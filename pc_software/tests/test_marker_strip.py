"""Every marker in view is outlined and listed; only the vehicle marker gives the pose."""

from __future__ import annotations

import numpy as np
import pytest

from autonomous_robot_pc.camera.frame import CapturedFrame
from test_local_camera import Factory, FakeCapture
from test_local_camera_gui import pump
from test_pose_link_gui import window  # noqa: F401 - the same offscreen dashboard fixture
from test_pose_stream import two_marker_frame

AMBER_BGR = (0, 190, 255)
GREEN_BGR = (0, 220, 70)


class TwoMarkers(FakeCapture):
    def read(self):
        ok, _ = super().read()
        return ok, two_marker_frame().copy()


def chips(window):
    return [chip.text() for chip in window.marker_chips]


def pixel_on_top_edge(frame, corners):
    (x1, y1), (x2, y2) = corners[0], corners[1]
    return tuple(int(v) for v in frame[round((y1 + y2) / 2), round((x1 + x2) / 2)])


def test_strip_is_hidden_until_a_camera_is_open(window):
    assert window.marker_strip.isHidden()
    window.local_capture_factory = Factory(TwoMarkers())
    window.pose_estimator.marker_id = 2
    window.open_camera_button.click()
    assert not window.marker_strip.isHidden()
    window.close_camera()
    assert window.marker_strip.isHidden() and chips(window) == []


def test_all_markers_in_view_are_listed_and_the_vehicle_one_is_marked(window):
    window.pose_estimator.marker_id = 2
    window.local_capture_factory = Factory(TwoMarkers())
    window.open_camera_button.click()
    assert pump(window, lambda: chips(window) == ["02", "05"])
    vehicle = {chip.text(): chip.property("vehicle") for chip in window.marker_chips}
    assert vehicle == {"02": True, "05": False}
    assert "2" in window.marker_detail.text() and "in view" in window.marker_detail.text()
    window.close_camera()


def test_the_vehicle_marker_missing_is_said_even_when_others_are_in_view(window):
    window.pose_estimator.marker_id = 0
    window.local_capture_factory = Factory(TwoMarkers())
    window.open_camera_button.click()
    assert pump(window, lambda: chips(window) == ["02", "05"])
    assert "not in view" in window.marker_detail.text()
    assert not any(chip.property("vehicle") for chip in window.marker_chips)
    window.close_camera()


def test_the_list_empties_when_no_marker_is_in_view(window):
    window.pose_estimator.marker_id = 2
    window.local_capture_factory = Factory(FakeCapture())          # plain gray frames
    window.open_camera_button.click()
    assert pump(window, lambda: window.camera_phase == "live")
    pump(window, lambda: False, timeout=0.3)
    assert chips(window) == [] and "no marker" in window.marker_detail.text().lower()
    window.close_camera()


def test_chips_are_not_rebuilt_while_the_markers_stay_the_same(window):
    window.pose_estimator.marker_id = 2
    window.local_capture_factory = Factory(TwoMarkers())
    window.open_camera_button.click()
    assert pump(window, lambda: chips(window) == ["02", "05"])
    before = list(window.marker_chips)
    pump(window, lambda: False, timeout=0.4)
    assert list(window.marker_chips) == before
    assert all(a is b for a, b in zip(window.marker_chips, before))
    window.close_camera()


def test_every_marker_is_outlined_the_vehicle_green_and_the_others_amber(window):
    window.pose_estimator.marker_id = 2
    captured = CapturedFrame(two_marker_frame(), 1000, 1_000_000_000)
    estimate = window.pose_estimator.estimate(captured)
    window._show_estimate(captured, estimate, record=False)
    by_id = {marker.marker_id: marker for marker in estimate.markers}
    assert pixel_on_top_edge(captured.image, by_id[5].corners) == AMBER_BGR
    assert pixel_on_top_edge(captured.image, by_id[2].corners) == GREEN_BGR


def test_a_lost_camera_does_not_leave_old_markers_on_screen(window):
    window.pose_estimator.marker_id = 2
    window.local_frame_timeout_s, window.local_reopen_interval_s = 0.15, 5.0
    window.local_capture_factory = Factory(TwoMarkers(frames=20), FakeCapture())
    window.open_camera_button.click()
    assert pump(window, lambda: chips(window) == ["02", "05"])
    assert pump(window, lambda: window.camera_state.text() == "LOCAL CAMERA LOST")
    assert chips(window) == [] and "no marker" in window.marker_detail.text().lower()
    window.close_camera()
