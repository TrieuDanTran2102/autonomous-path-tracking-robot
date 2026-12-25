"""PI_CAMERA_ENABLED: the Pi camera path is off by default; the code stays, nothing starts."""

import json
import logging
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import robot_pi.app.pi_service as pi_service
from robot_pi.api.http_server import PiHttpServer
from robot_pi.app.main_config import CONFIG_KEYS, load_main_environment

TOKEN = "test-token"
WORKSPACE = Path(__file__).resolve().parents[1]


class ExplodingFeed:
    """Constructing it proves the camera path started."""

    def __init__(self, *_args, **_kwargs):
        raise AssertionError("CameraFeed must not be created while the camera is disabled")


class FakeFeed:
    started = 0

    def __init__(self, config):
        self.config = config

    def start(self):
        FakeFeed.started += 1

    def stop(self):
        pass

    def failure(self):
        return None

    def status(self):
        return {"online": True, "frame_id": 1, "frame_age_ms": 5}

    def latest(self):
        return None

    def latest_raw(self):
        return None


class FakeArucoFeed:
    created = 0

    def __init__(self, *_args, **_kwargs):
        FakeArucoFeed.created += 1

    def start(self):
        pass

    def stop(self):
        pass

    def latest(self):
        return {}


def environment(**values):
    base = {key: value for key, value in os.environ.items() if key != "PI_CAMERA_ENABLED"}
    base.update(values)
    return patch.dict(os.environ, base, clear=True)


class CameraComponentFlagTest(unittest.TestCase):
    def setUp(self):
        FakeFeed.started = FakeArucoFeed.created = 0

    def start_component(self, component):
        component.start(service=None)
        self.addCleanup(component.stop)

    def test_disabled_by_default_starts_no_feed_and_no_aruco(self):
        with environment(), patch.object(pi_service, "CameraFeed", ExplodingFeed), \
             patch.object(pi_service, "ArucoObservationFeed", FakeArucoFeed):
            component = pi_service.CameraComponent()
            self.start_component(component)
        self.assertFalse(component.enabled)
        self.assertIsNone(component.feed)
        self.assertEqual(FakeArucoFeed.created, 0)
        self.assertIsNone(component.health().failure)
        self.assertFalse(component.essential_when(None))
        self.assertEqual(component.status(), {"online": False, "enabled": False})

    def test_explicit_zero_is_disabled_too(self):
        with environment(PI_CAMERA_ENABLED="0"), patch.object(pi_service, "CameraFeed", ExplodingFeed):
            component = pi_service.CameraComponent()
            self.start_component(component)
        self.assertFalse(component.enabled)

    def test_enabled_by_flag_behaves_as_before(self):
        with environment(PI_CAMERA_ENABLED="1"), patch.object(pi_service, "CameraFeed", FakeFeed), \
             patch.object(pi_service, "ArucoObservationFeed", FakeArucoFeed), \
             patch.object(pi_service, "CaptureArchive", side_effect=ValueError("no storage")):
            component = pi_service.CameraComponent()
            self.start_component(component)
        self.assertTrue(component.enabled)
        self.assertEqual((FakeFeed.started, FakeArucoFeed.created), (1, 1))
        status = component.status()
        self.assertEqual(status["online"], True)
        self.assertNotIn("enabled", status)          # unchanged shape when the camera path is on
        self.assertIn("camera_session_id", status)

    def test_an_injected_feed_counts_as_enabled(self):
        with environment(), patch.object(pi_service, "ArucoObservationFeed", FakeArucoFeed), \
             patch.object(pi_service, "CaptureArchive", side_effect=ValueError("no storage")):
            component = pi_service.CameraComponent(FakeFeed(None))
            self.start_component(component)
        self.assertTrue(component.enabled)

    def test_an_invalid_value_leaves_the_camera_off_and_says_why(self):
        with environment(PI_CAMERA_ENABLED="maybe"), patch.object(pi_service, "CameraFeed", ExplodingFeed), \
             self.assertLogs(pi_service.log, level=logging.WARNING) as logs:
            component = pi_service.CameraComponent()
            self.start_component(component)
        self.assertFalse(component.enabled)
        self.assertIn("PI_CAMERA_ENABLED", component.health().failure)
        self.assertIn("PI_CAMERA_ENABLED", "".join(logs.output))
        self.assertEqual(component.status(), {"online": False, "enabled": False})


