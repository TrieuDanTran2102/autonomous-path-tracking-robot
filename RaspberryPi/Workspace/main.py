import logging
import os
import signal
import sys
import threading
from contextlib import ExitStack
from secrets import randbelow

from http_server import PORT, TOKEN, PiHttpServer, heartbeat_online
from mission_store import MissionStore, default_mission_directory
from status_led import StatusLED
from uart_protocol import Command, UartProtocol

log = logging.getLogger(__name__)
ALIVE_STEP = 0.05


def robot_command(uart, command):
    if command == "START":
        return "mission_start_unavailable"
    if command == "ARM":
        return "arm_unsupported"
    if command != "STOP":
        return "invalid_command"
    if uart is None:
        return "uart_unavailable"
    try:
        command_id = uart.request_stop()
    except RuntimeError as exc:
        return str(exc)
    return {"command_id": command_id}


def bench_console(uart, stop):
    commands = {"sync": Command.SYNC, "recover": Command.START,
                "front-left": Command.START_FRONT_LEFT}
    print("Bench commands: stop, sync, recover, front-left, quit", flush=True)
    for line in sys.stdin:
        name = line.strip().lower()
        if name == "quit":
            stop.set()
            return
        try:
            if name == "stop":
                command_id = uart.request_stop()
            elif name in commands:
                if name == "front-left" and not heartbeat_online(uart.heartbeat_ack_age_ms()):
                    raise RuntimeError("heartbeat_unavailable")
                command_id = uart.request_bench_command(commands[name])
            else:
                continue
        except RuntimeError as exc:
            print(str(exc), flush=True)
            continue
        while not stop.is_set():
            result = uart.command_result(command_id)
            if result["state"] in ("executed", "failed", "unconfirmed"):
                if result["state"] == "unconfirmed":
                    print("Chưa xác nhận", flush=True)
                print(result, flush=True)
                break
            stop.wait(0.02)
    stop.set()


def main(stop: threading.Event, *, bench=False) -> None:
    if not TOKEN:
        raise SystemExit("Hãy đặt biến môi trường PI_API_TOKEN")

    led = StatusLED()
    try:
        try:
            led.start()
        except (OSError, RuntimeError) as exc:
            log.warning("ACT LED unavailable: %s", exc)

        with ExitStack() as stack:
            try:
                uart = stack.enter_context(UartProtocol("/dev/serial0",
                                                       initial_sequence=randbelow(255) + 1))
            except OSError as exc:
                uart = None
                log.error("UART unavailable: %s", exc)
            age = uart.heartbeat_ack_age_ms if uart is not None else lambda: None
            with PiHttpServer(("0.0.0.0", PORT), TOKEN, age) as server:
                server.mission_store = MissionStore(default_mission_directory())
                server.command_backend = lambda command: robot_command(uart, command)
                if uart is not None:
                    server.read_command_result = uart.stop_result
                    server.read_motor_telemetry = (
                        lambda: uart.read_motor_telemetry()
                        if heartbeat_online(uart.heartbeat_ack_age_ms()) else None
                    )
                    if bench:
                        threading.Thread(target=bench_console, args=(uart, stop),
                                         name="Motor bench", daemon=True).start()
                http_thread = threading.Thread(
                    target=server.serve_forever, kwargs={"poll_interval": 0.1}, name="Pi HTTP"
                )
                http_thread.start()
                try:
                    log.info("Pi HTTP listening on 0.0.0.0:%d", PORT)
                    while not stop.is_set():
                        if not http_thread.is_alive():
                            raise RuntimeError("Pi HTTP server stopped")
                        if uart is not None:
                            uart.alive()
                            if not heartbeat_online(uart.heartbeat_ack_age_ms()):
                                uart.clear_motor_telemetry()
                        stop.wait(ALIVE_STEP)
                finally:
                    server.shutdown()
                    http_thread.join()
    finally:
        led.stop()


if __name__ == "__main__":
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    stop = threading.Event()

    def request_stop(*_):
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    if sys.argv[1:] not in ([], ["--bench-console"]):
        raise SystemExit("Usage: python3 main.py [--bench-console]")
    main(stop, bench="--bench-console" in sys.argv)
