"""Produce timestamped pose results and measure the delivered stream."""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from enum import Enum

import numpy as np

from autonomous_robot_pc.camera.aruco_localizer import (
    DetectedMarker,
    MarkerObservation,
    MarkerOffset,
    find_markers,
)
from autonomous_robot_pc.camera.calibration import FloorCalibration
from autonomous_robot_pc.camera.frame import CapturedFrame
from autonomous_robot_pc.camera.pose_filter import PoseFilter, PoseFilterConfig
from autonomous_robot_pc.models import Pose


class PoseStatus(str, Enum):
    VALID = "VALID"
    MARKER_MISSING = "MARKER_MISSING"
    OUTLIER_REJECTED = "OUTLIER_REJECTED"
    POSE_LOST = "POSE_LOST"
    UNCALIBRATED = "UNCALIBRATED"
    INVALID_GEOMETRY = "INVALID_GEOMETRY"
    CAMERA_OFFLINE = "CAMERA_OFFLINE"


@dataclass(frozen=True, slots=True)
class PoseSample:
    capture_timestamp_ms: int
    capture_monotonic_ns: int
    pose: Pose | None
    status: PoseStatus
    quality: float

    @property
    def valid(self) -> bool:
        return self.status is PoseStatus.VALID and self.pose is not None


@dataclass(frozen=True, slots=True)
class PoseEstimate:
    sample: PoseSample
    observation: MarkerObservation | None       # only the vehicle marker gives the pose
    markers: tuple[DetectedMarker, ...] = ()    # every marker in view, for display


def marker_quality(observation: MarkerObservation) -> float:
    """Heuristic 0..1 from marker size and corner geometry; not a probability."""
    corners = observation.corners.astype(np.float64)
    edges = np.linalg.norm(np.roll(corners, -1, axis=0) - corners, axis=1)
    longest = float(np.max(edges))
    if longest <= 0 or not np.isfinite(edges).all():
        return 0.0
    shortest = float(np.min(edges))
    size_score = min(1.0, shortest / 40.0)
    shape_score = min(1.0, (shortest / longest) / 0.6)
    return max(0.0, min(1.0, size_score * shape_score))


class PoseEstimator:
    def __init__(
        self,
        marker_id: int,
        dictionary_name: str,
        calibration: FloorCalibration | None,
        marker_offset: MarkerOffset | None = None,
        filter_config: PoseFilterConfig | None = None,
    ) -> None:
        self.marker_id = marker_id
        self.dictionary_name = dictionary_name
        self.calibration = calibration
        self.marker_offset = marker_offset or MarkerOffset()
        self.filter = PoseFilter(filter_config)
        self._tracking_start_ns: int | None = None
        self._last_marker_ns: int | None = None
        self._loss_announced = False

    def start_tracking(self, monotonic_ns: int) -> None:
        """Reset temporal state when a camera session or calibration changes."""
        self.filter.reset()
        self._tracking_start_ns = monotonic_ns
        self._last_marker_ns = None
        self._loss_announced = False

    def poll_timeout(self, monotonic_ns: int, timestamp_ms: int) -> PoseSample | None:
        """Emit one loss event even if the camera stops delivering frames."""
        if self._loss_announced or not self._is_lost(monotonic_ns):
            return None
        self._enter_lost()
        return PoseSample(timestamp_ms, monotonic_ns, None, PoseStatus.POSE_LOST, 0.0)

    def estimate(self, captured: CapturedFrame) -> PoseEstimate:
        if self._tracking_start_ns is None:
            self.start_tracking(captured.monotonic_ns)
        search = find_markers(captured.image, self.marker_id, self.dictionary_name)
        observation, markers = search.vehicle, search.markers
        if observation is None:
            status = self._status_for_gap(captured.monotonic_ns, PoseStatus.MARKER_MISSING)
            return PoseEstimate(self._sample(captured, None, status, 0.0), None, markers)

        if self._is_lost(captured.monotonic_ns):
            self._enter_lost()
        self._last_marker_ns = captured.monotonic_ns
        self._loss_announced = False

        quality = marker_quality(observation)
        if quality == 0.0:
            status = self._status_for_gap(captured.monotonic_ns, PoseStatus.INVALID_GEOMETRY)
            return PoseEstimate(
                self._sample(captured, None, status, 0.0), observation, markers
            )
        if self.calibration is None:
            return PoseEstimate(
                self._sample(captured, None, PoseStatus.UNCALIBRATED, quality), observation, markers
            )

        marker_pose = observation.world_pose(self.calibration, captured.timestamp_ms)
        pose = self.marker_offset.apply(marker_pose)
        if not all(math.isfinite(value) for value in (pose.x_m, pose.y_m, pose.heading_rad)):
            status = self._status_for_gap(captured.monotonic_ns, PoseStatus.INVALID_GEOMETRY)
            return PoseEstimate(
                self._sample(captured, None, status, 0.0), observation, markers
            )
        filtered = self.filter.update(pose, captured.monotonic_ns)
        if filtered is None:
            status = self._status_for_gap(captured.monotonic_ns, PoseStatus.OUTLIER_REJECTED)
            return PoseEstimate(self._sample(captured, None, status, quality), observation, markers)
        return PoseEstimate(
            self._sample(captured, filtered, PoseStatus.VALID, quality), observation, markers
        )

    def _is_lost(self, monotonic_ns: int) -> bool:
        reference_ns = self._last_marker_ns
        if reference_ns is None:
            reference_ns = self._tracking_start_ns
        return (
            reference_ns is not None
            and monotonic_ns - reference_ns >= self.filter.config.lost_timeout_ms * 1_000_000
        )

    def _enter_lost(self) -> None:
        if not self._loss_announced:
            self.filter.reset()
            self._loss_announced = True

    def _status_for_gap(self, monotonic_ns: int, fallback: PoseStatus) -> PoseStatus:
        if self._is_lost(monotonic_ns):
            self._enter_lost()
            return PoseStatus.POSE_LOST
        return fallback

    @staticmethod
    def _sample(
        captured: CapturedFrame, pose: Pose | None, status: PoseStatus, quality: float
    ) -> PoseSample:
        return PoseSample(
            captured.timestamp_ms, captured.monotonic_ns, pose, status, quality
        )


