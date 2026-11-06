from pathlib import Path

from PySide6 import QtWidgets

from autonomous_robot_pc.camera.calibration import FloorCalibration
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
