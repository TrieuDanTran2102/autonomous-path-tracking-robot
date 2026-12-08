"""Camera HTTP contract with a capture that never touches video hardware."""

import http.client
import json
import queue
import threading
import time
import unittest
from unittest.mock import patch

from robot_pi.camera.camera_service import CameraConfig, CameraFeed
from robot_pi.api.http_server import PiHttpServer


class FakeCapture:
    def __init__(self):
        self.frames = queue.Queue()
        self.released = False

    def read(self):
        return True, self.frames.get(timeout=3)

    def release(self):
        self.released = True


class CameraHttpTest(unittest.TestCase):
    def request(self, port, path, token=None):
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            client.request("GET", path, headers=headers)
            response = client.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            client.close()

    def test_frame_freshness_auth_recovery_and_independent_ping(self):
        capture = FakeCapture()
        feed = CameraFeed(CameraConfig(preview_fps=1000),
                          opener=lambda _config: capture,
                          encoder=lambda image, _quality: image)
        with patch("robot_pi.camera.camera_service.CAMERA_MAX_FRAME_AGE_MS", 80), \
             PiHttpServer(("127.0.0.1", 0), "secret") as server:
            server.camera_status = feed.status
            server.read_camera_frame = feed.latest
            thread = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.01})
            thread.start()
            try:
                port = server.server_port
                code, _, body = self.request(port, "/v1/ping")
                self.assertEqual(code, 200)
                self.assertTrue(json.loads(body)["ok"])
                for path in ("/v1/status", "/v1/camera/frame"):
                    self.assertEqual(self.request(port, path, "wrong")[0], 401)
                code, _, body = self.request(port, "/v1/status", "secret")
                self.assertEqual(code, 200)
                self.assertEqual(json.loads(body)["camera_link"], {
                    "online": False, "frame_id": None, "frame_age_ms": None,
                })
                self.assertEqual(self.request(port, "/v1/camera/frame", "secret")[0], 204)

                feed.start()
                capture.frames.put(b"jpeg-one")
                deadline = time.monotonic() + 1
                while feed.latest() is None and time.monotonic() < deadline:
                    time.sleep(0.005)
                code, headers, body = self.request(port, "/v1/camera/frame", "secret")
                self.assertEqual((code, body), (200, b"jpeg-one"))
                self.assertEqual(headers["X-Frame-Id"], "1")
                self.assertEqual(headers["Content-Type"], "image/jpeg")
                self.assertEqual(json.loads(self.request(port, "/v1/status", "secret")[2])
                                 ["camera_link"]["online"], True)

                time.sleep(0.1)
                code, _, body = self.request(port, "/v1/status", "secret")
                stale = json.loads(body)["camera_link"]
                self.assertFalse(stale["online"])
                self.assertEqual(stale["frame_id"], 1)
                self.assertGreaterEqual(stale["frame_age_ms"], 80)
                self.assertEqual(self.request(port, "/v1/camera/frame", "secret")[0], 204)
                self.assertEqual(self.request(port, "/v1/ping")[0], 200)

                capture.frames.put(b"jpeg-two")
                deadline = time.monotonic() + 1
                while feed.status()["frame_id"] != 2 and time.monotonic() < deadline:
                    time.sleep(0.005)
                code, headers, body = self.request(port, "/v1/camera/frame", "secret")
                self.assertEqual((code, headers["X-Frame-Id"], body),
                                 (200, "2", b"jpeg-two"))
            finally:
                server.shutdown()
                thread.join(timeout=1)
                capture.frames.put(b"shutdown")
                feed.stop()
        self.assertTrue(capture.released)
