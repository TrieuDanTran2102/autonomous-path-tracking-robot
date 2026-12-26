"""Shared data models used by PC modules."""

from dataclasses import dataclass
from typing import Literal, TypedDict


class MotorTelemetrySample(TypedDict, total=False):
    """Internal PC sample of signed wheel tangential speed in m/s. Missing keys or None mean no reading."""

    FL: float | int | None
    FR: float | int | None
    RL: float | int | None
    RR: float | int | None


WheelCode = Literal["FL", "FR", "RL", "RR"]
WHEEL_CODES: tuple[WheelCode, ...] = ("FL", "FR", "RL", "RR")


@dataclass(frozen=True, slots=True)
class MotorTelemetryReading:
    """Parsed PC telemetry with a conservative local monotonic sample time."""

    sample_id: int
    sampled_at: float
    speed_mps: MotorTelemetrySample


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
