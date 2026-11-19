import cv2
import numpy as np

from robot_pi.vision import PoseEstimator, PoseStatus, create_homography, pixel_to_world


OPTIONS = {
    "position_alpha": 0.35, "heading_alpha": 0.35,
    "max_translation_speed_mps": 1.0, "max_turn_speed_radps": 4.0,
    "max_position_jump_m": 0.25, "max_heading_jump_rad": 1.57,
    "lost_timeout_ms": 300,
}


def test_floor_projection_and_marker_loss() -> None:
    matrix = create_homography([(0, 0), (399, 0), (399, 399), (0, 399)], 1, 1)
    assert np.allclose(pixel_to_world(matrix, (0, 399)), (0, 0))
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    marker = cv2.aruco.generateImageMarker(dictionary, 0, 100)
    frame = np.full((400, 400), 255, dtype=np.uint8)
    frame[150:250, 150:250] = marker
    estimator = PoseEstimator(marker_id=0, dictionary="DICT_4X4_50",
                              homography=matrix, offset_forward_m=0, offset_left_m=0,
                              filter_options=OPTIONS)
    first = estimator.estimate(frame, 1000, 1_000_000_000)
    assert first.status is PoseStatus.VALID
    assert first.pose is not None
    assert abs(first.pose.x_m - 0.5) < 0.02
    assert abs(first.pose.y_m - 0.5) < 0.02
    assert abs(first.pose.heading_rad - np.pi / 2) < 0.05
    blank = np.full_like(frame, 255)
    assert estimator.estimate(blank, 1100, 1_100_000_000).status is PoseStatus.MARKER_MISSING
    assert estimator.estimate(blank, 1400, 1_400_000_000).status is PoseStatus.POSE_LOST


def test_outlier_does_not_replace_last_valid_pose() -> None:
    matrix = create_homography([(0, 0), (399, 0), (399, 399), (0, 399)], 1, 1)
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    marker = cv2.aruco.generateImageMarker(dictionary, 0, 100)
    frame = np.full((400, 400), 255, dtype=np.uint8)
    frame[150:250, 150:250] = marker
    moved = np.full_like(frame, 255)
    moved[50:150, 50:150] = marker
    estimator = PoseEstimator(marker_id=0, dictionary="DICT_4X4_50",
                              homography=matrix, offset_forward_m=0, offset_left_m=0,
                              filter_options=OPTIONS)
    first = estimator.estimate(frame, 1000, 1_000_000_000)
    second = estimator.estimate(moved, 1010, 1_010_000_000)
    assert first.status is PoseStatus.VALID
    assert second.status is PoseStatus.OUTLIER_REJECTED
    assert estimator.last_valid == first.pose
