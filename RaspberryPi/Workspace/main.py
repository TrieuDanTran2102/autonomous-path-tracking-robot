import logging
import os
import signal
import threading

from http_server import PORT, TOKEN, PiHttpServer
from mission_store import MissionStore, default_mission_directory
from status_led import StatusLED
from uart_protocol import UartProtocol

log = logging.getLogger(__name__)
ALIVE_STEP = 0.05


def robot_command(uart, command):
    if command == "START":
        return "mission_start_unavailable"
    if command == "ARM":
        return "arm_unsupported"
    if command != "STOP":
        return "invalid_command"
    try:
        command_id = uart.request_stop()
    except RuntimeError as exc:
        return str(exc)
    return {"command_id": command_id}


def main(stop: threading.Event) -> None:
    if not TOKEN:
        raise SystemExit("Hãy đặt biến môi trường PI_API_TOKEN")

    led = StatusLED()
    try:
        try:
            led.start()
        except (OSError, RuntimeError) as exc:
            log.warning("ACT LED unavailable: %s", exc)

        with UartProtocol("/dev/serial0") as uart:
            with PiHttpServer(("0.0.0.0", PORT), TOKEN, uart.heartbeat_ack_age_ms) as server:
                server.mission_store = MissionStore(default_mission_directory())
                server.command_backend = lambda command: robot_command(uart, command)
                server.read_command_result = uart.stop_result
                http_thread = threading.Thread(
                    target=server.serve_forever, kwargs={"poll_interval": 0.1}, name="Pi HTTP"
                )
                http_thread.start()
                try:
                    log.info("Pi HTTP listening on 0.0.0.0:%d", PORT)
                    while not stop.is_set():
                        if not http_thread.is_alive():
                            raise RuntimeError("Pi HTTP server stopped")
                        uart.alive()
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
    main(stop)
