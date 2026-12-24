"""Load versioned pose inputs with distinct missing, invalid and mode errors."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from robot_pi.vision.camera_intrinsics import CalibrationError, CameraIntrinsics, load_intrinsics
from robot_pi.vision.marker_map import MarkerMap, MarkerMapError, load_marker_map


@dataclass(frozen=True)
class PoseInputs:
    intrinsics: CameraIntrinsics | None
    marker_map: MarkerMap | None
    error: str | None
    detail: str | None


def load_pose_inputs(intrinsics_path: Path, marker_map_path: Path,
                     camera_mode: dict) -> PoseInputs:
    marker_map = None
    map_error = map_detail = None
    try:
        marker_map = load_marker_map(marker_map_path)
    except MarkerMapError as exc:
        map_error = "MARKER_MAP_MISSING" if not marker_map_path.exists() else "MARKER_MAP_INVALID"
        map_detail = str(exc)
    intrinsics = None
    intrinsics_error = intrinsics_detail = None
    try:
        intrinsics = load_intrinsics(intrinsics_path, camera_mode)
    except CalibrationError as exc:
        if not intrinsics_path.exists():
            intrinsics_error = "INTRINSICS_MISSING"
        elif "camera_mode_mismatch" in str(exc):
            intrinsics_error = "INTRINSICS_MISMATCH"
        else:
            intrinsics_error = "INTRINSICS_INVALID"
        intrinsics_detail = str(exc)
    return PoseInputs(intrinsics, marker_map, map_error or intrinsics_error,
                      map_detail or intrinsics_detail)
