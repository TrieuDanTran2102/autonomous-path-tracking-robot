import math

import cv2
import numpy as np
import pytest

from autonomous_robot_pc.camera.aruco_localizer import MarkerOffset, find_vehicle_marker
from autonomous_robot_pc.camera.calibration import (
    CalibrationCheckPoint,
    FloorCalibration,
    evaluate_calibration,
    save_calibration_report,
)
from autonomous_robot_pc.models import Pose


def test_floor_calibration_round_trip() -> None:
    calibration = FloorCalibration.from_corners(
        [(10, 20), (210, 20), (210, 120), (10, 120)], 2.0, 1.0
    )
    assert calibration.pixel_to_world(10, 120) == pytest.approx((0.0, 0.0))
    assert calibration.pixel_to_world(210, 20) == pytest.approx((2.0, 1.0))
    assert calibration.world_to_pixel(1.0, 0.5) == pytest.approx((110.0, 70.0))


def test_marker_detection_and_world_pose() -> None:
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    marker = cv2.aruco.generateImageMarker(dictionary, 0, 160)
    frame = np.full((240, 240, 3), 255, dtype=np.uint8)
    frame[40:200, 40:200] = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
    observation = find_vehicle_marker(frame, 0, "DICT_4X4_50")
    assert observation is not None
    assert observation.center_px == pytest.approx((119.5, 119.5), abs=1)
    calibration = FloorCalibration.from_corners(
        [(0, 0), (240, 0), (240, 240), (0, 240)], 2.4, 2.4
    )
    pose = observation.world_pose(calibration, timestamp_ms=1234)
    assert (pose.x_m, pose.y_m) == pytest.approx((1.195, 1.205), abs=0.02)
    assert pose.heading_rad == pytest.approx(np.pi / 2, abs=0.05)
    assert pose.timestamp_ms == 1234


@pytest.mark.parametrize(
    ("heading", "expected_x", "expected_y"),
    [(0.0, 1.2, 2.05), (math.pi / 2, 0.95, 2.2)],
)
def test_marker_offset_rotates_with_vehicle(
    heading: float, expected_x: float, expected_y: float
) -> None:
    marker_pose = Pose(1.0, 2.0, heading, 1234)
    centre = MarkerOffset(forward_m=0.2, left_m=0.05).apply(marker_pose)
    assert (centre.x_m, centre.y_m) == pytest.approx((expected_x, expected_y))
    assert centre.heading_rad == heading and centre.timestamp_ms == 1234


def test_homography_report_uses_independent_grid_and_exports_each_error(tmp_path) -> None:
    calibration = FloorCalibration.from_corners(
        [(10, 20), (210, 30), (220, 130), (0, 120)], 2.0, 1.0
    )
    points = []
    for row in range(3):
        for column in range(3):
            world_x, world_y = column * 0.8 + 0.2, row * 0.3 + 0.2
            pixel_x, pixel_y = calibration.world_to_pixel(world_x, world_y)
            if (row, column) == (1, 1):
                world_x += 0.03
            points.append(CalibrationCheckPoint(pixel_x, pixel_y, world_x, world_y))
    report = evaluate_calibration(calibration, points)
    assert report.count == 9
    assert report.rmse_m == pytest.approx(0.01, abs=1e-6)
    assert report.max_error_m == pytest.approx(0.03, abs=1e-6)
    assert report.mean_error_m == pytest.approx(0.03 / 9, abs=1e-6)
    output = tmp_path / "calibration_check.csv"
    save_calibration_report(output, report)
    lines = output.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10
    assert "estimated_x_m" in lines[0] and "error_m" in lines[0]
