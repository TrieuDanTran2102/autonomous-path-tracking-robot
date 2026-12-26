"""Gửi Pose xe từ PC về Pi theo một Phiên camera (D19, D20).

Không phụ thuộc Qt. Một luồng riêng giữ tối đa một request đang bay và chỉ gửi mẫu
mới nhất: khi mạng chậm, mẫu cũ bị bỏ chứ không xếp hàng. Một mẫu cũ cũng không bao
giờ được gửi lại: Pi tính tuổi pose từ lúc nhận, nên gửi lại sẽ làm pose cũ trông mới.
"""

from __future__ import annotations

import logging
import math
import statistics
import threading
import time
from collections import deque
from collections.abc import Callable
from enum import Enum

from autonomous_robot_pc.camera.pose_stream import PoseSample, PoseStatus
from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
OFFLINE_INTERVAL_S = 0.2
CLOSE_JOIN_TIMEOUT_S = 3.0
MAX_LATENCY_SAMPLES = 20_000     # đủ cho hàng chục phút ở 30 Hz; không để bộ nhớ tăng vô hạn
_RETRY_KINDS = frozenset(("timeout", "unreachable", "server_error"))
_REFUSED_KINDS = frozenset(("session_superseded", "session_ended", "stale_seq"))


class PoseLinkState(str, Enum):
    """Trạng thái POSE LINK công bố cho giao diện (ticket 05 gắn vào dashboard)."""

    IDLE = "IDLE"                    # chưa gửi mẫu nào
    SENDING = "SENDING"              # Pi nhận mẫu gần nhất
    RETRYING = "RETRYING"            # timeout, không tới được Pi hoặc Pi lỗi 5xx
    SUPERSEDED = "SUPERSEDED"        # Pi từ chối phiên này; người vận hành mở lại camera
    UNAUTHORIZED = "UNAUTHORIZED"    # sai token
    CLOSED = "CLOSED"                # đã đóng phiên


def summarize_latency_ms(values: list[float]) -> dict:
    """Trung vị, p95 (nearest-rank) và tối đa; rỗng thì các số là None."""
    if not values:
        return {"count": 0, "median_ms": None, "p95_ms": None, "max_ms": None}
    ordered = sorted(values)
    rank = max(1, math.ceil(0.95 * len(ordered)))
    return {"count": len(ordered), "median_ms": float(statistics.median(ordered)),
            "p95_ms": float(ordered[rank - 1]), "max_ms": float(ordered[-1])}


