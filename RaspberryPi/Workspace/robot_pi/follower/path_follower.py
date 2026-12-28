"""Rotate-then-drive waypoint follower. Pure logic: no I/O, the caller passes the time.

Frame: metres on the floor map, heading 0 along +x, positive heading counter-clockwise
(the PC camera's convention). Turning left (counter-clockwise) means the left side
runs backward and the right side forward.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from robot_pi.follower.follower_config import FollowerConfig

TURN, DRIVE, SETTLE = "TURN", "DRIVE", "SETTLE"
MOVING_AWAY_M = 0.15
RATE_SMOOTHING = 0.6              # weight of the newest heading difference in the spin rate
RATE_LIMIT_RAD_S = math.radians(300)   # a faster "spin" is a pose glitch, not the vehicle
RATE_GAP_S = 0.5                  # a longer pause between steps: do not differentiate across it
TURNING_WRONG_WAY_RAD = math.radians(45)
PASS_MARGIN_M = 0.02              # moving this far past its closest point means the car passed by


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
    coast_deg: float | None = None  # learned early-exit angle for the direction of this error
    brake: bool = False           # hold the wheels with BRAKE instead of a 0/0 speed target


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
        self._closest = math.inf            # smallest distance to the current waypoint so far
        # Learned coast per spin direction (+1 counter-clockwise, -1 clockwise), radians
        self._coast = {1: math.radians(config.turn_coast_deg), -1: math.radians(config.turn_coast_deg)}
        self._pending: tuple[int, float, float] | None = None   # (direction, heading, |e|) at exit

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
        moving = self._mode in (TURN, DRIVE)    # the wheels may still be running at this tick
        advanced = False
        while True:
            tx, ty = self._points[self._index]
            distance = math.hypot(tx - x, ty - y)
            self._closest = min(self._closest, distance)
            passed = (self._index < len(self._points) - 1 and cfg.capture_radius_m > 0
                      and self._closest < cfg.capture_radius_m
                      and distance > self._closest + PASS_MARGIN_M)
            if distance >= cfg.goal_tolerance_m and not passed:
                break
            self._index += 1
            self._closest = math.inf
            advanced = True
            self._mode = None
            self._pending = None
            self._reset_progress(now)
            if self._index == len(self._points):
                self._index -= 1
                self._finished = True
                return self._stop(done=True, distance=distance)
        error = wrap_angle(math.atan2(ty - y, tx - x) - heading)
        magnitude = abs(error)
        self._track_rate(heading, now)
        enter, leave = math.radians(cfg.turn_enter_deg), math.radians(cfg.turn_exit_deg)
        accept = max(leave, min(math.radians(cfg.turn_accept_deg), enter))
        if advanced and moving and self._mode is None and cfg.turn_settle_s > 0:
            # Reached a waypoint with the wheels running: a new turn on top of that would start
            # with the PWM still slewing the old way (28/12: +12 deg the wrong way, an arc of 0.3 m).
            # Stop first when the next waypoint needs a turn; otherwise keep driving.
            self._mode = SETTLE if magnitude > accept else DRIVE
            self._settle_since = now
        previous = self._mode
        if self._mode is None:
            self._mode = TURN if magnitude > leave else DRIVE
        elif self._mode == DRIVE and magnitude > enter:
            self._mode = TURN
        elif self._mode == TURN and magnitude < self._turn_exit(error, leave):
            self._pending = self._exit_record(error, heading) if cfg.turn_settle_s > 0 else None
            self._mode = SETTLE if cfg.turn_settle_s > 0 else DRIVE
            self._settle_since = now
        elif self._mode == SETTLE and self._settled(now):
            self._learn_coast(heading)
            # The car stands still: aim again from a fresh pose instead of driving off crooked.
            # A bang-bang spin lands only within about +-30 deg of the aim (dead time, coast), so
            # asking for +-10 deg here makes it hunt forever. Accept the wider window and let the
            # steering in DRIVE take out what is left.
            self._mode = TURN if magnitude > accept else DRIVE
        if self._mode != previous:
            self._reset_progress(now)

        if self._mode == SETTLE:      # waiting for the spin to die: no progress is expected
            return replace(self._output(0, 0, distance, error), brake=cfg.turn_brake)
        fault = self._check_progress(distance if self._mode == DRIVE else magnitude, now, distance)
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

    def _closing(self, error: float) -> float:
        """Spin rate toward zero error, rad/s (negative while turning away)."""
        return self._rate if error > 0 else -self._rate

    def _turn_exit(self, error: float, leave: float) -> float:
        """Error below which TURN ends: `leave`, or earlier by the coast that is still to come."""
        cfg = self._config
        if cfg.turn_coast_deg <= 0 or self._closing(error) < math.radians(cfg.turn_coast_rate_deg_s):
            return leave        # not spinning yet: the wheels have not even started
        return max(leave, self._coast[1 if error > 0 else -1])

    def _exit_record(self, error: float, heading: float) -> tuple[int, float, float] | None:
        """What a learning step needs from the tick that ended TURN, or None when not to learn."""
        cfg = self._config
        if cfg.turn_coast_deg <= 0 or cfg.turn_coast_gain <= 0:
            return None
        if self._closing(error) < math.radians(cfg.turn_coast_rate_deg_s):
            return None         # ended by the plain threshold, with no coast worth measuring
        return (1 if error > 0 else -1, heading, abs(error))

    def _learn_coast(self, heading: float) -> None:
        """After a turn: the coast measured is what this exit threshold should have been."""
        record, self._pending = self._pending, None
        if record is None:
            return
        cfg = self._config
        direction, exit_heading, exit_error = record
        coast = direction * wrap_angle(heading - exit_heading)       # spin after the exit, > 0
        passed = coast - exit_error           # > 0: went past the bearing, < 0: stopped short of it
        limit = math.radians(20.0)            # one odd pose must not move the estimate far
        step = cfg.turn_coast_gain * max(-limit, min(limit, passed))   # passed: leave earlier
        self._coast[direction] = max(0.0, min(math.radians(cfg.turn_coast_max_deg),
                                              self._coast[direction] + step))

    def _settled(self, now: float) -> bool:
        cfg = self._config
        waited = now - self._settle_since
        if waited >= cfg.turn_settle_max_s:
            return True
        return waited >= cfg.turn_settle_s and abs(self._rate) <= math.radians(cfg.settle_rate_deg_s)

    def _reset_progress(self, now: float) -> None:
        self._best = None
        self._best_at = now

    def _check_progress(self, metric: float, now: float, distance: float) -> str | None:
        cfg = self._config
        needed = (cfg.min_progress_m if self._mode == DRIVE
                  else math.radians(cfg.min_turn_progress_deg))
        if self._best is None or metric <= self._best - needed:
            self._best = metric
            self._best_at = now
            return None
        if self._mode == DRIVE and metric > self._best + MOVING_AWAY_M:
            return "moving_away_from_waypoint"
        if (self._mode == TURN and metric > self._best + TURNING_WRONG_WAY_RAD
                and distance >= cfg.wrong_way_min_distance_m):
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
        coast = math.degrees(self._coast[1 if error > 0 else -1])
        return WheelCommand(left, right, self._mode, self._index, distance, error,
                            coast_deg=coast if self._config.turn_coast_deg > 0 else None)

    def _stop(self, *, done: bool = False, distance: float | None = None) -> WheelCommand:
        return WheelCommand(0, 0, None, self._index, distance, None, done=done)

    def _fail(self, reason: str, distance: float | None = None,
              error: float | None = None) -> WheelCommand:
        self._finished = True
        self._fault = reason
        return WheelCommand(0, 0, None, self._index, distance, error, fault=reason)
