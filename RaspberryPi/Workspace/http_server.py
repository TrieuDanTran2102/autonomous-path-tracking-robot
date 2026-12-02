# HTTP server dùng chung cho chương trình tích hợp và chế độ HTTP riêng.
import hmac
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ.get("PI_API_TOKEN", "")
PORT = 8000
MAX_BODY = 4096
MOTOR_LINK_MAX_ACK_AGE_MS = 500


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, obj: dict) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth_ok(self) -> bool:
        got = self.headers.get("Authorization", "").encode("utf-8")
        token = self.server.token
        return bool(token) and hmac.compare_digest(got, f"Bearer {token}".encode("utf-8"))

    def do_GET(self) -> None:
        if self.path == "/v1/ping":  # không cần token: kiểm tra tầng mạng
            self._send(200, {"ok": True, "pi_time_ms": int(time.time() * 1000)})
        elif self.path == "/v1/status":
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            age_ms = self.server.heartbeat_ack_age_ms()
            self._send(200, {"motor_link": {
                "online": age_ms is not None and age_ms < MOTOR_LINK_MAX_ACK_AGE_MS,
                "heartbeat_ack_age_ms": age_ms,
            }})
        else:
            self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/v1/echo":
            return self._send(404, {"error": "not_found"})
        if not self._auth_ok():
            return self._send(401, {"error": "unauthorized"})
        length = int(self.headers.get("Content-Length", 0))
        if length > MAX_BODY:
            return self._send(413, {"error": "too_large"})
        raw = self.rfile.read(length)
        try:
            text = str(json.loads(raw)["text"])
        except (ValueError, KeyError, TypeError) as exc:
            print(f"[echo] body lỗi ({exc!r}): {raw!r}")  # giúp debug lỗi quote của PowerShell
            return self._send(400, {"error": "bad_request", "detail": "body phải là JSON có trường text"})
        print(f"[echo] {text!r}")
        self._send(200, {"echo": text, "len": len(text)})

    def log_message(self, fmt, *args) -> None:
        print(f"[{self.address_string()}] {fmt % args}")


class PiHttpServer(ThreadingHTTPServer):
    def __init__(self, address, token, heartbeat_ack_age_ms=lambda: None):
        self.token = token
        self.heartbeat_ack_age_ms = heartbeat_ack_age_ms
        super().__init__(address, Handler)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Hãy đặt biến môi trường PI_API_TOKEN")
    print(f"Pi hello server: 0.0.0.0:{PORT}")
    with PiHttpServer(("0.0.0.0", PORT), TOKEN) as server:
        server.serve_forever()
