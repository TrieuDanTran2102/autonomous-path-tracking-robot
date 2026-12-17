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
    ArucoObservation, ArucoObservationReply, CameraFrameReply, PiError, PiHttpClient, PiReply,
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


def test_dashboard_has_pi_camera_only_and_offline_status(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = _get_app()
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    try:
        assert window.open_pi_button.text() == "Open PI CAMERA"
        assert not hasattr(window, "open_button")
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


def test_dashboard_shows_pi_ids_in_compact_strip_without_pc_pose(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = _get_app()
    image = np.full((40, 60, 3), 255, dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    frame_id = 0

    def read_frame(_client):
        nonlocal frame_id
        frame_id += 1
        return CameraFrameReply(frame_id, 10, 123456, encoded.tobytes())

    corners = ((10.0, 10.0), (20.0, 10.0), (20.0, 20.0), (10.0, 20.0))
    result = ArucoObservationReply(
        "DETECTED", "session-a", 1, 123456, 20, 60, 40,
        (ArucoObservation(7, corners), ArucoObservation(17, corners)),
    )
    current_result = [result]

    def read_aruco(_client):
        if isinstance(current_result[0], PiError):
            raise current_result[0]
        return current_result[0]

    monkeypatch.setattr(PiHttpClient, "read_camera_frame", read_frame)
    monkeypatch.setattr(PiHttpClient, "read_aruco_observations", read_aruco)
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    try:
        window.pi_link.host_edit.setText("127.0.0.1")
        window.pi_link.token_edit.setText("token")
        window._on_pi_link_state("ok", "CONNECTED")
        window.open_pi_camera()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            app.processEvents()
            if hasattr(window, "aruco_status_label") and window.aruco_status_label.text() == "DETECTED":
                break
            time.sleep(0.01)
        assert window.aruco_status_label.text() == "DETECTED"
        assert [item.text() for item in window.aruco_id_labels] == ["07", "17"]
        assert "Chưa có Pose xe" in window.pose_label.text()
        assert not window.camera_view.pixmap().isNull()
        current_result[0] = ArucoObservationReply(
            "NO_MARKER", "session-a", 2, 123457, 20, 60, 40, (),
        )
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            app.processEvents()
            if window.aruco_status_label.text() == "NO_MARKER":
                break
            time.sleep(0.01)
        assert window.aruco_status_label.text() == "NO_MARKER"
        assert window.aruco_id_labels == []
        current_result[0] = ArucoObservationReply(
            "DETECTED", "session-a", 3, 123458, 20, 60, 40,
            (ArucoObservation(7, corners), ArucoObservation(7, corners)),
        )
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            app.processEvents()
            if len(window.aruco_id_labels) == 2:
                break
            time.sleep(0.01)
        assert [item.text() for item in window.aruco_id_labels] == ["07", "07"]
        current_result[0] = ArucoObservationReply(
            "WAITING_FOR_SCAN", "session-b", None, None, None, None, None, (),
        )
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            app.processEvents()
            if window.aruco_status_label.text() == "WAITING_FOR_SCAN":
                break
            time.sleep(0.01)
        assert window.aruco_id_labels == []
        for unavailable in ("NO_FRESH_FRAME", "SCAN_ERROR"):
            current_result[0] = ArucoObservationReply(
                "DETECTED", "session-b", 4, 123459, 20, 60, 40,
                (ArucoObservation(17, corners),),
            )
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                app.processEvents()
                if [item.text() for item in window.aruco_id_labels] == ["17"]:
                    break
                time.sleep(0.01)
            assert [item.text() for item in window.aruco_id_labels] == ["17"]
            current_result[0] = ArucoObservationReply(
                unavailable, "session-b", 4, 123459,
                1600 if unavailable == "NO_FRESH_FRAME" else 20, 60, 40, (),
            )
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                app.processEvents()
                if window.aruco_status_label.text() == unavailable:
                    break
                time.sleep(0.01)
            assert window.aruco_status_label.text() == unavailable
            assert window.aruco_id_labels == []
        current_result[0] = PiError("bad_response", "HTTP 404")
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            app.processEvents()
            if window.aruco_status_label.text() == "HTTP_ERROR":
                break
            time.sleep(0.01)
        assert window.aruco_status_label.text() == "HTTP_ERROR"
        assert window.aruco_id_labels == []
        assert not window.camera_view.pixmap().isNull()
    finally:
        window.close_camera()
        assert window.aruco_strip.isHidden()
        window.close()
        app.processEvents()
