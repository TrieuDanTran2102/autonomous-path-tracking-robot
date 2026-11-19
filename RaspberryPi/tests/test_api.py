import io
import json
import time
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest

from robot_pi.config import load_config
from robot_pi.http_api import make_handler
from robot_pi.service import State, validate_waypoints


def test_waypoints_validation() -> None:
    points = validate_waypoints({"waypoints": [
        {"x_m": 0, "y_m": 0, "target_speed_mps": 0.1},
        {"x_m": 1, "y_m": 0.5, "target_speed_mps": 0.2},
    ]})
    assert points[1]["x_m"] == 1.0
    with pytest.raises(ValueError):
        validate_waypoints({"waypoints": [
            {"x_m": 0, "y_m": 0, "target_speed_mps": float("nan")},
            {"x_m": 1, "y_m": 0, "target_speed_mps": 0.2},
        ]})


def test_api_staging_and_motion_rejection(tmp_path: Path) -> None:
    state = State(300, False, tmp_path)
    service = SimpleNamespace(state=state, config=SimpleNamespace(http_token="abcdefghijklmnop"))
    handler_type = make_handler(service)
    handler = object.__new__(handler_type)
    responses = []
    handler._json = lambda code, body: responses.append((code, body))
    try:
        handler.headers = Message()
        handler.path = "/v1/status"
        handler.do_GET()
        assert responses.pop()[0] == 401
        handler.headers["Authorization"] = "Bearer abcdefghijklmnop"
        handler.headers["Content-Type"] = "application/json"
        payload = {"waypoints": [
            {"x_m": 0, "y_m": 0, "target_speed_mps": 0.1},
            {"x_m": 1, "y_m": 0, "target_speed_mps": 0.2},
        ]}
        body = json.dumps(payload).encode()
        handler.headers["Content-Length"] = str(len(body))
        handler.rfile = io.BytesIO(body)
        handler.path = "/v1/waypoints"
        handler.do_POST()
        assert responses.pop() == (202, {"staged_count": 2, "sent_to_stm32": False})
        handler.path = "/v1/start"
        handler.do_POST()
        assert responses.pop()[0] == 409
        handler.path = "/v1/waypoints"
        handler.do_GET()
        assert responses.pop()[1]["waypoints"] == payload["waypoints"]
    finally:
        state.close()


def test_dashboard_and_recent_frame(tmp_path: Path) -> None:
    state = State(300, False, tmp_path)
    service = SimpleNamespace(state=state, config=SimpleNamespace(http_token="abcdefghijklmnop"))
    handler = object.__new__(make_handler(service))
    handler.headers = Message()
    handler.wfile = io.BytesIO()
    codes = []
    handler.send_response = lambda code: codes.append(code)
    handler.send_header = lambda *args: None
    handler.end_headers = lambda: None
    try:
        handler.path = "/"
        handler.do_GET()
        assert codes[-1] == 200
        assert b"Robot Pi" in handler.wfile.getvalue()
        state.preview(b"\xff\xd8\xff\xd9", time.monotonic_ns())
        handler.headers["Authorization"] = "Bearer abcdefghijklmnop"
        handler.wfile = io.BytesIO()
        handler.path = "/v1/frame.jpg"
        handler.do_GET()
        assert codes[-1] == 200
        assert handler.wfile.getvalue() == b"\xff\xd8\xff\xd9"
    finally:
        state.close()


def test_config_rejects_public_bind_without_token(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[1] / "config.example.yaml"
    content = example.read_text(encoding="utf-8").replace("host: 127.0.0.1", "host: 0.0.0.0")
    path = tmp_path / "config.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="token"):
        load_config(path)
