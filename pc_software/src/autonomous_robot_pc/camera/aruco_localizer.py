"""Find the vehicle ArUco marker and estimate its floor pose."""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from autonomous_robot_pc.camera.calibration import FloorCalibration
from autonomous_robot_pc.models import Pose


@dataclass(frozen=True, slots=True)
class MarkerOffset:
    """Marker centre to robot centre, in marker axes: forward and left (metres)."""

    forward_m: float = 0.0
    left_m: float = 0.0

    def __post_init__(self) -> None:
        if not math.isfinite(self.forward_m) or not math.isfinite(self.left_m):
            raise ValueError("Marker offset must be finite")

    def apply(self, marker_pose: Pose) -> Pose:
        heading = marker_pose.heading_rad
        return Pose(
            marker_pose.x_m + self.forward_m * math.cos(heading) - self.left_m * math.sin(heading),
            marker_pose.y_m + self.forward_m * math.sin(heading) + self.left_m * math.cos(heading),
            heading,
            marker_pose.timestamp_ms,
        )


@dataclass(frozen=True)
class MarkerObservation:
    corners: np.ndarray
    center_px: tuple[float, float]
    forward_px: tuple[float, float]

    def world_pose(self, calibration: FloorCalibration, timestamp_ms: int) -> Pose:
        x, y = calibration.pixel_to_world(*self.center_px)
        front_x, front_y = calibration.pixel_to_world(*self.forward_px)
        return Pose(x, y, math.atan2(front_y - y, front_x - x), timestamp_ms)


@dataclass(frozen=True)
class DetectedMarker:
    """Any ArUco marker found in a frame (the vehicle marker or not)."""

    marker_id: int
    corners: np.ndarray    # 4x2, in the order OpenCV reports them


@dataclass(frozen=True)
class MarkerSearch:
    vehicle: MarkerObservation | None
    markers: tuple[DetectedMarker, ...] = ()


def find_vehicle_marker(
    frame: np.ndarray, marker_id: int, dictionary_name: str
) -> MarkerObservation | None:
    return find_markers(frame, marker_id, dictionary_name).vehicle


def find_markers(frame: np.ndarray, marker_id: int, dictionary_name: str) -> MarkerSearch:
    """One detection pass: every marker in view, and the observation of the vehicle marker."""
    dictionary_id = getattr(cv2.aruco, dictionary_name, None)
    if dictionary_id is None:
        raise ValueError(f"Unknown ArUco dictionary: {dictionary_name}")
    dictionary = cv2.aruco.getPredefinedDictionary(dictionary_id)
    detector = cv2.aruco.ArucoDetector(dictionary)
    corners, ids, _ = detector.detectMarkers(frame)
    if ids is None:
        return MarkerSearch(None)
    detected = tuple(
        DetectedMarker(int(detected_id), marker_corners.reshape(4, 2))
        for marker_corners, detected_id in zip(corners, ids.flatten())
    )
    vehicle = None
    for marker in detected:
        if marker.marker_id == marker_id:
            points = marker.corners
            center = points.mean(axis=0)
            forward = (points[0] + points[1]) / 2
            vehicle = MarkerObservation(
                points,
                (float(center[0]), float(center[1])),
                (float(forward[0]), float(forward[1])),
            )
            break
    return MarkerSearch(vehicle, detected)
