"""Run one bounded motor and STOP sequence against a simulated or real UART."""

from __future__ import annotations

import argparse
from datetime import datetime
import logging
import queue
import signal
import threading
import time
from pathlib import Path
from secrets import randbelow
from uuid import uuid4

from robot_pi.uart.uart_protocol import (
    COMMAND_TIMEOUT_S, MOTOR_COMMANDS as UART_MOTOR_COMMANDS, Command, PacketParser, Status,
    UartProtocol, encode,
)
from robot_pi.app.paths import MOTOR_SEQUENCE_LOG_DIR

PORT = "/dev/serial0"
HEARTBEAT_FRESH_MS = 300
HEARTBEAT_WAIT_S = 2
MIN_HOLD_S = 1.0
MAX_HOLD_S = 5.0
POLL_S = 0.01
EVT_LINK_FAILSAFE = 0x32
MOTOR_COMMANDS = {"front-left": Command.START_FRONT_LEFT}
TERMINAL_STATES = {"executed", "failed", "unconfirmed"}
log = logging.getLogger("motor_sequence")


class FakeSerial:
    """Echo tagged firmware replies through the real UART frame parser."""

    in_waiting = 0

    def __init__(self, _port, _baud, *, timeout, write_timeout):
        self.is_open = True
        self._timeout = timeout
        self._parser = PacketParser()
        self._replies = queue.Queue()

    def write(self, frame):
        for message in self._parser.feed(frame):
            for reply in self.responses(message):
                self._replies.put(reply)
        return len(frame)

    def responses(self, message):
        if message.id == Command.HEARTBEAT:
            yield encode(Status.ACK_HEARTBEAT, 0, message.seq)
        elif message.id == Command.STOP or message.id in UART_MOTOR_COMMANDS:
            yield encode(Status.ACK_UART, message.data, message.seq)
            yield encode(Status.ACK_MOTOR, message.data, message.seq)
        elif message.id in (Command.SYNC, Command.START):
            yield encode(Status.ACK_UART, message.data, message.seq)
            ack = Status.ACK_SYNC if message.id == Command.SYNC else Status.ACK_LINK_RECOVERED
            yield encode(ack, message.data, message.seq)

    def read(self, _size):
        try:
            return self._replies.get(timeout=self._timeout)
        except queue.Empty:
            return b""

    def close(self):
        self.is_open = False


class SimulatedUart(UartProtocol):
    def __init__(self, serial_factory=FakeSerial):
        super().__init__("fake-uart", serial_factory=serial_factory)
        # The fake starts in an already-synchronized session, without a SYNC frame.
        self._bench_ready = True


def wait_command(uart, command_id, *, monitor=None):
    deadline = time.monotonic() + COMMAND_TIMEOUT_S + POLL_S
    while True:
        uart.alive()
        if monitor is not None:
            monitor()
        result = uart.command_result(command_id)
        if result is not None and result["state"] in TERMINAL_STATES:
            return result
        if time.monotonic() >= deadline:
            raise RuntimeError("command tracking deadline exceeded")
        time.sleep(POLL_S)


