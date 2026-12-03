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
@pytest.mark.parametrize("terminal", ["unconfirmed", "executed", "failed", "wrong_id"])
def test_stop_result_lookup_preserves_the_level_of_ack(terminal):
    import requests

    command_id = "1" * 32
    calls = []

    def transport(method, url, **kwargs):
        response = requests.Response()
        calls.append((method, url, kwargs))
        if method == "POST":
            response.status_code = 202
            data = {"accepted": True, "command_id": command_id}
        else:
            response.status_code = 200
            mismatched = terminal == "wrong_id" and len(calls) == 3
            data = {
                "command": "STOP", "command_id": "2" * 32 if mismatched else command_id,
                "seq": 12,
                "state": "frame_received" if len(calls) == 2 else "executed" if mismatched else terminal,
                "frame_ack": True,
                "error": "ack_timeout" if terminal == "unconfirmed" else None,
            }
        response._content = json.dumps(data).encode()
        return response

    with PiHttpClient("127.0.0.1", 8000, TOKEN, transport=transport) as client:
        result = client.send_command("STOP")
    expected = "unconfirmed" if terminal == "wrong_id" else terminal
    assert result.status_code == 202 and result.data["state"] == expected
    assert result.data["seq"] == 12 and result.data["frame_ack"] is True
    assert [method for method, _, _ in calls] == ["POST", "GET", "GET"]
    assert all(kw["headers"] == {"Authorization": f"Bearer {TOKEN}"} for _, _, kw in calls)
    assert all(url.endswith("/" + command_id) for _, url, _ in calls[1:])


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


def test_manual_ping_supersedes_pending_credentials(qapp, panel, mock_http):
    import requests

    started, release = threading.Event(), threading.Event()
    calls = []
    states = []

    def respond(method, url, **kwargs):
        calls.append((method, url, kwargs["headers"], kwargs["timeout"]))
        if len(calls) == 1:
            started.set()
            assert release.wait(5)
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"ok":true}'
        return response

    mock_http.side_effect = respond
    panel.link_state_changed.connect(lambda *state: states.append(state))
    panel.test_button.click()
    try:
        _wait_for(qapp, started.is_set)
        assert not panel.ping_timer.isActive()
        for host, token in (("192.0.2.1", "discarded"), ("192.0.2.2", "latest")):
            panel.host_edit.setText(host)
            panel.token_edit.setText(token)
            panel.test_button.click()
        assert len(calls) == 1
        assert states == []
    finally:
        release.set()
    _wait_idle(qapp, panel)
    assert states == [("ok", "CONNECTED")]
    assert calls[-1] == (
        "GET", "http://192.0.2.2:8000/v1/ping", {"Authorization": "Bearer latest"}, (0.35, 0.65),
    )
    assert len(calls) == 2
    assert panel.ping_timer.isActive()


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
    assert not panel.ping_timer.isActive()


@pytest.mark.parametrize(("status", "body"), [(404, b""), (200, b'{"ok":false}')])
def test_bad_ping_contract_does_not_start_monitor(qapp, panel, mock_http, status, body):
    import requests

    response = requests.Response()
    response.status_code = status
    response._content = body
    mock_http.side_effect = None
    mock_http.return_value = response
    states = []
    panel.link_state_changed.connect(lambda *state: states.append(state))
    panel.test_button.click()
    _wait_idle(qapp, panel)
    assert states == [("warn", "ERROR")]
    assert not panel.ping_timer.isActive()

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


