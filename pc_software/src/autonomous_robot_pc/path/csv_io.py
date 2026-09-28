"""Read and write the common waypoint CSV format."""

from __future__ import annotations

import csv
from pathlib import Path

from autonomous_robot_pc.models import Waypoint


def load_waypoints(path: Path) -> list[Waypoint]:
    waypoints: list[Waypoint] = []
    with path.open("r", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            waypoints.append(
                Waypoint(
                    index=int(row["index"]),
                    x_m=float(row["x_m"]),
                    y_m=float(row["y_m"]),
                    target_speed_mps=float(row["target_speed_mps"]),
                )
            )
    return waypoints


def save_waypoints(path: Path, waypoints: list[Waypoint]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("index", "x_m", "y_m", "target_speed_mps"),
        )
        writer.writeheader()
        writer.writerows(
            {
                "index": point.index,
                "x_m": point.x_m,
                "y_m": point.y_m,
                "target_speed_mps": point.target_speed_mps,
            }
            for point in waypoints
        )
