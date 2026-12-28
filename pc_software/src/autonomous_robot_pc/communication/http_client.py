"""Client HTTP từ PC tới Raspberry Pi (giai đoạn kiểm tra kết nối).

Không phụ thuộc Qt: gọi được từ worker thread và test được độc lập.
Thay RobotTcpClient (stub) cho đường PC -> Pi.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

import requests

from autonomous_robot_pc.models import (
    WHEEL_CODES,
    MotorTelemetryReading,
    MotorTelemetrySample,
    Waypoint,
)

COMMANDS_ROUTE = "/v1/commands"
MOTOR_TELEMETRY_ROUTE = "/v1/telemetry/motors"
POSE_ROUTE = "/v1/pose"
POSE_END_ROUTE = "/v1/pose/end"
MISSION_RUNS_ROUTE = "/v1/mission/runs"
RUN_ID = re.compile(r"run_\d{8}_\d{6}_[0-9a-f]{8}")
# Pi error code -> PiError.kind on the pose routes only; other routes keep `bad_request`.
POSE_ERROR_KINDS = {
    "session_superseded": "session_superseded",
    "session_ended": "session_ended",
    "stale_seq": "stale_seq",
    "invalid_json": "pose_rejected",
    "invalid_schema": "pose_rejected",
    "unsupported_schema": "pose_rejected",
    "non_finite": "pose_rejected",
    "too_large": "pose_rejected",
}
ROBOT_COMMANDS = ("ARM", "START", "STOP")
DEMO_PI_TOKEN = "abc123"

CONNECT_TIMEOUT_S = 1.0  # thiết lập kết nối TCP
READ_TIMEOUT_S = 1.5     # chờ Pi trả lời sau khi đã gửi yêu cầu
COMMAND_RESULT_TIMEOUT_S = 1.5
RUN_FILE_READ_TIMEOUT_S = 10.0   # a mission CSV or plot is a few hundred KB over Wi-Fi


class PiError(Exception):
    """Lỗi giao tiếp với Pi.

    kind: bad_config | unreachable | timeout | unauthorized | bad_request |
          server_error | bad_response, và trên route pose còn: session_superseded |
          session_ended | stale_seq | pose_rejected.
    code: mã `error` Pi trả về (nếu có), ví dụ "stale_seq".
    """

    def __init__(self, kind: str, detail: str = "", *, simulated: bool = False,
                 code: str | None = None) -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail
        self.simulated = simulated
        self.code = code


@dataclass(frozen=True)
class PiReply:
    data: dict
    latency_ms: float
    status_code: int = 200


@dataclass(frozen=True)
class PiFileReply(PiReply):
    content: bytes = b""


@dataclass(frozen=True)
class MotorTelemetryReply(PiReply):
    reading: MotorTelemetryReading | None = None


def _finite_number(value: object) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _error_code(response: requests.Response) -> str | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    error = payload.get("error") if isinstance(payload, dict) else None
    return error if isinstance(error, str) else None


def _parse_motor_telemetry(data: dict, requested_at: float) -> MotorTelemetryReading:
    sample_id = data.get("sample_id")
    age_ms = _finite_number(data.get("age_ms"))
    wheels = data.get("wheel_speed_mps")
    if type(sample_id) is not int or age_ms is None or age_ms < 0 or not isinstance(wheels, dict):
        raise PiError("bad_response", "Invalid motor telemetry metadata")
    speed_mps: MotorTelemetrySample = {}
    for code in WHEEL_CODES:
        speed_mps[code] = _finite_number(wheels.get(code))
    # Count the full GET duration toward freshness because one-way delay is unknown.
    return MotorTelemetryReading(sample_id, requested_at - age_ms / 1000, speed_mps)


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

    def _call(
        self, method: str, path: str, *, headers=None, require_json=True, allow_empty=False,
        timeout: tuple[float, float] | None = None, command_response=False, raw=False,
        error_kinds: dict[str, str] | None = None, **kwargs
    ) -> PiReply:
        started = time.perf_counter()
        try:
            request = self._session.request if self._request is None else self._request
            response = request(
                method, self._base + path,
                headers={**self._headers, **(headers or {})}, timeout=timeout or self._timeout,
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
        detail = f"HTTP {code}"
        simulated = False
        if command_response and code in (409, 503):
            try:
                payload = response.json()
                if isinstance(payload, dict) and isinstance(payload.get("error"), str):
                    simulated = payload.get("simulated") is True
                    detail += f": {payload['error']}"
                    if isinstance(payload.get("detail"), str):
                        detail += f" — {payload['detail']}"
            except ValueError:
                pass
        if code == 401:
            raise PiError("unauthorized", "HTTP 401")
        if code == 403:
            raise PiError("forbidden", "HTTP 403")
        if error_kinds is not None and code in (400, 409, 413):
            error = _error_code(response)
            if error in error_kinds:
                raise PiError(error_kinds[error], f"HTTP {code}: {error}", code=error)
        if code in (400, 409, 413, 422):
            raise PiError("bad_request", detail, simulated=simulated)
        if code >= 500:
            raise PiError("server_error", detail, simulated=simulated)
        if not 200 <= code < 300:
            raise PiError("bad_response", f"HTTP {code}")
        if raw:
            return PiFileReply({}, latency_ms, code, response.content)
        if not require_json or (allow_empty and code == 204) or (
            command_response and not response.content
        ):
            return PiReply({}, latency_ms, code)
        try:
            data = response.json()
        except ValueError as exc:
            if command_response:
                return PiReply({}, latency_ms, code)
            raise PiError("bad_response", "phản hồi không phải JSON") from exc
        if not isinstance(data, dict):
            raise PiError("bad_response", "JSON không phải đối tượng")
        return PiReply(data, latency_ms, code)

    def ping(self, *, timeout: tuple[float, float] | None = None) -> PiReply:
        """GET /v1/ping: kiểm tra tầng mạng, server không đòi token."""
        reply = self._call("GET", "/v1/ping", timeout=timeout)
        if reply.status_code != 200:
            raise PiError("bad_response", f"HTTP {reply.status_code}")
        if reply.data.get("ok") is not True:
            raise PiError("bad_response", "Invalid ping response")
        return reply

    def echo(self, text: str) -> PiReply:
        """POST /v1/echo: Pi trả lại đúng text; kiểm tra cả token."""
        return self._call("POST", "/v1/echo", json={"text": text})

    def read_status(self, *, timeout: tuple[float, float] | None = None) -> PiReply:
        reply = self._call("GET", "/v1/status", timeout=timeout)
        link = reply.data.get("motor_link")
        if reply.status_code == 200 and isinstance(link, dict):
            online = link.get("online")
            age = link.get("heartbeat_ack_age_ms")
            if type(online) is bool and "heartbeat_ack_age_ms" in link and (
                (type(age) is int and age >= 0) or (age is None and not online)
            ):
                return reply
        raise PiError("bad_response", "Invalid motor link status")

    def post_pose(self, sample: dict) -> PiReply:
        """POST /v1/pose: một mẫu Pose xe. Giá trị không hữu hạn không bao giờ rời PC."""
        try:
            body = json.dumps(sample, separators=(",", ":"), allow_nan=False).encode("utf-8")
        except ValueError:
            raise PiError("pose_rejected", "non-finite value in pose sample",
                          code="non_finite") from None
        return self.post_pose_raw(body)

    def post_pose_raw(self, body: bytes) -> PiReply:
        """Gửi nguyên byte tới /v1/pose; dành cho bộ giả lập tiêm lỗi."""
        return self._call("POST", POSE_ROUTE, data=body, error_kinds=POSE_ERROR_KINDS,
                          headers={"Content-Type": "application/json"})

    def end_pose_session(self, camera_session_id: str) -> PiReply:
        """POST /v1/pose/end: PC đóng camera, Pi chuyển phiên sang ENDED."""
        body = json.dumps({"camera_session_id": camera_session_id}).encode("utf-8")
        return self._call("POST", POSE_END_ROUTE, data=body, error_kinds=POSE_ERROR_KINDS,
                          headers={"Content-Type": "application/json"})

    def read_pose(self) -> PiReply:
        """GET /v1/pose: trạng thái phiên và mẫu mới nhất Pi đang giữ."""
        return self._call("GET", POSE_ROUTE)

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

    def list_mission_runs(self) -> list[str]:
        """GET /v1/mission/runs: ids of the finished, reported runs, newest first."""
        runs = self._call("GET", MISSION_RUNS_ROUTE).data.get("runs")
        if not isinstance(runs, list) or not all(isinstance(run, str) for run in runs):
            raise PiError("bad_response", "Invalid mission run list")
        return runs

    def read_mission_run(self, run_id: str) -> dict:
        """GET /v1/mission/runs/<run_id>: `{"run_id", "files": [{"name", "size", "sha256"}]}`."""
        self._check_run_id(run_id)
        data = self._call("GET", f"{MISSION_RUNS_ROUTE}/{run_id}").data
        files = data.get("files")
        if data.get("run_id") != run_id or not isinstance(files, list) or not all(
            isinstance(entry, dict) and isinstance(entry.get("name"), str)
            and type(entry.get("size")) is int and isinstance(entry.get("sha256"), str)
            for entry in files
        ):
            raise PiError("bad_response", "Invalid mission run file list")
        return data

    def download_mission_file(self, run_id: str, name: str) -> bytes:
        """GET /v1/mission/runs/<run_id>?file=<name>: the bytes of one file of a run."""
        self._check_run_id(run_id)
        reply = self._call("GET", f"{MISSION_RUNS_ROUTE}/{run_id}", params={"file": name},
                           raw=True, timeout=(self._timeout[0], RUN_FILE_READ_TIMEOUT_S))
        return reply.content

    @staticmethod
    def _check_run_id(run_id: str) -> None:
        if not RUN_ID.fullmatch(run_id):
            raise PiError("bad_config", "invalid mission run id")

    def send_command(self, command: str) -> PiReply:
        if command not in ROBOT_COMMANDS:
            raise PiError("bad_config", "Unknown robot command")
        reply = self._call("POST", COMMANDS_ROUTE, json={"command": command},
                           command_response=True)
        command_id = reply.data.get("command_id")
        if command_id is None:
            return reply  # Legacy 2xx: HTTP acceptance only.
        if command != "STOP" or not isinstance(command_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}", command_id
        ):
            raise PiError("bad_response", "Invalid command ID")
        return self._wait_for_stop(command_id, reply)

    def _wait_for_stop(self, command_id: str, accepted: PiReply) -> PiReply:
        deadline = time.monotonic() + COMMAND_RESULT_TIMEOUT_S
        last = accepted.data
        sequence = None
        while (remaining := deadline - time.monotonic()) > 0:
            timeout = (min(0.35, remaining / 2), min(0.35, remaining / 2))
            try:
                reply = self._call("GET", f"{COMMANDS_ROUTE}/{command_id}", timeout=timeout)
            except PiError:
                break
            data = reply.data
            seq, state = data.get("seq"), data.get("state")
            if (reply.status_code != 200 or data.get("command_id") != command_id
                or data.get("command") != "STOP" or type(seq) is not int
                or not 1 <= seq <= 255 or (sequence is not None and seq != sequence)
                or state not in ("queued", "sent", "frame_received", "executed",
                                 "unconfirmed", "failed")
                or type(data.get("frame_ack")) is not bool):
                last = {**last, "error": "invalid_stop_result"}
                break
            sequence = seq
            last = {**accepted.data, **data}
            if state in ("executed", "unconfirmed", "failed"):
                return PiReply(last, accepted.latency_ms, accepted.status_code)
            time.sleep(min(0.05, max(0, deadline - time.monotonic())))
        return PiReply({**last, "state": "unconfirmed"}, accepted.latency_ms, accepted.status_code)

    def read_motor_telemetry(self) -> MotorTelemetryReply:
        requested_at = time.monotonic()
        reply = self._call("GET", MOTOR_TELEMETRY_ROUTE, allow_empty=True)
        if reply.status_code == 204:
            return MotorTelemetryReply({}, reply.latency_ms, 204)
        if reply.status_code != 200:
            raise PiError("bad_response", f"HTTP {reply.status_code}")
        reading = _parse_motor_telemetry(reply.data, requested_at)
        return MotorTelemetryReply({}, reply.latency_ms, 200, reading)


class DemoPiTransport:
    """Return simulated HTTP responses without opening a socket."""

    ping_available = True
    motor_online = False
    command_status_code = 202
    telemetry_scenario = "normal"

    def __init__(self) -> None:
        self._telemetry_id = 0

    def _motor_telemetry(self) -> tuple[int, dict]:
        scenario = self.telemetry_scenario
        if scenario == "empty":
            return 204, {}
        if scenario == "unsupported":
            return 404, {}
        self._telemetry_id += 1
        step = (self._telemetry_id - 1) % 20
        return 200, {
            "sample_id": self._telemetry_id,
            "age_ms": 3000 if scenario == "stale" else 80,
            "wheel_speed_mps": {
                "FL": None if scenario == "rear_only" else (61 + 4 * step) / 1000,
                "FR": None if scenario == "rear_only" else -(82 + 4 * step) / 1000,
                "RL": (124 + 4 * step) / 1000,
                "RR": 0 if scenario == "zero" else -(120 + 4 * step) / 1000,
            },
        }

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
        elif method == "GET" and url.endswith("/v1/status"):
            if not self.ping_available:
                raise requests.ConnectionError("Demo Pi offline")
            data = {"motor_link": {
                "online": self.motor_online,
                "heartbeat_ack_age_ms": 84 if self.motor_online else None,
            }}
            response.status_code = 200
        elif method == "GET" and url.endswith(MOTOR_TELEMETRY_ROUTE):
            response.status_code, data = self._motor_telemetry()
        elif method == "POST" and url.endswith(COMMANDS_ROUTE):
            response.status_code = self.command_status_code
        elif method == "POST" and url.endswith(POSE_END_ROUTE):
            response.status_code, data = 200, {"ended": True}
        elif method == "POST" and url.endswith(POSE_ROUTE):
            response.status_code, data = 200, {"accepted": True}
        elif method == "POST" and url.endswith("/v1/mission"):
            response.status_code = 200
            data = {"accepted": True, "sha256": hashlib.sha256(kwargs["data"]).hexdigest()}
        response._content = b"" if response.status_code == 204 else json.dumps(data).encode("utf-8")
        return response
