"""Run the Pi HTTP API with terminal-controlled STM32 heartbeat ACKs."""

import errno
import os
import signal
import threading

from heartbeat_state import HEARTBEAT_PERIOD_MS, HeartbeatState
from http_server import PORT, PiHttpServer


def main() -> None:
    token = os.environ.get("PI_API_TOKEN", "")
    if not token:
        raise SystemExit("Set PI_API_TOKEN before starting the simulator.")

    heartbeat = HeartbeatState()
    try:
        server = PiHttpServer(("0.0.0.0", PORT), token, heartbeat.heartbeat_ack_age_ms)
    except OSError as exc:
        if exc.errno in (errno.EADDRINUSE, 10048):
            raise SystemExit(f"Cannot listen on port {PORT}: address already in use.") from None
        raise

    # The terminal and emitter share this lock so ACKs stop before "ACK OFF" is printed.
    control = threading.Condition()
    enabled = False
    stopping = False

    def emit_acks() -> None:
        with control:
            while not stopping:
                if enabled:
                    heartbeat.record_ack()
                    control.wait(HEARTBEAT_PERIOD_MS / 1000)
                else:
                    control.wait()

    with server:
        emitter = threading.Thread(target=emit_acks, name="STM32 ACK simulator")
        http = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1})
        http.start()
        try:
            emitter.start()
            print(f"STM32 simulator listening on 0.0.0.0:{server.server_port}. ACK OFF.")
            print("Commands: on, off, quit. Press Enter after each command.")
            while True:
                command = input().strip().lower()
                if command == "quit":
                    break
                if command not in ("on", "off"):
                    print("Commands: on, off, quit.")
                    continue
                with control:
                    enabled = command == "on"
                    control.notify()
                print(f"ACK {'ON' if enabled else 'OFF'}.")
        except (EOFError, KeyboardInterrupt):
            pass
        finally:
            with control:
                stopping = True
                control.notify()
            server.shutdown()
            http.join()
            if emitter.ident is not None:
                emitter.join()


if __name__ == "__main__":
    def terminate(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, terminate)
    main()
