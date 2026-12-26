import cv2
import numpy as np
import pytest

from autonomous_robot_pc.camera.aruco_localizer import MarkerObservation, MarkerSearch
from autonomous_robot_pc.camera.calibration import FloorCalibration
from autonomous_robot_pc.camera.aruco_localizer import MarkerOffset
from autonomous_robot_pc.camera.frame import CapturedFrame
from autonomous_robot_pc.camera.pose_stream import (
    PoseEstimator,
    PoseRateTracker,
    PoseSample,
    PoseStatus,
    PoseStream,
)
from autonomous_robot_pc.models import Pose


def marker_frame() -> np.ndarray:
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    marker = cv2.aruco.generateImageMarker(dictionary, 0, 160)
    frame = np.full((240, 240, 3), 255, dtype=np.uint8)
    frame[40:200, 40:200] = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
    return frame


def test_estimator_emits_capture_time_status_and_quality() -> None:
    calibration = FloorCalibration.from_corners(
        [(0, 0), (240, 0), (240, 240), (0, 240)], 2.4, 2.4
    )
    estimator = PoseEstimator(0, "DICT_4X4_50", calibration)
    captured = CapturedFrame(marker_frame(), 123456, 1_000_000_000)
    sample = estimator.estimate(captured).sample
    assert sample.valid
    assert sample.status is PoseStatus.VALID
    assert sample.pose is not None
    assert sample.pose.timestamp_ms == sample.capture_timestamp_ms == 123456
    assert sample.capture_monotonic_ns == 1_000_000_000
    assert sample.quality == pytest.approx(1.0)

    missing = CapturedFrame(np.full((240, 240, 3), 255, np.uint8), 123490, 1_034_000_000)
    lost = estimator.estimate(missing).sample
    assert lost.status is PoseStatus.MARKER_MISSING
    assert not lost.valid and lost.pose is None and lost.quality == 0.0

    uncalibrated = PoseEstimator(0, "DICT_4X4_50", None).estimate(captured).sample
    assert uncalibrated.status is PoseStatus.UNCALIBRATED
    assert not uncalibrated.valid and uncalibrated.pose is None
    assert uncalibrated.quality > 0


def test_pose_lost_after_timeout_and_reacquisition() -> None:
    calibration = FloorCalibration.from_corners(
        [(0, 0), (240, 0), (240, 240), (0, 240)], 2.4, 2.4
    )
    estimator = PoseEstimator(0, "DICT_4X4_50", calibration)
    good = CapturedFrame(marker_frame(), 1000, 1_000_000_000)
    blank = np.full((240, 240, 3), 255, np.uint8)
    assert estimator.estimate(good).sample.status is PoseStatus.VALID
    assert estimator.estimate(
        CapturedFrame(blank, 1100, 1_100_000_000)
    ).sample.status is PoseStatus.MARKER_MISSING
    assert estimator.poll_timeout(1_299_000_000, 1299) is None
    lost = estimator.poll_timeout(1_300_000_000, 1300)
    assert lost is not None and lost.status is PoseStatus.POSE_LOST
    assert lost.pose is None
    assert estimator.poll_timeout(1_350_000_000, 1350) is None
    assert estimator.estimate(
        CapturedFrame(blank, 1400, 1_400_000_000)
    ).sample.status is PoseStatus.POSE_LOST
    assert estimator.estimate(
        CapturedFrame(marker_frame(), 1450, 1_450_000_000)
    ).sample.status is PoseStatus.VALID


def test_visible_marker_does_not_trigger_pose_lost_without_calibration() -> None:
    estimator = PoseEstimator(0, "DICT_4X4_50", None)
    estimator.start_tracking(1_000_000_000)
    for offset_ms in (100, 250, 400):
        sample = estimator.estimate(
            CapturedFrame(marker_frame(), 1000 + offset_ms, 1_000_000_000 + offset_ms * 1_000_000)
        ).sample
        assert sample.status is PoseStatus.UNCALIBRATED
    assert estimator.poll_timeout(1_500_000_000, 1500) is None


