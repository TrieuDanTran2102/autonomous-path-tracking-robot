"""PiService owns the pose intake and hands it to the HTTP server."""

import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import robot_pi.app.pi_service as pi_service
from robot_pi.app.shutdown import ShutdownReport
from robot_pi.pose.pose_intake import PoseIntake


class FakeServer:
    instances = []

    def __init__(self, *_args, **_kwargs):
        self.done = threading.Event()
        self.pose_intake = None
        FakeServer.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def serve_forever(self, **_):
        self.done.wait()

    def shutdown(self):
        self.done.set()


class FakeLed:
    def start(self):
        pass

    def stop(self):
        pass


class FakeCameraFeed:
    def __init__(self, config):
        self.config = config

    def start(self):
        pass

    def stop(self):
        pass

    def failure(self):
        return None

    def status(self):
        return {"online": False, "frame_id": None, "frame_age_ms": None}

    def latest(self):
        return None

    def latest_raw(self):
        return None


class PoseServiceTest(unittest.TestCase):
    def make_service(self, directory):
        FakeServer.instances = []
        report = ShutdownReport()
        return pi_service.PiService(
            threading.Event(), report, token="test-token",
            shutdown_log=Path(directory) / "pi_uart_shutdown.log")

    def test_intake_starts_before_http_and_is_attached_to_the_server(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(pi_service, "UartProtocol", side_effect=OSError("no_uart")), \
             patch.object(pi_service, "PiHttpServer", FakeServer), \
             patch.object(pi_service, "StatusLED", FakeLed), \
             patch.object(pi_service, "CameraFeed", FakeCameraFeed):
            service = self.make_service(directory)
            names = [component.name for component in service._components]
            self.assertLess(names.index("pose_intake"), names.index("http_task"))
            service.start()
            try:
                (server,) = FakeServer.instances
                self.assertIsInstance(server.pose_intake, PoseIntake)
                self.assertIs(server.pose_intake, service.pose.intake)
            finally:
                service.stop()

    def test_pose_intake_fault_never_stops_the_service(self):
        with tempfile.TemporaryDirectory() as directory:
            service = self.make_service(directory)
            component = service.component("pose_intake")
            self.assertFalse(component.essential_when(service))
            self.assertIsNone(component.health().failure)


REPO_ROOT = Path(__file__).resolve().parents[3]


def pose_sample(seq=1, session="cam-1"):
    return {"schema_version": 1, "camera_session_id": session, "seq": seq,
            "capture_time_ms": 1_700_000_000_000, "status": "VALID",
            "pose": {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5}, "quality": 0.9}


class PoseRecordingTest(unittest.TestCase):
    def make_component(self, directory, **options):
        with patch.dict(os.environ, {"PI_ARUCO_DATA_DIR": directory}):
            component = pi_service.PoseComponent(**options)
        self.addCleanup(component.stop)  # idempotent; tests also stop it before the directory goes
        return component

    def test_default_storage_is_outside_the_source_tree(self):
        environment = {key: value for key, value in os.environ.items()
                       if key != "PI_ARUCO_DATA_DIR"}
        with patch.dict(os.environ, environment, clear=True):
            component = pi_service.PoseComponent()
        directory = component.store.directory
        self.assertEqual(directory.name, "pose_sessions")
        self.assertEqual(directory.parent, Path.home() / ".local" / "share" / "robot-pi" / "aruco")
        self.assertFalse(directory.is_relative_to(REPO_ROOT))
        self.assertFalse(directory.exists() and not directory.is_dir())  # nothing created yet

    def test_configured_directory_is_used_and_a_session_is_flushed_in_the_background(self):
        with tempfile.TemporaryDirectory() as directory:
            component = self.make_component(directory, flush_interval_s=0.05)
            component.start(service=None)
            component.intake.submit(pose_sample())
            written = Path(directory) / "pose_sessions" / "cam-1" / "pose.jsonl"
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and not (
                    written.exists() and written.read_text(encoding="utf-8")):
                time.sleep(0.02)
            self.assertEqual(json.loads(written.read_text(encoding="utf-8"))["seq"], 1)
            component.stop()

    def test_a_silent_session_is_recorded_as_expired_without_anyone_reading_the_pose(self):
        from robot_pi.pose.pose_config import PoseThresholds
        with tempfile.TemporaryDirectory() as directory:
            component = self.make_component(directory, flush_interval_s=0.05,
                                            thresholds=PoseThresholds(10, 100))
            component.start(service=None)
            component.intake.submit(pose_sample())
            meta = Path(directory) / "pose_sessions" / "cam-1" / "session.json"
            deadline = time.monotonic() + 3
            reason = None
            while time.monotonic() < deadline and reason is None:
                time.sleep(0.05)
                reason = json.loads(meta.read_text(encoding="utf-8"))["end_reason"]
            self.assertEqual(reason, "EXPIRED")
            component.stop()

    def test_stopping_the_pi_closes_and_flushes_the_session(self):
        with tempfile.TemporaryDirectory() as directory:
            component = self.make_component(directory, flush_interval_s=60)
            component.start(service=None)
            component.intake.submit(pose_sample())
            component.stop()
            folder = Path(directory) / "pose_sessions" / "cam-1"
            self.assertEqual(json.loads((folder / "session.json").read_text(encoding="utf-8"))
                             ["end_reason"], "PI_STOPPED")
            self.assertEqual(len((folder / "pose.jsonl").read_text(encoding="utf-8").splitlines()), 1)
            component.stop()   # idempotent

    def test_a_bad_data_directory_setting_is_a_storage_fault_not_a_startup_failure(self):
        with self.assertLogs("robot_pi.pose.pose_store", "WARNING"):
            with patch.dict(os.environ, {"PI_ARUCO_DATA_DIR": "relative/path"}):
                component = pi_service.PoseComponent()
            self.addCleanup(component.stop)
            component.start(service=None)
            component.intake.submit(pose_sample())
        self.assertFalse(component.intake.snapshot()["storage_ok"])
        self.assertTrue(component.intake.snapshot()["usable"])


if __name__ == "__main__":
    unittest.main()
