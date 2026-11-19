"""Overhead-camera ArUco localisation in floor metres.

The marker's top edge defines forward. Floor axes: x right, y up. Four
calibration clicks are top-left, top-right, bottom-right, bottom-left.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path

import cv2
import numpy as np


class PoseStatus(str, Enum):
    VALID = "VALID"
    MARKER_MISSING = "MARKER_MISSING"
    OUTLIER_REJECTED = "OUTLIER_REJECTED"
    POSE_LOST = "POSE_LOST"
    UNCALIBRATED = "UNCALIBRATED"
    INVALID_GEOMETRY = "INVALID_GEOMETRY"
    CAMERA_OFFLINE = "CAMERA_OFFLINE"


@dataclass(frozen=True)
class Pose:
    x_m: float
    y_m: float
    heading_rad: float


@dataclass(frozen=True)
class PoseSample:
    timestamp_ms: int
    monotonic_ns: int
    status: PoseStatus
    pose: Pose | None
    quality: float

    def to_dict(self) -> dict:
        return {
            "timestamp_ms": self.timestamp_ms,
            "status": self.status.value,
            "pose": asdict(self.pose) if self.pose else None,
            "quality": self.quality,
        }


def create_homography(
    corners_px: list[tuple[float, float]], width_m: float, height_m: float
) -> np.ndarray:
    source = np.asarray(corners_px, dtype=np.float64)
    if source.shape != (4, 2) or not np.isfinite(source).all():
        raise ValueError("Exactly four finite pixel corners are required")
    contour = source.astype(np.float32).reshape(4, 1, 2)
    if not cv2.isContourConvex(contour) or abs(cv2.contourArea(contour)) < 10:
        raise ValueError("Pixel corners must form a non-degenerate convex quadrilateral")
    if not math.isfinite(width_m) or not math.isfinite(height_m) or width_m <= 0 or height_m <= 0:
        raise ValueError("Floor dimensions must be positive and finite")
    destination = np.array([(0, height_m), (width_m, height_m),
                            (width_m, 0), (0, 0)], dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(source.astype(np.float32), destination)
    return validate_homography(matrix)


def validate_homography(matrix: np.ndarray) -> np.ndarray:
    matrix = np.asarray(matrix, dtype=np.float64)
    if matrix.shape != (3, 3) or not np.isfinite(matrix).all() or abs(np.linalg.det(matrix)) < 1e-12:
        raise ValueError("Homography must be a finite, invertible 3x3 matrix")
    return matrix


def load_homography(path: Path | None) -> np.ndarray | None:
    return validate_homography(np.load(path, allow_pickle=False)) if path else None


def pixel_to_world(matrix: np.ndarray, point: tuple[float, float]) -> tuple[float, float]:
    result = cv2.perspectiveTransform(
        np.asarray([[point]], dtype=np.float64), matrix
    )[0, 0]
    if not np.isfinite(result).all():
        raise ValueError("Invalid projected point")
    return float(result[0]), float(result[1])


def _angle_delta(target: float, source: float) -> float:
    return math.atan2(math.sin(target - source), math.cos(target - source))


class PoseEstimator:
    def __init__(self, *, marker_id: int, dictionary: str, homography: np.ndarray | None,
                 offset_forward_m: float, offset_left_m: float, filter_options: dict) -> None:
        if not hasattr(cv2, "aruco"):
            raise RuntimeError("OpenCV ArUco is unavailable; install opencv-contrib-python-headless")
        dictionary_id = getattr(cv2.aruco, dictionary, None)
        if dictionary_id is None:
            raise ValueError(f"Unknown ArUco dictionary: {dictionary}")
        self.detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(dictionary_id))
        self.marker_id = marker_id
        self.homography = validate_homography(homography) if homography is not None else None
        self.forward = offset_forward_m
        self.left = offset_left_m
        self.options = filter_options
        self.last_valid: Pose | None = None
        self.last_raw: Pose | None = None
        self.last_valid_ns: int | None = None
        self.start_ns: int | None = None
        self.lost_announced = False

    def reset(self, now_ns: int | None = None) -> None:
        self.last_valid = self.last_raw = None
        self.last_valid_ns = None
        self.start_ns = now_ns
        self.lost_announced = False

    def _lost(self, now_ns: int) -> bool:
        reference = self.last_valid_ns if self.last_valid_ns is not None else self.start_ns
        return reference is not None and now_ns - reference >= self.options["lost_timeout_ms"] * 1_000_000

    def _missing(self, status: PoseStatus, timestamp_ms: int, now_ns: int) -> PoseSample:
        if self._lost(now_ns):
            if not self.lost_announced:
                self.last_valid = self.last_raw = None
                self.lost_announced = True
            status = PoseStatus.POSE_LOST
        return PoseSample(timestamp_ms, now_ns, status, None, 0.0)

    def timeout(self, timestamp_ms: int, now_ns: int) -> PoseSample | None:
        if self._lost(now_ns) and not self.lost_announced:
            return self._missing(PoseStatus.POSE_LOST, timestamp_ms, now_ns)
        return None

    def estimate(self, frame: np.ndarray, timestamp_ms: int, now_ns: int) -> PoseSample:
        if self.start_ns is None:
            self.start_ns = now_ns
        corners, ids, _ = self.detector.detectMarkers(frame)
        if ids is None or self.marker_id not in ids.flatten():
            return self._missing(PoseStatus.MARKER_MISSING, timestamp_ms, now_ns)
        idx = list(ids.flatten()).index(self.marker_id)
        points = corners[idx].reshape(4, 2).astype(np.float64)
        edges = np.linalg.norm(np.roll(points, -1, axis=0) - points, axis=1)
        if not np.isfinite(edges).all() or float(np.max(edges)) <= 0:
            return self._missing(PoseStatus.INVALID_GEOMETRY, timestamp_ms, now_ns)
        shortest, longest = float(np.min(edges)), float(np.max(edges))
        quality = min(1.0, shortest / 40.0) * min(1.0, (shortest / longest) / 0.6)
        if quality <= 0:
            return self._missing(PoseStatus.INVALID_GEOMETRY, timestamp_ms, now_ns)
        if self.homography is None:
            return PoseSample(timestamp_ms, now_ns, PoseStatus.UNCALIBRATED, None, quality)
        center = tuple(points.mean(axis=0))
        front = tuple((points[0] + points[1]) / 2)
        try:
            x, y = pixel_to_world(self.homography, center)
            fx, fy = pixel_to_world(self.homography, front)
        except ValueError:
            return self._missing(PoseStatus.INVALID_GEOMETRY, timestamp_ms, now_ns)
        if math.hypot(fx - x, fy - y) < 1e-9:
            return self._missing(PoseStatus.INVALID_GEOMETRY, timestamp_ms, now_ns)
        heading = math.atan2(fy - y, fx - x)
        raw = Pose(x + self.forward * math.cos(heading) - self.left * math.sin(heading),
                   y + self.forward * math.sin(heading) + self.left * math.cos(heading), heading)
        previous, previous_raw, previous_ns = self.last_valid, self.last_raw, self.last_valid_ns
        if previous is not None and previous_raw is not None and previous_ns is not None:
            dt = (now_ns - previous_ns) / 1e9
            distance = math.hypot(raw.x_m - previous_raw.x_m, raw.y_m - previous_raw.y_m)
            turn = abs(_angle_delta(raw.heading_rad, previous_raw.heading_rad))
            if (dt <= 0 or distance > self.options["max_position_jump_m"] or
                distance / dt > self.options["max_translation_speed_mps"] or
                turn > self.options["max_heading_jump_rad"] or
                turn / dt > self.options["max_turn_speed_radps"]):
                return self._missing(PoseStatus.OUTLIER_REJECTED, timestamp_ms, now_ns)
            filtered = Pose(
                previous.x_m + self.options["position_alpha"] * (raw.x_m - previous.x_m),
                previous.y_m + self.options["position_alpha"] * (raw.y_m - previous.y_m),
                previous.heading_rad + self.options["heading_alpha"] *
                _angle_delta(raw.heading_rad, previous.heading_rad),
            )
            filtered = Pose(filtered.x_m, filtered.y_m,
                            math.atan2(math.sin(filtered.heading_rad), math.cos(filtered.heading_rad)))
        else:
            filtered = raw
        self.last_valid = filtered
        self.last_raw = raw
        self.last_valid_ns = now_ns
        self.lost_announced = False
        return PoseSample(timestamp_ms, now_ns, PoseStatus.VALID, filtered, quality)
