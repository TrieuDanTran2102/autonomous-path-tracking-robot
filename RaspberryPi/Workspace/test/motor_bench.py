"""Test-only motor bench controller; one UART owner and bounded motion sessions."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
import logging
from pathlib import Path
import queue
from secrets import token_urlsafe
import threading
import time

from RaspberryPi.Workspace.test.motor_sequence_test import (
    FakeSerial, HEARTBEAT_FRESH_MS, HEARTBEAT_WAIT_S, POLL_S, wait_command,
)
from robot_pi.app.paths import DRIVE_CONFIG, DRIVE_LOG_DIR
from robot_pi.drive.drive_config import DriveConfig, action_for, signed_targets
from robot_pi.drive.run_log import RunLog
from robot_pi.drive.runner import PwmCheck, send_duties
from robot_pi.uart.uart_frame import WHEELS
from robot_pi.uart.uart_protocol import (
    MAX_SPEED_KP_X10000, MOTOR_COMMANDS, SPEED_KP_SCALE, Command, Status, UartProtocol, encode,
)


WHEEL_COMMANDS = (
    Command.START_REAR_PAIR, Command.START_REAR_LEFT, Command.START_REAR_RIGHT,
    Command.START_FRONT_LEFT, Command.START_FRONT_RIGHT,
    Command.START_LEFT_GROUP, Command.START_RIGHT_GROUP,
)
DRIVE_COMMANDS = (
    Command.FORWARD, Command.REVERSE, Command.TURN_LEFT, Command.TURN_RIGHT,
    Command.ROTATE_LEFT, Command.ROTATE_RIGHT,
)
HALT_COMMANDS = (Command.RAMP_STOP, Command.COAST, Command.BRAKE)
COMMAND_GROUPS = {"wheels": WHEEL_COMMANDS, "drive": DRIVE_COMMANDS, "halt": HALT_COMMANDS}
assert set(WHEEL_COMMANDS + DRIVE_COMMANDS + HALT_COMMANDS) == MOTOR_COMMANDS
TARGET_WAIT_S = 5.0
# Firmware cuts the motors when no 0x70 arrives for 500 ms while rear speed control is on
# (rear_speed_watchdog.c), so an active speed hold repeats the confirmed target.
TARGET_REFRESH_S = 0.2
# One-click speed-controlled driving: the sign of (RL, RR) for each direction.
DRIVE_DIRECTIONS = {
    "forward": (1, 1), "reverse": (-1, -1), "rotate_left": (-1, 1), "rotate_right": (1, -1),
}
MIN_DRIVE_HOLD_S = 0.5
MAX_DRIVE_HOLD_S = 30.0


@dataclass(frozen=True)
class BenchAction:
    kind: str
    command: Command | None = None
    hold: float | None = None
    left: int | None = None
    right: int | None = None
    kp: int | None = None          # Kp x 10000, for kind "kp"
    generation: int = 0

    @property
    def name(self) -> str:
        if self.command is not None:
            return self.command.name
        return {"set_speed": "SET_REAR_SPEED_PERCENT", "enable": "ENABLE_REAR_SPEED",
                "disable": "DISABLE_REAR_SPEED", "stop": "STOP", "drive": "DRIVE",
                "kp": "SET_SPEED_KP"}[self.kind]


@dataclass
class SpeedSession:
    phase: str = "idle"
    left: int | None = None
    right: int | None = None
    deadline: float | None = None


class BenchFakeSerial(FakeSerial):
    """Exercise the speed opcodes through the real Pi parser and command tracker."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.target_fresh = False
        self.target = (0, 0)

    def responses(self, message):
        command = message.id
        if command == Command.SET_REAR_SPEED_PERCENT:
            left, right = message.data & 0xFF, message.data >> 8
            left = left - 256 if left >= 128 else left
            right = right - 256 if right >= 128 else right
            yield encode(Status.ACK_UART, message.data, message.seq)
            if abs(left) > 100 or abs(right) > 100:
                yield encode(Status.ERR_MOTOR_SPEED_RANGE, message.data, message.seq)
            else:
                self.target = (left, right)
                self.target_fresh = True
                yield encode(Status.ACK_MOTOR, message.data, message.seq)
        elif command == Command.SET_WHEEL_DUTY:
            yield encode(Status.ACK_UART, message.data, message.seq)
            yield encode(Status.ACK_MOTOR, message.data, message.seq)
        elif command == Command.ENABLE_REAR_SPEED:
            yield encode(Status.ACK_UART, message.data, message.seq)
            reply = (Status.ACK_MOTOR if self.target_fresh and self.target != (0, 0)
                     else Status.ERR_MOTOR_SPEED_NOT_READY)
            yield encode(reply, message.data, message.seq)
        elif command == Command.SET_SPEED_KP:
            # Like the firmware: tuning only, the target and its freshness stay as they are.
            yield encode(Status.ACK_UART, message.data, message.seq)
            reply = (Status.ACK_MOTOR if 1 <= message.data <= MAX_SPEED_KP_X10000
                     else Status.ERR_MOTOR_SPEED_RANGE)
            yield encode(reply, message.data, message.seq)
        elif command == Command.DISABLE_REAR_SPEED:
            self.target_fresh = False
            yield encode(Status.ACK_UART, message.data, message.seq)
            yield encode(Status.ACK_MOTOR, message.data, message.seq)
        else:
            if command == Command.STOP or command in MOTOR_COMMANDS:
                self.target_fresh = False
            yield from super().responses(message)


