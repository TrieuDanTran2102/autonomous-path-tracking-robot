# HTTP server dùng chung cho chương trình tích hợp và chế độ HTTP riêng.
import hmac
import json
import os
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from robot_pi.camera.capture_archive import CaptureError
from robot_pi.mission.mission_store import MAX_MISSION_BODY, InvalidMission
from robot_pi.pose.pose_intake import PoseRejected

TOKEN = os.environ.get("PI_API_TOKEN", "")
PORT = 8000
MAX_BODY = 4096
MOTOR_LINK_MAX_ACK_AGE_MS = 500
COMMANDS = frozenset(("ARM", "START", "STOP"))
COMMAND_RESULT_PREFIX = "/v1/commands/"
CAPTURE_ROUTE = "/v1/camera/captures"
POSE_ROUTE = "/v1/pose"
POSE_END_ROUTE = "/v1/pose/end"


def _capture_unavailable(*_args):
    raise CaptureError("camera_unavailable", 503)


class _NonFiniteConstant(ValueError):
    """JSON `NaN`/`Infinity` literals are not numbers the Pi accepts."""


def _reject_constant(_name):
    raise _NonFiniteConstant


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def _send(self, code: int, obj: dict, *, no_store: bool = False) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if no_store:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _auth_ok(self) -> bool:
        got = self.headers.get("Authorization", "").encode("utf-8")
        token = self.server.token
        return bool(token) and hmac.compare_digest(got, f"Bearer {token}".encode("utf-8"))

    def _reject_large_body(self):
        self._send(413, {"error": "too_large"})
        # Send the response before closing a socket that may still have unread body bytes.
        try:
            self.connection.shutdown(socket.SHUT_WR)
            deadline = time.monotonic() + 0.25
            remaining = MAX_MISSION_BODY * 2
            while remaining > 0:
                timeout = deadline - time.monotonic()
                if timeout <= 0:
                    break
                self.connection.settimeout(timeout)
                chunk = self.connection.recv(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass

    def do_GET(self) -> None:
        if self.path == "/v1/ping":  # không cần token: kiểm tra tầng mạng
            self._send(200, {"ok": True, "pi_time_ms": int(time.time() * 1000)})
        elif self.path == "/v1/status":
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            age_ms = self.server.heartbeat_ack_age_ms()
            self._send(200, {"motor_link": {
                "online": heartbeat_online(age_ms),
                "heartbeat_ack_age_ms": age_ms,
            }, "camera_link": self.server.camera_status()})
        elif self.path == "/v1/camera/frame":
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            if not self.server.camera_enabled:
                return self._send(503, {"error": "camera_disabled"})
            frame = self.server.read_camera_frame()
            if frame is None:
                self.send_response(204)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(frame.jpeg)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Id", str(frame.frame_id))
            self.send_header("X-Frame-Age-Ms", str(max(0, int(
                (time.monotonic() - frame.captured_at) * 1000))))
            self.send_header("X-Capture-Time-Ms", str(frame.capture_time_ms))
            self.end_headers()
            self.wfile.write(frame.jpeg)
        elif self.path == "/v1/camera/aruco":
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            if not self.server.camera_enabled:
                return self._send(503, {"error": "camera_disabled"})
            self._send(200, self.server.read_aruco_observations(), no_store=True)
        elif self.path.startswith(CAPTURE_ROUTE + "/") and self.path.endswith("/image"):
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            if not self.server.camera_enabled:
                return self._send(503, {"error": "camera_disabled"})
            segments = self.path.split("/")
            if len(segments) != 7:
                return self._send(404, {"error": "not_found"})
            try:
                png = self.server.read_captured_image(segments[4], segments[5])
            except CaptureError as exc:
                return self._send(exc.status, {"error": exc.code})
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(png)
        elif self.path == POSE_ROUTE:
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            if self.server.pose_intake is None:
                return self._send(503, {"error": "pose_unavailable"})
            self._send(200, self.server.pose_intake.snapshot(), no_store=True)
        elif self.path == "/v1/telemetry/motors":
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            sample = self.server.read_motor_telemetry()
            if sample is None:
                self.send_response(204)
                self.end_headers()
            else:
                self._send(200, sample)
        elif self.path.startswith(COMMAND_RESULT_PREFIX):
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            lookup = self.server.read_command_result
            result = lookup(self.path[len(COMMAND_RESULT_PREFIX):]) if lookup else None
            if result is None:
                return self._send(404, {"error": "command_result_not_found"})
            self._send(200, result)
        else:
            self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path not in ("/v1/echo", "/v1/mission", "/v1/commands", CAPTURE_ROUTE,
                             POSE_ROUTE, POSE_END_ROUTE):
            return self._send(404, {"error": "not_found"})
        if not self._auth_ok():
            return self._send(401, {"error": "unauthorized"})
        try:
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) > 1 or self.headers.get("Transfer-Encoding") is not None:
                raise ValueError
            length = int(lengths[0]) if lengths else 0
            if length < 0:
                raise ValueError
        except ValueError:
            return self._send(400, {"error": "invalid_content_length"})
        limit = MAX_MISSION_BODY if self.path == "/v1/mission" else MAX_BODY
        if length > limit:
            if self.path in (POSE_ROUTE, POSE_END_ROUTE) and self.server.pose_intake is not None:
                self.server.pose_intake.count_rejection("too_large")
            return self._reject_large_body()
        try:
            raw = self.rfile.read(length)
        except TimeoutError:
            return self._send(408, {"error": "body_timeout"})
        if len(raw) != length:
            return self._send(400, {"error": "incomplete_body"})
        if self.path == "/v1/mission":
            return self._mission(raw)
        if self.path == "/v1/commands":
            return self._command(raw)
        if self.path in (POSE_ROUTE, POSE_END_ROUTE):
            return self._pose(raw, ending=self.path == POSE_END_ROUTE)
        if self.path == CAPTURE_ROUTE:
            if not self.server.camera_enabled:
                return self._send(503, {"error": "camera_disabled"})
            try:
                payload = json.loads(raw)
            except (ValueError, RecursionError):
                return self._send(400, {"error": "invalid_json"})
            try:
                record = self.server.capture_image(payload)
            except CaptureError as exc:
                return self._send(exc.status, {"error": exc.code})
            return self._send(200, record, no_store=True)
        try:
            text = str(json.loads(raw)["text"])
        except (ValueError, KeyError, TypeError, RecursionError):
            return self._send(400, {"error": "bad_request", "detail": "body phải là JSON có trường text"})
        print(f"[echo] {text!r}")
        self._send(200, {"echo": text, "len": len(text)})

    def _pose(self, raw, *, ending=False):
        intake = self.server.pose_intake
        if intake is None:
            return self._send(503, {"error": "pose_unavailable"})
        try:
            payload = json.loads(raw, parse_constant=_reject_constant)
        except _NonFiniteConstant:
            intake.count_rejection("non_finite")
            return self._send(400, {"error": "non_finite"})
        except (ValueError, RecursionError):
            intake.count_rejection("invalid_json")
            return self._send(400, {"error": "invalid_json"})
        try:
            if ending:
                intake.end(payload)
                return self._send(200, {"ended": True})
            result = intake.submit(payload)
        except PoseRejected as exc:
            return self._send(exc.status, {"error": exc.code})
        self._send(200, {"accepted": True, **({"duplicate": True} if result["duplicate"] else {})})

    def _mission(self, raw):
        if self.server.mission_store is None:
            return self._send(503, {"error": "mission_store_unavailable"})
        try:
            digest = self.server.mission_store.accept(raw, self.headers.get("X-Mission-SHA256", ""))
        except InvalidMission as exc:
            return self._send(400, {"error": str(exc)})
        except OSError:
            return self._send(500, {"error": "mission_storage_failed"})
        self._send(200, {"accepted": True, "sha256": digest})

    def _command(self, raw):
        try:
            payload = json.loads(raw)
        except (ValueError, RecursionError):
            return self._send(400, {"error": "invalid_json"})
        command = payload.get("command") if isinstance(payload, dict) else None
        if not isinstance(command, str) or command not in COMMANDS:
            return self._send(400, {"error": "invalid_command"})
        if self.server.command_backend is None:
            return self._send(503, {"error": "command_backend_unavailable"})
        result = self.server.command_backend(command)
        if isinstance(result, str):
            code = 503 if result == "uart_unavailable" else 409
            payload = {"error": result}
            if self.server.simulated:
                payload["simulated"] = True
            if result == "mission_start_unavailable":
                payload["detail"] = (
                    "Mission selection, live pose, map requirements, mission execution "
                    "and STM32 setpoints are not verified."
                )
            return self._send(code, payload)
        payload = {"accepted": True}
        if self.server.simulated:
            payload["simulated"] = True
        self._send(202, {**payload, **(result or {})})

    def log_message(self, fmt, *args) -> None:
        print(f"[{self.address_string()}] {fmt % args}")


