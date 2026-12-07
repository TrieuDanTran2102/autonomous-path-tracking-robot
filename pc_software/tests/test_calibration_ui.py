from pathlib import Path

import numpy as np
import pytest
from PySide6 import QtWidgets

from autonomous_robot_pc.camera.calibration import FloorCalibration
from autonomous_robot_pc.camera.camera_stream import CameraWorker
from autonomous_robot_pc.gui import RobotApp


def test_grid_check_click_records_known_point_without_adding_waypoint(monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    try:
        window.calibration = FloorCalibration.from_corners(
            [(0, 0), (240, 0), (240, 240), (0, 240)], 2.4, 2.4
        )
        window.pose_estimator.calibration = window.calibration
        window.camera_phase = "live"
        window.check_world_x.setValue(1.2)
        window.check_world_y.setValue(1.2)
        window.begin_calibration_check()
        window.check_world_x.setValue(1.8)
        window._on_preview_click(120, 120)
        assert len(window.check_points) == 1
        assert window.check_points[0].world_x_m == 1.2
        assert "RMSE 0.0 cm" in window.check_report_label.text()
        assert window.path_list.count() == 0
        window.clear_calibration_checks()
        assert window.check_points == []
    finally:
        window.close()
        app.processEvents()


@pytest.fixture
def dashboard(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    window.frame_timer.stop()
    yield window
    window.close()
    app.processEvents()


def test_motor_link_state_keeps_commands_locked(dashboard):
    assert dashboard.motor_state.text() == "MOTOR LINK: UNAVAILABLE"
    assert set(dashboard.robot_command_buttons) == {"ARM", "START", "STOP"}
    for connected, state, color in (
        (True, "CONNECTED", "#2ecc71"),
        (False, "DISCONNECTED", "#e5484d"),
        (None, "UNAVAILABLE", "#f5c518"),
    ):
        dashboard._on_motor_link_state(connected)
        assert dashboard.motor_state.text() == f"MOTOR LINK: {state}"
        assert color in dashboard.motor_state.styleSheet()
        assert all(not button.isEnabled() for button in dashboard.robot_command_buttons.values())


@pytest.mark.parametrize(("start", "source"), [("open_camera", "USB"), ("start_demo", "DEMO")])
def test_pi_camera_state_leaves_local_source_intact(dashboard, monkeypatch, start, source):
    monkeypatch.setattr(CameraWorker, "start", lambda worker: None)
    getattr(dashboard, start)()
    assert dashboard.camera_source == source
    header = dashboard.camera_state.text()
    style = dashboard.camera_state.styleSheet()
    phase = dashboard.camera_phase
    worker = dashboard.camera_worker
    dashboard.camera_view.set_frame(np.zeros((16, 16, 3), dtype=np.uint8))
    preview = dashboard.camera_view.pixmap().cacheKey()
    for connected in (True, False):
        dashboard._on_pi_camera_state(connected)
        assert dashboard.camera_state.text() == header
        assert dashboard.camera_state.styleSheet() == style
        assert dashboard.camera_phase == phase
        assert dashboard.camera_worker is worker
        assert dashboard.camera_view.pixmap().cacheKey() == preview


def test_pi_camera_loss_clears_preview_only_for_selected_pi_source(dashboard, monkeypatch):
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *_args: None)
    dashboard._on_pi_link_state("ok", "CONNECTED")
    dashboard.camera_source = "PI CAMERA"
    dashboard.camera_phase = "live"
    dashboard.camera_view.set_frame(np.zeros((16, 16, 3), dtype=np.uint8))
    dashboard._on_pi_camera_state(True)
    assert dashboard.camera_state.text() == "PI CAMERA CONNECTED"
    assert not dashboard.camera_view.pixmap().isNull()
    dashboard._on_pi_camera_state(False)
    assert dashboard.camera_state.text() == "PI CAMERA OFFLINE"
    assert dashboard.camera_phase == "reconnecting"
    assert dashboard.camera_view.pixmap().isNull()
    assert dashboard.camera_view.text().startswith("CAMERA OFFLINE")
    dashboard.begin_calibration()
    assert not dashboard.calibrating