class PoseSender:
    """Luồng gửi pose của một Phiên camera. `submit` không bao giờ chặn."""

    def __init__(self, client: PiHttpClient | None, camera_session_id: str, *,
                 on_state: Callable[[PoseLinkState], None] | None = None,
                 offline_interval_s: float = OFFLINE_INTERVAL_S,
                 clock: Callable[[], float] = time.monotonic,
                 time_ms: Callable[[], int] = lambda: int(time.time() * 1000)) -> None:
        self._client = client
        self._session_id = camera_session_id
        self._on_state = on_state
        self._offline_interval_s = offline_interval_s
        self._clock = clock
        self._time_ms = time_ms
        self._cond = threading.Condition()
        self._thread: threading.Thread | None = None
        self._state = PoseLinkState.IDLE
        self._pending: PoseSample | None = None
        self._offline = False
        self._next_offline_at = 0.0
        self._seq = 0
        self._in_flight = False
        self._halted = False
        self._halt_state: PoseLinkState | None = None
        self._stopping = False
        self._ended = False
        self._counters = {"sent": 0, "failed": 0, "rejected": 0, "dropped": 0}
        self._latencies_ms: deque[float] = deque(maxlen=MAX_LATENCY_SAMPLES)
        self.last_error: PiError | None = None

    @property
    def state(self) -> PoseLinkState:
        return self._state

    @property
    def camera_session_id(self) -> str:
        return self._session_id

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="PoseSender", daemon=True)
            self._thread.start()

    def set_client(self, client: PiHttpClient | None) -> None:
        """Đổi IP/token giữa phiên: phiên và `seq` giữ nguyên, nên Pi không thấy phiên mới.

        `None` (thiếu IP hoặc token) tạm dừng gửi và bỏ mẫu cho đến khi có client. Client mới sau
        UNAUTHORIZED gỡ chặn vì sửa token chính là cách khắc phục; SUPERSEDED thì không."""
        with self._cond:
            was_paused = self._client is None
            self._client = client
            unhalted = (client is not None and self._halted
                        and self._halt_state is PoseLinkState.UNAUTHORIZED)
            if unhalted:
                self._halted, self._halt_state, self.last_error = False, None, None
            if client is None:
                self._pending = None
            still_halted = self._halted
            self._cond.notify_all()
        if client is not None and (unhalted or (was_paused and not still_halted)):
            self._set_state(PoseLinkState.IDLE)

    def submit(self, sample: PoseSample) -> None:
        """Đặt mẫu mới nhất; mẫu chưa gửi trước đó bị bỏ. Camera có khung thì hết offline."""
        with self._cond:
            if self._halted or self._stopping or self._client is None:
                return
            if self._pending is not None:
                self._counters["dropped"] += 1
            self._pending = sample
            self._offline = False
            self._cond.notify_all()

    def set_camera_offline(self, offline: bool) -> None:
        """Camera không ra khung: gửi CAMERA_OFFLINE mỗi `offline_interval_s` cho đến khi
        có mẫu thật."""
        with self._cond:
            if offline and not self._offline:
                self._next_offline_at = self._clock()
            self._offline = offline
            self._cond.notify_all()

    def drain(self, timeout: float = 5.0) -> bool:
        """Chờ đến khi không còn mẫu chờ và không còn request đang bay."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while self._pending is not None or self._in_flight:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cond.wait(remaining)
            return True

    def stats(self) -> dict:
        with self._cond:
            return {**self._counters, "latencies_ms": list(self._latencies_ms),
                    "seq": self._seq}

    def close(self) -> None:
        """Dừng luồng rồi gọi `/v1/pose/end` đúng một lần; lỗi bị bỏ qua."""
        with self._cond:
            self._stopping = True
            self._pending = None
            self._cond.notify_all()
            already_ended, self._ended = self._ended, True
            client = self._client
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=CLOSE_JOIN_TIMEOUT_S)
        if not already_ended and client is not None:
            try:
                client.end_pose_session(self._session_id)
            except Exception as exc:  # noqa: BLE001 - đóng phiên không bao giờ bị chặn
                log.info("pose/end ignored: %s", exc)
        self._set_state(PoseLinkState.CLOSED)

    # -- luồng gửi ------------------------------------------------------------

    def _run(self) -> None:
        while True:
            with self._cond:
                sample = self._next_sample()
                if sample is None:
                    return
                self._seq += 1
                seq = self._seq
                client = self._client
                self._in_flight = True
            try:
                self._send(client, sample, seq)
            finally:
                with self._cond:
                    self._in_flight = False
                    self._cond.notify_all()

    def _next_sample(self):
        """Gọi khi giữ khóa. Trả mẫu cần gửi, hoặc None khi đang đóng."""
        while not self._stopping:
            if self._halted or self._client is None:
                self._pending = None
                self._cond.wait()
                continue
            if self._pending is not None:
                sample, self._pending = self._pending, None
                return sample
            if self._offline:
                wait = self._next_offline_at - self._clock()
                if wait <= 0:
                    self._next_offline_at = self._clock() + self._offline_interval_s
                    return _offline_sample(self._time_ms())
                self._cond.wait(wait)
            else:
                self._cond.wait()
        return None

    def _send(self, client: PiHttpClient, sample, seq: int) -> None:
        pose = sample.pose
        payload = {
            "schema_version": SCHEMA_VERSION, "camera_session_id": self._session_id,
            "seq": seq, "capture_time_ms": sample.capture_timestamp_ms,
            "status": sample.status.value,
            "pose": None if pose is None else {
                "x_m": pose.x_m, "y_m": pose.y_m, "heading_rad": pose.heading_rad},
            "quality": float(sample.quality),
        }
        try:
            reply = client.post_pose(payload)
        except PiError as exc:
            self._on_error(exc)
            return
        except Exception:  # noqa: BLE001 - lỗi ngoài dự kiến không được giết luồng gửi
            log.exception("pose send failed unexpectedly")
            with self._cond:
                self._counters["failed"] += 1
            self._set_state(PoseLinkState.RETRYING)
            return
        with self._cond:
            self._counters["sent"] += 1
            self._latencies_ms.append(reply.latency_ms)
        self._set_state(PoseLinkState.SENDING)

    def _on_error(self, exc: PiError) -> None:
        self.last_error = exc
        if exc.kind == "unauthorized":
            self._halt(PoseLinkState.UNAUTHORIZED)
        elif exc.kind in _REFUSED_KINDS:
            self._halt(PoseLinkState.SUPERSEDED)
        elif exc.kind in _RETRY_KINDS:
            with self._cond:
                self._counters["failed"] += 1
            self._set_state(PoseLinkState.RETRYING)
        else:   # mẫu bị Pi chê (400, cấu hình): đếm, không làm đứt liên kết
            with self._cond:
                self._counters["rejected"] += 1
            log.warning("Pi rejected a pose sample: %s", exc)

    def _halt(self, state: PoseLinkState) -> None:
        with self._cond:
            self._halted = True
            self._halt_state = state
            self._pending = None
        self._set_state(state)

    def _set_state(self, state: PoseLinkState) -> None:
        with self._cond:
            if state is self._state or self._state is PoseLinkState.CLOSED:
                return   # một request còn dở sau close() không được mở lại trạng thái
            self._state = state
        if self._on_state is not None:
            try:
                self._on_state(state)
            except Exception:  # noqa: BLE001 - lỗi giao diện không được dừng việc gửi
                log.exception("POSE LINK callback failed")


def _offline_sample(capture_time_ms: int) -> PoseSample:
    return PoseSample(capture_time_ms, time.monotonic_ns(), None,
                      PoseStatus.CAMERA_OFFLINE, 0.0)
