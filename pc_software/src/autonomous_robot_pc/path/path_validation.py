"""Validation rules for waypoint paths."""

import math

from autonomous_robot_pc.models import Waypoint


def validate_waypoints(waypoints: list[Waypoint]) -> list[str]:
    errors: list[str] = []
    if len(waypoints) < 2:
        errors.append("A path must contain at least two waypoints.")
    if any(
        not math.isfinite(point.target_speed_mps) or point.target_speed_mps <= 0.0
        for point in waypoints
    ):
        errors.append("Every waypoint must have a finite positive target speed.")
    if any(not math.isfinite(point.x_m) or not math.isfinite(point.y_m) for point in waypoints):
        errors.append("Every waypoint must have finite coordinates.")
    if [point.index for point in waypoints] != list(range(len(waypoints))):
        errors.append("Waypoint indexes must start at 0 and be contiguous.")
    return errors
