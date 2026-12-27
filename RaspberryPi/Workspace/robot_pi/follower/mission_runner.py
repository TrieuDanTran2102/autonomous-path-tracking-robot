"""Run the accepted mission: pose -> PathFollower -> UART 0x70, and stop on any doubt.

One mission at a time, started only by START. Every UART request of the runner is
queued under `_lock` after checking `_aborted`, and `abort()` sets `_aborted` under the
same lock, so once an operator STOP is accepted the runner cannot queue another motion
command. The runner never restarts by itself after it stops.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from robot_pi.api.http_server import heartbeat_online
from robot_pi.follower.follower_config import FollowerConfig
from robot_pi.follower.path_follower import PathFollower, WheelCommand
from robot_pi.follower.run_recorder import RunRecorder
from robot_pi.uart.uart_commands import COMMAND_TIMEOUT_S
from robot_pi.uart.uart_frame import Command

log = logging.getLogger("mission")
IDLE, STARTING, RUNNING, DONE, STOPPED = "IDLE", "STARTING", "RUNNING", "DONE", "STOPPED"
TERMINAL = ("executed", "failed", "unconfirmed")
POLL_S = 0.005
STOP_WAIT_S = COMMAND_TIMEOUT_S + 0.25


class _Aborted(Exception):
    """An operator STOP or shutdown took over; the runner sends nothing more."""


class _Fault(Exception):
    """The runner must stop the vehicle itself; the text is the reported reason."""


class MissionRunner:
    def __init__(self, uart, pose_intake, config: FollowerConfig, *,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep,
                 log_dir: Path | None = None) -> None:
        self._uart = uart
        self._pose = pose_intake
        self.config = config
        self._clock = clock
        self._sleep = sleep
        self._log_dir = log_dir          # None: no mission CSV (tests)
        self._recorder: RunRecorder | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._aborted = False
        self._closed = False
        self._mission: tuple[str, list[tuple[float, float]]] | None = None
        self._status: dict = self._fresh_status(IDLE)

    @property
    def enabled(self) -> bool:
        return self.config.enabled

    # ---------- called from HTTP ----------
    def set_mission(self, payload: dict, digest: str) -> None:
        """Remember the newest accepted mission; a running mission is not changed."""
        points = [(float(point["x_m"]), float(point["y_m"])) for point in payload["waypoints"]]
        with self._lock:
            self._mission = (digest, points)
        log.info("Mission %s ready: %d waypoints", digest[:12], len(points))

    def start(self) -> str | dict:
        with self._lock:
            if not self.config.enabled:
                return "mission_start_unavailable"
            if self._closed:
                return "mission_runner_closed"
            if self._uart is None:
                return "uart_unavailable"
            if self._thread is not None and self._thread.is_alive():
                return "mission_running"
            if self._mission is None:
                return "no_mission"
            if not heartbeat_online(self._uart.heartbeat_ack_age_ms()):
                return "motor_link_offline"
            snapshot = self._pose.snapshot()
            if not snapshot["usable"]:
                return "pose_unusable"
            digest, points = self._mission
            self._aborted = False
            self._status = self._fresh_status(STARTING)
            self._status.update(mission_sha256=digest, waypoint_count=len(points),
                                started_at_ms=int(time.time() * 1000))
            epoch = snapshot["camera_session_epoch"]
            self._thread = threading.Thread(target=self._session, args=(points, epoch),
                                            name="Mission runner", daemon=True)
            self._thread.start()
        log.info("Mission %s started", digest[:12])
        return {"mission_state": STARTING}

    def abort(self, reason: str) -> None:
        """Operator STOP or shutdown: block further runner commands; the caller sends STOP."""
        with self._lock:
            running = self._thread is not None and self._thread.is_alive()
            self._aborted = True
            if running or self._status["state"] in (STARTING, RUNNING):
                self._status.update(state=STOPPED, reason=reason)
        if running:
            log.warning("Mission aborted: %s", reason)

    def status(self) -> dict:
        with self._lock:
            status = dict(self._status)
            status["enabled"] = self.config.enabled
            status["mission_ready"] = None if self._mission is None else self._mission[0]
            return status

    def close(self) -> None:
        self.abort("pi_stopping")
        with self._lock:
            self._closed = True
            thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)

    # ---------- runner thread ----------
    @staticmethod
    def _fresh_status(state: str) -> dict:
        return {"state": state, "reason": None, "mission_sha256": None, "waypoint_count": 0,
                "waypoint_index": 0, "mode": None, "distance_m": None,
                "heading_error_deg": None, "last_command": None, "stop_confirmed": None,
                "started_at_ms": None, "log_file": None}

    def _session(self, points: Sequence[tuple[float, float]], epoch: int) -> None:
        try:
            self._prepare()
            self._update(state=RUNNING)
            self._follow(points, epoch)
        except _Aborted:
            return
        except _Fault as exc:
            self._stop_vehicle(STOPPED, str(exc))
        except Exception:
            log.exception("Mission runner failed")
            self._stop_vehicle(STOPPED, "runner_exception")
        finally:
            if self._recorder is not None:
                status = self.status()
                self._recorder.close(status["state"], status["reason"] or "")
                self._recorder = None

    def _prepare(self) -> None:
        """STOP -> SYNC -> START, each confirmed by the STM32, as the bench does."""
        self._confirmed("STOP", self._uart.request_stop)
        self._confirmed("SYNC", self._uart.request_bench_command, Command.SYNC)
        self._confirmed("START", self._uart.request_bench_command, Command.START)

    def _follow(self, points: Sequence[tuple[float, float]], epoch: int) -> None:
        cfg = self.config
        follower = PathFollower(points, cfg, self._clock())
        first = self._pose.snapshot()["latest"]
        start = (first["pose"]["x_m"], first["pose"]["y_m"]) if first and first.get("pose") \
            else points[0]
        with self._lock:
            digest = self._status["mission_sha256"] or "0" * 64
        self._recorder = RunRecorder(self._log_dir, digest, points, start, self._clock)
        self._update(log_file=None if self._recorder.path is None else str(self._recorder.path))
        speed_enabled = False
        next_tick = self._clock()
        while True:
            snapshot = self._pose.snapshot()
            if snapshot["camera_session_epoch"] != epoch:
                raise _Fault("camera_session_changed")
            if not snapshot["usable"]:
                raise _Fault("pose_unusable")
            if not heartbeat_online(self._uart.heartbeat_ack_age_ms()):
                raise _Fault("motor_link_lost")
            pose = snapshot["latest"]["pose"]
            command = follower.step(pose["x_m"], pose["y_m"], pose["heading_rad"],
                                    self._clock())
            self._record(command)
            self._recorder.record(pose, snapshot["latest"].get("quality"), command)
            if command.fault:
                raise _Fault(command.fault)
            if command.done:
                self._stop_vehicle(DONE, "mission_complete")
                return
            self._confirmed("SPEED", self._uart.request_rear_speed_percent,
                            command.left, command.right)
            if not speed_enabled and (command.left, command.right) != (0, 0):
                self._confirmed("ENABLE", self._uart.request_rear_speed_control, True)
                speed_enabled = True
            next_tick += cfg.period_s
            delay = next_tick - self._clock()
            if delay > 0:
                self._sleep(delay)
            else:
                next_tick = self._clock()

    def _request(self, function, *args) -> str:
        with self._lock:
            if self._aborted:
                raise _Aborted
            try:
                return function(*args)
            except RuntimeError as exc:
                raise _Fault(f"uart_{exc}") from None

    def _confirmed(self, name: str, function, *args) -> None:
        command_id = self._request(function, *args)
        result = self._wait(command_id, COMMAND_TIMEOUT_S + 0.25)
        if result is None or result["state"] != "executed":
            detail = "no_result" if result is None else (result["error"] or result["state"])
            raise _Fault(f"uart_{name.lower()}_{detail}")

    def _wait(self, command_id: str, limit_s: float) -> dict | None:
        deadline = self._clock() + limit_s
        while True:
            result = self._uart.command_result(command_id)
            if result is not None and result["state"] in TERMINAL:
                return result
            with self._lock:
                aborted = self._aborted
            if aborted:
                raise _Aborted
            if self._clock() >= deadline:
                return result
            self._sleep(POLL_S)

    def _stop_vehicle(self, state: str, reason: str) -> None:
        confirmed = False
        with self._lock:
            if self._aborted:      # an operator STOP already owns the stop
                return
            self._status.update(state=state, reason=reason, mode=None)
            try:
                command_id = self._uart.request_stop()
            except RuntimeError as exc:
                log.error("Mission STOP could not be queued: %s", exc)
                command_id = None
        if command_id is not None:
            try:
                result = self._wait(command_id, STOP_WAIT_S)
                confirmed = result is not None and result["state"] == "executed"
            except _Aborted:
                confirmed = None
        self._update(stop_confirmed=confirmed)
        level = logging.INFO if state == DONE else logging.WARNING
        log.log(level, "Mission %s: %s (STOP confirmed=%s)", state, reason, confirmed)

    def _record(self, command: WheelCommand) -> None:
        self._update(
            waypoint_index=command.waypoint_index, mode=command.mode,
            distance_m=None if command.distance_m is None else round(command.distance_m, 3),
            heading_error_deg=(None if command.heading_error_rad is None
                               else round(math.degrees(command.heading_error_rad), 1)),
            last_command={"left": command.left, "right": command.right})

    def _update(self, **values) -> None:
        with self._lock:
            if self._status["state"] in (DONE, STOPPED) and "state" in values:
                values.pop("state")      # an abort already wrote the final state
            self._status.update(values)