def test_normal_dashboard_over_simulator_http(qapp, dashboard, monkeypatch, tmp_path):
    from pathlib import Path

    from autonomous_robot_pc.communication import connection_service

    workspace = Path(__file__).resolve().parents[2] / "RaspberryPi" / "Workspace"
    monkeypatch.syspath_prepend(str(workspace))
    from http_server import PiHttpServer
    from mission_store import MissionStore
    from simulate_stm32 import SimulatedStm32

    class SimulatedHeartbeat:
        age_ms = None

        def heartbeat_ack_age_ms(self):
            return self.age_ms

    heartbeat = SimulatedHeartbeat()
    simulator = SimulatedStm32(heartbeat)
    command_entered = threading.Event()
    release = threading.Event()

    def command(name):
        command_entered.set()
        release.wait(2)
        return simulator.command(name)

    with PiHttpServer(
        ("127.0.0.1", 0), TOKEN, heartbeat.heartbeat_ack_age_ms,
        command_backend=command, mission_store=MissionStore(tmp_path),
        read_motor_telemetry=simulator.telemetry, simulated=True,
    ) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            # The dashboard keeps its real HTTP transport and normal mode.
            monkeypatch.setattr(connection_service, "PI_API_PORT", server.server_port)
            assert not dashboard.demo_mode
            dashboard.waypoints = MISSION.copy()
            dashboard.pi_link.test_button.click()
            _wait_idle(qapp, dashboard.pi_link)
            assert dashboard._pi_connected and not dashboard._motor_connected
            assert not dashboard.robot_command_buttons["STOP"].isEnabled()
            heartbeat.age_ms = 10
            _wait_for(qapp, dashboard.robot_command_buttons["STOP"].isEnabled)
            dashboard.robot_command_buttons["STOP"].click()
            _wait_for(qapp, command_entered.is_set)
            simulator.publish("normal")
            dashboard.pi_link.test_button.click()
            dashboard.send_mission_button.click()
            _wait_idle(qapp, dashboard.pi_link)
            _wait_for(qapp, lambda: dashboard.mission_status.text() == "Mission accepted")
            _wait_for(qapp, lambda: dashboard._motor_connected)
            _wait_for(qapp, lambda: dashboard.motor_value_labels["FL"].text() != "—")
            assert dashboard._command_busy
            release.set()
            _wait_for(qapp, lambda: dashboard.command_status.text().startswith("Simulated"))
            assert "HTTP 202" in dashboard.command_status.text()
            assert len(list(tmp_path.glob("*.json"))) == 1
        finally:
            release.set()
            server.shutdown()
            thread.join()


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
    assert not dashboard.robot_command_buttons["STOP"].isEnabled()
    assert not dashboard.robot_command_buttons["START"].isEnabled()
    dashboard.demo_motor_up.setChecked(True)
    dashboard.demo_camera_up.setChecked(True)
    _wait_for(qapp, lambda: dashboard._motor_connected)
    return dashboard


@pytest.mark.parametrize("lost_link", ["pi", "motor"])
def test_demo_motor_telemetry_clears_until_new_sample(qapp, demo_dashboard, lost_link):
    dashboard = demo_dashboard
    values = dashboard.motor_value_labels
    notes = dashboard.motor_note_labels

    def readings():
        return {wheel: label.text() for wheel, label in values.items()}

    empty = dict.fromkeys(("FL", "FR", "RL", "RR"), "—")
    assert readings() == empty
    dashboard.frame_timer.stop()
    header = (dashboard.pi_state.text(), dashboard.motor_state.text(), dashboard.camera_state.text())
    assert dashboard.telemetry_timer.isActive()
    _wait_for(qapp, lambda: readings()["RR"] == "-35.2 rpm")
    assert readings() == {"FL": "18 rpm", "FR": "-24 rpm", "RL": "36.5 rpm", "RR": "-35.2 rpm"}
    selector = dashboard.demo_telemetry_scenario
    selector.setCurrentIndex(selector.findData("zero"))
    _wait_for(qapp, lambda: readings()["RR"] == "0 rpm")
    assert readings() == {"FL": "19 rpm", "FR": "-25 rpm", "RL": "37.5 rpm", "RR": "0 rpm"}
    assert notes["FL"].text() == notes["FR"].text() == ""
    selector.setCurrentIndex(selector.findData("rear_only"))
    _wait_for(qapp, lambda: readings()["FL"] == "—")
    assert readings() == {**empty, "RL": "38.5 rpm", "RR": "-37.2 rpm"}
    assert notes["FL"].text() == notes["FR"].text() == "No telemetry"
    assert notes["RR"].text() == ""
    assert (dashboard.pi_state.text(), dashboard.motor_state.text(),
            dashboard.camera_state.text()) == header
    assert all(control.isEnabled() for control in dashboard.robot_command_buttons.values())

    generation = dashboard._pi_link_generation
    if lost_link == "pi":
        dashboard.demo_pi_up.setChecked(False)
        dashboard.pi_link.test_button.click()
        _wait_idle(qapp, dashboard.pi_link)
        assert dashboard.pi_state.text() == "PI LINK: DOWN"
    else:
        dashboard.demo_motor_up.setChecked(False)
        _wait_for(qapp, lambda: not dashboard._motor_connected)
    assert readings() == empty
    assert not dashboard.telemetry_timer.isActive()
    dashboard._poll_motor_telemetry()
    assert readings() == empty
    assert all(label.text() == "No telemetry" for label in notes.values())

    if lost_link == "pi":
        dashboard.demo_pi_up.setChecked(True)
        dashboard.pi_link.test_button.click()
        _wait_idle(qapp, dashboard.pi_link)
    dashboard.demo_motor_up.setChecked(True)
    assert readings() == empty
    if lost_link == "pi":
        dashboard._on_motor_telemetry_received({"RL": 999}, generation)
        assert readings() == empty
    selector.setCurrentIndex(selector.findData("zero"))
    _wait_for(qapp, lambda: readings()["RR"] == "0 rpm")
    dashboard.close_camera()
    assert readings() == empty


