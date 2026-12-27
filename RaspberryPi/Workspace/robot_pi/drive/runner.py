"""One bounded movement: STOP, SYNC, START, set PWM, move, hold, STOP."""

from __future__ import annotations

import logging
from pathlib import Path
import threading
import time
from typing import Callable
from uuid import uuid4

from robot_pi.app.paths import DRIVE_LOG_DIR
from robot_pi.drive.drive_config import ACTIONS, DriveConfig, signed_targets
from robot_pi.drive.run_log import RunLog
from robot_pi.uart.uart_frame import WHEELS, Command
from robot_pi.uart.uart_protocol import COMMAND_TIMEOUT_S, UartProtocol

log = logging.getLogger("drive")
STOP_ACTION = "stop"
DEFAULT_DURATION_S = 1.0
MIN_DURATION_S = 0.2
MAX_DURATION_S = 10.0
HEARTBEAT_FRESH_MS = 300
HEARTBEAT_WAIT_S = 2.0
AFTER_STOP_LOG_S = 0.6
POLL_S = 0.01
RAMP_SETTLE_S = 0.7   # 0 to 100 % takes 0.5 s, plus one 0.2 s telemetry period
TERMINAL_STATES = frozenset({"executed", "failed", "unconfirmed"})


def check_duration(value) -> float:
    if type(value) not in (int, float) or not MIN_DURATION_S <= value <= MAX_DURATION_S:
        raise ValueError(f"duration must be {MIN_DURATION_S:g} to {MAX_DURATION_S:g} seconds")
    return float(value)


class PwmCheck:
    """Compare PWM reported by firmware with the target once the ramp has finished."""

    def __init__(self, targets: dict[str, int]) -> None:
        self.targets = targets
        self.settled: dict[str, int] | None = None
        self._idle_samples = 0

    def update(self, sample: dict | None, elapsed: float) -> None:
        if sample is None or sample["applied_pwm"] is None or elapsed < RAMP_SETTLE_S:
            return
        self.settled = sample["applied_pwm"]
        idle = any(self.targets.values()) and not any(self.settled.values())
        self._idle_samples = self._idle_samples + 1 if idle else 0
        if self._idle_samples >= 2:
            raise RuntimeError("firmware reports 0 % PWM while a movement is commanded")

    def result(self) -> str:
        if self.settled is None:
            return "not_checked"
        same = all(abs(self.settled[wheel] - self.targets[wheel]) <= 1 for wheel in WHEELS)
        return "match" if same else "mismatch"


def send_duties(uart: UartProtocol, duty: dict[str, int],
                confirm: Callable[[str, str], None]) -> None:
    for wheel in WHEELS:
        confirm(uart.request_wheel_duty(wheel, duty[wheel]),
                f"SET_WHEEL_DUTY {wheel}={duty[wheel]}")


