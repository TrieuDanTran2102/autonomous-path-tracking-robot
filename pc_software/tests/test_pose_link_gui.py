"""Dashboard -> PoseSender -> Pi (in-process), POSE LINK states, and no PI CAMERA left in the UI."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6 import QtWidgets

from autonomous_robot_pc.camera.calibration import FloorCalibration
from autonomous_robot_pc.communication.http_client import PiHttpClient
from autonomous_robot_pc.communication.pose_sender import PoseSender
from autonomous_robot_pc.gui import RobotApp
from test_local_camera import Factory, FakeCapture
from test_pose_simulator import TOKEN, InProcessPi
from test_pose_stream import marker_frame
from test_local_camera_gui import pump

SRC = Path(__file__).resolve().parents[1] / "src"


class MarkerCapture(FakeCapture):
    """A camera that always sees the vehicle marker."""

    def read(self):
        ok, _ = super().read()
        return ok, marker_frame().copy()


@pytest.fixture
def pi(monkeypatch, tmp_path):
    server = InProcessPi(monkeypatch, tmp_path / "pi")
    yield server
    server.close()


@pytest.fixture
def window(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    app = RobotApp(Path(__file__).resolve().parents[2] / "config")
    app.pose_log_dir = tmp_path / "runs"
    app.calibration_path = tmp_path / "calibration.npy"
    app.calibration = FloorCalibration.from_corners([(0, 0), (240, 0), (240, 240), (0, 240)], 2.4, 2.4)
    app.pose_estimator.calibration = app.calibration
    app.pose_estimator.marker_id = 0   # khung giả dùng marker 0, không phụ thuộc config thật
    yield app
    app.close()


def point_at(window, pi, *, token=TOKEN):
    window.pi_link.host_edit.setText("127.0.0.1")
    window.pi_link.token_edit.setText(token)
    window.pi_port = pi.port
    window.pose_transport = pi._transport


def read(pi):
    return PiHttpClient("127.0.0.1", pi.port, TOKEN, transport=pi._transport).read_pose().data


def link(window):
    return window.pose_link_state.text()


def open_camera(window, *captures):
    window.local_capture_factory = Factory(*captures)
    window.open_camera_button.click()


def test_pose_link_starts_off(window):
    assert link(window) == "POSE LINK: OFF"


def test_local_camera_pose_reaches_the_pi_as_usable_under_the_camera_session(window, pi):
    point_at(window, pi)
    open_camera(window, MarkerCapture())
    assert pump(window, lambda: link(window) == "POSE LINK: SENDING")
    session = window.local_worker.camera_session_id
    assert pump(window, lambda: read(pi)["usable"] is True)
    snapshot = read(pi)
    assert snapshot["state"] == "ACTIVE" and snapshot["camera_session_id"] == session
    assert snapshot["latest"]["status"] == "VALID"
    window.close_camera()


def test_closing_the_camera_ends_the_session_on_the_pi(window, pi):
    point_at(window, pi)
    open_camera(window, MarkerCapture())
    assert pump(window, lambda: link(window) == "POSE LINK: SENDING")
    window.close_camera()
    assert link(window) == "POSE LINK: OFF"
    assert pump(window, lambda: read(pi)["state"] == "ENDED")


def test_unplugging_sends_camera_offline_and_reopening_is_a_new_session(window, pi):
    point_at(window, pi)
    window.local_frame_timeout_s, window.local_reopen_interval_s = 0.15, 0.3
    open_camera(window, MarkerCapture(frames=30), MarkerCapture())
    assert pump(window, lambda: link(window) == "POSE LINK: SENDING")
    first = window.local_worker.camera_session_id
    epoch = read(pi)["camera_session_epoch"]
    assert pump(window, lambda: read(pi)["latest"]["status"] == "CAMERA_OFFLINE")
    assert read(pi)["usable"] is False and read(pi)["camera_session_id"] == first
    assert pump(window, lambda: read(pi)["camera_session_id"] not in (first, None), timeout=5)
    assert read(pi)["camera_session_epoch"] == epoch + 1
    assert pump(window, lambda: read(pi)["usable"] is True)
    window.close_camera()


def test_another_dashboard_takes_over_and_this_one_shows_superseded_without_reclaiming(window, pi):
    point_at(window, pi)
    open_camera(window, MarkerCapture())
    assert pump(window, lambda: link(window) == "POSE LINK: SENDING")
    session = window.local_worker.camera_session_id
    other = PoseSender(PiHttpClient("127.0.0.1", pi.port, TOKEN, transport=pi._transport), "other-dashboard")
    other.start()
    try:
        from autonomous_robot_pc.camera.pose_stream import PoseSample, PoseStatus
        other.submit(PoseSample(1, 1, None, PoseStatus.MARKER_MISSING, 0.0))
        assert other.drain()
        assert pump(window, lambda: link(window) == "POSE LINK: SUPERSEDED")
        assert "reopen" in window.pose_link_detail.text().lower()
        epoch = read(pi)["camera_session_epoch"]
        time.sleep(0.3)
        pump(window, lambda: False, timeout=0.3)
        assert read(pi)["camera_session_id"] == "other-dashboard"
        assert read(pi)["camera_session_epoch"] == epoch
        assert window.local_worker.camera_session_id == session        # no new session on its own
    finally:
        other.close()
        window.close_camera()


def test_wrong_token_shows_unauthorized_with_a_reason(window, pi):
    point_at(window, pi, token="wrong")
    open_camera(window, MarkerCapture())
    assert pump(window, lambda: link(window) == "POSE LINK: UNAUTHORIZED")
    assert "token" in window.pose_link_detail.text().lower()
    window.close_camera()


def test_unreachable_pi_shows_retrying(window, pi):
    point_at(window, pi)
    open_camera(window, MarkerCapture())
    assert pump(window, lambda: link(window) == "POSE LINK: SENDING")
    pi.network_up = False
    assert pump(window, lambda: link(window) == "POSE LINK: RETRYING")
    pi.network_up = True
    assert pump(window, lambda: link(window) == "POSE LINK: SENDING")
    window.close_camera()


def test_without_pi_address_and_token_the_camera_still_runs_and_the_link_says_not_configured(window):
    open_camera(window, MarkerCapture())
    assert pump(window, lambda: window.camera_phase == "live")
    assert pump(window, lambda: link(window) == "POSE LINK: NOT CONFIGURED")
    window.close_camera()


def test_demo_source_sends_to_the_simulated_pi(window):
    window.start_demo()
    assert pump(window, lambda: link(window) == "POSE LINK: SENDING")
    window.close_camera()
    assert link(window) == "POSE LINK: OFF"


def test_the_dashboard_has_no_pi_camera_entry_points_or_labels(window):
    for name in ("open_pi_camera", "_start_camera_worker", "_on_pi_camera_state",
                 "_poll_aruco", "_show_aruco_result", "_set_demo_camera_available"):
        assert not hasattr(window, name), name
    for name in ("open_pi_button", "aruco_strip", "demo_camera_up", "_pi_camera_connected"):
        assert not hasattr(window, name), name
    texts = []
    for widget in window.findChildren(QtWidgets.QWidget):
        if isinstance(widget, (QtWidgets.QLabel, QtWidgets.QAbstractButton, QtWidgets.QGroupBox)):
            texts.append(widget.text() if not isinstance(widget, QtWidgets.QGroupBox) else widget.title())
    joined = "\n".join(texts).lower()
    assert "pi camera" not in joined and "camera link" not in joined and "aruco" not in joined


def test_starting_the_dashboard_does_not_load_the_frozen_pi_camera_modules():
    code = (
        "import sys; import autonomous_robot_pc.gui, autonomous_robot_pc.main; "
        "bad = [m for m in ('autonomous_robot_pc.camera.pi_camera', 'autonomous_robot_pc.camera.pi_aruco', "
        "'autonomous_robot_pc.capture_main', 'autonomous_robot_pc.capture_window') if m in sys.modules]; "
        "print(bad); sys.exit(1 if bad else 0)"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                            env={**__import__("os").environ, "PYTHONPATH": str(SRC),
                                 "QT_QPA_PLATFORM": "offscreen"})
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_frozen_modules_are_still_in_the_source_tree():
    base = SRC / "autonomous_robot_pc"
    for name in ("camera/pi_camera.py", "camera/pi_aruco.py", "capture_main.py", "capture_window.py"):
        assert (base / name).is_file(), name
    assert hasattr(PiHttpClient, "read_camera_frame") and hasattr(PiHttpClient, "capture_image")


class DemoFrames(FakeCapture):
    """DemoCamera's synthetic arena as a camera: a marker moving along a known path."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        from autonomous_robot_pc.camera.demo_camera import DemoCamera

        self._demo, self._started = DemoCamera(0, "DICT_4X4_50"), time.monotonic()

    def read(self):
        ok, _ = super().read()
        return ok, self._demo.render_frame(time.monotonic() - self._started)