def test_estimator_rejects_jump_but_accepts_next_plausible_marker(monkeypatch) -> None:
    calibration = FloorCalibration.from_corners(
        [(0, 0), (240, 0), (240, 240), (0, 240)], 2.4, 2.4
    )
    estimator = PoseEstimator(0, "DICT_4X4_50", calibration)

    def observation(center_x: float) -> MarkerObservation:
        corners = np.array(
            [
                (center_x - 20, 80), (center_x + 20, 80),
                (center_x + 20, 120), (center_x - 20, 120),
            ],
            dtype=np.float32,
        )
        return MarkerObservation(corners, (center_x, 100), (center_x, 80))

    detections = iter((observation(100), observation(200), observation(102)))
    monkeypatch.setattr(
        "autonomous_robot_pc.camera.pose_stream.find_markers",
        lambda *_: MarkerSearch(next(detections)),
    )
    frame = np.zeros((240, 240, 3), np.uint8)
    first = estimator.estimate(CapturedFrame(frame, 1000, 1_000_000_000)).sample
    jump = estimator.estimate(CapturedFrame(frame, 1100, 1_100_000_000)).sample
    recovered = estimator.estimate(CapturedFrame(frame, 1200, 1_200_000_000)).sample
    assert first.valid
    assert jump.status is PoseStatus.OUTLIER_REJECTED and jump.pose is None
    assert recovered.valid and recovered.pose is not None
    assert recovered.pose.x_m - first.pose.x_m < 0.03


def test_estimator_outputs_robot_centre_not_marker_centre() -> None:
    calibration = FloorCalibration.from_corners(
        [(0, 0), (240, 0), (240, 240), (0, 240)], 2.4, 2.4
    )
    captured = CapturedFrame(marker_frame(), 123456, 1_000_000_000)
    marker_sample = PoseEstimator(0, "DICT_4X4_50", calibration).estimate(captured).sample
    robot_sample = PoseEstimator(
        0, "DICT_4X4_50", calibration, MarkerOffset(forward_m=0.2, left_m=0.05)
    ).estimate(captured).sample
    assert marker_sample.pose is not None and robot_sample.pose is not None
    assert robot_sample.pose.x_m == pytest.approx(marker_sample.pose.x_m - 0.05, abs=0.002)
    assert robot_sample.pose.y_m == pytest.approx(marker_sample.pose.y_m + 0.2, abs=0.002)


def test_pose_stream_is_bounded_and_rate_uses_delivered_samples() -> None:
    stream = PoseStream(capacity=2)
    rate = PoseRateTracker(window_s=5)
    for index, valid in enumerate((True, False, True)):
        timestamp_ns = 1_000_000_000 + index * 100_000_000
        pose = Pose(0.0, 0.0, 0.0, index * 100) if valid else None
        sample = PoseSample(
            index * 100, timestamp_ns, pose,
            PoseStatus.VALID if valid else PoseStatus.POSE_LOST,
            1.0 if valid else 0.0,
        )
        stream.publish(sample)
        rate.add(sample)
    metrics = rate.metrics(now_ns=1_200_000_000)
    assert metrics.valid_hz == pytest.approx(5.0)
    assert metrics.valid_ratio == pytest.approx(2 / 3)
    assert (metrics.valid_count, metrics.total_count) == (2, 3)
    assert [sample.capture_timestamp_ms for sample in stream.drain()] == [100, 200]
    assert stream.drain() == []
    assert stream.latest() is not None
    assert rate.metrics(now_ns=7_000_000_000).valid_hz == 0.0


def two_marker_frame() -> np.ndarray:
    """Vehicle marker 2 on the left, another marker 5 on the right."""
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    frame = np.full((240, 480, 3), 255, dtype=np.uint8)
    for marker_id, left in ((2, 40), (5, 280)):
        marker = cv2.aruco.generateImageMarker(dictionary, marker_id, 160)
        frame[40:200, left:left + 160] = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
    return frame


def test_every_marker_in_view_is_reported_but_only_the_vehicle_marker_gives_the_pose() -> None:
    calibration = FloorCalibration.from_corners(
        [(0, 0), (480, 0), (480, 240), (0, 240)], 4.8, 2.4
    )
    estimator = PoseEstimator(2, "DICT_4X4_50", calibration)
    estimate = estimator.estimate(CapturedFrame(two_marker_frame(), 1000, 1_000_000_000))
    assert sorted(marker.marker_id for marker in estimate.markers) == [2, 5]
    assert estimate.sample.valid and estimate.observation is not None
    assert estimate.observation.center_px[0] < 240                 # the left one, marker 2
    assert all(marker.corners.shape == (4, 2) for marker in estimate.markers)


def test_other_markers_alone_do_not_make_a_pose_but_are_still_listed() -> None:
    estimator = PoseEstimator(0, "DICT_4X4_50", None)             # vehicle marker 0 is not in view
    estimate = estimator.estimate(CapturedFrame(two_marker_frame(), 1000, 1_000_000_000))
    assert estimate.observation is None
    assert estimate.sample.status is PoseStatus.MARKER_MISSING
    assert sorted(marker.marker_id for marker in estimate.markers) == [2, 5]


def test_a_frame_without_markers_lists_none() -> None:
    estimate = PoseEstimator(2, "DICT_4X4_50", None).estimate(
        CapturedFrame(np.full((240, 240, 3), 255, np.uint8), 1000, 1_000_000_000))
    assert estimate.markers == ()