class ConfigTest(unittest.TestCase):
    def test_main_env_accepts_the_key_and_the_example_documents_it(self):
        self.assertIn("PI_CAMERA_ENABLED", CONFIG_KEYS)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.env"
            path.write_text("PI_API_TOKEN=x\nPI_CAMERA_ENABLED=1\n", encoding="utf-8")
            with environment(PI_API_TOKEN=""):
                os.environ.pop("PI_API_TOKEN")
                load_main_environment(path)
                self.assertEqual(os.environ["PI_CAMERA_ENABLED"], "1")
        example = (WORKSPACE / "config" / "main.env.example").read_text(encoding="utf-8")
        self.assertIn("PI_CAMERA_ENABLED", example)


class DisabledRoutesTest(unittest.TestCase):
    def setUp(self):
        self.server = PiHttpServer(
            ("127.0.0.1", 0), TOKEN, camera_enabled=False,
            camera_status=lambda: {"online": False, "enabled": False})
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

        def cleanup():
            self.server.shutdown()
            self.thread.join(2)
            self.server.server_close()

        self.addCleanup(cleanup)

    def call(self, method, path, *, token=TOKEN, body=None):
        request = urllib.request.Request(self.base + path, method=method)
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, data=data, timeout=3) as reply:
                return reply.status, json.loads(reply.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"null")

    def test_camera_and_capture_routes_answer_503_camera_disabled(self):
        for method, path, body in (
                ("GET", "/v1/camera/frame", None),
                ("GET", "/v1/camera/aruco", None),
                ("GET", "/v1/camera/captures/s/c/image", None),
                ("POST", "/v1/camera/captures", {"label": "x"})):
            with self.subTest(route=path):
                self.assertEqual(self.call(method, path, body=body),
                                 (503, {"error": "camera_disabled"}))

    def test_authentication_is_still_checked_first(self):
        self.assertEqual(self.call("GET", "/v1/camera/frame", token="wrong")[0], 401)
        self.assertEqual(self.call("POST", "/v1/camera/captures", token="", body={})[0], 401)

    def test_status_reports_the_camera_as_disabled_and_pose_is_unaffected(self):
        status, body = self.call("GET", "/v1/status")
        self.assertEqual(status, 200)
        self.assertEqual(body["camera_link"], {"online": False, "enabled": False})
        self.assertEqual(self.call("GET", "/v1/ping", token="")[0], 200)
        self.assertEqual(self.call("GET", "/v1/pose")[1], {"error": "pose_unavailable"})


class DisabledServiceTest(unittest.TestCase):
    """The whole service: default flag, real HTTP, no camera feed ever built."""

    def test_default_service_serves_pose_and_reports_camera_disabled(self):
        from robot_pi.app.shutdown import ShutdownReport

        with tempfile.TemporaryDirectory() as directory, environment(PI_ARUCO_DATA_DIR=directory), \
             patch.object(pi_service, "UartProtocol", side_effect=OSError("no_uart")), \
             patch.object(pi_service, "StatusLED", lambda: type("L", (), {
                 "start": lambda s: None, "stop": lambda s: None})()), \
             patch.object(pi_service, "CameraFeed", ExplodingFeed), \
             patch.object(pi_service, "PORT", 0):
            service = pi_service.PiService(
                threading.Event(), ShutdownReport(), token=TOKEN,
                shutdown_log=Path(directory) / "shutdown.log")
            service.start()
            try:
                port = service.component("http_task").server.server_address[1]
                request = urllib.request.Request(
                    f"http://127.0.0.1:{port}/v1/status",
                    headers={"Authorization": f"Bearer {TOKEN}"})
                with urllib.request.urlopen(request, timeout=3) as reply:
                    self.assertEqual(json.loads(reply.read())["camera_link"],
                                     {"online": False, "enabled": False})
                request = urllib.request.Request(
                    f"http://127.0.0.1:{port}/v1/camera/frame",
                    headers={"Authorization": f"Bearer {TOKEN}"})
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(request, timeout=3)
                self.assertEqual(caught.exception.code, 503)
                caught.exception.close()
            finally:
                service.stop()


if __name__ == "__main__":
    unittest.main()