def test_motor_telemetry_signal_is_queued_and_invalid_readings_clear(dashboard, qapp):
    dashboard.frame_timer.stop()
    dashboard._on_pi_link_state("ok", "CONNECTED")
    dashboard._on_motor_link_state(True)
    dashboard.telemetry_timer.stop()
    generation = dashboard._pi_link_generation
    values = dashboard.motor_value_labels
    worker = threading.Thread(
        target=dashboard.motor_telemetry_received.emit,
        args=({"FL": 12, "FR": -2, "RL": 35, "RR": 0}, generation),
    )
    worker.start()
    worker.join()
    assert values["FL"].text() == "—"
    _wait_for(qapp, lambda: values["FL"].text() == "12 rpm")
    assert values["FR"].text() == "-2 rpm"
    assert values["RR"].text() == "0 rpm"
    dashboard._on_motor_telemetry_received(
        {"FR": True, "RL": float("nan"), "RR": "invalid"}, generation
    )
    assert all(label.text() == "—" for label in values.values())
    dashboard._on_motor_telemetry_received({"RR": float("inf")}, generation)
    assert values["RR"].text() == "—"


def test_real_mode_motor_telemetry_maps_all_wheels_and_clears_missing(
    qapp, dashboard, mock_http, monkeypatch,
):
    import requests

    monkeypatch.setattr(dashboard.pi_link, "_save_address", lambda host: None)
    payloads = iter((
        {"sample_id": 10, "age_ms": 80, "wheel_rpm": {"RR": -4.5, "FL": 0, "RL": 12, "FR": -2}},
        {"sample_id": 11, "age_ms": 80, "wheel_rpm": {"RR": 8, "FL": 1, "RL": 0}},
        {"sample_id": 12, "age_ms": 80, "wheel_rpm": {"RR": -9, "RL": 3}},
    ))

    def respond(method, url, **kwargs):
        assert method == "GET"
        assert kwargs["headers"] == {"Authorization": f"Bearer {TOKEN}"}
        if url.endswith("/v1/ping"):
            data = {"ok": True}
        elif url.endswith("/v1/status"):
            data = {"motor_link": {"online": True, "heartbeat_ack_age_ms": 84}}
        else:
            data = next(payloads)
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(data).encode("utf-8")
        return response

    mock_http.side_effect = respond
    dashboard.pi_link.test_button.click()
    _wait_idle(qapp, dashboard.pi_link)
    assert not dashboard.demo_mode
    assert dashboard.telemetry_service.transport is None
    assert not dashboard.telemetry_timer.isActive()
    _wait_for(qapp, lambda: dashboard._motor_connected)
    assert dashboard.telemetry_timer.isActive()
    values = dashboard.motor_value_labels
    notes = dashboard.motor_note_labels
    for expected in (
        {"FL": "0 rpm", "FR": "-2 rpm", "RL": "12 rpm", "RR": "-4.5 rpm"},
        {"FL": "1 rpm", "FR": "—", "RL": "0 rpm", "RR": "8 rpm"},
        {"FL": "—", "FR": "—", "RL": "3 rpm", "RR": "-9 rpm"},
    ):
        _wait_for(qapp, lambda: values["RR"].text() == expected["RR"])
        assert {wheel: label.text() for wheel, label in values.items()} == expected
        assert {wheel: label.text() for wheel, label in notes.items()} == {
            wheel: "No telemetry" if rpm == "—" else "" for wheel, rpm in expected.items()
        }
    dashboard.telemetry_timer.stop()
    assert [call.args[1] for call in mock_http.call_args_list
            if call.args[1].endswith("/v1/telemetry/motors")] == [
        "http://127.0.0.1:8000/v1/telemetry/motors",
    ] * 3


