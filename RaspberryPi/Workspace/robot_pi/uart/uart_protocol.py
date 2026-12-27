"""Raspberry Pi UART facade and serial workers for the STM32 wire protocol."""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from secrets import randbelow
from typing import Callable

try:
    import serial  # type: ignore  # pyserial is required for real UART
except ImportError:
    serial = None

from robot_pi.uart.heartbeat_state import HEARTBEAT_PERIOD_MS, HeartbeatState
from robot_pi.uart.uart_commands import COMMAND_TIMEOUT_S, QUEUE_LEN, CommandEngine, CommandResult, put_nowait
from robot_pi.uart.uart_frame import (
    ACK_TEXT, COMMAND_ERRORS, CRC8_INIT, CRC8_POLY, CRC8_XOROUT,
    DATA_LEN, FOOTER, HEADER, MOTOR_COMMANDS, PACKET_SIZE, SEQ_NONE,
    STATUS_ERRORS, STATUS_EVENTS, TELEMETRY_IDS, Command, PacketParser, Status, StatusMsg, crc8, encode,
    MAX_SPEED_KP_X10000, SPEED_KP_SCALE, pack_rear_speed_percent, pack_speed_kp,
    seq_str, status_to_str,
)
from robot_pi.uart.uart_imu import ImuSample, ImuTelemetry
from robot_pi.uart.uart_link import LIVENESS_COMMANDS, UartLink
from robot_pi.uart.uart_telemetry import TELEMETRY_MAX_AGE_S, TELEMETRY_PAIR_TIMEOUT_S, TelemetryAssembler

log = logging.getLogger("uart")
BAUD = 115200
LINK_CHECK_PERIOD_MS = 20
ALIVE_TIMEOUT_MS = 300
_HEARTBEAT_PERIOD = HEARTBEAT_PERIOD_MS / 1000
_LINK_CHECK_PERIOD = LINK_CHECK_PERIOD_MS / 1000
_ALIVE_TIMEOUT = ALIVE_TIMEOUT_MS / 1000

StatusHandler = Callable[[StatusMsg], None]
_ACK_TEXT = ACK_TEXT
_seq_str = seq_str
_put = put_nowait


def _on_error(msg: StatusMsg) -> None:
    log.error("%s rx=0x%02X seq=%s", status_to_str(msg.id), msg.data, seq_str(msg.seq))


def _on_event(msg: StatusMsg) -> None:
    level = logging.WARNING if msg.id == Status.EVT_LINK_FAILSAFE else logging.INFO
    log.log(level, "%s data=0x%04X seq=%s", status_to_str(msg.id), msg.data, seq_str(msg.seq))


