"""Small authenticated JSON API for diagnostics and waypoint staging."""

from __future__ import annotations

import hmac
import json
from importlib import resources
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .service import PiService


def make_handler(service: PiService) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "RobotPi/0.1"

        def _json(self, code: int, body: object) -> None:
            encoded = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(encoded)

        def _authorized(self) -> bool:
            token = service.config.http_token
            if token is None:
                return True
            supplied = self.headers.get("Authorization", "")
            if hmac.compare_digest(supplied, f"Bearer {token}"):
                return True
            self._json(HTTPStatus.UNAUTHORIZED, {"error": "Bearer token required"})
            return False

        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                page = resources.files("robot_pi.web").joinpath("index.html").read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(page)
                return
            if not self._authorized():
                return
            if self.path == "/v1/frame.jpg":
                jpeg = service.state.preview_bytes()
                if jpeg is None:
                    self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "No recent camera frame"})
                    return
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpeg)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(jpeg)
                return
            snapshot = service.state.snapshot()
            if self.path == "/v1/health":
                self._json(HTTPStatus.OK, {"service": "robot-pi", "camera": snapshot.status["camera"],
                                           "camera_stale": snapshot.status["camera_stale"],
                                           "calibrated": snapshot.status["calibrated"],
                                           "motion_enabled": False})
            elif self.path == "/v1/status":
                self._json(HTTPStatus.OK, snapshot.status)
            elif self.path == "/v1/pose":
                self._json(HTTPStatus.OK, {"sample": snapshot.pose})
            elif self.path == "/v1/metrics":
                self._json(HTTPStatus.OK, snapshot.metrics)
            elif self.path == "/v1/waypoints":
                self._json(HTTPStatus.OK, {"waypoints": snapshot.waypoints,
                                           "sent_to_stm32": False})
            elif self.path == "/v1/events":
                self._json(HTTPStatus.OK, {"events": snapshot.events})
            else:
                self._json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})

        def do_POST(self) -> None:
            if not self._authorized():
                return
            if self.path in ("/v1/arm", "/v1/start", "/v1/stop", "/v1/commands"):
                self._json(HTTPStatus.CONFLICT, {"error": "Motion commands unavailable: STM32 command dispatch and safety watchdog need validation"})
                return
            if self.path != "/v1/waypoints":
                self._json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})
                return
            if self.headers.get_content_type() != "application/json":
                self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected application/json"})
                return
            try:
                size = int(self.headers.get("Content-Length", ""))
            except ValueError:
                size = 0
            if not 0 < size <= 1_000_000:
                self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "JSON body must be 1..1000000 bytes"})
                return
            try:
                payload = json.loads(self.rfile.read(size))
                points = service.state.stage_waypoints(payload)
            except (ValueError, UnicodeDecodeError) as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._json(HTTPStatus.ACCEPTED, {"staged_count": len(points),
                                              "sent_to_stm32": False})

    return Handler


class RobotHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(service: PiService) -> None:
    server = RobotHTTPServer((service.config.http_host, service.config.http_port),
                             make_handler(service))
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.server_close()