def test_demo_timer_polls_and_updates_all_four_wheels(qapp, demo_dashboard):
    dashboard = demo_dashboard
    dashboard.frame_timer.stop()
    service = dashboard.telemetry_service
    transport = service.transport
    requests = []
    displayed = []

    def record(method, url, **kwargs):
        requests.append((time.monotonic(), method, url))
        return transport(method, url, **kwargs)

    def capture(*_args):
        displayed.append(tuple(label.text() for label in dashboard.motor_value_labels.values()))
        if len(displayed) == 3:
            dashboard.telemetry_timer.stop()

    service.transport = record
    service.finished.connect(capture)
    assert dashboard.telemetry_timer.isActive()
    assert dashboard.telemetry_timer.interval() == 500
    _wait_for(qapp, lambda: len(displayed) == 3)
    assert [(method, url) for _, method, url in requests] == [
        ("GET", "http://127.0.0.1:8000/v1/telemetry/motors")
    ] * 3
    times = [started for started, _, _ in requests]
    assert all(0.30 <= second - first <= 0.85 for first, second in zip(times, times[1:]))
    assert displayed == [
        ("18 rpm", "-24 rpm", "36.5 rpm", "-35.2 rpm"),
        ("19 rpm", "-25 rpm", "37.5 rpm", "-36.2 rpm"),
        ("20 rpm", "-26 rpm", "38.5 rpm", "-37.2 rpm"),
    ]


def test_telemetry_parser_validates_metadata_and_wheels():
    from autonomous_robot_pc.communication.http_client import _parse_motor_telemetry

    payload = {
        "sample_id": 42, "age_ms": 80,
        "wheel_rpm": {"FL": True, "RL": -35.2, "RR": 0},
    }
    reading = _parse_motor_telemetry(payload, 10.0)
    assert reading.sample_id == 42
    assert reading.sampled_at == pytest.approx(9.92)
    assert reading.rpm == {"FL": None, "FR": None, "RL": -35.2, "RR": 0}
    for invalid in ({"sample_id": True}, {"age_ms": float("inf")}, {"wheel_rpm": []}):
        with pytest.raises(PiError, match="Invalid motor telemetry metadata"):
            _parse_motor_telemetry({**payload, **invalid}, 10.0)


def test_demo_telemetry_status_and_404_retry(qapp, demo_dashboard, monkeypatch):
    import requests as http

    dashboard = demo_dashboard
    dashboard.frame_timer.stop()
    status = dashboard.motor_telemetry_status
    selector = dashboard.demo_telemetry_scenario
    rr = dashboard.motor_value_labels["RR"]
    transport_type = type(dashboard.telemetry_service.transport)
    respond = transport_type.__call__
    requests = []
    reject_telemetry = False

    def record(transport, method, url, **kwargs):
        if url.endswith("/v1/telemetry/motors"):
            requests.append((method, url, kwargs["headers"]))
            if reject_telemetry:
                response = http.Response()
                response.status_code = 401
                return response
        return respond(transport, method, url, **kwargs)

    monkeypatch.setattr(transport_type, "__call__", record)
    _wait_for(qapp, lambda: rr.text() != "—")
    selector.setCurrentIndex(selector.findData("empty"))
    _wait_for(qapp, lambda: rr.text() == "—")
    assert status.text() == ""
    assert requests[0] == (
        "GET", "http://127.0.0.1:8000/v1/telemetry/motors",
        {"Authorization": "Bearer abc123"},
    )
    selector.setCurrentIndex(selector.findData("stale"))
    _wait_for(qapp, lambda: status.text() == "Telemetry quá hạn")
    selector.setCurrentIndex(selector.findData("unsupported"))
    reject_telemetry = True
    _wait_for(qapp, lambda: "HTTP 401" in status.text())
    reject_telemetry = False
    _wait_for(qapp, lambda: status.text() == "Telemetry chưa được hỗ trợ")
    assert not dashboard.telemetry_timer.isActive()
    count = len(requests)
    selector.setCurrentIndex(selector.findData("normal"))
    dashboard._poll_motor_telemetry()
    assert len(requests) == count
    assert not dashboard.telemetry_timer.isActive()
    dashboard.pi_link.test_button.click()
    _wait_idle(qapp, dashboard.pi_link)
    _wait_for(qapp, lambda: rr.text() != "—")
    assert dashboard.pi_state.text() == "PI LINK: CONNECTED"
    assert dashboard.motor_state.text() == "MOTOR LINK: CONNECTED"
    assert all(button.isEnabled() for button in dashboard.robot_command_buttons.values())


