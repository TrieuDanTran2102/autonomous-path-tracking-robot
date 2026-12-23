"""The capture dashboard shows the PNG that Pi confirms it saved."""

import json
import time
from urllib.parse import urlsplit

import cv2
import numpy as np
import requests
from PySide6 import QtWidgets

from autonomous_robot_pc.capture_window import CaptureWindow


def response(code, body=b"", content_type="application/json"):
    reply = requests.Response()
    reply.status_code = code
    reply._content = body
    reply._content_consumed = True
    reply.headers["Content-Type"] = content_type
    reply.headers["Content-Length"] = str(len(body))
    return reply


def wait_for(predicate, app, seconds=3):
    deadline = time.monotonic() + seconds
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert predicate()


class FakeCameraWorker:
    def __init__(self, *_args):
        pass

    def start(self):
        pass

    def stop(self):
        pass

    def take_events(self):
        return []

    def take_frame(self):
        return None


def test_capture_dashboard_reads_back_saved_png(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr("autonomous_robot_pc.capture_window.PiCameraWorker", FakeCameraWorker)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    image = np.zeros((24, 32, 3), dtype=np.uint8)
    image[4:12, 5:15] = (10, 80, 200)
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    captured = []
    state = {"online": True, "fail_capture": False}

    def transport(method, url, **kwargs):
        route = urlsplit(url).path
        assert kwargs["headers"]["Authorization"] == "Bearer token"
        if route == "/v1/ping":
            return response(200, b'{"ok":true}')
        if route == "/v1/status":
            data = {"motor_link": {"online": False, "heartbeat_ack_age_ms": None},
                    "camera_link": {"online": state["online"], "frame_id": 3, "frame_age_ms": 10,
                                    "camera_session_id": "pi-session",
                                    "frame_width_px": 32, "frame_height_px": 24,
                                    "camera_mode": {"device": "0", "width_px": None,
                                                    "height_px": None, "fps": None}}}
            return response(200, json.dumps(data).encode())
        if route == "/v1/camera/captures" and method == "POST":
            if state["fail_capture"]:
                return response(500, b'{"error":"capture_storage_failed"}')
            payload = kwargs["json"]
            captured.append(payload)
            data = {**payload, "frame_id": 3, "capture_time_ms": 123456,
                    "camera_session_id": "pi-session"}
            return response(200, json.dumps(data).encode())
        if route.endswith("/image") and method == "GET":
            return response(200, encoded.tobytes(), "image/png")
        raise AssertionError((method, route))

    window = CaptureWindow()
    window.connection_service.transport = transport
    window.status_service.transport = transport
    window.capture_service.transport = transport
    window.pi_link.host_edit.setText("127.0.0.1")
    window.pi_link.token_edit.setText("token")
    window.pi_link.test_button.click()
    try:
        wait_for(lambda: window.capture_button.isEnabled(), app)
        window.mode_select.setCurrentIndex(2)
        window.capture_button.click()
        assert window.capture_button.text() == "Hủy (3)"
        window.countdown_timer.setInterval(10)
        wait_for(lambda: window.saved_record is not None, app)
        assert len(captured) == 1
        assert captured[0]["mode"] == "pose_test"
        assert window.saved_record["capture_id"] == captured[0]["capture_id"]
        assert window.saved_view.pixmap() is not None
        assert "ẢNH ĐÃ LƯU" in window.saved_label.text()
        window.capture_button.click()
        assert window.capture_button.text() == "Hủy (3)"
        window.capture_button.click()
        assert len(captured) == 1
        state["fail_capture"] = True
        window.capture_button.click()
        wait_for(lambda: "Chụp thất bại" in window.message.text(), app)
        assert window.saved_record["capture_id"] == captured[0]["capture_id"]
        state["online"] = False
        wait_for(lambda: not window.capture_button.isEnabled(), app)
        assert "ẢNH LỊCH SỬ" in window.saved_label.text()
        assert window.saved_view.pixmap() is not None
    finally:
        window.close()