def heartbeat_online(age_ms):
    return age_ms is not None and age_ms < MOTOR_LINK_MAX_ACK_AGE_MS


class PiHttpServer(ThreadingHTTPServer):
    def __init__(self, address, token, heartbeat_ack_age_ms=lambda: None, *,
                 mission_store=None, command_backend=None, read_motor_telemetry=lambda: None,
                 read_command_result=None, simulated=False,
                 camera_status=lambda: {"online": False, "frame_id": None,
                                        "frame_age_ms": None},
                 read_camera_frame=lambda: None, read_aruco_observations=lambda: {},
                 capture_image=None, read_captured_image=None, pose_intake=None,
                 camera_enabled=True):
        self.token = token
        self.camera_enabled = camera_enabled
        self.pose_intake = pose_intake
        self.heartbeat_ack_age_ms = heartbeat_ack_age_ms
        self.mission_store = mission_store
        self.command_backend = command_backend
        self.read_motor_telemetry = read_motor_telemetry
        self.read_command_result = read_command_result
        self.simulated = simulated
        self.camera_status = camera_status
        self.read_camera_frame = read_camera_frame
        self.read_aruco_observations = read_aruco_observations
        self.capture_image = capture_image or _capture_unavailable
        self.read_captured_image = read_captured_image or _capture_unavailable
        super().__init__(address, Handler)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Hãy đặt biến môi trường PI_API_TOKEN")
    print(f"Pi hello server: 0.0.0.0:{PORT}")
    with PiHttpServer(("0.0.0.0", PORT), TOKEN) as server:
        server.serve_forever()