def test_duplicate_motor_sample_does_not_extend_expiry(qapp, demo_dashboard, monkeypatch):
    import autonomous_robot_pc.gui as gui

    dashboard = demo_dashboard
    dashboard.frame_timer.stop()
    monkeypatch.setattr(gui, "MOTOR_TELEMETRY_MAX_AGE_MS", 180)
    transport = dashboard.telemetry_service.transport
    monkeypatch.setattr(transport, "_motor_telemetry", lambda: (
        200, {"sample_id": 1, "age_ms": 0, "wheel_rpm": {"RR": 15}}
    ))
    dashboard.telemetry_timer.setInterval(30)
    _wait_for(qapp, lambda: dashboard.motor_value_labels["RR"].text() == "15 rpm")
    _wait_for(qapp, lambda: dashboard.motor_telemetry_status.text() == "Telemetry quá hạn")
    assert dashboard.motor_value_labels["RR"].text() == "—"


@pytest.mark.parametrize("invalidate", ["motor", "pi", "host", "token", "exit"])
def test_pending_telemetry_is_isolated_and_old_reply_is_discarded(
    qapp, demo_dashboard, invalidate,
):
    dashboard = demo_dashboard
    dashboard.waypoints = MISSION.copy()
    service = dashboard.telemetry_service
    transport = service.transport
    started, release, idle = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def hold(method, url, **kwargs):
        calls.append(url)
        started.set()
        assert release.wait(10)
        return transport(method, url, **kwargs)

    service.transport = hold
    service.busy_changed.connect(lambda busy: None if busy else idle.set())
    try:
        _wait_for(qapp, started.is_set)
        held_until = time.monotonic() + dashboard.telemetry_timer.interval() / 1000 + 0.2
        dashboard.send_mission_button.click()
        dashboard.robot_command_buttons["ARM"].click()
        _wait_for(qapp, lambda: dashboard.mission_status.text() == "Mission accepted")
        _wait_for(qapp, lambda: "HTTP 202" in dashboard.command_status.text())
        _wait_for(qapp, lambda: dashboard.camera_phase == "live")
        frame = dashboard.camera_view.pixmap().cacheKey()
        _wait_for(qapp, lambda: dashboard.camera_view.pixmap().cacheKey() != frame)
        _wait_for(qapp, lambda: time.monotonic() >= held_until)
        assert len(calls) == 1
        assert not idle.is_set()
        if invalidate == "motor":
            dashboard.demo_motor_up.setChecked(False)
            _wait_for(qapp, lambda: not dashboard._motor_connected)
        elif invalidate == "pi":
            dashboard.demo_pi_up.setChecked(False)
            dashboard.pi_link.test_button.click()
            _wait_idle(qapp, dashboard.pi_link)
        elif invalidate == "host":
            dashboard.pi_link.host_edit.setText("192.0.2.43")
        elif invalidate == "token":
            dashboard.pi_link.token_edit.setText("different")
        else:
            dashboard.close_camera()
        if invalidate in {"motor", "pi", "exit"}:
            assert not dashboard.telemetry_timer.isActive()
        dashboard.telemetry_timer.stop()
    finally:
        release.set()
    _wait_for(qapp, idle.is_set)
    assert len(calls) == 1
    assert all(label.text() == "—" for label in dashboard.motor_value_labels.values())


