"""Run the Pi HTTP API with terminal-controlled STM32 heartbeat ACKs."""

import errno
import os
import random
import signal
import threading
import time

from robot_pi.uart.heartbeat_state import HEARTBEAT_PERIOD_MS, HeartbeatState
from robot_pi.api.http_server import PORT, PiHttpServer, heartbeat_online
from robot_pi.mission.mission_store import MissionStore, default_mission_directory

RPM_PROFILES = {
    "normal": (36.5, -35.2),
    "zero": (0, -35.2),
    "missing": (None, -35.2),
}
WHEELS = ("RL", "RR")
RANDOM_RPM_LIMIT = 50
TERMINAL_HELP = "Commands: on, off, rpm normal|zero|missing|random|off, quit."


class SimulatedStm32:
    def __init__(self, heartbeat):
        self._heartbeat = heartbeat
        self._lock = threading.Lock()
        self._state = "stopped"
        self._sample = None
        self._sample_id = 0

    def command(self, command):
        with self._lock:
            if command == "STOP":
                self._state = "stopped"
                return None
            if not heartbeat_online(self._heartbeat.heartbeat_ack_age_ms()):
                self._state = "stopped"
                return "heartbeat_unavailable"
            if command == "ARM":
                if self._state == "stopped":
                    self._state = "armed"
                return None
            if self._state == "stopped":
                return "not_armed"
            self._state = "running"
            return None

    def publish(self, profile):
        if profile == "random":
            rpm = tuple(round(random.uniform(-RANDOM_RPM_LIMIT, RANDOM_RPM_LIMIT), 1) for _ in WHEELS)
        else:
            rpm = RPM_PROFILES[profile]
        with self._lock:
            self._sample_id += 1
            self._sample = (self._sample_id, time.monotonic(), rpm)

    def telemetry(self):
        with self._lock:
            if self._sample is None:
                return None
            sample_id, sampled_at, rpm = self._sample
            return {
                "sample_id": sample_id,
                "age_ms": int((time.monotonic() - sampled_at) * 1000),
                "wheel_rpm": dict(zip(WHEELS, rpm)),
            }


def main() -> None:
    token = os.environ.get("PI_API_TOKEN", "")
    if not token:
        raise SystemExit("Set PI_API_TOKEN before starting the simulator.")

    heartbeat = HeartbeatState()
    stm32 = SimulatedStm32(heartbeat)
    directory = os.environ.get("PI_SIM_MISSION_DIR") or default_mission_directory(simulated=True)
    try:
        server = PiHttpServer(
            ("0.0.0.0", PORT), token, heartbeat.heartbeat_ack_age_ms,
            mission_store=MissionStore(directory), command_backend=stm32.command,
            read_motor_telemetry=stm32.telemetry, simulated=True,
        )
    except OSError as exc:
        if exc.errno in (errno.EADDRINUSE, 10048):
            raise SystemExit(f"Cannot listen on port {PORT}: address already in use.") from None
        raise

    # The terminal and emitter share this lock so ACKs stop before "ACK OFF" is printed.
    control = threading.Condition()
    enabled = False
    profile = "off"
    stopping = False

    def emit_samples() -> None:
        with control:
            while not stopping:
                if enabled:
                    heartbeat.record_ack()
                if profile != "off":
                    stm32.publish(profile)
                control.wait(HEARTBEAT_PERIOD_MS / 1000 if enabled or profile != "off" else None)

    with server:
        emitter = threading.Thread(target=emit_samples, name="STM32 simulator")
        http = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1})
        http.start()
        try:
            emitter.start()
            print(f"STM32 simulator listening on 0.0.0.0:{server.server_port}. ACK OFF.")
            print(TERMINAL_HELP)
            while True:
                command = input().strip().lower()
                if command == "quit":
                    break
                if command.startswith("rpm "):
                    mode = command[4:]
                    if mode in RPM_PROFILES or mode in ("random", "off"):
                        with control:
                            profile = mode
                            control.notify()
                        print(f"RPM profile: {mode}.")
                        continue
                if command not in ("on", "off"):
                    print(TERMINAL_HELP)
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