class PoseStream:
    """Bounded output queue for logging or later network transmission."""

    def __init__(self, capacity: int = 512) -> None:
        if capacity < 1:
            raise ValueError("Pose stream capacity must be positive")
        self._pending: deque[PoseSample] = deque(maxlen=capacity)
        self._latest: PoseSample | None = None
        self._lock = threading.Lock()

    def publish(self, sample: PoseSample) -> None:
        with self._lock:
            self._latest = sample
            self._pending.append(sample)

    def latest(self) -> PoseSample | None:
        with self._lock:
            return self._latest

    def drain(self) -> list[PoseSample]:
        with self._lock:
            samples = list(self._pending)
            self._pending.clear()
            return samples


@dataclass(frozen=True, slots=True)
class PoseMetrics:
    valid_hz: float
    valid_count: int
    total_count: int

    @property
    def valid_ratio(self) -> float:
        return self.valid_count / self.total_count if self.total_count else 0.0


class PoseRateTracker:
    def __init__(self, window_s: float = 5.0) -> None:
        if window_s <= 0:
            raise ValueError("Window must be positive")
        self.window_ns = int(window_s * 1_000_000_000)
        self._samples: deque[tuple[int, bool]] = deque()

    def add(self, sample: PoseSample) -> None:
        if sample.status is PoseStatus.CAMERA_OFFLINE:
            return
        self._samples.append((sample.capture_monotonic_ns, sample.valid))
        self._prune(sample.capture_monotonic_ns)

    def metrics(self, now_ns: int | None = None) -> PoseMetrics:
        current_ns = time.monotonic_ns() if now_ns is None else now_ns
        self._prune(current_ns)
        valid_times = [timestamp for timestamp, valid in self._samples if valid]
        hz = 0.0
        if len(valid_times) >= 2 and current_ns > valid_times[0]:
            hz = (len(valid_times) - 1) * 1_000_000_000 / (current_ns - valid_times[0])
        return PoseMetrics(hz, len(valid_times), len(self._samples))

    def _prune(self, now_ns: int) -> None:
        oldest_allowed = now_ns - self.window_ns
        while self._samples and self._samples[0][0] < oldest_allowed:
            self._samples.popleft()
