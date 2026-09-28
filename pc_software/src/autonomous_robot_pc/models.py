"""Shared data models used by PC modules."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Pose:
    x_m: float
    y_m: float
    heading_rad: float
    timestamp_ms: int


@dataclass(frozen=True, slots=True)
class Waypoint:
    index: int
    x_m: float
    y_m: float
    target_speed_mps: float