def test_periodic_demo_ping_threshold_and_recovery(qapp, demo_dashboard, monkeypatch, caplog):
    import logging
    from unittest.mock import Mock

    import autonomous_robot_pc.connection_panel as connection_panel

    dashboard = demo_dashboard
    panel = dashboard.pi_link
    caplog.set_level(logging.INFO, logger=connection_panel.LOG.name)
    monkeypatch.setattr(connection_panel, "PING_CONNECTED_MS", 120)
    monkeypatch.setattr(connection_panel, "PING_RETRY_MS", 180)
    reset = Mock(wraps=dashboard._on_motor_link_state)
    monkeypatch.setattr(dashboard, "_on_motor_link_state", reset)
    frame_source = dashboard.camera_source
    panel.ping_timer.start(120)

    dashboard.demo_pi_up.setChecked(False)
    _wait_for(qapp, lambda: panel._failures == 2)
    assert dashboard.pi_state.text() == "PI LINK: CONNECTED"
    assert reset.call_count == 0
    dashboard.demo_pi_up.setChecked(True)
    _wait_for(qapp, lambda: panel._failures == 0)
    dashboard.demo_pi_up.setChecked(False)
    _wait_for(qapp, lambda: dashboard.pi_state.text() == "PI LINK: DOWN")
    assert panel._failures == 3
    assert panel.ping_timer.interval() == 180
    assert reset.call_count == 1
    assert dashboard.motor_state.text() == "MOTOR LINK: DISCONNECTED"
    assert not dashboard._pi_camera_connected
    assert dashboard.camera_source == frame_source
    assert not dashboard.telemetry_timer.isActive()
    assert all(label.text() == "—" for label in dashboard.motor_value_labels.values())
    assert not dashboard.send_mission_button.isEnabled()
    assert not any(button.isEnabled() for button in dashboard.robot_command_buttons.values())
    _wait_for(qapp, lambda: panel._failures >= 4)
    assert reset.call_count == 1

    dashboard.demo_pi_up.setChecked(True)
    _wait_for(qapp, lambda: dashboard.pi_state.text() == "PI LINK: CONNECTED")
    assert panel.ping_timer.interval() == 120
    assert not dashboard._motor_connected
    assert not dashboard._pi_camera_connected
    assert not dashboard.telemetry_timer.isActive()
    assert dashboard.send_mission_button.isEnabled()
    assert reset.call_count == 1
    assert caplog.text.count("PI LINK down:") == 1
    assert "PI LINK recovered:" in caplog.text
    assert "abc123" not in caplog.text
    assert "configured-real-token" not in caplog.text
    assert "Bearer" not in caplog.text


def test_periodic_ping_busy_is_independent_and_stale_on_demo_exit(qapp, demo_dashboard):
    dashboard = demo_dashboard
    dashboard.waypoints = MISSION.copy()
    panel = dashboard.pi_link
    service = dashboard.connection_service
    transport = service.transport
    started, release, idle = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def hold(method, url, **kwargs):
        calls.append(url)
        started.set()
        assert release.wait(5)
        return transport(method, url, **kwargs)

    service.transport = hold
    service.busy_changed.connect(lambda busy: None if busy else idle.set())
    panel.ping_timer.start(80)
    try:
        _wait_for(qapp, started.is_set)
        held_until = time.monotonic() + 0.25
        dashboard.send_mission_button.click()
        dashboard.robot_command_buttons["ARM"].click()
        _wait_for(qapp, lambda: dashboard.mission_status.text() == "Mission accepted")
        _wait_for(qapp, lambda: "HTTP 202" in dashboard.command_status.text())
        _wait_for(qapp, lambda: dashboard.motor_value_labels["FL"].text() == "18 rpm")
        _wait_for(qapp, lambda: time.monotonic() >= held_until)
        assert len(calls) == 1
        assert panel._failures == 0
        dashboard.close_camera()
        assert not panel.ping_timer.isActive()
    finally:
        release.set()
    _wait_for(qapp, idle.is_set)
    assert dashboard.pi_state.text() == "PI LINK: NOT TESTED"
    assert len(calls) == 1


def test_pending_command_reports_unconfirmed_after_lost_pi(qapp, demo_dashboard):
    dashboard = demo_dashboard
    service = dashboard.command_service
    transport = service.transport
    started, release, idle = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def hold(method, url, **kwargs):
        calls.append(url)
        started.set()
        assert release.wait(5)
        return transport(method, url, **kwargs)

    service.transport = hold
    service.busy_changed.connect(lambda busy: None if busy else idle.set())
    dashboard.robot_command_buttons["ARM"].click()
    try:
        _wait_for(qapp, started.is_set)
        dashboard.demo_pi_up.setChecked(False)
        dashboard.pi_link.test_button.click()
        _wait_idle(qapp, dashboard.pi_link)
        assert dashboard.command_status.text() == "Chưa xác nhận"
        dashboard.demo_pi_up.setChecked(True)
        dashboard.pi_link.test_button.click()
        _wait_idle(qapp, dashboard.pi_link)
    finally:
        release.set()
    _wait_for(qapp, idle.is_set)
    assert dashboard.command_status.text() == "Chưa xác nhận"
    assert len(calls) == 1


