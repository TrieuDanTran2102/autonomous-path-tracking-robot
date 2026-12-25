"""Camera HTTP contract with a capture that never touches video hardware."""

import http.client
import json
import os
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from robot_pi.camera.camera_service import CameraConfig, CameraFeed
from robot_pi.api.http_server import PiHttpServer
from robot_pi.vision.aruco_observations import ArucoObservationFeed
from robot_pi.app.shutdown import ShutdownReport
import robot_pi.app.pi_service as pi_service


class FakeCapture:
    def __init__(self):
        self.frames = queue.Queue()
        self.released = False

    def read(self):
        return True, self.frames.get(timeout=3)

    def release(self):
        self.released = True


class ConfiguredCapture(FakeCapture):
    def __init__(self):
        super().__init__()
        self.properties = []

    def isOpened(self):
        return True

    def set(self, property_id, value):
        self.properties.append((property_id, value))
        return True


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

    def test_capture_http_saves_original_png_and_reads_it_back(self):
        import cv2
        import numpy as np
        import uuid

        from robot_pi.camera.capture_archive import CaptureArchive

        image = np.zeros((24, 32, 3), dtype=np.uint8)
        image[4:12, 5:15] = (10, 80, 200)
        camera = FakeCapture()
        feed = CameraFeed(CameraConfig(preview_fps=1000), opener=lambda _config: camera)
        with tempfile.TemporaryDirectory() as directory, \
             PiHttpServer(("127.0.0.1", 0), "secret") as server:
            archive = CaptureArchive(feed, "camera-session", Path(directory))
            server.capture_image = archive.capture
            server.read_captured_image = archive.read_image
            server.read_camera_frame = feed.latest
            server.camera_status = feed.status
            thread = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.01})
            thread.start()
            feed.start()
            try:
                camera.frames.put(image)
                deadline = time.monotonic() + 1
                while feed.latest_raw() is None and time.monotonic() < deadline:
                    time.sleep(0.005)
                session_id, capture_id = str(uuid.uuid4()), str(uuid.uuid4())
                payload = {"session_id": session_id, "capture_id": capture_id,
                           "mode": "calibration", "expected_camera_session_id": "camera-session",
                           "expected_frame_width_px": 32, "expected_frame_height_px": 24}
                client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=2)
                try:
                    client.request("POST", "/v1/camera/captures", json.dumps(payload),
                                   {"Authorization": "Bearer secret", "Content-Type": "application/json"})
                    response = client.getresponse()
                    self.assertEqual(response.status, 200)
                    record = json.loads(response.read())
                finally:
                    client.close()
                self.assertEqual(record["frame_id"], 1)
                png_path = Path(directory) / "sessions" / session_id / "calibration" / f"{capture_id}.png"
                json_path = png_path.with_suffix(".json")
                self.assertTrue(png_path.is_file())
                self.assertEqual(json.loads(json_path.read_text(encoding="utf-8"))["capture_id"], capture_id)
                code, headers, png = self.request(server.server_port,
                    f"/v1/camera/captures/{session_id}/{capture_id}/image", "secret")
                self.assertEqual((code, headers["Content-Type"]), (200, "image/png"))
                self.assertTrue(np.array_equal(cv2.imdecode(np.frombuffer(png, dtype=np.uint8),
                                                            cv2.IMREAD_COLOR), image))

                def post(body, token="secret"):
                    connection = http.client.HTTPConnection("127.0.0.1", server.server_port,
                                                            timeout=2)
                    try:
                        connection.request("POST", "/v1/camera/captures", json.dumps(body),
                                           {"Authorization": f"Bearer {token}",
                                            "Content-Type": "application/json"})
                        answer = connection.getresponse()
                        return answer.status, json.loads(answer.read())
                    finally:
                        connection.close()

                self.assertEqual(post(payload, "bad")[0], 401)
                self.assertEqual(post({**payload, "capture_id": str(uuid.uuid4()),
                                       "expected_camera_session_id": "other-session"})[0], 409)
                self.assertEqual(post({**payload, "capture_id": str(uuid.uuid4()),
                                       "expected_frame_width_px": 33})[0], 409)
                with patch("robot_pi.camera.camera_service.CAMERA_MAX_FRAME_AGE_MS", 1):
                    time.sleep(0.02)
                    self.assertEqual(post(payload), (200, record))  # safe retry after save
                    self.assertEqual(post({**payload, "mode": "validation"})[0], 409)
                    self.assertEqual(post({**payload, "capture_id": str(uuid.uuid4())})[0], 409)
                blocked_root = Path(directory) / "not_a_directory"
                blocked_root.write_text("occupied", encoding="utf-8")
                server.capture_image = CaptureArchive(feed, "camera-session", blocked_root).capture
                camera.frames.put(image)
                deadline = time.monotonic() + 1
                while feed.latest_raw().frame_id < 2 and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertEqual(post({**payload, "capture_id": str(uuid.uuid4())})[0], 500)
                self.assertEqual(self.request(server.server_port, "/v1/camera/frame", "secret")[0], 200)
            finally:
                server.shutdown()
                thread.join(timeout=1)
                camera.frames.put(image)
                feed.stop()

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

    def test_aruco_ids_are_scanned_without_pc_get_and_read_over_authenticated_http(self):
        import cv2
        import numpy as np

        marker = cv2.aruco.generateImageMarker(
            cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), 7, 100
        )
        image = np.full((240, 320, 3), 255, dtype=np.uint8)
        image[45:145, 70:170] = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
        capture = FakeCapture()
        feed = CameraFeed(CameraConfig(preview_fps=1000), opener=lambda _config: capture)
        observations = ArucoObservationFeed(feed)
        with PiHttpServer(("127.0.0.1", 0), "secret") as server:
            server.read_aruco_observations = observations.latest
            thread = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.01})
            thread.start()
            feed.start()
            observations.start()
            try:
                capture.frames.put(image)
                time.sleep(0.15)  # scanner must make progress before the first GET
                self.assertEqual(self.request(server.server_port, "/v1/camera/aruco", "bad")[0], 401)
                deadline = time.monotonic() + 1
                data = None
                while time.monotonic() < deadline:
                    code, _, body = self.request(server.server_port, "/v1/camera/aruco", "secret")
                    if code == 200:
                        data = json.loads(body)
                        if data.get("status") == "DETECTED":
                            break
                    time.sleep(0.01)
                self.assertEqual(data["status"], "DETECTED")
                self.assertEqual([item["id"] for item in data["observations"]], [7])
                self.assertEqual(len(data["observations"][0]["corners_px"]), 4)
                self.assertEqual(data["dictionary"], "DICT_4X4_50")
                self.assertEqual((data["frame_width_px"], data["frame_height_px"]), (320, 240))
                self.assertEqual(data["frame_id"], 1)
                self.assertIsInstance(data["camera_session_id"], str)
                _, _, repeated_body = self.request(server.server_port, "/v1/camera/aruco", "secret")
                repeated = json.loads(repeated_body)
                self.assertEqual(repeated["frame_id"], 1)
                self.assertEqual(repeated["observations"], data["observations"])
                capture.frames.put(np.full((240, 320, 3), 255, dtype=np.uint8))
                deadline = time.monotonic() + 1
                while time.monotonic() < deadline:
                    _, _, body = self.request(server.server_port, "/v1/camera/aruco", "secret")
                    data = json.loads(body)
                    if data["status"] == "NO_MARKER":
                        break
                    time.sleep(0.01)
                self.assertEqual(data["status"], "NO_MARKER")
                self.assertEqual(data["observations"], [])
                self.assertEqual(data["frame_id"], 2)
                duplicated = np.full((240, 320, 3), 255, dtype=np.uint8)
                small = cv2.aruco.generateImageMarker(
                    cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), 7, 80
                )
                tile = cv2.cvtColor(small, cv2.COLOR_GRAY2BGR)
                duplicated[45:125, 35:115] = tile
                duplicated[45:125, 195:275] = tile
                capture.frames.put(duplicated)
                deadline = time.monotonic() + 1
                while time.monotonic() < deadline:
                    _, _, body = self.request(server.server_port, "/v1/camera/aruco", "secret")
                    data = json.loads(body)
                    if data["frame_id"] == 3 and data["status"] == "DETECTED":
                        break
                    time.sleep(0.01)
                self.assertEqual(sorted(item["id"] for item in data["observations"]), [7, 7])
            finally:
                server.shutdown()
                thread.join(timeout=1)
                capture.frames.put(image)
                observations.stop()
                feed.stop()

    def test_native_camera_preview_does_not_force_resolution_or_fps(self):
        import cv2
        import numpy as np

        capture = ConfiguredCapture()
        with patch.dict(os.environ, {"PI_CAMERA_DEVICE": "0"}, clear=True), \
             patch("cv2.VideoCapture", return_value=capture), \
             PiHttpServer(("127.0.0.1", 0), "secret") as server:
            feed = CameraFeed(CameraConfig.from_env())
            server.read_camera_frame = feed.latest
            thread = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.01})
            thread.start()
            feed.start()
            try:
                capture.frames.put(np.full((240, 320, 3), 255, dtype=np.uint8))
                deadline = time.monotonic() + 1
                code = None
                while time.monotonic() < deadline:
                    code, _, _ = self.request(server.server_port, "/v1/camera/frame", "secret")
                    if code == 200:
                        break
                    time.sleep(0.01)
                self.assertEqual(code, 200)
                self.assertEqual(capture.properties, [])
            finally:
                server.shutdown()
                thread.join(timeout=1)
                capture.frames.put(np.zeros((1, 1, 3), dtype=np.uint8))
                feed.stop()

        configured = ConfiguredCapture()
        with patch.dict(os.environ, {
            "PI_CAMERA_DEVICE": "0", "PI_CAMERA_WIDTH": "320",
            "PI_CAMERA_HEIGHT": "240", "PI_CAMERA_FPS": "20",
        }, clear=True), patch("cv2.VideoCapture", return_value=configured):
            feed = CameraFeed(CameraConfig.from_env())
            feed.start()
            try:
                configured.frames.put(np.full((240, 320, 3), 255, dtype=np.uint8))
                deadline = time.monotonic() + 1
                while not feed.status()["online"] and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertTrue(feed.status()["online"])
                self.assertEqual(configured.properties, [
                    (cv2.CAP_PROP_FRAME_WIDTH, 320),
                    (cv2.CAP_PROP_FRAME_HEIGHT, 240),
                    (cv2.CAP_PROP_FPS, 20),
                ])
            finally:
                configured.frames.put(np.zeros((1, 1, 3), dtype=np.uint8))
                feed.stop()

    def test_pi_service_owns_background_scan_even_without_stm32(self):
        import cv2
        import numpy as np

        class FakeLed:
            def start(self):
                pass

            def stop(self):
                pass

        marker = cv2.aruco.generateImageMarker(
            cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), 17, 100
        )
        image = np.full((240, 320, 3), 255, dtype=np.uint8)
        image[45:145, 70:170] = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
        capture = FakeCapture()
        feed = CameraFeed(CameraConfig(preview_fps=1000), opener=lambda _config: capture)
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, {"PI_CAMERA_ENABLED": "1"}), \
             patch.object(pi_service, "CameraFeed", return_value=feed), \
             patch.object(pi_service, "UartProtocol", side_effect=OSError("no_uart")), \
             patch.object(pi_service, "StatusLED", FakeLed), \
             patch.object(pi_service, "PORT", 0):
            service = pi_service.PiService(
                threading.Event(), ShutdownReport(), token="secret",
                shutdown_log=Path(directory) / "shutdown.log",
            )
            service.start()
            try:
                capture.frames.put(image)
                time.sleep(0.15)
                port = service.component("http_task").server.server_port
                deadline = time.monotonic() + 1
                data = None
                while time.monotonic() < deadline:
                    code, _, body = self.request(port, "/v1/camera/aruco", "secret")
                    data = json.loads(body)
                    if data.get("status") == "DETECTED":
                        break
                    time.sleep(0.01)
                self.assertEqual(code, 200)
                self.assertEqual([item["id"] for item in data["observations"]], [17])
            finally:
                capture.frames.put(image)
                service.stop()

    def test_aruco_waiting_stale_scan_error_and_recovery(self):
        import cv2
        import numpy as np

        marker = cv2.aruco.generateImageMarker(
            cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), 7, 80
        )
        image = np.full((240, 320, 3), 255, dtype=np.uint8)
        image[45:125, 70:150] = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
        capture = FakeCapture()
        feed = CameraFeed(CameraConfig(preview_fps=1000), opener=lambda _config: capture,
                          encoder=lambda _image, _quality: b"jpeg")
        observations = ArucoObservationFeed(feed)
        with patch("robot_pi.camera.camera_service.CAMERA_MAX_FRAME_AGE_MS", 80), \
             patch("robot_pi.vision.aruco_observations.CAMERA_MAX_FRAME_AGE_MS", 80), \
             PiHttpServer(("127.0.0.1", 0), "secret") as server:
            server.read_aruco_observations = observations.latest
            server.read_camera_frame = feed.latest
            thread = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.01})
            thread.start()
            feed.start()
            observations.start()
            try:
                port = server.server_port
                code, headers, body = self.request(port, "/v1/camera/aruco", "secret")
                self.assertEqual(code, 200)
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertEqual(json.loads(body)["status"], "WAITING_FOR_SCAN")

                def wait_for_status(expected):
                    deadline = time.monotonic() + 1
                    result = None
                    while time.monotonic() < deadline:
                        _, _, raw = self.request(port, "/v1/camera/aruco", "secret")
                        result = json.loads(raw)
                        if result["status"] == expected:
                            return result
                        time.sleep(0.005)
                    self.fail(f"Expected {expected}, got {result}")

                capture.frames.put(image)
                detected = wait_for_status("DETECTED")
                self.assertEqual([item["id"] for item in detected["observations"]], [7])
                time.sleep(0.11)
                stale = wait_for_status("NO_FRESH_FRAME")
                self.assertEqual(stale["observations"], [])

                capture.frames.put(np.zeros((240, 320, 3), dtype=np.float64))
                failed = wait_for_status("SCAN_ERROR")
                self.assertEqual(failed["observations"], [])
                self.assertEqual(self.request(port, "/v1/camera/frame", "secret")[0], 200)

                capture.frames.put(image)
                recovered = wait_for_status("DETECTED")
                self.assertEqual([item["id"] for item in recovered["observations"]], [7])
            finally:
                server.shutdown()
                thread.join(timeout=1)
                capture.frames.put(image)
                observations.stop()
                feed.stop()
