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


# -- dải marker không đổi kích thước theo số marker (khung xem camera không bị giật) -----------

from types import SimpleNamespace  # noqa: E402

from autonomous_robot_pc.gui import MarkerChipRow  # noqa: E402


def markers_with_ids(ids):
    return [SimpleNamespace(marker_id=i) for i in ids]


def strip_size(window, ids, vehicle_id=2):
    window._marker_key = None
    window._show_markers(markers_with_ids(ids), vehicle_id)
    strip = window.marker_strip
    return (strip.sizeHint().width(), strip.sizeHint().height(),
            strip.minimumSizeHint().width(), strip.minimumSizeHint().height())


def test_the_strip_size_does_not_depend_on_how_many_markers_are_in_view(window):
    empty = strip_size(window, [])
    assert strip_size(window, [2]) == empty
    assert strip_size(window, range(8)) == empty
    assert strip_size(window, range(50)) == empty


def test_a_long_detail_text_does_not_make_the_strip_taller(window):
    short = window.marker_detail.sizeHint().height()
    window.marker_detail.setText("Vehicle marker 2 not in view; 48 other marker(s) in amber. " * 5)
    assert window.marker_detail.sizeHint().height() == short
    assert window.marker_detail.text().startswith("Vehicle marker 2")     # chữ đầy đủ vẫn đọc được


def test_chips_keep_full_size_when_there_is_room(window):
    row = window.marker_chip_row
    row.resize(600, MarkerChipRow.HEIGHT)
    window._marker_key = None
    window._show_markers(markers_with_ids([0, 1, 3, 4, 5, 6]), 0)
    widths = {chip.width() for chip in row.chips}
    assert widths == {MarkerChipRow.FULL_WIDTH}
    assert all(not chip.isHidden() for chip in row.chips) and row._overflow.isHidden()


def test_chips_shrink_to_fit_the_row_before_anything_is_hidden(window):
    row = window.marker_chip_row
    row.resize(400, MarkerChipRow.HEIGHT)
    window._marker_key = None
    window._show_markers(markers_with_ids(range(12)), 2)
    chips = sorted(row.chips, key=lambda chip: chip.x())
    assert all(not chip.isHidden() for chip in chips) and row._overflow.isHidden()
    assert MarkerChipRow.MIN_WIDTH <= chips[0].width() < MarkerChipRow.FULL_WIDTH
    assert chips[0].x() >= 0 and chips[-1].geometry().right() < row.width()
    assert all(a.geometry().right() < b.x() for a, b in zip(chips, chips[1:]))      # không chồng nhau


def test_too_many_markers_collapse_into_a_plus_n_chip_and_keep_the_vehicle(window):
    row = window.marker_chip_row
    row.resize(400, MarkerChipRow.HEIGHT)
    window._marker_key = None
    window._show_markers(markers_with_ids(range(50)), 49)      # marker xe có id lớn nhất
    shown = [chip for chip in row.chips if not chip.isHidden()]
    assert 0 < len(shown) < 50 and not row._overflow.isHidden()
    assert row._overflow.text() == f"+{50 - len(shown)}"
    assert "49" not in row._overflow.toolTip()                  # marker xe không nằm trong phần bị gộp
    assert any(chip.property("vehicle") and chip.text() == "49" for chip in shown)
    assert len(row.chips) == 50                                 # danh sách vẫn đủ mọi marker
    boxes = sorted([chip.geometry() for chip in shown] + [row._overflow.geometry()],
                   key=lambda box: box.x())
    assert boxes[0].x() >= 0 and boxes[-1].right() < row.width()
    assert all(a.right() < b.x() for a, b in zip(boxes, boxes[1:]))


def test_a_very_narrow_row_still_shows_the_count(window):
    row = window.marker_chip_row
    row.resize(20, MarkerChipRow.HEIGHT)
    window._marker_key = None
    window._show_markers(markers_with_ids(range(5)), 2)
    assert all(chip.isHidden() for chip in row.chips)
    assert row._overflow.text() == "+5"


def test_resizing_the_row_re_fits_the_same_chips_without_rebuilding_them(window):
    window.show()                       # widget chưa hiện thì Qt chưa gửi sự kiện đổi cỡ
    window.marker_strip.show()
    row = window.marker_chip_row
    row.setFixedWidth(600)
    window._marker_key = None
    window._show_markers(markers_with_ids(range(12)), 2)
    before = list(row.chips)
    wide = row.chips[0].width()
    row.setFixedWidth(380)
    assert list(row.chips) == before and all(a is b for a, b in zip(row.chips, before))
    assert row.chips[0].width() < wide
