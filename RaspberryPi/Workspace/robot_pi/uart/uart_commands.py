"""Thread-safe UART command sequencing, priority STOP and ACK correlation."""

from __future__ import annotations

import logging
import queue
import struct
import threading
import time
from dataclasses import dataclass
from typing import Callable
from uuid import uuid4

from robot_pi.uart.uart_frame import (
    ACK_TEXT, COMMAND_ERRORS, MOTOR_COMMANDS, SEQ_NONE, Command, Status,
    StatusMsg, encode, pack_rear_speed_percent, pack_speed_kp, pack_wheel_duty, status_to_str,
)

log = logging.getLogger("uart")
QUEUE_LEN = 16
COMMAND_TIMEOUT_S = 0.75


def put_nowait(q: queue.Queue, item) -> bool:
    try:
        q.put_nowait(item)
    except queue.Full:
        return False
    return True


@dataclass
class CommandResult:
    command_id: str
    seq: int
    deadline: float
    command: Command
    tag: int
    queued_at: float
    state: str = "queued"
    frame_ack: bool = False
    completion: str | None = None
    error: str | None = None


class CommandEngine:
    """Owns every value that affects sequence allocation and command completion."""

    def __init__(self, *, initial_sequence: int, initial_tag: int,
                 available: Callable[[], bool], wake: threading.Event,
                 timeout: Callable[[], float]) -> None:
        self.lock = threading.Lock()
        self.tx_q: queue.Queue[bytes] = queue.Queue(QUEUE_LEN)
        self.wake = wake
        self.available = available
        self.timeout = timeout
        self.next_seq = initial_sequence
        self.next_tag = initial_tag
        self.pending: CommandResult | None = None
        self.results: dict[str, CommandResult] = {}
        self.motion_inhibited = False
        self.shutdown_inhibited = False
        self.confirmed_stop_tag = 0
        self.bench_ready = False

    def inhibit_motion(self) -> None:
        with self.lock:
            self.shutdown_inhibited = True
            self.bench_ready = False

    def send(self, command: int, data: int = 0) -> int:
        with self.lock:
            if (self.motion_inhibited or self.shutdown_inhibited) and command not in (Command.STOP, Command.IDLE):
                return SEQ_NONE
            seq = self.next_seq
            try:
                frame = encode(Command(command), data, seq)
            except (ValueError, struct.error):
                return SEQ_NONE
            if not put_nowait(self.tx_q, frame):
                return SEQ_NONE
            self.next_seq = seq % 255 + 1
            self.wake.set()
            return seq

    def queue_heartbeat(self) -> bool:
        with self.lock:
            queued = put_nowait(self.tx_q, encode(Command.HEARTBEAT, 0, SEQ_NONE))
            if queued:
                self.wake.set()
            return queued

    def _queue_command(self, command: Command, tag: int | None = None) -> str:
        if not self.available():
            raise RuntimeError("uart_unavailable")
        if tag is None:
            tag = self.next_tag
            self.next_tag = tag % 65535 + 1
        seq = self.next_seq
        self.next_seq = seq % 255 + 1
        queued_at = time.monotonic()
        result = CommandResult(uuid4().hex, seq, queued_at + self.timeout(),
                               command, tag, queued_at)
        if len(self.results) >= 256:
            del self.results[next(iter(self.results))]
        self.results[result.command_id] = result
        self.pending = result
        log.info("UART queued command=%s opcode=0x%02X seq=%d tag=%d command_id=%s",
                 command.name, command, seq, tag, result.command_id)
        self.wake.set()
        return result.command_id

    def request_stop(self) -> str:
        with self.lock:
            self.motion_inhibited = True
            self.bench_ready = False
            self.confirmed_stop_tag = 0
            while True:
                try:
                    self.tx_q.get_nowait()
                except queue.Empty:
                    break
            self._expire_command()
            if self.pending is not None:
                if self.pending.command == Command.STOP:
                    return self.pending.command_id
                self._finish(self.pending, "unconfirmed", "superseded_by_stop")
            return self._queue_command(Command.STOP)

    def request_bench_command(self, command: Command) -> str:
        with self.lock:
            if self.shutdown_inhibited:
                raise RuntimeError("motion_inhibited")
            self._expire_command()
            if self.pending is not None:
                raise RuntimeError("command_pending")
            if command == Command.SYNC and self.confirmed_stop_tag:
                return self._queue_command(command, self.confirmed_stop_tag)
            if (command == Command.START or command in MOTOR_COMMANDS) and self.bench_ready:
                return self._queue_command(command)
            raise RuntimeError("confirmed_stop_and_sync_required")

    def request_rear_speed_percent(self, left: int, right: int) -> str:
        payload = pack_rear_speed_percent(left, right)
        with self.lock:
            self._check_rear_ready()
            return self._queue_command(Command.SET_REAR_SPEED_PERCENT, payload)

    def request_speed_kp(self, kp_x10000: int) -> str:
        payload = pack_speed_kp(kp_x10000)
        with self.lock:
            self._check_rear_ready()
            return self._queue_command(Command.SET_SPEED_KP, payload)

    def request_wheel_duty(self, wheel: str, percent: int) -> str:
        payload = pack_wheel_duty(wheel, percent)
        with self.lock:
            self._check_rear_ready()
            return self._queue_command(Command.SET_WHEEL_DUTY, payload)

    def request_rear_speed_control(self, enabled: bool) -> str:
        if type(enabled) is not bool:
            raise ValueError("enabled must be bool")
        with self.lock:
            self._check_rear_ready()
            command = Command.ENABLE_REAR_SPEED if enabled else Command.DISABLE_REAR_SPEED
            return self._queue_command(command)

    def _check_rear_ready(self) -> None:
        if self.shutdown_inhibited:
            raise RuntimeError("motion_inhibited")
        self._expire_command()
        if self.pending is not None:
            raise RuntimeError("command_pending")
        if not self.bench_ready:
            raise RuntimeError("confirmed_stop_and_sync_required")

    def deadline(self, command_id: str) -> float | None:
        with self.lock:
            result = self.results.get(command_id)
            return result.deadline if result is not None else None

    def result(self, command_id: str) -> dict | None:
        with self.lock:
            self._expire_command()
            result = self.results.get(command_id)
            if result is None:
                return None
            return {
                "command_id": command_id, "command": result.command.name, "seq": result.seq,
                "state": "queued" if result.state == "sending" else result.state,
                "frame_ack": result.frame_ack, "error": result.error,
            }

    def stop_result(self, command_id: str) -> dict | None:
        result = self.result(command_id)
        return result if result and result["command"] == "STOP" else None

    def bench_motion_ready(self) -> bool:
        with self.lock:
            return self.bench_ready

    def is_tagged(self, msg: StatusMsg) -> bool:
        with self.lock:
            return any(result.seq == msg.seq and result.tag == msg.data
                       for result in self.results.values())

    def next_frame(self) -> tuple[bytes, CommandResult | None] | None:
        with self.lock:
            self._expire_command()
            result = self.pending
            if result is not None and result.state == "queued":
                result.state = "sending"
                frame = encode(result.command, result.tag, result.seq)
            else:
                result = None
                try:
                    frame = self.tx_q.get_nowait()
                except queue.Empty:
                    return None
            if not self.tx_q.empty():
                self.wake.set()
            return frame, result

    def record_write(self, result: CommandResult | None, written: int, frame: bytes) -> None:
        if result is None:
            return
        if written == len(frame):
            log.info("UART written command=%s opcode=0x%02X seq=%d command_id=%s",
                     result.command.name, result.command, result.seq, result.command_id)
        with self.lock:
            self._expire_command()
            if self.pending is result:
                if written != len(frame):
                    self._finish(result, "failed", "uart_write_failed")
                elif result.completion:
                    self._complete_reply(result)
                else:
                    result.state = "frame_received" if result.frame_ack else "sent"

    def accept_status(self, msg: StatusMsg) -> None:
        with self.lock:
            self._expire_command()
            result = self.pending
            reason = None
            if result is None:
                reason = "no_pending_command (late or unsolicited)"
            elif result.seq != msg.seq:
                reason = f"wrong_sequence (expected {result.seq})"
            elif result.tag != msg.data:
                reason = "wrong_tag"
            elif result.state == "queued":
                reason = "command_not_sent"
            if reason is not None:
                if self.results and (msg.id in ACK_TEXT or msg.id in COMMAND_ERRORS):
                    log.info("UART ignored %s code=0x%02X seq=%d data=%d: %s",
                             status_to_str(msg.id), msg.id, msg.seq, msg.data, reason)
                return
            log.info("UART matched %s code=0x%02X seq=%d tag=%d command_id=%s elapsed_ms=%.1f",
                     status_to_str(msg.id), msg.id, msg.seq, msg.data, result.command_id,
                     (time.monotonic() - result.queued_at) * 1000)
            if msg.id == Status.ACK_UART:
                result.frame_ack = True
                if result.state == "sent":
                    result.state = "frame_received"
                return
            expected = {
                Command.SYNC: Status.ACK_SYNC,
                Command.START: Status.ACK_LINK_RECOVERED,
            }.get(result.command, Status.ACK_MOTOR)
            if msg.id == expected:
                result.completion = "executed"
            elif msg.id in COMMAND_ERRORS and (
                result.command != Command.STOP or msg.id == Status.ERR_MOTOR_STOP_FAILED
            ):
                result.completion = status_to_str(msg.id)
            else:
                log.info("UART ignored %s seq=%d for %s: expected %s",
                         status_to_str(msg.id), msg.seq, result.command.name, expected.name)
                return
            if result.state != "sending":
                self._complete_reply(result)

    def _complete_reply(self, result: CommandResult) -> None:
        if result.completion == "executed":
            self._finish(result, "executed")
        else:
            self._finish(result, "failed", result.completion)

    def _expire_command(self) -> None:
        result = self.pending
        if result is not None and time.monotonic() >= result.deadline:
            if result.state == "queued":
                self._finish(result, "failed", "uart_queue_timeout")
            else:
                self._finish(result, "unconfirmed", "ack_timeout")

    def _finish(self, result: CommandResult, state: str, error: str | None = None) -> None:
        log.info("UART result command=%s seq=%d command_id=%s state=%s error=%s elapsed_ms=%.1f",
                 result.command.name, result.seq, result.command_id, state, error,
                 (time.monotonic() - result.queued_at) * 1000)
        result.state, result.error = state, error
        self.pending = None
        if state != "executed":
            self.bench_ready = False
            self.confirmed_stop_tag = 0
        elif result.command == Command.STOP:
            self.confirmed_stop_tag = result.tag
        elif result.command == Command.SYNC:
            self.confirmed_stop_tag = 0
            self.bench_ready = True
