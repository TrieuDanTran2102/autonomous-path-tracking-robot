"""One measured floor marker to a three-dimensional camera pose in map axes."""

from __future__ import annotations

import math
import time

import cv2
import numpy as np

from robot_pi.vision.aruco_scan import MarkerObservation
from robot_pi.vision.camera_intrinsics import CameraIntrinsics
from robot_pi.vision.marker_map import FloorMarker, MarkerMap

# A frame older than this is not turned into a pose.
CAMERA_MAX_FRAME_AGE_MS = 1500


def _object_corners(side_m: float) -> np.ndarray:
    half = side_m / 2.0
    # OpenCV ArUco order: top-left, top-right, bottom-right, bottom-left.
    return np.asarray([[-half, half, 0], [half, half, 0],
                       [half, -half, 0], [-half, -half, 0]], dtype=np.float64)


def _map_from_marker(marker: FloorMarker) -> np.ndarray:
    cosine = math.cos(marker.heading_rad)
    sine = math.sin(marker.heading_rad)
    return np.asarray([[cosine, -sine, 0], [sine, cosine, 0],
                       [0, 0, 1]], dtype=np.float64)


def _candidate(marker: FloorMarker, corners_px: np.ndarray,
               intrinsics: CameraIntrinsics, rvec: np.ndarray, tvec: np.ndarray) -> dict | None:
    object_corners = _object_corners(marker.side_length_m)
    try:
        projected, _ = cv2.projectPoints(object_corners, rvec, tvec,
                                         intrinsics.matrix, intrinsics.distortion)
        marker_to_camera, _ = cv2.Rodrigues(rvec)
    except cv2.error:
        return None
    rms = float(np.sqrt(np.mean(np.sum((projected.reshape(4, 2) - corners_px) ** 2,
                                        axis=1))))
    position_marker = -marker_to_camera.T @ tvec.reshape(3)
    position_map = (_map_from_marker(marker) @ position_marker
                    + np.asarray([marker.x_m, marker.y_m, 0], np.float64))
    rotation_map_camera = _map_from_marker(marker) @ marker_to_camera.T
    if (not math.isfinite(rms) or not np.isfinite(position_map).all()
            or not np.isfinite(rotation_map_camera).all()
            or not np.isfinite(tvec).all() or tvec.reshape(3)[2] <= 0
            or position_map[2] <= 0):
        return None
    return {"reprojection_rms_px": rms,
            "pose": {"position_m": {"x_m": float(position_map[0]),
                                     "y_m": float(position_map[1]),
                                     "z_m": float(position_map[2])},
                     "rotation_map_camera": rotation_map_camera.tolist()}}


def estimate_camera_pose(observations: tuple[MarkerObservation, ...], *,
                         frame_id: int, capture_time_ms: int,
                         intrinsics: CameraIntrinsics | None, marker_map: MarkerMap | None,
                         camera_session_id: str, age_ms: int | None = None,
                         setup_error: str | None = None,
                         setup_detail: str | None = None) -> dict:
    """Return a replayable measurement; an invalid frame never inherits an older pose."""
    started = time.perf_counter()
    result = {"schema_version": 1, "status": "POSE_UNAVAILABLE", "reason": None,
              "configuration_error_detail": setup_detail,
              "pose": None, "camera_session_id": camera_session_id,
              "frame_id": frame_id, "capture_time_ms": capture_time_ms,
              "age_ms": age_ms,
              "map_version": None if marker_map is None else marker_map.version,
              "intrinsics_version": None if intrinsics is None else intrinsics.version,
              "marker_ids_observed": [item.marker_id for item in observations],
              "marker_ids_used": [], "candidates": [], "reprojection_rms_px": None,
              "processing_time_ms": None, "ground_truth_error": None}
    try:
        if age_ms is not None and age_ms >= CAMERA_MAX_FRAME_AGE_MS:
            result["reason"] = "STALE_FRAME"
            return result
        if setup_error is not None:
            result["reason"] = setup_error
            return result
        if intrinsics is None:
            result["reason"] = "INTRINSICS_MISSING"
            return result
        if marker_map is None:
            result["reason"] = "MARKER_MAP_MISSING"
            return result
        if not observations:
            result["reason"] = "NO_MARKER"
            return result
        known = [item for item in observations if item.marker_id in marker_map.markers]
        if not known:
            result["reason"] = "UNKNOWN_MARKER"
            return result
        # Ticket 03 deliberately estimates from one marker. Prefer the largest
        # projection, whose corners usually retain more image detail.
        def area(item: MarkerObservation) -> float:
            return abs(float(cv2.contourArea(np.asarray(item.corners_px, np.float32))))

        observation = max(known, key=area)
        if sum(item.marker_id == observation.marker_id for item in known) > 1:
            result["reason"] = "DUPLICATE_MARKER_IN_FRAME"
            return result
        corners = np.asarray(observation.corners_px, dtype=np.float64)
        if (corners.shape != (4, 2) or not np.isfinite(corners).all()
                or area(observation) <= 1.0 or not cv2.isContourConvex(
                    corners.astype(np.float32))):
            result["reason"] = "INVALID_CORNERS"
            return result
        marker = marker_map.markers[observation.marker_id]
        try:
            solved, rvecs, tvecs, _errors = cv2.solvePnPGeneric(
                _object_corners(marker.side_length_m), corners,
                intrinsics.matrix, intrinsics.distortion,
                flags=cv2.SOLVEPNP_IPPE_SQUARE)
        except cv2.error:
            result["reason"] = "PNP_FAILED"
            return result
        if not solved:
            result["reason"] = "PNP_FAILED"
            return result
        candidates = [candidate for rvec, tvec in zip(rvecs, tvecs)
                      if (candidate := _candidate(marker, corners, intrinsics, rvec, tvec))
                      is not None]
        candidates.sort(key=lambda item: item["reprojection_rms_px"])
        result["marker_ids_used"] = [marker.marker_id]
        result["candidates"] = candidates
        if not candidates:
            result["reason"] = "PNP_INVALID_GEOMETRY"
            return result
        best = candidates[0]
        # A single planar square has two possible IPPE poses. Require the
        # runner-up to have at least twice the residual before selecting one;
        # this is a provisional uniqueness guard, not an accuracy threshold.
        if (len(candidates) > 1 and candidates[1]["reprojection_rms_px"]
                < 2.0 * max(best["reprojection_rms_px"], 1e-9)):
            result["reason"] = "PNP_AMBIGUOUS"
            return result
        result.update(status="POSE_OK", pose=best["pose"],
                      reprojection_rms_px=best["reprojection_rms_px"])
        return result
    finally:
        result["processing_time_ms"] = (time.perf_counter() - started) * 1000
