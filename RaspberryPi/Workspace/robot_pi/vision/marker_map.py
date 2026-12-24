"""Measured floor markers in the navigation map, separate from printable PNGs."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path


COORDINATE_FRAME = {
    "origin": "bottom_left", "x_axis": "right", "y_axis": "up", "z_axis": "up",
    "length_unit": "m", "angle_unit": "rad",
    "heading_reference": "marker_top_left_to_top_right",
}


class MarkerMapError(ValueError):
    """The marker survey is missing or cannot describe a unique floor map."""


@dataclass(frozen=True)
class FloorMarker:
    marker_id: int
    side_length_m: float
    x_m: float
    y_m: float
    heading_rad: float


@dataclass(frozen=True)
class MarkerMap:
    version: str
    markers: dict[int, FloorMarker]


def _finite_number(value: object, name: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise MarkerMapError(f"{name} must be a finite number")
    return float(value)


def marker_map_from_payload(payload: object) -> MarkerMap:
    """Validate the same JSON contract for local files and a future PC upload."""
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise MarkerMapError("marker map schema_version must be 1")
    if payload.get("dictionary") != "DICT_4X4_50":
        raise MarkerMapError("marker map dictionary must be DICT_4X4_50")
    if payload.get("coordinate_frame") != COORDINATE_FRAME:
        raise MarkerMapError("marker map coordinate_frame does not match the floor convention")
    version = payload.get("map_version")
    if not isinstance(version, str) or not version.strip():
        raise MarkerMapError("marker map needs a nonempty map_version")
    entries = payload.get("markers")
    if not isinstance(entries, list) or not entries:
        raise MarkerMapError("marker map needs at least one measured marker")
    markers: dict[int, FloorMarker] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise MarkerMapError("each marker must be a JSON object")
        marker_id = entry.get("id")
        if type(marker_id) is not int or not 0 <= marker_id < 50:
            raise MarkerMapError("marker ID must be an integer from 0 to 49")
        if marker_id in markers:
            raise MarkerMapError(f"duplicate marker ID: {marker_id}")
        center = entry.get("center")
        if not isinstance(center, dict):
            raise MarkerMapError(f"marker {marker_id} needs a measured center")
        side = _finite_number(entry.get("side_length_m"), "side_length_m")
        if side <= 0:
            raise MarkerMapError(f"marker {marker_id} side_length_m must be positive")
        markers[marker_id] = FloorMarker(
            marker_id, side,
            _finite_number(center.get("x_m"), "center.x_m"),
            _finite_number(center.get("y_m"), "center.y_m"),
            _finite_number(entry.get("heading_rad"), "heading_rad"),
        )
    return MarkerMap(version.strip(), markers)


def load_marker_map(path: Path) -> MarkerMap:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MarkerMapError(f"cannot read marker map {path}: {exc}") from exc
    return marker_map_from_payload(data)
