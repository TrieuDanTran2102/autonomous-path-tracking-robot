import time
from pathlib import Path

import cv2
import numpy as np
import pytest
import requests
from PySide6 import QtWidgets

from autonomous_robot_pc.camera.pi_camera import PiCameraWorker
from autonomous_robot_pc.communication.http_client import (
    CameraFrameReply, PiError, PiHttpClient, PiReply,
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


def test_dashboard_keeps_pc_usb_and_offline_pi_status(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = _get_app()
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    try:
        assert window.open_button.text() == "Open PC USB"
        assert window.open_pi_button.text() == "Open PI CAMERA"
        assert not window.open_pi_button.isEnabled()
        window._on_pi_link_state("ok", "CONNECTED")
        assert window.open_pi_button.isEnabled()
        window.camera_source = "PI CAMERA"
        window.camera_phase = "opening"
        window._on_pi_camera_state(False)
        assert window.camera_phase == "opening"  # a later frame can recover
        assert window.camera_state.text() == "PI CAMERA OFFLINE"
        window._on_pi_camera_state(True)
        assert window.camera_state.text() == "PI CAMERA CONNECTED"
    finally:
        window.camera_source = None
        window.camera_phase = "offline"
        window.close()
        app.processEvents()


def test_dashboard_checks_pi_camera_frame_age(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = _get_app()
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    try:
        window._on_pi_link_state("ok", "CONNECTED")
        window.camera_source = "PI CAMERA"
        window.camera_phase = "opening"
        for age_ms, expected in ((2000, False), (50, True)):
            window._motor_status_started_at = time.monotonic()
            window._on_motor_status_finished(
                str(window._motor_status_generation), "127.0.0.1",
                PiReply({"motor_link": {"online": False, "heartbeat_ack_age_ms": None},
                         "camera_link": {"online": True, "frame_id": 2,
                                         "frame_age_ms": age_ms}}, 1.0), None,
            )
            assert window._pi_camera_connected is expected
    finally:
        window.camera_source = None
        window.camera_phase = "offline"
        window.close()
        app.processEvents()


def test_pi_and_pc_camera_use_separate_calibration_files(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = _get_app()
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    try:
        pc_path = window.calibration_path
        window._select_camera_calibration("PI CAMERA")
        assert window.calibration_path == window.pi_calibration_path
        assert window.calibration_path != pc_path
        window._select_camera_calibration("USB")
        assert window.calibration_path == pc_path
    finally:
        window.close()
        app.processEvents()