def test_end_to_end_without_hardware_demo_frames_to_the_pi_files_and_a_new_session_on_reopen(window, pi):
    import json

    window.calibration = window.pose_estimator.calibration = FloorCalibration.from_corners(
        [(0, 0), (959, 0), (959, 539), (0, 539)], 2.0, 1.5)
    point_at(window, pi)
    window.local_frame_timeout_s, window.local_reopen_interval_s = 0.15, 0.3
    open_camera(window, DemoFrames(frames=40), DemoFrames())
    assert pump(window, lambda: read(pi)["usable"] is True)
    first = window.local_worker.camera_session_id
    snapshot = read(pi)
    assert snapshot["camera_session_id"] == first and snapshot["state"] == "ACTIVE"
    assert snapshot["latest"]["pose"] is not None
    assert pump(window, lambda: read(pi)["camera_session_id"] not in (first, None), timeout=6)
    second = read(pi)["camera_session_id"]
    assert read(pi)["camera_session_epoch"] >= 2
    assert pump(window, lambda: read(pi)["usable"] is True)
    window.close_camera()
    assert pump(window, lambda: read(pi)["state"] == "ENDED")
    pi.store.flush()
    for session in (first, second):
        lines = (pi.data_root / "pose_sessions" / session / "pose.jsonl").read_text(
            encoding="utf-8").splitlines()
        assert lines and json.loads(lines[0])["seq"] == 1            # mỗi phiên đếm lại từ 1
