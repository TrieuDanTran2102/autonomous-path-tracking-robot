"""Rotate-then-drive waypoint follower. Pure logic: no I/O, the caller passes the time.

Frame: metres on the floor map, heading 0 along +x, positive heading counter-clockwise
(the PC camera's convention). Turning left (counter-clockwise) means the left side
runs backward and the right side forward.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from robot_pi.follower.follower_config import FollowerConfig

TURN, DRIVE = "TURN", "DRIVE"
MOVING_AWAY_M = 0.15
TURNING_WRONG_WAY_RAD = math.radians(45)


def wrap_angle(angle: float) -> float:
    """Map an angle into (-pi, pi]."""
    return math.atan2(math.sin(angle), math.cos(angle))


@dataclass(frozen=True)
class WheelCommand:
    left: int                     # percent for the 0x70 left byte, sign and swap applied
    right: int
    mode: str | None              # TURN, DRIVE, or None when done or faulted
    waypoint_index: int
    distance_m: float | None
    heading_error_rad: float | None
    done: bool = False
    fault: str | None = None


class PathFollower:
    """Visits the waypoints in order and reports one wheel command per call to step()."""

    def __init__(self, waypoints: Sequence[tuple[float, float]], config: FollowerConfig,
                 start_time: float) -> None:
        points = [(float(x), float(y)) for x, y in waypoints]
        if not points:
            raise ValueError("at least one waypoint is required")
        if not all(math.isfinite(value) for point in points for value in point):
            raise ValueError("waypoints must be finite")
        self._points = points
        self._config = config
        self._started_at = start_time
        self._index = 0
        self._mode: str | None = None
        self._best: float | None = None
        self._best_at = start_time
        self._finished = False
        self._fault: str | None = None

    @property
    def waypoint_index(self) -> int:
        return self._index

    def step(self, x: float, y: float, heading: float, now: float) -> WheelCommand:
        if self._finished:
            if self._fault:
                return WheelCommand(0, 0, None, self._index, None, None, fault=self._fault)
            return self._stop(done=True)
        if not all(math.isfinite(value) for value in (x, y, heading, now)):
            return self._fail("invalid_pose")
        if now - self._started_at > self._config.mission_timeout_s:
            return self._fail("mission_timeout")
        cfg = self._config
        while True:
            tx, ty = self._points[self._index]
            distance = math.hypot(tx - x, ty - y)
            if distance >= cfg.goal_tolerance_m:
                break
            self._index += 1
            self._mode = None
            self._reset_progress(now)
            if self._index == len(self._points):
                self._index -= 1
                self._finished = True
                return self._stop(done=True, distance=distance)
        error = wrap_angle(math.atan2(ty - y, tx - x) - heading)
        magnitude = abs(error)
        enter, leave = math.radians(cfg.turn_enter_deg), math.radians(cfg.turn_exit_deg)
        previous = self._mode
        if self._mode is None:
            self._mode = TURN if magnitude > leave else DRIVE
        elif self._mode == DRIVE and magnitude > enter:
            self._mode = TURN
        elif self._mode == TURN and magnitude < leave:
            self._mode = DRIVE
        if self._mode != previous:
            self._reset_progress(now)

        fault = self._check_progress(distance if self._mode == DRIVE else magnitude, now)
        if fault:
            return self._fail(fault, distance, error)
        if self._mode == TURN:
            scale = min(1.0, max(0.5, magnitude / math.radians(45)))
            speed = max(cfg.min_percent, round(cfg.turn_percent * scale))
            left, right = (-speed, speed) if error > 0 else (speed, -speed)
        else:
            scale = min(1.0, max(0.5, distance / cfg.slow_radius_m))
            base = max(cfg.min_percent, round(cfg.drive_percent * scale))
            steer = max(-cfg.steer_max_percent,
                        min(cfg.steer_max_percent, round(cfg.steer_gain * error)))
            left, right = base - steer, base + steer
        return self._output(left, right, distance, error)

    def _reset_progress(self, now: float) -> None:
        self._best = None
        self._best_at = now

    def _check_progress(self, metric: float, now: float) -> str | None:
        cfg = self._config
        needed = (cfg.min_progress_m if self._mode == DRIVE
                  else math.radians(cfg.min_turn_progress_deg))
        if self._best is None or metric <= self._best - needed:
            self._best = metric
            self._best_at = now
            return None
        if self._mode == DRIVE and metric > self._best + MOVING_AWAY_M:
            return "moving_away_from_waypoint"
        if self._mode == TURN and metric > self._best + TURNING_WRONG_WAY_RAD:
            return "turning_wrong_way"
        if now - self._best_at > cfg.progress_window_s:
            return "no_progress"
        return None

    def _output(self, left: int, right: int, distance: float, error: float) -> WheelCommand:
        cfg = self._config
        limit = cfg.max_percent
        left = max(-limit, min(limit, int(left))) * cfg.left_sign
        right = max(-limit, min(limit, int(right))) * cfg.right_sign
        if cfg.swap_sides:
            left, right = right, left
        return WheelCommand(left, right, self._mode, self._index, distance, error)

    def _stop(self, *, done: bool = False, distance: float | None = None) -> WheelCommand:
        return WheelCommand(0, 0, None, self._index, distance, None, done=done)

    def _fail(self, reason: str, distance: float | None = None,
              error: float | None = None) -> WheelCommand:
        self._finished = True
        self._fault = reason
        return WheelCommand(0, 0, None, self._index, distance, error, fault=reason)
