import math

import pytest

from autonomous_robot_pc.camera.pose_filter import (
    PoseFilter,
    PoseFilterConfig,
    angle_delta,
)
from autonomous_robot_pc.models import Pose


def test_smooths_position_and_crosses_heading_wrap_by_shortest_turn() -> None:
    config = PoseFilterConfig(
        position_alpha=0.5, heading_alpha=0.5,
        max_translation_speed_mps=2.0, max_turn_speed_radps=2.0,
    )
    tracker = PoseFilter(config)
    first = tracker.update(Pose(0.0, 0.0, math.radians(179), 1000), 1_000_000_000)
    second = tracker.update(Pose(0.1, 0.0, math.radians(-179), 1100), 1_100_000_000)
    assert first is not None and second is not None
    assert second.x_m == pytest.approx(0.05)
    assert abs(angle_delta(second.heading_rad, first.heading_rad)) == pytest.approx(
        math.radians(1), abs=1e-6
    )
    assert abs(second.heading_rad) == pytest.approx(math.pi, abs=1e-6)
    assert second.timestamp_ms == 1100


def test_rejects_position_and_heading_jumps_without_advancing_filter() -> None:
    tracker = PoseFilter(PoseFilterConfig(position_alpha=0.5, heading_alpha=0.5))
    assert tracker.update(Pose(0, 0, 0, 1000), 1_000_000_000) is not None
    assert tracker.update(Pose(1.0, 0, 0, 1100), 1_100_000_000) is None
    assert tracker.update(Pose(0, 0, math.radians(120), 1100), 1_100_000_000) is None
    accepted = tracker.update(Pose(0.02, 0, 0.02, 1200), 1_200_000_000)
    assert accepted is not None
    assert accepted.x_m == pytest.approx(0.01)
    assert accepted.heading_rad == pytest.approx(0.01)


def test_filter_rejects_nonmonotonic_capture_time() -> None:
    tracker = PoseFilter()
    tracker.update(Pose(0, 0, 0, 1000), 1_000_000_000)
    assert tracker.update(Pose(0.01, 0, 0, 1001), 1_000_000_000) is None