class DriveRun:
    def __init__(self, uart: UartProtocol, action: str, duration: float | None,
                 duty: dict[str, int] | None, run_log: RunLog, cancelled: threading.Event,
                 *, keep_alive: Callable[[], None] = lambda: None) -> None:
        self.uart = uart
        self.action = action
        self.duration = duration
        self.duty = duty
        self.log = run_log
        self.cancelled = cancelled
        self.keep_alive = keep_alive

    def _require_link(self) -> None:
        if self.cancelled.is_set():
            raise RuntimeError("interrupted")
        age = self.uart.heartbeat_ack_age_ms()
        if age is None or age >= HEARTBEAT_FRESH_MS:
            raise RuntimeError("heartbeat lost")

    def _wait(self, command_id: str, label: str | None = None, *, guarded: bool = True) -> dict:
        deadline = time.monotonic() + COMMAND_TIMEOUT_S + 0.1
        while True:
            self.keep_alive()
            reply = self.uart.command_result(command_id)
            if reply is not None and reply["state"] in TERMINAL_STATES:
                break
            if guarded:
                self._require_link()
            if time.monotonic() >= deadline:
                raise RuntimeError("command tracking deadline exceeded")
            time.sleep(POLL_S)
        self.log.reply(reply, label)
        log.info("%s: %s%s", label or reply["command"], reply["state"],
                 f" ({reply['error']})" if reply["error"] else "")
        return reply

    def _confirm(self, command_id: str, label: str | None = None) -> None:
        reply = self._wait(command_id, label)
        if reply["state"] != "executed":
            hint = (" (firmware does not know SET_WHEEL_DUTY; flash the new build)"
                    if reply["command"] == "SET_WHEEL_DUTY"
                    and reply["error"] == "ERR_MOTOR_INVALID_CMD" else "")
            raise RuntimeError(f"{label or reply['command']} not confirmed: {reply['error']}{hint}")

    def _wait_heartbeat(self) -> None:
        deadline = time.monotonic() + HEARTBEAT_WAIT_S
        while True:
            self.keep_alive()
            if self.cancelled.is_set():
                raise RuntimeError("interrupted")
            age = self.uart.heartbeat_ack_age_ms()
            if age is not None and age < HEARTBEAT_FRESH_MS:
                return
            if time.monotonic() >= deadline:
                raise RuntimeError("no heartbeat ACK from STM32")
            time.sleep(POLL_S)

    def _move(self, check: PwmCheck) -> None:
        command = ACTIONS[self.action]
        self._wait_heartbeat()
        for step in (Command.STOP, Command.SYNC, Command.START):
            self._require_link()
            self._confirm(self.uart.request_stop() if step == Command.STOP
                          else self.uart.request_bench_command(step))
        send_duties(self.uart, self.duty, self._confirm)
        self._require_link()
        self.log.targets = check.targets
        self._confirm(self.uart.request_bench_command(command))
        started = time.monotonic()
        while (elapsed := time.monotonic() - started) < self.duration:
            self.keep_alive()
            self._require_link()
            if not self.uart.bench_motion_ready():
                raise RuntimeError("STOP requested elsewhere")
            check.update(self.log.sample(self.uart, command.name), elapsed)
            time.sleep(min(POLL_S, max(0.0, self.duration - elapsed)))

    def _stop(self) -> tuple[bool, str | None]:
        """Always the last command of a run; one retry if the first is not confirmed."""
        self.log.targets = dict.fromkeys(WHEELS, 0)
        error = None
        for _ in range(2):
            try:
                reply = self._wait(self.uart.request_stop(), guarded=False)
            except (OSError, RuntimeError) as exc:
                error = str(exc)
                self.log.event("command", "STOP", "failed", error)
                continue
            if reply["state"] == "executed":
                return True, None
            error = reply["error"]
        return False, error

    def run(self) -> dict:
        error = None
        check = PwmCheck(signed_targets(ACTIONS[self.action], self.duty)
                         if self.action != STOP_ACTION else dict.fromkeys(WHEELS, 0))
        try:
            if self.action != STOP_ACTION:
                self._move(check)
        except Exception as exc:  # noqa: BLE001 - whatever failed, STOP comes next
            error = str(exc) or type(exc).__name__
            log.error("Run interrupted: %s", error)
        stopped, stop_error = self._stop()
        # Coast-down samples: STOP is an ACK, only speed shows the rear wheels slowing.
        end = time.monotonic() + AFTER_STOP_LOG_S
        while stopped and time.monotonic() < end:
            self.keep_alive()
            self.log.sample(self.uart, "STOP")
            time.sleep(POLL_S)
        pwm = check.result()
        if pwm == "mismatch":
            log.warning("Applied PWM %s differs from target %s (check the firmware limit)",
                        check.settled, check.targets)
        if not stopped:
            error = f"{error}; STOP not confirmed: {stop_error}" if error else (
                f"STOP not confirmed: {stop_error}")
        outcome = "complete" if error is None else "incomplete"
        self.log.event("pwm_check", result=pwm, **{
            f"applied_pwm_{wheel.lower()}_pct": value
            for wheel, value in (check.settled or {}).items()})
        self.log.event("summary", self.action, outcome, error)
        return {"action": self.action, "outcome": outcome, "error": error,
                "stop_confirmed": stopped, "target_pwm": check.targets,
                "applied_pwm": check.settled, "pwm_check": pwm,
                "csv": str(self.log.path or "not recorded"), "csv_error": self.log.fault}


