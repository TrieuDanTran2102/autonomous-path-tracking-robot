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

TURN, DRIVE, SETTLE = "TURN", "DRIVE", "SETTLE"
MOVING_AWAY_M = 0.15
RATE_SMOOTHING = 0.6              # weight of the newest heading difference in the spin rate
RATE_LIMIT_RAD_S = math.radians(300)   # a faster "spin" is a pose glitch, not the vehicle
RATE_GAP_S = 0.5                  # a longer pause between steps: do not differentiate across it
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
        self._last_heading: float | None = None
        self._last_time = start_time
        self._rate = 0.0                    # smoothed spin rate, rad/s, positive counter-clockwise
        self._settle_since = start_time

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
        self._track_rate(heading, now)
        enter, leave = math.radians(cfg.turn_enter_deg), math.radians(cfg.turn_exit_deg)
        previous = self._mode
        if self._mode is None:
            self._mode = TURN if magnitude > leave else DRIVE
        elif self._mode == DRIVE and magnitude > enter:
            self._mode = TURN
        elif self._mode == TURN and magnitude < self._turn_exit(error, leave):
            self._mode = SETTLE if cfg.turn_settle_s > 0 else DRIVE
            self._settle_since = now
        elif self._mode == SETTLE and self._settled(now):
            # The car stands still: aim again from a fresh pose instead of driving off crooked.
            # A bang-bang spin lands only within about +-30 deg of the aim (dead time, coast), so
            # asking for +-10 deg here makes it hunt forever. Accept the wider window and let the
            # steering in DRIVE take out what is left.
            accept = max(leave, min(math.radians(cfg.turn_accept_deg), enter))
            self._mode = TURN if magnitude > accept else DRIVE
        if self._mode != previous:
            self._reset_progress(now)

        if self._mode == SETTLE:      # waiting for the spin to die: no progress is expected
            return self._output(0, 0, distance, error)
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

    def _track_rate(self, heading: float, now: float) -> None:
        """Smoothed spin rate from successive headings; the EKF heading already holds the gyro."""
        last, dt = self._last_heading, now - self._last_time
        self._last_heading, self._last_time = heading, now
        if last is None or dt <= 0 or dt > RATE_GAP_S:
            self._rate = 0.0
            return
        raw = max(-RATE_LIMIT_RAD_S, min(RATE_LIMIT_RAD_S, wrap_angle(heading - last) / dt))
        self._rate += RATE_SMOOTHING * (raw - self._rate)

    def _turn_exit(self, error: float, leave: float) -> float:
        """Error below which TURN ends: `leave`, or earlier by the spin still to come."""
        cfg = self._config
        closing = self._rate if error > 0 else -self._rate     # rad/s toward zero error
        lead = closing * cfg.turn_lead_s if closing > 0 else 0.0
        return max(leave, min(lead, math.radians(cfg.turn_lead_max_deg)))

    def _settled(self, now: float) -> bool:
        cfg = self._config
        waited = now - self._settle_since
        if waited >= cfg.turn_settle_max_s:
            return True
        return waited >= cfg.turn_settle_s and abs(self._rate) <= math.radians(cfg.settle_rate_deg_s)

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
