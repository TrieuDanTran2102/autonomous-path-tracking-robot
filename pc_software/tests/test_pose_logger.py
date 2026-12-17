import csv
import time
from pathlib import Path

import numpy as np
from PySide6 import QtWidgets

from autonomous_robot_pc.camera.frame import CapturedFrame
from autonomous_robot_pc.camera.pose_stream import PoseSample, PoseStatus
from autonomous_robot_pc.gui import RobotApp
from autonomous_robot_pc.models import Pose
from autonomous_robot_pc.monitoring.logger import PoseCsvLogger, summarize_pose_csv


def test_pose_csv_contains_invalid_frames_and_summary_excludes_timer_events(tmp_path) -> None:
    logger = PoseCsvLogger.start(tmp_path, demo=False)
    samples = [
        (PoseSample(1000, 1_000_000_000, Pose(1.0, 2.0, 0.1, 1000), PoseStatus.VALID, 0.9), True),
        (PoseSample(2000, 2_000_000_000, None, PoseStatus.MARKER_MISSING, 0.0), True),
        (PoseSample(2500, 2_500_000_000, None, PoseStatus.POSE_LOST, 0.0), False),
        (PoseSample(3000, 3_000_000_000, None, PoseStatus.OUTLIER_REJECTED, 0.8), True),
        (PoseSample(4000, 4_000_000_000, Pose(1.1, 2.1, 0.2, 4000), PoseStatus.VALID, 0.8), True),
    ]
    for sample, has_frame in samples:
        logger.write(sample, has_frame=has_frame)
    logger.close()

    with logger.path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["status"] for row in rows] == [sample.status.value for sample, _ in samples]
    assert [row["has_frame"] for row in rows] == ["1", "1", "0", "1", "1"]
    assert rows[1]["x_m"] == rows[1]["y_m"] == rows[1]["heading_rad"] == ""
    assert rows[2]["valid"] == "0"

    summary = summarize_pose_csv(logger.path)
    assert summary.frame_count == 4
    assert summary.valid_count == 2
    assert summary.valid_ratio == 0.5
    assert summary.duration_s == 3.0
    assert summary.frame_hz == 1.0
    assert summary.valid_hz == 0.5


def test_pi_camera_does_not_log_observations_as_robot_pose(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    window.pose_log_dir = tmp_path

    class FakeCamera:
        def __init__(self):
            self.events = [("opened", None)]

        def take_events(self):
            events, self.events = self.events, []
            return events

        def take_frame(self):
            return None

        def stop(self):
            pass

        def is_alive(self):
            return False

    try:
        window.camera_worker = FakeCamera()
        window.camera_source = "PI CAMERA"
        window.camera_phase = "opening"
        window._poll_camera()
        assert window.pose_logger is None

        now_ns = time.monotonic_ns()
        frame = CapturedFrame(
            np.zeros((540, 960, 3), dtype=np.uint8),
            1000,
            now_ns,
        )
        window._update_frame(frame)
        assert window.pose_stream.latest() is None
        window._on_pi_camera_state(False)
        assert window.pose_stream.latest() is None
        assert "Chưa có Pose xe" in window.pose_label.text()
        window.close_camera()
        assert list(tmp_path.glob("pose_real_*.csv")) == []
    finally:
        window.close()
        app.processEvents()