class DriveManager:
    """One run at a time for the process that owns the UART."""

    def __init__(self, uart: UartProtocol, *, config: DriveConfig | None = None,
                 log_dir: Path = DRIVE_LOG_DIR,
                 keep_alive: Callable[[], None] = lambda: None, mission=None) -> None:
        self.uart = uart
        self.config = config or DriveConfig()
        self.log_dir = log_dir
        self.keep_alive = keep_alive
        self.mission = mission   # MissionRunner sharing this UART, if any
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._cancelled = threading.Event()
        self._run_id: str | None = None
        self._result: dict | None = None
        self._closed = False

    def start(self, action: str, duration: float = DEFAULT_DURATION_S) -> str:
        """Raise ValueError for bad input, RuntimeError when busy, OSError without a CSV."""
        if action not in ACTIONS and action != STOP_ACTION:
            raise ValueError("invalid_action")
        duty = None
        if action != STOP_ACTION:
            duration = check_duration(duration)
            duty = self.config.load()[action]
        with self._lock:
            if self._closed or self._busy():
                raise RuntimeError("drive_busy")
            if self.mission is not None and self.mission.status()["state"] in ("STARTING", "RUNNING"):
                raise RuntimeError("mission_running")
            return self._launch(action, duration, duty)

    def when_idle(self, start_mission: Callable[[], str | dict]) -> str | dict:
        """Start a mission only while no drive run uses the UART."""
        with self._lock:
            return "drive_busy" if self._busy() else start_mission()

    def stop(self) -> str:
        """Send STOP first, then let the active run finish or record a stop-only run."""
        with self._lock:
            if self.mission is not None:
                self.mission.abort("operator_stop")   # before STOP, as in robot_command
            self._cancelled.set()
            self.uart.request_stop()
            if self._busy():
                return self._run_id
            if self._closed:
                raise RuntimeError("drive_busy")
            return self._launch(STOP_ACTION, None, None)

    def cancel(self) -> None:
        """Abort the active run when STOP was requested outside this class."""
        with self._lock:
            self._cancelled.set()

    def _busy(self) -> bool:
        return self._run_id is not None and self._result is None

    def _launch(self, action, duration, duty) -> str:
        run_log = RunLog(self.log_dir, action, required=action != STOP_ACTION)
        self._cancelled = threading.Event()
        self._result = None
        self._run_id = uuid4().hex
        run = DriveRun(self.uart, action, duration, duty, run_log, self._cancelled,
                       keep_alive=self.keep_alive)
        log.info("Run %s duration=%s PWM=%s CSV=%s", action, duration, duty, run_log.path)
        self._thread = threading.Thread(target=self._work, args=(run, self._run_id),
                                        name="Drive run", daemon=True)
        self._thread.start()
        return self._run_id

    def _work(self, run: DriveRun, run_id: str) -> None:
        try:
            result = run.run()
        except Exception as exc:  # noqa: BLE001 - report instead of losing the run
            log.exception("Drive run failed")
            result = {"action": run.action, "outcome": "incomplete", "error": str(exc),
                      "csv": str(run.log.path)}
        finally:
            run.log.close()
        with self._lock:
            if self._run_id == run_id:
                self._result = result

    def status(self) -> dict:
        with self._lock:
            state = ("idle" if self._run_id is None else
                     "running" if self._result is None else "finished")
            return {"run_id": self._run_id, "state": state, "result": self._result}

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._cancelled.set()
            thread = self._thread
        if thread is not None:
            thread.join(timeout=3 * COMMAND_TIMEOUT_S + AFTER_STOP_LOG_S)
