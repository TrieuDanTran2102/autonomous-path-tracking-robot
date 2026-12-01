"""Test client và panel PI LINK bằng server Pi giả trên 127.0.0.1.

Không cần Pi thật, camera hay màn hình (Qt chạy offscreen).
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient
from autonomous_robot_pc.models import Waypoint
from autonomous_robot_pc.path.path_validation import validate_waypoints

TOKEN = "abc123"
MISSION = [Waypoint(0, 0.0, 1.25, 0.15), Waypoint(1, 2.0, 0.0, 0.25)]
MISSION_BODY = (
    b'{"waypoints":[{"index":0,"target_speed_mps":0.15,"x_m":0.0,"y_m":1.25},'
    b'{"index":1,"target_speed_mps":0.25,"x_m":2.0,"y_m":0.0}]}'
)


class _QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        pass  # client đóng kết nối giữa chừng (ví dụ test timeout) là chuyện bình thường


def _make_handler(delay_s: float):
    accepted_missions: set[str] = set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def _send(self, code: int, obj: dict) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            time.sleep(delay_s)
            if self.path == "/v1/ping":
                self._send(200, {"ok": True, "pi_time_ms": 123})
            else:
                self._send(404, {"error": "not_found"})

        def do_POST(self) -> None:
            time.sleep(delay_s)
            if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                return self._send(401, {"error": "unauthorized"})
            raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path == "/v1/mission":
                digest = hashlib.sha256(raw).hexdigest()
                if self.headers.get("X-Mission-SHA256") != digest:
                    return self._send(400, {"error": "hash_mismatch"})
                try:
                    waypoints = [Waypoint(**item) for item in json.loads(raw)["waypoints"]]
                    if validate_waypoints(waypoints):
                        return self._send(422, {"error": "invalid_waypoints"})
                except (ValueError, TypeError, KeyError):
                    return self._send(422, {"error": "invalid_schema"})
                accepted_missions.add(digest)
                return self._send(200, {
                    "accepted": True, "sha256": digest, "stored": len(accepted_missions),
                })
            if self.path != "/v1/echo":
                return self._send(404, {"error": "not_found"})
            try:
                text = str(json.loads(raw)["text"])
            except (ValueError, KeyError):
                return self._send(400, {"error": "bad_request"})
            self._send(200, {"echo": text, "len": len(text)})

    return Handler


@pytest.fixture
def fake_pi():
    servers = []

    def start(delay_s: float = 0.0) -> int:
        server = _QuietServer(("127.0.0.1", 0), _make_handler(delay_s))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server.server_address[1]

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]  # đóng ngay: không ai lắng nghe


# ---- client ----
def test_ping_ok(fake_pi):
    with PiHttpClient("127.0.0.1", fake_pi()) as client:
        reply = client.ping()
    assert reply.data == {"ok": True, "pi_time_ms": 123}
    assert reply.latency_ms >= 0


def test_echo_returns_unicode_text(fake_pi):
    with PiHttpClient("127.0.0.1", fake_pi(), TOKEN) as client:
        assert client.echo("xin chào").data == {"echo": "xin chào", "len": 8}


def test_wrong_token_is_unauthorized(fake_pi):
    with PiHttpClient("127.0.0.1", fake_pi(), "sai") as client:
        with pytest.raises(PiError) as info:
            client.echo("x")
    assert info.value.kind == "unauthorized"


def test_mission_round_trip_and_repeat(fake_pi):
    digest = hashlib.sha256(MISSION_BODY).hexdigest()
    with PiHttpClient("127.0.0.1", fake_pi(), TOKEN) as client:
        for _ in range(2):
            assert client.send_mission(MISSION).data == {
                "accepted": True, "sha256": digest, "stored": 1,
            }


def test_slow_pi_times_out(fake_pi):
    port = fake_pi(delay_s=0.6)
    with PiHttpClient("127.0.0.1", port, TOKEN, read_timeout=0.1) as client:
        with pytest.raises(PiError) as info:
            client.ping()
    assert info.value.kind == "timeout"


def test_closed_port_fails_to_connect():
    # Linux từ chối ngay (unreachable); Windows có thể chờ hết timeout kết nối (timeout).
    with PiHttpClient("127.0.0.1", _closed_port(), connect_timeout=0.3) as client:
        with pytest.raises(PiError) as info:
            client.ping()
    assert info.value.kind in ("unreachable", "timeout")


def test_connection_refused_maps_to_unreachable(monkeypatch):
    import requests

    def refuse(*args, **kwargs):
        raise requests.ConnectionError("refused")

    with PiHttpClient("127.0.0.1", 8000) as client:
        monkeypatch.setattr(client._session, "request", refuse)
        with pytest.raises(PiError) as info:
            client.ping()
    assert info.value.kind == "unreachable"


def test_unknown_path_is_bad_response(fake_pi):
    with PiHttpClient("127.0.0.1", fake_pi()) as client:
        with pytest.raises(PiError) as info:
            client._call("GET", "/v1/khong-co")
    assert info.value.kind == "bad_response"


@pytest.mark.parametrize("host, port", [("", 8000), ("a b", 8000), ("1.2.3.4", 0), ("1.2.3.4", "x")])
def test_bad_config_rejected(host, port):
    with pytest.raises(PiError) as info:
        PiHttpClient(host, port)
    assert info.value.kind == "bad_config"


# ---- panel (cần PySide6, chạy offscreen) ----
@pytest.fixture
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.fixture
def panel_settings(tmp_path):
    from PySide6 import QtCore

    settings = QtCore.QSettings(str(tmp_path / "settings.ini"), QtCore.QSettings.Format.IniFormat)
    settings.setValue("pi/port", 9123)
    return settings


@pytest.fixture
def panel(qapp, panel_settings, monkeypatch):
    from PySide6 import QtWidgets

    from autonomous_robot_pc.communication.connection_service import ConnectionService
    from autonomous_robot_pc.connection_panel import ConnectionPanel

    monkeypatch.setenv("PI_API_TOKEN", "env-token")
    service = ConnectionService()
    widget = ConnectionPanel(service, settings=panel_settings)
    assert not widget.findChildren(QtWidgets.QSpinBox)
    assert widget.token_edit.text() == "env-token"
    assert widget.token_edit.echoMode() == QtWidgets.QLineEdit.EchoMode.Password
    widget.host_edit.setText("127.0.0.1")
    widget.token_edit.setText(TOKEN)
    yield widget
    service.shutdown()


@pytest.fixture
def mock_http(monkeypatch):
    from unittest.mock import Mock

    import requests

    def respond(method, url, *, headers, timeout, **kwargs):
        if method == "GET":
            status, data = 200, {"ok": True}
        elif headers.get("Authorization") != f"Bearer {TOKEN}":
            status, data = 401, {"error": "unauthorized"}
        else:
            text = kwargs["json"]["text"]
            status, data = 200, {"echo": text, "len": len(text)}
        response = requests.Response()
        response.status_code = status
        response.json = lambda: data
        return response

    request = Mock(side_effect=respond)
    monkeypatch.setattr(requests.Session, "request", request)
    return request


def _wait_idle(qapp, panel, timeout_s: float = 5.0) -> None:
    _wait_for(qapp, panel.test_button.isEnabled, timeout_s)


def _wait_for(qapp, condition, timeout_s: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition() and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    assert condition(), "Expected result did not reach the UI"


def test_panel_click_does_not_block_ui(qapp, panel, mock_http):
    states: list[tuple[str, str]] = []
    panel.link_state_changed.connect(lambda level, text: states.append((level, text)))
    respond = mock_http.side_effect
    worker_threads = []

    def record_thread(*args, **kwargs):
        worker_threads.append(threading.get_ident())
        return respond(*args, **kwargs)

    mock_http.side_effect = record_thread
    panel.test_button.click()
    assert not panel.test_button.isEnabled()
    _wait_idle(qapp, panel)

    assert len(worker_threads) == 1 and worker_threads[0] != threading.get_ident()
    assert states == [("ok", "CONNECTED")]
    assert "ping" in panel.result_label.text()
    assert mock_http.call_args.args == ("GET", "http://127.0.0.1:8000/v1/ping")


def test_panel_reports_wrong_token_and_unreachable(qapp, panel, mock_http):
    import requests

    states = []
    panel.link_state_changed.connect(lambda level, text: states.append((level, text)))
    response = requests.Response()
    response.status_code = 401
    mock_http.side_effect = None
    mock_http.return_value = response
    panel.test_button.click()
    _wait_idle(qapp, panel)

    mock_http.side_effect = requests.ConnectionError("refused")
    panel.test_button.click()
    _wait_idle(qapp, panel)
    assert states == [("warn", "AUTH FAILED"), ("down", "DOWN")]

def test_panel_remembers_address_but_not_token(qapp, panel, panel_settings, mock_http):
    from PySide6 import QtCore

    from autonomous_robot_pc.communication.connection_service import ConnectionService
    from autonomous_robot_pc.connection_panel import ConnectionPanel

    panel.test_button.click()
    _wait_idle(qapp, panel)

    saved = QtCore.QSettings(panel_settings.fileName(), QtCore.QSettings.Format.IniFormat)
    assert set(saved.allKeys()) == {"pi/host", "pi/port"}
    assert saved.value("pi/port", type=int) == 9123
    restored = ConnectionPanel(ConnectionService(), settings=saved)
    assert restored.host_edit.text() == "127.0.0.1"
    assert restored.token_edit.text() == "env-token"


@pytest.fixture
def dashboard(qapp, monkeypatch):
    from pathlib import Path

    from autonomous_robot_pc.gui import RobotApp

    monkeypatch.setenv("PI_API_TOKEN", TOKEN)
    window = RobotApp(Path(__file__).resolve().parents[2] / "config")
    window.pi_link.host_edit.setText("127.0.0.1")
    yield window
    window.close()
    qapp.processEvents()


def test_dashboard_blocks_invalid_waypoints(dashboard, mock_http):
    dashboard._on_pi_link_state("ok", "CONNECTED")
    dashboard.waypoints = [Waypoint(0, 0.0, 0.0, 0.0)]
    dashboard.send_mission_button.click()
    assert "finite positive target speed" in dashboard.mission_status.text()
    mock_http.assert_not_called()


@pytest.mark.parametrize(("outcome", "expected"), [
    ("accepted", "Mission accepted"),
    ("unauthorized", "Pi từ chối token (HTTP 401)"),
    ("forbidden", "Pi từ chối yêu cầu (HTTP 403)"),
    ("timeout", "Connection timed out"),
    ("wrong_hash", "Invalid reply from Pi"),
    ("missing_acceptance", "Invalid reply from Pi"),
    ("non_json", "Invalid reply from Pi"),
])
def test_dashboard_mission_results(qapp, dashboard, mock_http, outcome, expected):
    import requests
    from PySide6 import QtWidgets

    def respond(*args, **kwargs):
        if outcome == "timeout":
            raise requests.ReadTimeout()
        digest = hashlib.sha256(MISSION_BODY).hexdigest()
        response = requests.Response()
        response.status_code = {"unauthorized": 401, "forbidden": 403}.get(outcome, 200)
        if outcome != "non_json":
            response.json = lambda: {
                "accepted": outcome != "missing_acceptance",
                "sha256": "0" * 64 if outcome == "wrong_hash" else digest,
            }
        return response

    mock_http.side_effect = respond
    dashboard._on_pi_link_state("ok", "CONNECTED")
    dashboard.waypoints = MISSION.copy()
    dashboard.send_mission_button.click()
    assert dashboard.mission_status.text().startswith("Sending mission")
    assert not dashboard.send_mission_button.isEnabled()
    assert dashboard.pi_link.test_button.isEnabled()
    _wait_for(qapp, dashboard.send_mission_button.isEnabled)

    assert expected in dashboard.mission_status.text()
    if outcome == "accepted":
        assert dashboard.mission_status.text() == "Mission accepted"
        commands = {
            button.text(): button.isEnabled()
            for button in dashboard.findChildren(QtWidgets.QPushButton)
            if button.text() in {"ARM", "START", "STOP"}
        }
        assert commands == {"ARM": False, "START": False, "STOP": False}
    assert dashboard.send_mission_button.isEnabled()
    assert dashboard.pi_state.text() == "PI LINK: CONNECTED"
    assert mock_http.call_args.args == ("POST", "http://127.0.0.1:8000/v1/mission")
    assert mock_http.call_args.kwargs["data"] == MISSION_BODY
    assert mock_http.call_args.kwargs["headers"] == {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json",
        "X-Mission-SHA256": hashlib.sha256(MISSION_BODY).hexdigest(),
    }


def test_setup_controls_keep_height_and_scroll_at_minimum_size(qapp, dashboard):
    from PySide6 import QtWidgets

    dashboard.show()
    for size in (dashboard.size(), dashboard.minimumSize()):
        dashboard.resize(size)
        qapp.processEvents()
        scroll = dashboard.setup_scroll
        calibration = next(
            group for group in scroll.widget().findChildren(QtWidgets.QGroupBox)
            if group.title() == "FLOOR CALIBRATION"
        )
        controls = calibration.findChildren(QtWidgets.QPushButton)
        controls += calibration.findChildren(QtWidgets.QDoubleSpinBox)
        for widget in controls:
            assert widget.height() >= widget.minimumSizeHint().height()
        scroll.ensureWidgetVisible(dashboard.send_mission_button)
        qapp.processEvents()
        button = dashboard.send_mission_button
        position = button.mapTo(scroll.viewport(), button.rect().center())
        assert scroll.viewport().rect().contains(position)
    assert scroll.verticalScrollBar().maximum() > 0


@pytest.fixture
def demo_dashboard(qapp, dashboard, monkeypatch):
    import requests

    def unexpected_network(*args, **kwargs):
        pytest.fail("Demo attempted an actual network request")

    monkeypatch.setattr(requests.Session, "request", unexpected_network)
    monkeypatch.setattr(dashboard, "_start_pose_log", lambda: None)
    dashboard.pi_link.host_edit.setText("192.0.2.42")
    dashboard.pi_link.token_edit.setText("configured-real-token")
    dashboard.start_demo()
    assert dashboard.pi_link.token_edit.text() == "abc123"
    dashboard.pi_link.test_button.click()
    _wait_idle(qapp, dashboard.pi_link)
    assert dashboard.pi_state.text() == "PI LINK: CONNECTED"
    assert not any(button.isEnabled() for button in dashboard.robot_command_buttons.values())
    dashboard.demo_motor_up.setChecked(True)
    dashboard.demo_camera_up.setChecked(True)
    return dashboard


def test_demo_links_reset_only_from_failed_pi_test(qapp, demo_dashboard):
    dashboard = demo_dashboard
    dashboard.demo_motor_up.setChecked(False)
    assert dashboard.pi_state.text() == "PI LINK: CONNECTED"
    assert dashboard._pi_camera_connected
    assert not any(button.isEnabled() for button in dashboard.robot_command_buttons.values())
    dashboard.demo_motor_up.setChecked(True)
    dashboard.demo_camera_up.setChecked(False)
    assert dashboard.pi_state.text() == "PI LINK: CONNECTED"
    assert dashboard.motor_state.text() == "MOTOR LINK: CONNECTED"
    assert all(button.isEnabled() for button in dashboard.robot_command_buttons.values())
    dashboard.demo_camera_up.setChecked(True)
    generation = dashboard._pi_link_generation
    dashboard.demo_pi_up.setChecked(False)
    dashboard.pi_link.test_button.click()
    _wait_idle(qapp, dashboard.pi_link)
    assert dashboard.pi_state.text() == "PI LINK: DOWN"
    assert dashboard.motor_state.text() == "MOTOR LINK: DISCONNECTED"
    assert not dashboard._pi_camera_connected
    assert not any(button.isEnabled() for button in dashboard.robot_command_buttons.values())
    assert dashboard.camera_source == "DEMO"
    assert dashboard.camera_phase in {"opening", "live"}
    dashboard.demo_motor_up.setChecked(True)
    dashboard.demo_camera_up.setChecked(True)
    assert dashboard.pi_state.text() == "PI LINK: DOWN"
    assert dashboard.motor_state.text() == "MOTOR LINK: DISCONNECTED"
    assert not dashboard._pi_camera_connected
    assert not any(button.isEnabled() for button in dashboard.robot_command_buttons.values())

    dashboard.demo_pi_up.setChecked(True)
    dashboard.pi_link.test_button.click()
    _wait_idle(qapp, dashboard.pi_link)
    assert dashboard.pi_state.text() == "PI LINK: CONNECTED"
    dashboard._on_motor_link_state(True, link_generation=generation)
    dashboard._on_pi_camera_state(True, link_generation=generation)
    assert dashboard.motor_state.text() == "MOTOR LINK: DISCONNECTED"
    assert not dashboard._pi_camera_connected
    assert not any(button.isEnabled() for button in dashboard.robot_command_buttons.values())
    assert not dashboard.demo_motor_up.isChecked()
    assert not dashboard.demo_camera_up.isChecked()
    dashboard.demo_motor_up.setChecked(True)
    dashboard.demo_camera_up.setChecked(True)
    assert dashboard.motor_state.text() == "MOTOR LINK: CONNECTED"
    assert dashboard._pi_camera_connected
    assert all(button.isEnabled() for button in dashboard.robot_command_buttons.values())


def test_demo_mission_requires_pi_link(qapp, demo_dashboard, monkeypatch):
    dashboard = demo_dashboard
    dashboard.waypoints = MISSION.copy()
    button = dashboard.send_mission_button
    assert button.isEnabled()
    dashboard.demo_pi_up.setChecked(False)
    dashboard.pi_link.test_button.click()
    _wait_idle(qapp, dashboard.pi_link)
    assert dashboard.pi_state.text() == "PI LINK: DOWN"
    assert dashboard.pi_link.token_edit.text() == "abc123"
    assert not button.isEnabled()
    from unittest.mock import Mock

    submit = Mock()
    monkeypatch.setattr(dashboard.mission_service, "submit", submit)
    button.click()
    dashboard.send_mission()
    submit.assert_not_called()

    dashboard.demo_pi_up.setChecked(True)
    dashboard.pi_link.test_button.click()
    _wait_idle(qapp, dashboard.pi_link)
    assert button.isEnabled()
    assert not dashboard._motor_connected


def test_demo_command_http_contract(qapp, demo_dashboard, monkeypatch):
    import requests

    dashboard = demo_dashboard
    transport_type = type(dashboard.command_service.transport)
    respond = transport_type.__call__
    calls = []

    def record(transport, method, url, **kwargs):
        calls.append((method, url, kwargs["headers"], kwargs["json"]))
        if len(calls) == 6:
            raise requests.ReadTimeout()
        return respond(transport, method, url, **kwargs)

    monkeypatch.setattr(transport_type, "__call__", record)
    assert dashboard.demo_command_scenario.currentData() == 202
    for command, status, expected in (
        ("ARM", 202, "Pi accepted ARM (HTTP 202)"),
        ("START", 202, "Pi accepted START (HTTP 202)"),
        ("STOP", 202, "Pi accepted STOP (HTTP 202)"),
        ("STOP", 403, "HTTP 403"),
        ("STOP", 404, "endpoint unavailable (HTTP 404)"),
        ("STOP", 202, "timed out"),
    ):
        selector = dashboard.demo_command_scenario
        selector.setCurrentIndex(selector.findData(status))
        button = dashboard.robot_command_buttons[command]
        button.click()
        assert not any(other.isEnabled() for other in dashboard.robot_command_buttons.values())
        button.click()
        _wait_for(qapp, button.isEnabled)
        assert dashboard.command_status.text().startswith("Simulated")
        assert expected in dashboard.command_status.text()
    assert calls == [
        ("POST", "http://127.0.0.1:8000/v1/commands",
         {"Authorization": "Bearer abc123"}, {"command": command})
        for command in ("ARM", "START", "STOP", "STOP", "STOP", "STOP")
    ]


def test_demo_write_token_validation_and_restore(qapp, demo_dashboard, monkeypatch):
    dashboard = demo_dashboard
    dashboard.waypoints = MISSION.copy()
    token_edit = dashboard.pi_link.token_edit
    arm = dashboard.robot_command_buttons["ARM"]
    mission = dashboard.send_mission_button
    transport_type = type(dashboard.command_service.transport)
    respond = transport_type.__call__
    writes = []

    def record(transport, method, url, **kwargs):
        if method == "POST":
            writes.append((url, kwargs["headers"].get("Authorization")))
        return respond(transport, method, url, **kwargs)

    monkeypatch.setattr(transport_type, "__call__", record)
    for token in ("", "   "):
        token_edit.setText(token)
        for button, label in ((arm, dashboard.command_status), (mission, dashboard.mission_status)):
            button.click()
            assert button.isEnabled()
            assert label.text() == "Nhập token Raspberry Pi"
    assert writes == []

    token_edit.setText("invalid-demo-token")
    selector = dashboard.demo_command_scenario
    selector.setCurrentIndex(selector.findData(403))
    dashboard.pi_link.test_button.click()
    _wait_idle(qapp, dashboard.pi_link)
    assert token_edit.text() == "invalid-demo-token"
    states = (dashboard.pi_state.text(), dashboard.motor_state.text(), dashboard.camera_state.text())
    for button, label in ((arm, dashboard.command_status), (mission, dashboard.mission_status)):
        button.click()
        _wait_for(qapp, button.isEnabled)
        assert "Pi từ chối token (HTTP 401)" in label.text()
        assert "invalid-demo-token" not in label.text()
    assert writes == [
        ("http://127.0.0.1:8000/v1/commands", "Bearer invalid-demo-token"),
        ("http://127.0.0.1:8000/v1/mission", "Bearer invalid-demo-token"),
    ]

    token_edit.setText("abc123")
    mission.click()
    _wait_for(qapp, mission.isEnabled)
    assert dashboard.mission_status.text() == "Mission accepted"
    for status, expected in ((403, "Pi từ chối yêu cầu"), (404, "endpoint unavailable")):
        selector.setCurrentIndex(selector.findData(status))
        arm.click()
        _wait_for(qapp, arm.isEnabled)
        assert expected in dashboard.command_status.text()
        assert f"HTTP {status}" in dashboard.command_status.text()
        assert (dashboard.pi_state.text(), dashboard.motor_state.text(),
                dashboard.camera_state.text()) == states
        assert dashboard._pi_camera_connected
    dashboard.close_camera()
    assert token_edit.text() == "configured-real-token"


def test_motor_column_scrolls_without_clipping(qapp, demo_dashboard):
    from PySide6 import QtCore

    dashboard = demo_dashboard
    dashboard.show()
    scroll = dashboard.motor_scroll
    for demo in (True, False):
        if not demo:
            dashboard.close_camera()
        for size in (QtCore.QSize(1500, 840), dashboard.minimumSize()):
            dashboard.resize(size)
            for message in (
                "Pi accepted STOP.",
                "The simulated Pi rejected the request. " * 8,
            ):
                dashboard.command_status.setText(message)
                qapp.processEvents()
                assert scroll.horizontalScrollBar().maximum() == 0
                assert scroll.widget().width() <= scroll.viewport().width()
                assert dashboard.motor_canvas.height() >= 280
                label = dashboard.command_status
                assert label.height() >= label.heightForWidth(label.width())
                assert dashboard.demo_links.isVisible() == demo
                if demo and size == dashboard.minimumSize():
                    assert scroll.verticalScrollBar().maximum() > 0
                widgets = [
                    dashboard.motor_canvas, dashboard.motor_pose,
                    dashboard.robot_command_buttons["STOP"], label,
                ]
                if demo:
                    widgets += [
                        dashboard.demo_pi_up, dashboard.demo_motor_up,
                        dashboard.demo_camera_up, dashboard.demo_command_scenario,
                    ]
                previous_bottom = -1
                for widget in widgets:
                    assert widget.width() >= widget.minimumSizeHint().width()
                    top = widget.mapTo(scroll.widget(), widget.rect().topLeft()).y()
                    assert top > previous_bottom
                    previous_bottom = top + widget.height() - 1
                    scroll.ensureWidgetVisible(widget, 0, 0)
                    qapp.processEvents()
                    position = widget.mapTo(scroll.viewport(), widget.rect().center())
                    assert scroll.viewport().rect().contains(position)


@pytest.mark.parametrize("held", ["ping", "mission", "commands"])
def test_demo_http_tasks_overlap_and_preview_advances(qapp, demo_dashboard, held):
    dashboard = demo_dashboard
    dashboard.waypoints = MISSION.copy()
    service = dashboard.connection_service
    transport = service.transport
    started = {name: threading.Event() for name in ("ping", "mission", "commands")}
    release = threading.Event()
    finished_held = threading.Event()

    def hold(method, url, **kwargs):
        name = url.rsplit("/", 1)[-1]
        started[name].set()
        if name == held:
            assert release.wait(10)
            finished_held.set()
        return transport(method, url, **kwargs)

    clicks = {
        "ping": dashboard.pi_link.test_button,
        "mission": dashboard.send_mission_button,
        "commands": dashboard.robot_command_buttons["ARM"],
    }
    for task_service in (service, dashboard.mission_service, dashboard.command_service):
        task_service.transport = hold
    try:
        clicks[held].click()
        _wait_for(qapp, started[held].is_set)
        for name, button in clicks.items():
            if name != held:
                assert button.isEnabled()
                button.click()
                _wait_for(qapp, started[name].is_set)
        _wait_for(qapp, lambda: dashboard.camera_phase == "live")
        frame = dashboard.camera_view.pixmap().cacheKey()
        _wait_for(qapp, lambda: dashboard.camera_view.pixmap().cacheKey() != frame)
        assert not finished_held.is_set()
        assert not clicks[held].isEnabled()
    finally:
        release.set()
    _wait_for(qapp, lambda: all(button.isEnabled() for button in clicks.values()))