def test_demo_links_reset_only_from_failed_pi_test(qapp, demo_dashboard):
    dashboard = demo_dashboard
    dashboard.demo_motor_up.setChecked(False)
    _wait_for(qapp, lambda: not dashboard._motor_connected)
    assert dashboard.pi_state.text() == "PI LINK: CONNECTED"
    assert dashboard._pi_camera_connected
    assert not dashboard.robot_command_buttons["STOP"].isEnabled()
    assert not dashboard.robot_command_buttons["ARM"].isEnabled()
    dashboard.demo_motor_up.setChecked(True)
    dashboard.demo_camera_up.setChecked(False)
    _wait_for(qapp, lambda: dashboard._motor_connected)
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
    assert not dashboard.robot_command_buttons["STOP"].isEnabled()
    assert not dashboard.demo_motor_up.isChecked()
    assert not dashboard.demo_camera_up.isChecked()
    dashboard.demo_motor_up.setChecked(True)
    dashboard.demo_camera_up.setChecked(True)
    _wait_for(qapp, lambda: dashboard._motor_connected)
    assert dashboard.motor_state.text() == "MOTOR LINK: CONNECTED"
    assert dashboard._pi_camera_connected
    assert all(button.isEnabled() for button in dashboard.robot_command_buttons.values())


def test_status_unauthorized_revokes_motor_with_ping_still_running(qapp, demo_dashboard):
    dashboard = demo_dashboard
    panel = dashboard.pi_link
    dashboard.pi_link.token_edit.setText("wrong")
    panel.test_button.click()
    _wait_idle(qapp, panel)
    dashboard._poll_motor_status()
    _wait_for(qapp, lambda: not dashboard._motor_connected, timeout_s=1)
    assert panel.ping_timer.isActive()
    assert dashboard._pi_connected
    assert not dashboard.robot_command_buttons["STOP"].isEnabled()
    assert not dashboard.robot_command_buttons["ARM"].isEnabled()
    dashboard.pi_link.token_edit.setText(TOKEN)
    panel.test_button.click()
    _wait_idle(qapp, panel)
    _wait_for(qapp, lambda: dashboard._motor_connected)


def test_status_hang_expires_without_blocking_other_work_and_old_reply_is_discarded(
    qapp, demo_dashboard,
):
    dashboard = demo_dashboard
    dashboard.waypoints = MISSION.copy()
    panel = dashboard.pi_link
    service = dashboard.motor_status_service
    demo = service.transport
    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def hold(method, url, **kwargs):
        calls.append(url)
        reply = demo(method, url, **kwargs)
        if len(calls) == 1:
            started.set()
            assert release.wait(5)
        return reply

    service.transport = hold
    service.finished.connect(lambda *_: finished.set())
    try:
        _wait_for(qapp, started.is_set)
        panel.test_button.click()
        _wait_idle(qapp, panel)
        dashboard.send_mission_button.click()
        dashboard.robot_command_buttons["ARM"].click()
        _wait_for(qapp, lambda: dashboard.mission_status.text() == "Mission accepted")
        _wait_for(qapp, lambda: "HTTP 202" in dashboard.command_status.text())
        _wait_for(qapp, lambda: dashboard.camera_phase == "live")
        frame = dashboard.camera_view.pixmap().cacheKey()
        _wait_for(qapp, lambda: dashboard.camera_view.pixmap().cacheKey() != frame)
        _wait_for(qapp, lambda: not dashboard._motor_connected, timeout_s=3)
        assert calls == ["http://127.0.0.1:8000/v1/status"]
        assert dashboard._pi_connected

        dashboard.demo_pi_up.setChecked(False)
        panel.test_button.click()
        _wait_idle(qapp, panel)
        assert not dashboard.motor_status_timer.isActive()
        dashboard.demo_pi_up.setChecked(True)
        panel.test_button.click()
        _wait_idle(qapp, panel)
        demo.motor_online = False
        assert dashboard._pi_connected and not dashboard._motor_connected
    finally:
        release.set()
    _wait_for(qapp, finished.is_set)
    assert not dashboard._motor_connected
    demo.motor_online = True
    _wait_for(qapp, lambda: dashboard._motor_connected)
    dashboard.close()
    assert not dashboard.motor_status_timer.isActive()
    assert not dashboard.motor_status_expiry.isActive()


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
        if method != "POST":
            return respond(transport, method, url, **kwargs)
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
    dashboard.motor_status_timer.stop()
    dashboard.motor_status_expiry.stop()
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
                        dashboard.demo_telemetry_scenario,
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
