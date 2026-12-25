"""PiService owns the pose intake and hands it to the HTTP server."""

import tempfile
import threading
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


if __name__ == "__main__":
    unittest.main()
