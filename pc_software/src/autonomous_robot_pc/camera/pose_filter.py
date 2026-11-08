"""Stateful position/heading smoothing with motion-based outlier rejection."""

from __future__ import annotations

import math
from dataclasses import dataclass

from autonomous_robot_pc.models import Pose


def angle_delta(target_rad: float, source_rad: float) -> float:
    """Shortest signed turn from source to target, including across ±π."""
    delta = target_rad - source_rad
    return math.atan2(math.sin(delta), math.cos(delta))


def wrap_angle(angle_rad: float) -> float:
    return math.atan2(math.sin(angle_rad), math.cos(angle_rad))


@dataclass(frozen=True, slots=True)
class PoseFilterConfig:
    position_alpha: float = 0.35
    heading_alpha: float = 0.35
    max_translation_speed_mps: float = 1.0
    max_turn_speed_radps: float = 4.0
    max_position_jump_m: float = 0.25
    max_heading_jump_rad: float = 1.57
    lost_timeout_ms: int = 300

    def __post_init__(self) -> None:
        if not 0 < self.position_alpha <= 1 or not 0 < self.heading_alpha <= 1:
            raise ValueError("Pose filter alpha must be in (0, 1]")
        limits = (
            self.max_translation_speed_mps,
            self.max_turn_speed_radps,
            self.max_position_jump_m,
            self.max_heading_jump_rad,
        )
        if not all(math.isfinite(value) and value > 0 for value in limits):
            raise ValueError("Pose filter limits must be finite and positive")
        if self.lost_timeout_ms <= 0:
            raise ValueError("Pose lost timeout must be positive")


class PoseFilter:
    def __init__(self, config: PoseFilterConfig | None = None) -> None:
        self.config = config or PoseFilterConfig()
        self.reset()

    def reset(self) -> None:
        self._last_raw: Pose | None = None
        self._last_filtered: Pose | None = None
        self._last_monotonic_ns: int | None = None

    def update(self, raw: Pose, monotonic_ns: int) -> Pose | None:
        """Return smoothed pose, or None when raw motion exceeds configured limits."""
        if not all(math.isfinite(value) for value in (raw.x_m, raw.y_m, raw.heading_rad)):
            return None
        previous_raw = self._last_raw
        previous_filtered = self._last_filtered
        previous_ns = self._last_monotonic_ns
        if previous_raw is None or previous_filtered is None or previous_ns is None:
            filtered = Pose(raw.x_m, raw.y_m, wrap_angle(raw.heading_rad), raw.timestamp_ms)
        else:
            dt_s = (monotonic_ns - previous_ns) / 1_000_000_000
            if dt_s <= 0:
                return None
            distance_m = math.hypot(
                raw.x_m - previous_raw.x_m, raw.y_m - previous_raw.y_m
            )
            turn_rad = abs(angle_delta(raw.heading_rad, previous_raw.heading_rad))
            limits = self.config
            if (
                distance_m > limits.max_position_jump_m
                or distance_m / dt_s > limits.max_translation_speed_mps
                or turn_rad > limits.max_heading_jump_rad
                or turn_rad / dt_s > limits.max_turn_speed_radps
            ):
                return None
            filtered = Pose(
                previous_filtered.x_m
                + limits.position_alpha * (raw.x_m - previous_filtered.x_m),
                previous_filtered.y_m
                + limits.position_alpha * (raw.y_m - previous_filtered.y_m),
                wrap_angle(
                    previous_filtered.heading_rad
                    + limits.heading_alpha
                    * angle_delta(raw.heading_rad, previous_filtered.heading_rad)
                ),
                raw.timestamp_ms,
            )
        self._last_raw = raw
        self._last_filtered = filtered
        self._last_monotonic_ns = monotonic_ns
        return filtered