def run_sequence(uart, command, hold_seconds, cancelled, *, prepare=False):
    motor_id = None
    motor_complete = hold_complete = stop_complete = False
    failsafe = threading.Event()

    @uart.on_status(EVT_LINK_FAILSAFE)
    def on_failsafe(message):
        if message.seq == 0:
            log.warning("STM32 EVT_LINK_FAILSAFE code=0x%02X data=%d", message.id, message.data)
            failsafe.set()

    def require_heartbeat(*, preparing=False):
        if cancelled.is_set():
            raise RuntimeError("interrupted")
        if failsafe.is_set() and not preparing:
            raise RuntimeError("STM32 reported failsafe")
        age = uart.heartbeat_ack_age_ms()
        if age is None or age >= HEARTBEAT_FRESH_MS:
            raise RuntimeError("heartbeat lost")

    try:
        log.info("Checking heartbeat ACK")
        deadline = time.monotonic() + HEARTBEAT_WAIT_S
        while True:
            uart.alive()
            if cancelled.is_set():
                raise RuntimeError("interrupted before motor")
            age = uart.heartbeat_ack_age_ms()
            if age is not None and age < HEARTBEAT_FRESH_MS:
                log.info("Heartbeat confirmed ACK_HEARTBEAT code=0x%02X seq=0 age_ms=%d",
                         Status.ACK_HEARTBEAT, age)
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("no fresh heartbeat ACK")
            time.sleep(POLL_S)

        if prepare:
            for step in (Command.STOP, Command.SYNC, Command.START):
                require_heartbeat(preparing=True)
                if step == Command.START:
                    failsafe.clear()
                command_id = (uart.request_stop() if step == Command.STOP
                              else uart.request_bench_command(step))
                result = wait_command(
                    uart, command_id, monitor=lambda: require_heartbeat(preparing=True)
                )
                log.info("Preparation %s: %s", step.name, result)
                if result["state"] != "executed":
                    raise RuntimeError(f"preparation {step.name} not confirmed: {result['error']}")
        require_heartbeat()
        if not uart.bench_motion_ready():
            raise RuntimeError("motion readiness unverified: fresh session lacks confirmed STOP/SYNC "
                               "and firmware provides no read-only failsafe/sequence check")
        log.info("Sending motor command=%s opcode=0x%02X", command.name, command)
        motor_id = uart.request_bench_command(command)
        motor = wait_command(uart, motor_id, monitor=require_heartbeat)
        log.info("Motor response: %s", motor)
        if motor["state"] != "executed":
            raise RuntimeError(f"motor not confirmed: {motor['error']}")
        motor_complete = True
        log.info("Hold started duration_s=%.3f", hold_seconds)
        deadline = time.monotonic() + hold_seconds
        try:
            while True:
                uart.alive()
                require_heartbeat()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    hold_complete = True
                    break
                time.sleep(min(remaining, POLL_S))
        finally:
            log.info("Hold ended completed=%s", hold_complete)
    except (OSError, RuntimeError, KeyboardInterrupt) as exc:
        log.error("Sequence interrupted: %s", exc or "Ctrl+C")
    finally:
        if motor_id is not None:
            try:
                log.info("Sending priority STOP opcode=0x%02X", Command.STOP)
                stop_id = uart.request_stop()
                log.info("Tracking STOP command_id=%s", stop_id)
                stop = wait_command(uart, stop_id)
                stop_complete = stop["state"] == "executed"
                log.info("STOP response: %s", stop)
            except (OSError, RuntimeError, KeyboardInterrupt) as exc:
                log.error("STOP tracking failed: %s", exc or "Ctrl+C")
            if stop_complete:
                log.info("Firmware confirmed STOP (source=%s). Wheel standstill was not measured.",
                         "simulated" if isinstance(uart, SimulatedUart) else "UART")
            else:
                log.error("STOP chưa được xác nhận")

    complete = motor_complete and hold_complete and stop_complete and not cancelled.is_set()
    log.info("Summary outcome=%s motor_confirmed=%s hold_completed=%s stop_confirmed=%s interrupted=%s",
             "complete" if complete else "incomplete", motor_complete, hold_complete,
             stop_complete, cancelled.is_set())
    return complete


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real-uart", action="store_true")
    parser.add_argument("--prepare", action="store_true",
                        help="explicitly run confirmed STOP, SYNC and watchdog recovery before motion")
    parser.add_argument("--command", choices=MOTOR_COMMANDS)
    parser.add_argument("--hold", type=float, metavar="SECONDS")
    parser.add_argument("--log-dir", type=Path, default=MOTOR_SEQUENCE_LOG_DIR)
    args = parser.parse_args(argv)
    if args.real_uart and (args.command is None or args.hold is None):
        parser.error("--real-uart requires --command and --hold")
    hold = args.hold if args.hold is not None else MIN_HOLD_S
    if not MIN_HOLD_S <= hold <= MAX_HOLD_S:
        parser.error(f"--hold must be between {MIN_HOLD_S:g} and {MAX_HOLD_S:g} seconds")
    command = MOTOR_COMMANDS[args.command or "front-left"]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = (args.log_dir / f"motor_sequence_{stamp}_{uuid4().hex[:8]}.log").resolve()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(path, mode="x", encoding="utf-8")
    except OSError as exc:
        parser.exit(1, f"Cannot open motor sequence log {path}: {exc}\n")

    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler(), file_handler],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
    cancelled = threading.Event()

    def interrupt(*_):
        cancelled.set()

    signals = {sig: signal.signal(sig, interrupt) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        log.info("Log file: %s", path)
        log.info("Mode=%s port=%s command=%s opcode=0x%02X hold_s=%.3f",
                 "real-uart" if args.real_uart else "simulation",
                 PORT if args.real_uart else "fake-uart", command.name, command, hold)
        uart = (UartProtocol(PORT, initial_sequence=randbelow(255) + 1)
                if args.real_uart else SimulatedUart())
        with uart:
            return 0 if run_sequence(uart, command, hold, cancelled, prepare=args.prepare) else 1
    except Exception:
        log.exception("Summary outcome=incomplete due to UART or program error")
        return 1
    finally:
        for sig, previous in signals.items():
            signal.signal(sig, previous)
        logging.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
