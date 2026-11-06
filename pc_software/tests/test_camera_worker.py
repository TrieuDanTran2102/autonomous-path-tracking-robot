import threading
import time
from pathlib import Path

from PySide6 import QtWidgets

from autonomous_robot_pc.camera.camera_stream import CameraStream
from autonomous_robot_pc.camera.pose_stream import PoseStatus
from autonomous_robot_pc.gui import RobotApp


def test_unresponsive_camera_does_not_block_gui(monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    gate = threading.Event()

    def blocked_start(self) -> None:
        gate.wait(timeout=2.0)
        raise RuntimeError("Camera unavailable")

    monkeypatch.setattr(CameraStream, "start", blocked_start)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    try:
        started = time.monotonic()
        window.open_camera()
        assert time.monotonic() - started < 0.2
        assert window.camera_phase == "opening"
        window.camera_opened_at -= window.CAMERA_OPEN_TIMEOUT_S + 1
        window._poll_camera()
        assert window.camera_phase == "offline"
        assert "did not respond" in window.status_label.text()
        assert window.pose_stream.latest().status is PoseStatus.CAMERA_OFFLINE
    finally:
        gate.set()
        window.close()
        app.processEvents()


def test_missing_camera_reports_error_without_freezing(monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")

    def unavailable(self) -> None:
        raise RuntimeError("Cannot open camera 0")

    monkeypatch.setattr(CameraStream, "start", unavailable)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    try:
        window.open_camera()
        deadline = time.monotonic() + 1.0
        while window.camera_phase != "offline" and time.monotonic() < deadline:
            window._poll_camera()
            app.processEvents()
            time.sleep(0.01)
        assert window.camera_phase == "offline"
        assert "Cannot open camera 0" in window.status_label.text()
        assert window.pose_stream.latest().status is PoseStatus.CAMERA_OFFLINE
    finally:
        window.close()
        app.processEvents()


def test_gui_publishes_pose_lost_when_frames_pause(monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")

    class IdleWorker:
        def take_events(self):
            return []

        def take_frame(self):
            return None

        def stop(self):
            pass

        def is_alive(self):
            return False

    try:
        window.camera_worker = IdleWorker()
        window.camera_phase = "live"
        window.camera_last_frame_at = time.monotonic()
        window.pose_estimator.start_tracking(time.monotonic_ns() - 400_000_000)
        window._poll_camera()
        assert window.pose_stream.latest().status is PoseStatus.POSE_LOST
        assert "POSE LOST" in window.pose_label.text()
    finally:
        window.close()
        app.processEvents()
