"""Client HTTP từ PC tới Raspberry Pi (giai đoạn kiểm tra kết nối).

Không phụ thuộc Qt: gọi được từ worker thread và test được độc lập.
Thay RobotTcpClient (stub) cho đường PC -> Pi.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

import requests

from autonomous_robot_pc.models import Waypoint

COMMANDS_ROUTE = "/v1/commands"
ROBOT_COMMANDS = ("ARM", "START", "STOP")
DEMO_PI_TOKEN = "abc123"

CONNECT_TIMEOUT_S = 1.0  # thiết lập kết nối TCP
READ_TIMEOUT_S = 1.5     # chờ Pi trả lời sau khi đã gửi yêu cầu


class PiError(Exception):
    """Lỗi giao tiếp với Pi.

    kind: bad_config | unreachable | timeout | unauthorized | bad_request |
          server_error | bad_response
    """

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True)
class PiReply:
    data: dict
    latency_ms: float
    status_code: int = 200


class PiHttpClient:
    """Một client = một Session. Đóng bằng close() hoặc dùng `with`."""

    def __init__(
        self,
        host: str,
        port: int,
        token: str = "",
        *,
        connect_timeout: float = CONNECT_TIMEOUT_S,
        read_timeout: float = READ_TIMEOUT_S,
        transport: Callable[..., requests.Response] | None = None,
    ) -> None:
        host = host.strip()
        if not host or any(ch.isspace() or ch in "/\\@?#" for ch in host):
            raise PiError("bad_config", "địa chỉ Pi không hợp lệ")
        if ":" in host:
            try:
                host = f"[{ipaddress.IPv6Address(host.removeprefix('[').removesuffix(']'))}]"
            except ValueError:
                raise PiError("bad_config", "invalid IPv6 address or host contains a port") from None
        try:
            port = int(port)
        except (TypeError, ValueError):
            raise PiError("bad_config", "cổng phải là số") from None
        if not 0 < port < 65536:
            raise PiError("bad_config", "cổng phải trong khoảng 1..65535")
        self._base = f"http://{host}:{port}"
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._timeout = (connect_timeout, read_timeout)
        self._session = requests.Session()
        # Pi nằm trong LAN: bỏ qua proxy hệ thống để khỏi bị chuyển hướng nhầm.
        self._session.trust_env = False
        self._request = transport

    def __enter__(self) -> PiHttpClient:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self._session.close()

    def _call(self, method: str, path: str, *, headers=None, require_json=True, **kwargs) -> PiReply:
        started = time.perf_counter()
        try:
            request = self._session.request if self._request is None else self._request
            response = request(
                method, self._base + path,
                headers={**self._headers, **(headers or {})}, timeout=self._timeout,
                allow_redirects=False, **kwargs,
            )
        except requests.ConnectTimeout as exc:
            raise PiError("timeout", "không thiết lập được kết nối kịp thời") from exc
        except requests.ReadTimeout as exc:
            raise PiError("timeout", "Pi nhận yêu cầu nhưng không trả lời kịp") from exc
        except requests.ConnectionError as exc:
            raise PiError(
                "unreachable",
                "sai IP/cổng, khác mạng, server Pi chưa chạy hoặc tường lửa chặn",
            ) from exc
        except requests.exceptions.InvalidHeader:
            raise PiError("bad_config", "Invalid HTTP header") from None
        except requests.RequestException:
            raise PiError("unreachable", "HTTP request failed") from None
        latency_ms = (time.perf_counter() - started) * 1000.0

        code = response.status_code
        if code == 401:
            raise PiError("unauthorized", "HTTP 401")
        if code == 403:
            raise PiError("forbidden", "HTTP 403")
        if code in (400, 409, 413, 422):
            raise PiError("bad_request", f"HTTP {code}")
        if code >= 500:
            raise PiError("server_error", f"HTTP {code}")
        if not 200 <= code < 300:
            raise PiError("bad_response", f"HTTP {code}")
        if not require_json:
            return PiReply({}, latency_ms, code)
        try:
            data = response.json()
        except ValueError as exc:
            raise PiError("bad_response", "phản hồi không phải JSON") from exc
        if not isinstance(data, dict):
            raise PiError("bad_response", "JSON không phải đối tượng")
        return PiReply(data, latency_ms, code)

    def ping(self) -> PiReply:
        """GET /v1/ping: kiểm tra tầng mạng, server không đòi token."""
        return self._call("GET", "/v1/ping")

    def echo(self, text: str) -> PiReply:
        """POST /v1/echo: Pi trả lại đúng text; kiểm tra cả token."""
        return self._call("POST", "/v1/echo", json={"text": text})

    def send_mission(self, waypoints: list[Waypoint]) -> PiReply:
        body = json.dumps(
            {"waypoints": [asdict(point) for point in waypoints]},
            sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        digest = hashlib.sha256(body).hexdigest()
        reply = self._call(
            "POST", "/v1/mission",
            headers={"Content-Type": "application/json", "X-Mission-SHA256": digest},
            data=body,
        )
        if reply.data.get("accepted") is not True or reply.data.get("sha256") != digest:
            raise PiError("bad_response", "Missing acceptance or SHA-256 does not match mission")
        return reply

    def send_command(self, command: str) -> PiReply:
        if command not in ROBOT_COMMANDS:
            raise PiError("bad_config", "Unknown robot command")
        return self._call(
            "POST", COMMANDS_ROUTE, json={"command": command}, require_json=False,
        )


class DemoPiTransport:
    """Return simulated HTTP responses without opening a socket."""

    ping_available = True
    command_status_code = 202

    def __call__(self, method, url, *, headers, **kwargs) -> requests.Response:
        response = requests.Response()
        response.status_code = 404
        data = {}
        if method == "GET" and url.endswith("/v1/ping"):
            if not self.ping_available:
                raise requests.ConnectionError("Demo Pi offline")
            response.status_code, data = 200, {"ok": True}
        elif headers.get("Authorization") != f"Bearer {DEMO_PI_TOKEN}":
            response.status_code = 401
        elif method == "POST" and url.endswith(COMMANDS_ROUTE):
            response.status_code = self.command_status_code
        elif method == "POST" and url.endswith("/v1/mission"):
            response.status_code = 200
            data = {"accepted": True, "sha256": hashlib.sha256(kwargs["data"]).hexdigest()}
        response._content = json.dumps(data).encode("utf-8")
        return response
