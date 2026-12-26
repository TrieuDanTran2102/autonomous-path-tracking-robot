"""Dashboard với nguồn LOCAL CAMERA, dùng capture giả (không cần camera USB)."""

import time
from pathlib import Path

import pytest
from PySide6 import QtWidgets

from autonomous_robot_pc.camera.pose_stream import PoseStatus
from autonomous_robot_pc.gui import RobotApp
from test_local_camera import Factory, FakeCapture, wait_for


@pytest.fixture
def app_window(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    window.pose_log_dir = tmp_path
    window.calibration_path = tmp_path / "calibration.npy"   # không ghi vào config thật
    yield window
    window.close()


def pump(window, condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        window._poll_camera()
        if condition():
            return True
        time.sleep(0.01)
    window._poll_camera()
    return condition()


def open_local(window, *captures, **config):
    factory = Factory(*captures)
    window.local_capture_factory = factory
    for key, value in config.items():
        setattr(window, key, value)
    window.open_local_camera()
    return factory


def test_local_camera_goes_live_shows_frames_and_closes_cleanly(app_window):
    window = app_window
    factory = open_local(window, FakeCapture())
    assert window.camera_source == "LOCAL CAMERA"
    assert pump(window, lambda: window.camera_phase == "live")
    assert window.camera_state.text() == "LOCAL CAMERA LIVE"
    assert factory.devices == [window.local_device]
    assert pump(window, lambda: window.pose_stream.latest() is not None)
    assert window.pose_stream.latest().status is not PoseStatus.VALID   # khung xám, không có marker
    assert pump(window, lambda: window.camera_view._source is not None)  # đã hiển thị khung

    worker, processor = window.local_worker, window.local_processor
    window.close_camera()
    assert window.camera_phase == "offline" and window.camera_source is None
    assert window.local_worker is None and window.local_processor is None
    assert wait_for(lambda: not worker.is_alive() and not processor.is_alive())
    assert window.camera_state.text() == "CAMERA OFFLINE"
    assert window.camera_view._source is None                   # khung cuối đã bị xóa


def test_estimation_runs_off_the_gui_thread(app_window, monkeypatch):
    import threading

    window = app_window
    threads = set()
    original = window.pose_estimator.estimate

    def spy(captured):
        threads.add(threading.get_ident())
        return original(captured)

    monkeypatch.setattr(window.pose_estimator, "estimate", spy)
    open_local(window, FakeCapture())
    assert pump(window, lambda: len(threads) > 0)
    assert threading.get_ident() not in threads
    window.close_camera()


def test_losing_the_camera_shows_the_reason_and_reopening_resumes(app_window):
    window = app_window
    first = FakeCapture(frames=5)                    # rồi im lặng
    second = FakeCapture()
    open_local(window, first, second, local_frame_timeout_s=0.15, local_reopen_interval_s=0.2)
    assert pump(window, lambda: window.camera_phase == "live")
    first_session = window.local_worker.camera_session_id
    assert pump(window, lambda: window.camera_state.text() == "LOCAL CAMERA LOST")
    assert "no frame" in window.status_label.text()
    assert "no frame" in window.pose_label.text()
    assert window.camera_phase == "reconnecting"
    assert pump(window, lambda: window.camera_state.text() == "LOCAL CAMERA LIVE")
    assert window.local_worker.camera_session_id != first_session
    window.close_camera()


def test_new_session_resets_the_estimator_tracking(app_window, monkeypatch):
    window = app_window
    starts = []
    original = window.pose_estimator.start_tracking
    monkeypatch.setattr(
        window.pose_estimator, "start_tracking", lambda ns: (starts.append(ns), original(ns))
    )
    open_local(window, FakeCapture(frames=5), FakeCapture(),
               local_frame_timeout_s=0.15, local_reopen_interval_s=0.2)
    assert pump(window, lambda: len(starts) >= 2, timeout=5.0)
    window.close_camera()


def test_closing_while_the_camera_is_reopening_does_not_hang(app_window):
    window = app_window
    open_local(window, FakeCapture(frames=3), FakeCapture(opens=False),
               local_frame_timeout_s=0.1, local_reopen_interval_s=30.0)
    assert pump(window, lambda: window.camera_state.text() == "LOCAL CAMERA LOST")
    worker = window.local_worker
    started = time.monotonic()
    window.close_camera()
    assert time.monotonic() - started < 1.0
    assert wait_for(lambda: not worker.is_alive(), timeout=2.0)
    assert window.camera_phase == "offline"


def test_pose_log_is_written_for_a_local_camera_run(app_window, tmp_path):
    window = app_window
    open_local(window, FakeCapture())
    assert pump(window, lambda: window.pose_logger is not None)
    assert window.pose_logger.path.name.startswith("pose_real_")
    assert pump(window, lambda: window.pose_stream.latest() is not None)
    window.close_camera()
    assert "RUN LOG" in window.pose_log_label.text()


def test_demo_cannot_start_while_a_local_camera_is_open(app_window):
    window = app_window
    open_local(window, FakeCapture())
    window.start_demo()
    assert window.camera_source == "LOCAL CAMERA" and not window.demo_mode
    window.close_camera()


def test_demo_still_works_after_a_local_camera_run(app_window):
    window = app_window
    open_local(window, FakeCapture())
    assert pump(window, lambda: window.camera_phase == "live")
    window.close_camera()
    window.start_demo()
    window._poll_camera()
    assert window.demo_mode and window.camera_phase == "live"
    window.close_camera()


def test_calibration_while_local_camera_runs_goes_through_the_processor(app_window):
    window = app_window
    open_local(window, FakeCapture())
    assert pump(window, lambda: window.camera_phase == "live")
    window.begin_calibration()
    assert window.calibrating
    for x, y in ((2, 2), (30, 2), (30, 22), (2, 22)):
        window._on_preview_click(x, y)
    assert window.calibration is not None
    assert window.pose_estimator.calibration is window.calibration
    window.close_camera()

def test_camera_button_is_plain_open_camera_without_a_device_box_or_pi_link(app_window):
    window = app_window
    assert window.open_camera_button.text() == "Open CAMERA"
    assert not window._pi_connected and window.open_camera_button.isEnabled()
    assert not hasattr(window, "open_pi_button") and not hasattr(window, "local_device_spin")
    assert window.local_device == 1                        # mặc định theo config/camera.yaml
    factory = Factory(FakeCapture())
    window.local_capture_factory = factory
    window.open_camera_button.click()
    assert window.camera_source == "LOCAL CAMERA" and factory.devices == [1]
    assert not window.open_camera_button.isEnabled()      # đang mở thì không mở lần hai
    window.close_camera()
    assert pump(window, window.open_camera_button.isEnabled)   # bật lại khi luồng cũ đã thoát
