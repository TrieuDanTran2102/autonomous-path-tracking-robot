"""Run the Pi HTTP API with terminal-controlled STM32 heartbeat ACKs."""

import errno
import os
import random
import signal
import threading
import time

from robot_pi.uart.heartbeat_state import HEARTBEAT_PERIOD_MS, HeartbeatState
from robot_pi.api.http_server import PORT, PiHttpServer, heartbeat_online
from robot_pi.uart.uart_imu import IMU_MAX_AGE_S
from robot_pi.mission.mission_store import MissionStore, default_mission_directory

SPEED_PROFILES = {
    "normal": (0.124, -0.120),
    "zero": (0, -0.120),
    "missing": (None, -0.120),
}
GYRO_PROFILES = {"normal": 0.100, "zero": 0.0}   # yaw rate, rad/s (+ = turning left)
GYRO_MODES = (*GYRO_PROFILES, "missing", "off")
WHEELS = ("RL", "RR")
RANDOM_SPEED_LIMIT_MPS = 0.5
IMU_MAX_AGE_MS = int(IMU_MAX_AGE_S * 1000)
TERMINAL_HELP = ("Commands: on, off, speed normal|zero|missing|random|off, "
                 "gyro normal|zero|missing|off, quit.")


class SimulatedStm32:
    def __init__(self, heartbeat):
        self._heartbeat = heartbeat
        self._lock = threading.Lock()
        self._state = "stopped"
        self._sample = None
        self._sample_id = 0
        self._imu_sample = None
        self._imu_sample_id = 0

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
            speed = tuple(round(random.uniform(-RANDOM_SPEED_LIMIT_MPS, RANDOM_SPEED_LIMIT_MPS), 3)
                          for _ in WHEELS)
        else:
            speed = SPEED_PROFILES[profile]
        with self._lock:
            self._sample_id += 1
            self._sample = (self._sample_id, time.monotonic(), speed)

    def publish_gyro(self, profile):
        with self._lock:
            if profile == "missing":      # the MPU is absent: no samples at all
                self._imu_sample = None
                return
            self._imu_sample_id += 1
            self._imu_sample = (self._imu_sample_id, time.monotonic(), GYRO_PROFILES[profile])

    def imu_telemetry(self):
        with self._lock:
            if self._imu_sample is None:
                return None
            sample_id, sampled_at, rate = self._imu_sample
            age_ms = int((time.monotonic() - sampled_at) * 1000)
            if age_ms >= IMU_MAX_AGE_MS:   # same freshness rule as the real Pi
                return None
            return {"sample_id": sample_id, "age_ms": age_ms, "state": 2,
                    "yaw_rate_rad_s": rate}

    def telemetry(self):
        with self._lock:
            if self._sample is None:
                return None
            sample_id, sampled_at, speed = self._sample
            return {
                "sample_id": sample_id,
                "age_ms": int((time.monotonic() - sampled_at) * 1000),
                "wheel_speed_mps": dict(zip(WHEELS, speed)),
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
            read_motor_telemetry=stm32.telemetry, read_imu_telemetry=stm32.imu_telemetry,
            simulated=True,
        )
    except OSError as exc:
        if exc.errno in (errno.EADDRINUSE, 10048):
            raise SystemExit(f"Cannot listen on port {PORT}: address already in use.") from None
        raise

    # The terminal and emitter share this lock so ACKs stop before "ACK OFF" is printed.
    control = threading.Condition()
    enabled = False
    profile = "off"
    gyro = "off"
    stopping = False

    def emit_samples() -> None:
        with control:
            while not stopping:
                if enabled:
                    heartbeat.record_ack()
                if profile != "off":
                    stm32.publish(profile)
                if gyro != "off":
                    stm32.publish_gyro(gyro)
                control.wait(HEARTBEAT_PERIOD_MS / 1000
                             if enabled or profile != "off" or gyro != "off" else None)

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
                if command.startswith("speed "):
                    mode = command[6:]
                    if mode in SPEED_PROFILES or mode in ("random", "off"):
                        with control:
                            profile = mode
                            control.notify()
                        print(f"Speed profile: {mode}.")
                        continue
                if command.startswith("gyro "):
                    mode = command[5:]
                    if mode in GYRO_MODES:
                        with control:
                            gyro = mode
                            if mode in ("missing", "off"):
                                stm32.publish_gyro("missing")
                            control.notify()
                        print(f"Gyro profile: {mode}.")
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
