"""Path follower settings from PI_FOLLOWER_* variables; defaults are untuned starting values."""

from __future__ import annotations

import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, fields

PREFIX = "PI_FOLLOWER_"
_INTEGER = re.compile(r"-?[0-9]+")
_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")
POSE_SOURCES = ("ekf", "camera")


@dataclass(frozen=True)
class FollowerConfig:
    """Percent values are the 0x70 units: 100 % = SPEED_CONTROLLER_MAX_TARGET_RPM (500 RPM).

    Speeds come from the 26/12 bench run: below about 20 % (100 RPM) the P loop
    (Kp 0.008) does not give enough PWM to start the wheels. The rest is not tuned yet.
    """

    enabled: bool = True               # PI_FOLLOWER_ENABLED=0 makes START refuse again
    # "ekf": camera + gyro + wheels, drives through short camera gaps; "camera": raw camera pose
    pose_source: str = "ekf"
    drive_percent: int = 25            # straight driving speed
    turn_percent: int = 25             # rotate-in-place speed
    min_percent: int = 20              # below this the wheels do not start (bench, 26/12)
    max_percent: int = 30              # hard cap for any wheel command
    steer_max_percent: int = 4         # largest left/right difference while driving
    steer_gain: float = 12.0           # percent per radian of heading error while driving
    goal_tolerance_m: float = 0.08     # a waypoint closer than this is reached
    slow_radius_m: float = 0.20        # start slowing down this far from a waypoint
    # A waypoint that is not the last one also counts as reached when the car came this close and
    # is now moving away: it passed by (28/12: it slid past at 0.09 m with the 0.08 m goal).
    capture_radius_m: float = 0.12     # 0 = only goal_tolerance_m counts
    # Within this distance the bearing swings faster than the car turns, so a growing heading
    # error is not "turning the wrong way"; the check is off there. 0 = checked everywhere.
    wrong_way_min_distance_m: float = 0.20
    turn_enter_deg: float = 25.0       # driving: stop and rotate when the error grows past this
    turn_exit_deg: float = 10.0        # rotating: drive again when the error falls below this
    period_s: float = 0.1              # control period (10 Hz)
    mission_timeout_s: float = 180.0
    progress_window_s: float = 4.0     # no progress for this long stops the mission
    min_progress_m: float = 0.02
    min_turn_progress_deg: float = 4.0
    # Turning in place overshoots: the wheels sit at +-100 % PWM and reversing them takes about a
    # second, so the car keeps spinning after TURN ends (bench 28/12: 55 deg past the target at
    # 104 deg/s). Two remedies, each off at 0:
    # The spin that follows the stop command is a fairly constant angle (21-29 deg in 51 turns on
    # 28/12), not a fixed time, because the PWM ramp is what coasts. So TURN ends that many degrees
    # early, and the angle is learned per direction from every turn.
    turn_coast_deg: float = 25.0       # first guess of the coast; 0 turns the early exit off
    turn_coast_max_deg: float = 40.0   # the learned coast stays below this
    turn_coast_gain: float = 0.5       # share of each turn's miss added to the coast; 0 = fixed
    turn_coast_rate_deg_s: float = 10.0  # exit early only once the car spins at least this fast
    # 1: SETTLE sends BRAKE (0x62, all four motors shorted) instead of a 0/0 speed target, whose PWM
    # needs 0.33 s to ramp down. Bench 28/12, wheels lifted: 42 deg of wheel roll against 153 deg.
    turn_brake: bool = True
    turn_settle_s: float = 0.4         # after TURN, command 0/0 at least this long and re-measure
    turn_settle_max_s: float = 1.0     # stop waiting for the spin to die after this long
    settle_rate_deg_s: float = 8.0     # the spin counts as stopped below this rate
    # After SETTLE the car is driven on when the error is below this (never above turn_enter_deg);
    # the steering takes out the rest. 28/12: a spin lands within +-27 deg, so 10 deg hunted.
    turn_accept_deg: float = 25.0
    left_sign: int = 1                 # -1 when a positive percent turns the left side backward
    right_sign: int = 1
    swap_sides: bool = False           # 1 when the left and right commands are wired swapped

    def __post_init__(self) -> None:
        def require(condition: bool, message: str) -> None:
            if not condition:
                raise ValueError(f"follower config: {message}")

        require(self.pose_source in POSE_SOURCES,
                f"pose_source must be one of {', '.join(POSE_SOURCES)}, got {self.pose_source!r}")
        for name in ("drive_percent", "turn_percent", "min_percent", "max_percent",
                     "steer_max_percent"):
            require(0 <= getattr(self, name) <= 100, f"{name} must be 0..100")
        require(self.max_percent >= 1, "max_percent must be at least 1")
        require(self.min_percent <= self.drive_percent <= self.max_percent,
                "need min_percent <= drive_percent <= max_percent")
        require(self.min_percent <= self.turn_percent <= self.max_percent,
                "need min_percent <= turn_percent <= max_percent")
        require(self.drive_percent >= 1 and self.turn_percent >= 1,
                "drive_percent and turn_percent must be at least 1")
        for name in ("steer_gain", "goal_tolerance_m", "slow_radius_m", "turn_enter_deg",
                     "turn_exit_deg", "turn_accept_deg", "period_s", "mission_timeout_s", "progress_window_s",
                     "min_progress_m", "min_turn_progress_deg"):
            value = getattr(self, name)
            require(math.isfinite(value) and value > 0, f"{name} must be a positive number")
        require(self.goal_tolerance_m < 1.0, "goal_tolerance_m must be below 1 m")
        for name in ("capture_radius_m", "wrong_way_min_distance_m"):
            value = getattr(self, name)
            require(math.isfinite(value) and 0 <= value < 1.0, f"{name} must be 0..1 m")
        require(self.capture_radius_m == 0 or self.capture_radius_m >= self.goal_tolerance_m,
                "capture_radius_m must be 0 or at least goal_tolerance_m")
        value = self.turn_settle_s
        require(math.isfinite(value) and 0 <= value <= 2, "turn_settle_s must be 0..2 (0 = off)")
        value = self.turn_coast_gain
        require(math.isfinite(value) and 0 <= value <= 1, "turn_coast_gain must be 0..1")
        value = self.turn_coast_deg
        require(math.isfinite(value) and 0 <= value <= self.turn_coast_max_deg,
                "turn_coast_deg must be 0..turn_coast_max_deg (0 = off)")
        for name in ("turn_coast_max_deg", "turn_coast_rate_deg_s", "turn_settle_max_s",
                     "settle_rate_deg_s"):
            value = getattr(self, name)
            require(math.isfinite(value) and value > 0, f"{name} must be a positive number")
        require(self.turn_coast_max_deg <= 90, "turn_coast_max_deg must be at most 90")
        require(self.turn_settle_max_s >= self.turn_settle_s,
                "need turn_settle_max_s >= turn_settle_s")
        require(self.turn_exit_deg <= self.turn_accept_deg,
                "need turn_exit_deg <= turn_accept_deg")
        require(self.turn_exit_deg < self.turn_enter_deg <= 180,
                "need turn_exit_deg < turn_enter_deg <= 180")
        require(0.02 <= self.period_s <= 0.5, "period_s must be 0.02..0.5")
        require(self.left_sign in (1, -1) and self.right_sign in (1, -1), "signs must be 1 or -1")


def _env_name(field_name: str) -> str:
    return PREFIX + field_name.upper()


def known_variables() -> frozenset[str]:
    return frozenset(_env_name(field.name) for field in fields(FollowerConfig))


def load_follower_config(environ: Mapping[str, str] | None = None) -> FollowerConfig:
    """Read every PI_FOLLOWER_<FIELD> that is set; a bad value raises ValueError."""
    environ = os.environ if environ is None else environ
    values = {}
    for field in fields(FollowerConfig):
        name = _env_name(field.name)
        raw = environ.get(name)
        if raw is None:
            continue
        text = raw.strip()
        if field.type in (bool, "bool"):
            if text not in ("0", "1"):
                raise ValueError(f"{name} must be 0 or 1, got {raw!r}")
            values[field.name] = text == "1"
        elif field.type in (str, "str"):
            values[field.name] = text
        elif field.type in (int, "int"):
            if not _INTEGER.fullmatch(text):
                raise ValueError(f"{name} must be a whole number, got {raw!r}")
            values[field.name] = int(text)
        else:
            if not _NUMBER.fullmatch(text):
                raise ValueError(f"{name} must be a number, got {raw!r}")
            values[field.name] = float(text)
    return FollowerConfig(**values)