class UartProtocol:
    """Own serial I/O; delegate state transitions to the responsible object."""

    def __init__(self, port: str = "/dev/serial0", baudrate: int = BAUD, *,
                 initial_sequence: int = 1, serial_factory=None) -> None:
        if serial_factory is None:
            if serial is None:
                raise OSError("pyserial is required for real UART")
            serial_factory = serial.Serial
        self._ser = serial_factory(port, baudrate, timeout=0.02, write_timeout=0.1)
        if os.name == "posix" and hasattr(self._ser, "fileno"):
            import fcntl
            try:
                fcntl.flock(self._ser.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                self._ser.close()
                raise OSError(f"Cannot own UART {port}: {exc}") from exc

        self._stopping = threading.Event()
        self._tx_ready = threading.Event()
        self._heartbeat_state = HeartbeatState()
        self._link = UartLink(
            self._heartbeat_state,
            alive_timeout=lambda: _ALIVE_TIMEOUT,
            heartbeat_period=lambda: _HEARTBEAT_PERIOD,
        )
        self._commands = CommandEngine(
            initial_sequence=initial_sequence,
            initial_tag=randbelow(65535) + 1,
            available=lambda: not self._stopping.is_set() and getattr(self._ser, "is_open", True),
            wake=self._tx_ready,
            timeout=lambda: COMMAND_TIMEOUT_S,
        )
        self._telemetry = TelemetryAssembler()
        self._imu = ImuTelemetry()
        self._parser = PacketParser()
        self._status_q: queue.Queue[StatusMsg] = queue.Queue(QUEUE_LEN)
        self._handlers: dict[int, StatusHandler] = {
            **dict.fromkeys(ACK_TEXT, self._on_ack),
            **dict.fromkeys(STATUS_ERRORS, _on_error),
            **dict.fromkeys(STATUS_EVENTS, _on_event),
        }
        self._handlers[Status.ACK_HEARTBEAT] = lambda msg: log.debug(
            "ACK_HEARTBEAT seq=%s (%u us)", seq_str(msg.seq), msg.data)
        self._threads = [
            threading.Thread(target=fn, name=name, daemon=True)
            for name, fn in (("uartTxTask", self._tx_task),
                             ("uartRxTask", self._rx_task),
                             ("statusTask", self._status_task),
                             ("linkTask", self._link_task))
        ]

    def __enter__(self) -> UartProtocol:
        for worker in self._threads:
            worker.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stopping.set()
        self._tx_ready.set()
        for worker in self._threads:
            worker.join(timeout=1.0)
        self._ser.close()

    def runtime_failure(self) -> str | None:
        if fault := self._link.failure():
            return fault
        if not self.is_open:
            return "uart_closed"
        for worker in self._threads:
            if not worker.is_alive():
                return f"{worker.name}_stopped"
        return None

    @property
    def is_open(self) -> bool:
        return bool(getattr(self._ser, "is_open", True))

    def alive(self) -> None:
        self._link.alive()

    def heartbeat_ack_age_ms(self) -> int | None:
        return self._link.ack_age_ms()

    def inhibit_motion(self) -> None:
        self._commands.inhibit_motion()

    def send(self, command: int, data: int = 0) -> int:
        return self._commands.send(command, data)

    def request_stop(self) -> str:
        return self._commands.request_stop()

    def request_bench_command(self, command: Command) -> str:
        return self._commands.request_bench_command(command)

    def request_rear_speed_percent(self, left: int, right: int) -> str:
        return self._commands.request_rear_speed_percent(left, right)

    def request_speed_kp(self, kp_x10000: int) -> str:
        return self._commands.request_speed_kp(kp_x10000)

    def request_rear_speed_control(self, enabled: bool) -> str:
        return self._commands.request_rear_speed_control(enabled)

    def request_wheel_duty(self, wheel: str, percent: int) -> str:
        return self._commands.request_wheel_duty(wheel, percent)

    def command_deadline(self, command_id: str) -> float | None:
        return self._commands.deadline(command_id)

    def command_result(self, command_id: str) -> dict | None:
        return self._commands.result(command_id)

    def stop_result(self, command_id: str) -> dict | None:
        return self._commands.stop_result(command_id)

    def bench_motion_ready(self) -> bool:
        return self._commands.bench_motion_ready()

    def read_motor_telemetry(self) -> dict | None:
        return self._telemetry.read()

    def read_wheel_pwm(self) -> dict | None:
        """Newest RPM sample plus the PWM the firmware reports it is applying."""
        return self._telemetry.read_with_pwm()

    def clear_motor_telemetry(self) -> None:
        self._telemetry.clear()

    def read_imu_telemetry(self) -> dict | None:
        return self._imu.read()

    def imu_samples_since(self, sample_id: int) -> list[ImuSample]:
        return self._imu.samples_since(sample_id)

    def clear_imu_telemetry(self) -> None:
        self._imu.clear()

    def on_status(self, status_id: int) -> Callable[[StatusHandler], StatusHandler]:
        def register(fn: StatusHandler) -> StatusHandler:
            self._handlers[int(status_id)] = fn
            return fn
        return register

    def status_post(self, msg: StatusMsg) -> bool:
        return put_nowait(self._status_q, msg)

    def _on_ack(self, msg: StatusMsg) -> None:
        if self._commands.is_tagged(msg):
            log.info("%s %s (tag=%u) seq=%s", status_to_str(msg.id), ACK_TEXT[msg.id],
                     msg.data, seq_str(msg.seq))
        else:
            log.info("%s %s (%u us) seq=%s", status_to_str(msg.id), ACK_TEXT[msg.id],
                     msg.data, seq_str(msg.seq))

    def _tx_task(self) -> None:
        while not self._stopping.is_set():
            self._tx_ready.wait(0.05)
            self._tx_ready.clear()
            next_item = self._commands.next_frame()
            if next_item is None:
                continue
            frame, result = next_item
            if self._stopping.is_set():
                return
            try:
                written = self._ser.write(frame)
            except OSError as exc:
                log.warning("UART write failed: %s", exc)
                written = 0
            if written != len(frame):
                self._link.write_failed()
            self._commands.record_write(result, written, frame)
            if written != len(frame):
                continue
            command = frame[1]
            self._link.frame_written(command)
            level = logging.DEBUG if command == Command.HEARTBEAT else logging.INFO
            log.log(level, "Send successfully! seq=%u %s", frame[5], frame.hex(" ").upper())

    def _rx_task(self) -> None:
        while not self._stopping.is_set():
            try:
                chunk = self._ser.read(self._ser.in_waiting or 1)
            except OSError as exc:
                log.error("UART read failed: %s", exc)
                return
            for msg in self._parser.feed(chunk):
                if msg.id in TELEMETRY_IDS:
                    self._telemetry.accept(msg)
                    continue
                if msg.id == Status.TELEMETRY_IMU_GZ_MRAD_S:
                    self._imu.accept_gz(msg)
                    continue
                if msg.id == Status.TELEMETRY_IMU_STATE:
                    self._imu.accept_state(msg)
                    continue
                if msg.id == Status.ACK_HEARTBEAT and msg.seq == SEQ_NONE:
                    self._link.record_ack()
                elif msg.seq != SEQ_NONE:
                    self._commands.accept_status(msg)
                if not self.status_post(msg):
                    log.warning("Status queue full. Status dropped")

    def _status_task(self) -> None:
        while not self._stopping.is_set():
            try:
                msg = self._status_q.get(timeout=0.05)
            except queue.Empty:
                continue
            if (handler := self._handlers.get(msg.id)) is None:
                log.warning("Unknown status id=0x%02X data=%u seq=%s",
                            msg.id, msg.data, seq_str(msg.seq))
                continue
            try:
                handler(msg)
            except Exception:
                log.exception("status handler 0x%02X failed", msg.id)

    def _link_task(self) -> None:
        while not self._stopping.wait(_LINK_CHECK_PERIOD):
            now = time.monotonic()
            if not self._link.heartbeat_due(now):
                continue
            if self._commands.queue_heartbeat():
                self._link.heartbeat_queued(now)
            else:
                log.debug("Heartbeat not queued")

    # Compatibility for existing diagnostic scripts that inspect private state.
    @property
    def _seq_lock(self):
        return self._commands.lock

    @property
    def _tx_q(self):
        return self._commands.tx_q

    @property
    def _pending(self):
        return self._commands.pending

    @property
    def _bench_ready(self):
        return self._commands.bench_ready

    @_bench_ready.setter
    def _bench_ready(self, value):
        self._commands.bench_ready = value

    @property
    def _next_seq(self):
        return self._commands.next_seq

    @_next_seq.setter
    def _next_seq(self, value):
        self._commands.next_seq = value

    @property
    def _last_alive(self):
        return self._link.last_alive

    @property
    def _last_tx(self):
        return self._link.last_tx

    @property
    def _tx_fault(self):
        return self._link.failure()

    @_tx_fault.setter
    def _tx_fault(self, value):
        with self._link.lock:
            self._link.tx_fault = value

    def _record_rear_speed(self, msg: StatusMsg) -> None:
        self._telemetry.accept(msg)

    def _command_status(self, msg: StatusMsg) -> None:
        self._commands.accept_status(msg)

    def _alive_fresh(self) -> bool:
        return self._link.alive_fresh()

    def _send_heartbeat(self) -> bool:
        return self._commands.queue_heartbeat()
