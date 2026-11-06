import csv
import time
from pathlib import Path

from PySide6 import QtWidgets

from autonomous_robot_pc.camera.calibration import FloorCalibration
from autonomous_robot_pc.camera.camera_stream import CapturedFrame
from autonomous_robot_pc.camera.demo_camera import DemoCamera
from autonomous_robot_pc.camera.pose_stream import PoseEstimator, PoseStatus
from autonomous_robot_pc.gui import RobotApp
from autonomous_robot_pc.main import build_parser


def test_demo_uses_real_detection_filter_and_loss_pipeline() -> None:
    demo = DemoCamera(0, "DICT_4X4_50")
    calibration = FloorCalibration.from_corners(
        [(0, 0), (959, 0), (959, 539), (0, 539)], 2.0, 1.5
    )
    estimator = PoseEstimator(0, "DICT_4X4_50", calibration)

    def sample(elapsed_s: float, *, hidden: bool = False, jump: bool = False):
        return estimator.estimate(
            CapturedFrame(
                demo.render_frame(elapsed_s, hidden=hidden, jump=jump),
                1000 + round(elapsed_s * 1000),
                1_000_000_000 + round(elapsed_s * 1_000_000_000),
            )
        ).sample

    assert sample(0).status is PoseStatus.VALID
    assert sample(0.04, jump=True).status is PoseStatus.OUTLIER_REJECTED
    assert sample(0.08).status is PoseStatus.VALID
    assert sample(0.12, hidden=True).status is PoseStatus.MARKER_MISSING
    assert sample(0.42, hidden=True).status is PoseStatus.POSE_LOST


def test_demo_button_runs_without_usb_and_restores_real_calibration(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    window.pose_log_dir = tmp_path
    original_calibration = window.calibration
    try:
        window.start_demo()
        window._poll_camera()
        assert window.demo_mode
        assert window.camera_phase == "live"
        log_path = window.pose_logger.path
        assert log_path.name.startswith("pose_demo_")
        assert window.pose_stream.latest().status is PoseStatus.VALID
        assert window.camera_state.text() == "DEMO LIVE"
        now_ns = time.monotonic_ns()
        window._update_frame(
            CapturedFrame(
                window.demo_source.render_frame(0.04, jump=True),
                1234,
                now_ns + 40_000_000,
            )
        )
        assert window.pose_stream.latest().status is PoseStatus.OUTLIER_REJECTED
        window._update_frame(
            CapturedFrame(window.demo_source.render_frame(0.08), 1274, now_ns + 80_000_000)
        )
        assert window.pose_stream.latest().status is PoseStatus.VALID
        assert "OUTLIER_REJECTED" in window.pose_event_label.text()
        window.hide_marker_checkbox.setChecked(True)
        assert window.demo_source.hidden
        window.close_camera()
        with log_path.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        assert [row["status"] for row in rows] == [
            "VALID", "OUTLIER_REJECTED", "VALID", "CAMERA_OFFLINE"
        ]
        assert [row["has_frame"] for row in rows] == ["1", "1", "1", "0"]
        assert "2/3 valid" in window.pose_log_label.text()
        assert window.calibration is original_calibration
        assert window.pose_estimator.calibration is original_calibration
        assert window.demo_source is None
    finally:
        window.close()
        app.processEvents()


def test_demo_cli_flag_is_available() -> None:
    args = build_parser().parse_args(["--config", "../config", "--demo"])
    assert args.demo