class Bench(logging.Handler):
    def __init__(self, uart: UartProtocol, *, real_uart: bool,
                 config: DriveConfig | None = None, log_dir: Path | None = None) -> None:
        super().__init__()
        # The simulated bench never touches the PWM or CSV files of the real robot.
        self.config = config or DriveConfig(
            DRIVE_CONFIG if real_uart else DRIVE_CONFIG.with_name("drive_sim.json"))
        self.log_dir = log_dir or (DRIVE_LOG_DIR if real_uart else DRIVE_LOG_DIR / "simulated")
        self.last_csv: str | None = None
        self.uart = uart
        self.real_uart = real_uart
        self.mode = "/dev/serial0" if real_uart else "Mô phỏng"
        self.token = token_urlsafe(32)
        self.events = deque(maxlen=80)
        self.guard = threading.Lock()
        self.jobs: queue.Queue[BenchAction | None] = queue.Queue()
        self.cancelled = threading.Event()
        self.failsafe = threading.Event()
        self.closing = False
        self.job: str | None = None
        self.result: dict | None = None
        self.session = SpeedSession()
        self.kp_x10000: int | None = None  # last Kp the STM32 confirmed
        self.generation = 0
        self.refreshed_at = 0.0
        self.stop_id: str | None = None
        self.stop_guard = threading.Lock()
        self.worker = threading.Thread(target=self.work, name="motor-bench")

        @uart.on_status(Status.EVT_LINK_FAILSAFE)
        def on_failsafe(message):
            if message.seq == 0:
                logging.warning("STM32 EVT_LINK_FAILSAFE data=%d", message.data)
                self.failsafe.set()

        self.worker.start()

    def emit(self, record):
        with self.guard:
            self.events.append(self.format(record))

    def snapshot(self) -> dict:
        with self.guard:
            session = self.session
            remaining_ms = (None if session.deadline is None else
                            max(0, int((session.deadline - time.monotonic()) * 1000)))
            state = {
                "mode": self.mode, "busy": self.job is not None,
                "result": self.result, "phase": session.phase,
                "target": None if session.left is None else {"RL": session.left, "RR": session.right},
                "remaining_ms": remaining_ms,
                "kp": None if self.kp_x10000 is None else self.kp_x10000 / SPEED_KP_SCALE,
                "command_groups": {key: [command.name for command in values]
                                   for key, values in COMMAND_GROUPS.items()},
                "events": list(self.events), "csv": self.last_csv,
            }
        try:
            state["drive_pwm"], state["drive_pwm_error"] = self.config.load(), None
        except ValueError as exc:
            state["drive_pwm"], state["drive_pwm_error"] = None, str(exc)
        state["heartbeat_age_ms"] = self.uart.heartbeat_ack_age_ms()
        return state

    def submit(self, action: BenchAction) -> str:
        with self.guard:
            if self.closing or self.job is not None:
                return "bench_busy"
            phase = self.session.phase
            if action.kind == "run" and phase != "idle":
                return "speed_session_active"
            if action.kind == "enable":
                if phase != "target_set" or (self.session.deadline or 0) <= time.monotonic():
                    return "target_not_ready"
                if (self.session.left, self.session.right) == (0, 0):
                    return "zero_target"
            if action.kind == "disable" and phase == "idle":
                return "speed_session_inactive"
            if action.kind == "set_speed" and phase != "idle" and (self.session.deadline or 0) <= time.monotonic():
                return "session_expired"
            if phase == "idle":
                self.stop_id = None   # a new run must send its own STOP
            self.cancelled.clear()
            self.job = action.name
            self.result = None
            self.jobs.put(replace(action, generation=self.generation))
            return "queued"

    def stop(self) -> str:
        with self.guard:
            if self.closing:
                return "bench_busy"
            self.cancelled.set()
            if self.job is not None:
                state = "stop_requested"
            else:
                self.stop_id = None
                self.job = "STOP"
                self.result = None
                self.jobs.put(BenchAction("stop", generation=self.generation))
                state = "queued"
        try:
            self._request_stop()
        except (OSError, RuntimeError) as exc:
            logging.error("Priority STOP unavailable: %s", exc)
            return "uart_unavailable"
        return state

    def _request_stop(self) -> str:
        with self.stop_guard:
            if self.stop_id is None:
                self.stop_id = self.uart.request_stop()
                logging.info("Priority STOP command_id=%s", self.stop_id)
            return self.stop_id

    def _require_link(self, *, preparing: bool = False, deadline: float | None = None) -> None:
        if self.cancelled.is_set():
            raise RuntimeError("interrupted")
        if self.failsafe.is_set() and not preparing:
            raise RuntimeError("STM32 reported failsafe")
        age = self.uart.heartbeat_ack_age_ms()
        if age is None or age >= HEARTBEAT_FRESH_MS:
            raise RuntimeError("heartbeat lost")
        if deadline is not None and time.monotonic() >= deadline:
            raise RuntimeError("hold deadline expired")

    def _confirmed(self, command_id: str, *, preparing: bool = False,
                   deadline: float | None = None) -> dict:
        result = wait_command(
            self.uart, command_id,
            monitor=lambda: self._require_link(preparing=preparing, deadline=deadline),
        )
        logging.info("Bench response: %s", result)
        if result["state"] != "executed":
            raise RuntimeError(f"{result['command']} not confirmed: {result['error']}")
        return result

    def _prepare(self) -> None:
        logging.info("Checking heartbeat ACK")
        deadline = time.monotonic() + HEARTBEAT_WAIT_S
        while True:
            self.uart.alive()
            if self.cancelled.is_set():
                raise RuntimeError("interrupted")
            age = self.uart.heartbeat_ack_age_ms()
            if age is not None and age < HEARTBEAT_FRESH_MS:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("no fresh heartbeat ACK")
            time.sleep(POLL_S)
        for command in (Command.STOP, Command.SYNC, Command.START):
            self._require_link(preparing=True)
            if command == Command.START:
                self.failsafe.clear()
            command_id = (self.uart.request_stop() if command == Command.STOP
                          else self.uart.request_bench_command(command))
            logging.info("Preparation %s command_id=%s", command.name, command_id)
            self._confirmed(command_id, preparing=True)
        self._require_link()
        if not self.uart.bench_motion_ready():
            raise RuntimeError("motion readiness unverified")

    def _stop_and_reset(self) -> bool:
        try:
            reply = wait_command(self.uart, self._request_stop())
            logging.info("STOP response: %s", reply)
            confirmed = reply["state"] == "executed"
        except (OSError, RuntimeError) as exc:
            logging.error("STOP tracking failed: %s", exc)
            confirmed = False
        with self.guard:
            self.session = SpeedSession()
            self.generation += 1
        if confirmed:
            logging.info("Firmware confirmed STOP (source=%s); wheel standstill was not measured",
                         "UART" if self.real_uart else "simulated")
        else:
            logging.error("STOP chưa được xác nhận")
        return confirmed

    def _run_motor(self, action: BenchAction) -> bool:
        motor_confirmed = hold_complete = False
        halting = action.command in HALT_COMMANDS
        try:
            duty = self.config.load()[action_for(action.command)]
            run_log = RunLog(self.log_dir, "web_" + action.name.lower())
        except (OSError, ValueError) as exc:
            logging.error("Motor sequence not started: %s", exc)
            return False
        with self.guard:
            self.last_csv = str(run_log.path)
        logging.info("CSV %s", run_log.path)
        check = PwmCheck(dict.fromkeys(WHEELS, 0) if halting
                         else signed_targets(action.command, duty))
        error = None

        def confirm(command_id: str, label: str) -> None:
            logging.info("%s command_id=%s", label, command_id)
            run_log.reply(self._confirmed(command_id), label)

        try:
            self._prepare()
            run_log.event("command", "STOP+SYNC+START", "executed")
            if not halting:
                send_duties(self.uart, duty, confirm)
                run_log.targets = check.targets
            command_id = self.uart.request_bench_command(action.command)
            logging.info("Motor command=%s opcode=0x%02X command_id=%s",
                         action.command.name, action.command, command_id)
            run_log.reply(self._confirmed(command_id))
            motor_confirmed = True
            if halting:
                hold_complete = True
            else:
                started = time.monotonic()
                deadline = started + action.hold
                logging.info("Hold started duration_s=%.3f", action.hold)
                while time.monotonic() < deadline:
                    self.uart.alive()
                    self._require_link()
                    check.update(run_log.sample(self.uart, action.name),
                                 time.monotonic() - started)
                    time.sleep(min(POLL_S, max(0, deadline - time.monotonic())))
                hold_complete = True
                logging.info("Hold ended")
        except (OSError, RuntimeError) as exc:
            error = str(exc)
            logging.error("Motor sequence interrupted: %s", exc)
        run_log.targets = dict.fromkeys(WHEELS, 0)
        stop_confirmed = self._stop_and_reset()
        run_log.event("command", "STOP", "executed" if stop_confirmed else "failed")
        complete = motor_confirmed and hold_complete and stop_confirmed and not self.cancelled.is_set()
        run_log.event("pwm_check", result="not_checked" if halting else check.result(), **{
            f"applied_pwm_{wheel.lower()}_pct": value
            for wheel, value in (check.settled or {}).items()})
        run_log.event("summary", action.name, "complete" if complete else "incomplete", error)
        run_log.close()
        if not halting:
            logging.info("PWM target=%s applied=%s check=%s",
                         check.targets, check.settled, check.result())
        logging.info("Summary outcome=%s motor_confirmed=%s stop_confirmed=%s",
                     "complete" if complete else "incomplete", motor_confirmed, stop_confirmed)
        return complete

    def _set_speed(self, action: BenchAction) -> bool:
        with self.guard:
            phase, deadline = self.session.phase, self.session.deadline
        try:
            if phase == "idle":
                self._prepare()
            else:
                self._require_link(deadline=deadline)
            command_id = self.uart.request_rear_speed_percent(action.left, action.right)
            logging.info("Set rear speed RL=%d%% RR=%d%% command_id=%s",
                         action.left, action.right, command_id)
            self._confirmed(command_id, deadline=deadline)
            with self.guard:
                self.session = SpeedSession(
                    phase="active" if phase == "active" else "target_set",
                    left=action.left, right=action.right,
                    deadline=deadline if deadline is not None else time.monotonic() + TARGET_WAIT_S,
                )
            logging.info("Rear speed target confirmed; phase=%s", self.session.phase)
            return True
        except (OSError, RuntimeError) as exc:
            logging.error("Set rear speed interrupted: %s", exc)
            self._stop_and_reset()
            return False

    def _enable_speed(self, action: BenchAction) -> bool:
        try:
            with self.guard:
                deadline = self.session.deadline
            self._require_link(deadline=deadline)
            command_id = self.uart.request_rear_speed_control(True)
            logging.info("Enable rear speed control command_id=%s", command_id)
            self._confirmed(command_id, deadline=deadline)
            with self.guard:
                self.session.phase = "active"
                self.session.deadline = time.monotonic() + action.hold
                self.refreshed_at = time.monotonic()
            logging.info("Speed hold started duration_s=%.3f", action.hold)
            return True
        except (OSError, RuntimeError) as exc:
            logging.error("Enable rear speed interrupted: %s", exc)
            self._stop_and_reset()
            return False

    def _drive(self, action: BenchAction) -> bool:
        """Set the target, enable speed control if needed, and (re)start the hold.

        From idle this prepares STOP -> SYNC -> START first. While a hold is active it only
        sends the new 0x70 target, so the direction changes without stopping.
        """
        with self.guard:
            phase, deadline = self.session.phase, self.session.deadline
        try:
            if phase == "idle":
                self._prepare()
                deadline = None
            else:
                self._require_link(deadline=deadline)
            command_id = self.uart.request_rear_speed_percent(action.left, action.right)
            logging.info("Drive RL=%d%% RR=%d%% hold_s=%.1f command_id=%s",
                         action.left, action.right, action.hold, command_id)
            self._confirmed(command_id, deadline=deadline)
            if phase != "active":
                command_id = self.uart.request_rear_speed_control(True)
                logging.info("Enable rear speed control command_id=%s", command_id)
                self._confirmed(command_id)
            with self.guard:
                self.session = SpeedSession(phase="active", left=action.left, right=action.right,
                                            deadline=time.monotonic() + action.hold)
                self.refreshed_at = time.monotonic()
            logging.info("Drive hold started duration_s=%.1f", action.hold)
            return True
        except (OSError, RuntimeError) as exc:
            logging.error("Drive interrupted: %s", exc)
            self._stop_and_reset()
            return False

    def _set_kp(self, action: BenchAction) -> bool:
        """Send 0x73. Allowed while driving, so the effect shows at once; kept until reset."""
        with self.guard:
            phase, deadline = self.session.phase, self.session.deadline
        try:
            if phase == "idle":
                self._prepare()
                deadline = None
            else:
                self._require_link(deadline=deadline)
            command_id = self.uart.request_speed_kp(action.kp)
            logging.info("Set speed Kp=%.4f command_id=%s", action.kp / SPEED_KP_SCALE, command_id)
            self._confirmed(command_id, deadline=deadline)
            with self.guard:
                self.kp_x10000 = action.kp
            logging.info("Speed Kp confirmed; the STM32 keeps it until it resets")
            return True
        except (OSError, RuntimeError) as exc:
            logging.error("Set Kp interrupted: %s", exc)
            self._stop_and_reset()
            return False

    def _disable_speed(self) -> bool:
        try:
            with self.guard:
                deadline = self.session.deadline
            self._require_link(deadline=deadline)
            command_id = self.uart.request_rear_speed_control(False)
            logging.info("Disable rear speed control command_id=%s", command_id)
            self._confirmed(command_id, deadline=deadline)
            disabled = True
        except (OSError, RuntimeError) as exc:
            logging.error("Disable rear speed interrupted: %s", exc)
            disabled = False
        stopped = self._stop_and_reset()
        return disabled and stopped

    def _expired(self) -> bool:
        with self.guard:
            deadline = self.session.deadline
            phase = self.session.phase
        if phase == "idle" or deadline is None:
            return False
        age = self.uart.heartbeat_ack_age_ms()
        reason = ("deadline_expired" if time.monotonic() >= deadline else
                  "heartbeat_lost" if age is None or age >= HEARTBEAT_FRESH_MS else
                  "failsafe" if self.failsafe.is_set() else None)
        if reason is None:
            return False
        with self.guard:
            own_job = self.job is None
            if own_job:
                self.job = "AUTO_STOP"
        logging.warning("%s %s; requesting priority STOP", phase, reason)
        confirmed = self._stop_and_reset()
        with self.guard:
            self.result = {"command": "AUTO_STOP", "confirmed": confirmed, "reason": reason}
            if own_job:
                self.job = None
        return True

    def _refresh_target(self) -> None:
        """Repeat the active target so the firmware's 500 ms target watchdog stays fed."""
        with self.guard:
            session = self.session
            if (session.phase != "active" or self.cancelled.is_set()
                    or time.monotonic() - self.refreshed_at < TARGET_REFRESH_S):
                return
            left, right, deadline = session.left, session.right, session.deadline
            self.refreshed_at = time.monotonic()
        try:
            self._require_link(deadline=deadline)
            self._confirmed(self.uart.request_rear_speed_percent(left, right), deadline=deadline)
        except (OSError, RuntimeError) as exc:
            if self._expired():
                return
            logging.error("Speed target refresh failed: %s", exc)
            self._stop_and_reset()

    def work(self) -> None:
        while True:
            self.uart.alive()
            if not self._expired():
                self._refresh_target()
            try:
                action = self.jobs.get(timeout=0.025)
            except queue.Empty:
                continue
            if action is None:
                return
            confirmed = False
            try:
                if action.kind == "stop":
                    confirmed = self._stop_and_reset()
                elif action.generation != self.generation or self._expired():
                    logging.error("Bench request skipped after session deadline")
                elif action.kind == "run":
                    confirmed = self._run_motor(action)
                elif action.kind == "set_speed":
                    confirmed = self._set_speed(action)
                elif action.kind == "enable":
                    confirmed = self._enable_speed(action)
                elif action.kind == "disable":
                    confirmed = self._disable_speed()
                elif action.kind == "drive":
                    confirmed = self._drive(action)
                elif action.kind == "kp":
                    confirmed = self._set_kp(action)
            except Exception:
                logging.exception("Bench request failed")
                self._stop_and_reset()
            finally:
                with self.guard:
                    self.result = {"command": action.name, "confirmed": confirmed}
                    self.job = None

    def finish(self) -> None:
        with self.guard:
            if self.closing:
                return
            self.closing = True
            self.cancelled.set()
            if self.job is None and self.session.phase != "idle":
                self.job = "STOP"
                self.jobs.put(BenchAction("stop", generation=self.generation))
            self.jobs.put(None)
        self.worker.join()
