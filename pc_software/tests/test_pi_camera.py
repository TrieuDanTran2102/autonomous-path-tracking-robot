import time
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
import requests
from PySide6 import QtWidgets

from autonomous_robot_pc.camera.pi_camera import PiCameraWorker
from autonomous_robot_pc.communication.http_client import (
    CameraFrameReply, PiError, PiHttpClient,
)
from autonomous_robot_pc.gui import RobotApp


_APP = None


def _get_app():
    global _APP
    _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return _APP


def response(code, body=b"", **headers):
    reply = requests.Response()
    reply.status_code = code
    reply._content = body
    reply._content_consumed = True
    reply.headers.update(headers)
    return reply


def test_camera_http_binary_contract():
    jpeg = b"jpeg-data"

    def transport(*_args, **_kwargs):
        return response(200, jpeg, **{
            "Content-Type": "image/jpeg", "Content-Length": str(len(jpeg)),
            "X-Frame-Id": "7", "X-Frame-Age-Ms": "40", "X-Capture-Time-Ms": "123456",
        })

    with PiHttpClient("127.0.0.1", 8000, "token", transport=transport) as client:
        assert client.read_camera_frame() == CameraFrameReply(7, 40, 123456, jpeg)
    with PiHttpClient("127.0.0.1", 8000, "token",
                      transport=lambda *_a, **_k: response(204)) as client:
        assert client.read_camera_frame() is None
    with PiHttpClient("127.0.0.1", 8000, "bad",
                      transport=lambda *_a, **_k: response(401)) as client:
        with pytest.raises(PiError) as exc:
            client.read_camera_frame()
        assert exc.value.kind == "unauthorized"


def test_aruco_http_contract_reads_integer_ids_and_pixel_corners():
    payload = {
        "status": "DETECTED", "camera_session_id": "session-a", "frame_id": 7,
        "capture_time_ms": 123456, "age_ms": 40, "dictionary": "DICT_4X4_50",
        "frame_width_px": 320, "frame_height_px": 240,
        "observations": [
            {"id": marker_id, "corners_px": [[10, 10], [20, 10], [20, 20], [10, 20]]}
            for marker_id in (7, 17)
        ],
    }

    def transport(method, url, **kwargs):
        assert method == "GET" and url.endswith("/v1/camera/aruco")
        assert kwargs["headers"]["Authorization"] == "Bearer token"
        return response(200, json.dumps(payload).encode("utf-8"))

    with PiHttpClient("127.0.0.1", 8000, "token", transport=transport) as client:
        result = client.read_aruco_observations()
    assert result.status == "DETECTED"
    assert [observation.marker_id for observation in result.observations] == [7, 17]
    assert result.observations[0].corners_px[0] == (10.0, 10.0)
    assert result.frame_id == 7


def test_aruco_http_result_expired_during_get_has_no_visible_ids():
    payload = {
        "status": "DETECTED", "camera_session_id": "session-a", "frame_id": 7,
        "capture_time_ms": 123456, "age_ms": 1600, "dictionary": "DICT_4X4_50",
        "frame_width_px": 320, "frame_height_px": 240,
        "observations": [{"id": 7, "corners_px": [[10, 10], [20, 10], [20, 20], [10, 20]]}],
    }
    with PiHttpClient(
        "127.0.0.1", 8000, "token",
        transport=lambda *_args, **_kwargs: response(200, json.dumps(payload).encode("utf-8")),
    ) as client:
        result = client.read_aruco_observations()
    assert result.status == "NO_FRESH_FRAME"
    assert result.observations == ()


def test_aruco_http_malformed_status_is_reported_as_bad_response():
    payload = {
        "status": [], "camera_session_id": "session-a", "frame_id": None,
        "capture_time_ms": None, "age_ms": None, "dictionary": "DICT_4X4_50",
        "frame_width_px": None, "frame_height_px": None, "observations": [],
    }
    with PiHttpClient(
        "127.0.0.1", 8000, "token",
        transport=lambda *_args, **_kwargs: response(200, json.dumps(payload).encode("utf-8")),
    ) as client:
        with pytest.raises(PiError) as error:
            client.read_aruco_observations()
    assert error.value.kind == "bad_response"


def test_pi_worker_receives_frame_without_waiting_on_qt(monkeypatch):
    image = np.zeros((16, 16, 3), dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    calls = 0

    def read_frame(_client):
        nonlocal calls
        calls += 1
        return CameraFrameReply(1, 0, 123456, encoded.tobytes()) if calls == 1 else None

    monkeypatch.setattr(PiHttpClient, "read_camera_frame", read_frame)
    worker = PiCameraWorker("127.0.0.1", "token")
    worker.start()
    try:
        deadline = time.monotonic() + 1
        frame = None
        while frame is None and time.monotonic() < deadline:
            frame = worker.take_frame()
            time.sleep(0.005)
        assert frame is not None
        assert frame.image.shape == image.shape
        assert ("opened", None) in worker.take_events()
    finally:
        worker.stop()
        worker._thread.join(timeout=1)
    assert not worker.is_alive()


def test_dashboard_uses_pi_camera_calibration_file(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = _get_app()
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    try:
        assert window.calibration_path == Path(__file__).resolve().parents[2] / "config" / "camera_homography_pi.npy"
        assert not hasattr(window, "pc_calibration_path")
    finally:
        window.close()
        app.processEvents()
