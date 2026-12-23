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
    state = {"online": True, "fail_capture": False, "fail_read": False,
             "auth_ok": True}

    def transport(method, url, **kwargs):
        route = urlsplit(url).path
        assert kwargs["headers"]["Authorization"] == "Bearer token"
        if route == "/v1/ping":
            return response(200, b'{"ok":true}')
        if route == "/v1/status":
            if not state["auth_ok"]:
                return response(401, b'{"error":"unauthorized"}')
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
            if state["fail_read"]:
                return response(500, b'{"error":"capture_storage_failed"}')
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
        window.countdown_timer.setInterval(10)
        for index, mode in enumerate(("calibration", "validation", "pose_test")):
            window.mode_select.setCurrentIndex(index)
            wait_for(lambda: window.capture_button.isEnabled(), app)
            window.capture_button.click()
            assert window.capture_button.text() == "Hủy (3)"
            wait_for(lambda: len(captured) == index + 1 and window.saved_record is not None
                     and window.saved_record["capture_id"] == captured[-1]["capture_id"], app)
            assert captured[-1]["mode"] == mode
        assert window.saved_view.pixmap() is not None
        assert "ẢNH ĐÃ LƯU" in window.saved_label.text()
        last_saved_id = window.saved_record["capture_id"]
        window.capture_button.click()
        assert window.capture_button.text() == "Hủy (3)"
        window.capture_button.click()
        assert len(captured) == 3
        state["fail_read"] = True
        window.capture_button.click()
        wait_for(lambda: "Đã lưu nhưng chưa đọc lại" in window.message.text(), app)
        assert len(captured) == 4
        assert window.saved_record["capture_id"] == last_saved_id
        state["fail_read"] = False
        state["fail_capture"] = True
        window.capture_button.click()
        wait_for(lambda: "Chụp thất bại" in window.message.text(), app)
        assert window.saved_record["capture_id"] == last_saved_id
        assert len(captured) == 4
        state["fail_capture"] = False
        window.countdown_timer.setInterval(1000)
        window.capture_button.click()
        assert window.capture_button.text() == "Hủy (3)"
        state["online"] = False
        wait_for(lambda: not window.capture_button.isEnabled()
                 and window.countdown_remaining is None, app)
        assert len(captured) == 4  # link loss cancelled the pending capture
        assert "ẢNH LỊCH SỬ" in window.saved_label.text()
        assert window.saved_view.pixmap() is not None
        state["auth_ok"] = False
        wait_for(lambda: "TOKEN ERROR" in window.pi_state.text(), app)
    finally:
        window.close()
