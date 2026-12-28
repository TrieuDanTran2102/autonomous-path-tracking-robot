"""Camera nối trực tiếp với PC: luồng riêng, luôn giữ khung mới nhất, tự mở lại khi mất.

Mỗi lần *mở* camera, kể cả tự mở lại sau khi mất, là một Phiên camera mới với
`camera_session_id` (UUID4). Worker không biết Qt hay Pi: giao diện đọc trạng thái, sự kiện và
khung; việc báo phiên cho Pi do `PoseSender` đảm nhiệm.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from queue import Empty, SimpleQueue

import cv2

from autonomous_robot_pc.camera.frame import CapturedFrame

log = logging.getLogger(__name__)

FRAME_TIMEOUT_S = 2.0      # không có khung quá lâu thì coi là LOST
REOPEN_INTERVAL_S = 1.0    # chờ giữa hai lần thử mở lại
# DirectShow sau khi rút dây vẫn trả khung (đen) nhưng mỗi giây một khung; đo bằng khoảng cách
# giữa các khung. Camera thật ở 640x480 ra khung mỗi 30-130 ms nên 0,5 s là rất rộng rãi.
MAX_FRAME_GAP_S = 0.5
SLOW_FRAMES_TO_LOSE = 2    # một khung chậm đơn lẻ chỉ là giật hình
_READ_FAILURE_PAUSE_S = 0.005
_MANUAL_EXPOSURE_VALUES = (0.25, 1.0)   # DirectShow/MSMF dùng 0.25, V4L2 dùng 1


class CameraState(str, Enum):
    CLOSED = "CLOSED"
    OPENING = "OPENING"
    LIVE = "LIVE"
    LOST = "LOST"
    REOPENING = "REOPENING"


@dataclass(frozen=True, slots=True)
class CameraEvent:
    """`kind` là "state" (đổi trạng thái), "session_opened" hoặc "session_closed"."""

    kind: str
    state: CameraState | None = None
    session_id: str | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class LockResult:
    exposure_locked: bool
    gain_locked: bool
    text: str


def lock_exposure_and_gain(capture, exposure_value: float | None = None,
                           gain_value: float | None = None) -> LockResult:
    """Tắt tự động phơi sáng rồi đặt exposure, gain; None thì giữ nguyên giá trị hiện tại.

    Exposure theo đơn vị của driver; với DirectShow là log2 giây (-5 = 31 ms, -7 = 8 ms). Ảnh
    phơi lâu làm marker nhòe và mất dấu khi xe chạy.

    Chỉ báo "locked" khi driver xác nhận bằng cách đọc lại đúng giá trị vừa đặt; nếu không thì
    nói rõ là không khóa được thay vì giả vờ."""
    exposure = False
    current_exposure = (capture.get(cv2.CAP_PROP_EXPOSURE) if exposure_value is None
                        else float(exposure_value))
    for manual in _MANUAL_EXPOSURE_VALUES:
        if capture.set(cv2.CAP_PROP_AUTO_EXPOSURE, manual) and (
                abs(capture.get(cv2.CAP_PROP_AUTO_EXPOSURE) - manual) < 1e-6):
            exposure = bool(capture.set(cv2.CAP_PROP_EXPOSURE, current_exposure)) and (
                abs(capture.get(cv2.CAP_PROP_EXPOSURE) - current_exposure) < 1e-6)
            break
    current_gain = capture.get(cv2.CAP_PROP_GAIN) if gain_value is None else float(gain_value)
    gain = bool(capture.set(cv2.CAP_PROP_GAIN, current_gain)) and (
        abs(capture.get(cv2.CAP_PROP_GAIN) - current_gain) < 1e-6)
    parts = [
        f"exposure locked at {current_exposure:g}" if exposure else "exposure not locked (driver does not confirm it)",
        f"gain locked at {current_gain:g}" if gain else "gain not locked (driver does not confirm it)",
    ]
    return LockResult(exposure, gain, ", ".join(parts))


def default_capture_factory(device: int):
    backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
    return cv2.VideoCapture(device, backend)


class LocalCameraWorker:
    def __init__(self, device: int, *,
                 capture_factory: Callable[[int], object] = default_capture_factory,
                 frame_timeout_s: float = FRAME_TIMEOUT_S,
                 reopen_interval_s: float = REOPEN_INTERVAL_S,
                 max_frame_gap_s: float = MAX_FRAME_GAP_S,
                 lock_exposure_gain: bool = True,
                 exposure: float | None = None, gain: float | None = None,
                 session_id_factory: Callable[[], str] = lambda: str(uuid.uuid4())) -> None:
        self.device = device
        self._capture_factory = capture_factory
        self._frame_timeout_s = frame_timeout_s
        self._reopen_interval_s = reopen_interval_s
        self._max_frame_gap_s = max_frame_gap_s
        self._lock_exposure_gain = lock_exposure_gain
        self._exposure, self._gain = exposure, gain
        self._new_session_id = session_id_factory
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._events: SimpleQueue[CameraEvent] = SimpleQueue()
        self._thread = threading.Thread(target=self._run, name="Local camera", daemon=True)
        self._state = CameraState.CLOSED
        self._detail = ""
        self._session_id: str | None = None
        self._latest: tuple[str, CapturedFrame] | None = None

    # -- giao diện cho GUI và PoseProcessor ----------------------------------------

    @property
    def state(self) -> CameraState:
        return self._state

    @property
    def detail(self) -> str:
        """Lý do hoặc tình trạng hiện tại, hiển thị được cho người vận hành."""
        return self._detail

    @property
    def camera_session_id(self) -> str | None:
        return self._session_id

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Không chặn: luồng tự dọn khi thoát (mở camera thật có thể mất vài giây)."""
        self._stop.set()

    def is_alive(self) -> bool:
        return self._thread.is_alive()

    def take_frame_with_session(self) -> tuple[str, CapturedFrame] | None:
        with self._lock:
            latest, self._latest = self._latest, None
            return latest

    def take_frame(self) -> CapturedFrame | None:
        taken = self.take_frame_with_session()
        return None if taken is None else taken[1]

    def take_events(self) -> list[CameraEvent]:
        events = []
        while True:
            try:
                events.append(self._events.get_nowait())
            except Empty:
                return events

    # -- luồng camera ---------------------------------------------------------------

    def _run(self) -> None:
        capture = None
        try:
            self._set_state(CameraState.OPENING, f"opening camera {self.device}")
            while not self._stop.is_set():
                capture = self._open()
                if capture is not None:
                    reason = self._read_until_lost(capture)
                    self._close(capture)
                    capture = None
                    if self._stop.is_set():
                        break
                    self._set_state(CameraState.LOST, reason)
                if self._stop.wait(self._reopen_interval_s):
                    break
                self._set_state(CameraState.REOPENING, f"reopening camera {self.device}")
        finally:
            if capture is not None:
                self._close(capture)
            self._set_state(CameraState.CLOSED, "closed")

    def _open(self):
        """Mở camera; thành công thì bắt đầu một phiên mới. Thất bại thì sang LOST."""
        try:
            capture = self._capture_factory(self.device)
        except Exception as exc:  # noqa: BLE001 - driver lỗi chỉ là một camera mất
            self._set_state(CameraState.LOST, f"cannot open camera {self.device}: {exc}")
            return None
        if self._stop.is_set():
            self._release(capture)
            return None
        try:
            opened = capture.isOpened()
        except Exception as exc:  # noqa: BLE001 - driver lỗi chỉ là một camera mất
            self._release(capture)
            self._set_state(CameraState.LOST, f"cannot open camera {self.device}: {exc}")
            return None
        if not opened:
            self._release(capture)
            self._set_state(CameraState.LOST, f"cannot open camera {self.device}")
            return None
        lock_text = "exposure/gain left automatic"
        if self._lock_exposure_gain:
            try:
                lock_text = lock_exposure_and_gain(capture, self._exposure, self._gain).text
            except Exception as exc:  # noqa: BLE001
                lock_text = f"exposure/gain not locked ({exc})"
        session_id = self._new_session_id()
        with self._lock:
            self._session_id = session_id
            self._latest = None
        self._events.put(CameraEvent("session_opened", session_id=session_id))
        self._set_state(CameraState.LIVE, f"camera {self.device} live; {lock_text}")
        return capture

    def _read_until_lost(self, capture) -> str:
        """Đọc khung cho đến khi camera mất hoặc có lệnh dừng; trả về lý do."""
        last_frame_at = time.monotonic()
        previous_frame_at: float | None = None   # khung đầu sau khi mở có thể đến chậm: không tính
        slow_frames = 0
        while not self._stop.is_set():
            try:
                ok, image = capture.read()
            except Exception as exc:  # noqa: BLE001
                return f"camera read failed: {exc}"
            if ok and image is not None:
                now = time.monotonic()
                if previous_frame_at is not None and now - previous_frame_at > self._max_frame_gap_s:
                    slow_frames += 1
                    if slow_frames >= SLOW_FRAMES_TO_LOSE:
                        return (f"frames arrive too slowly ({now - previous_frame_at:.1f} s apart); "
                                "camera unplugged or stalled")
                else:
                    slow_frames = 0
                previous_frame_at = now
                # perf_counter_ns, không phải monotonic_ns: trên Windows monotonic chỉ nhảy mỗi ~15,6 ms,
                # nên hai khung đến sát nhau có cùng dấu thời gian (dt = 0) và bộ lọc pose từ chối.
                frame = CapturedFrame(image, time.time_ns() // 1_000_000, time.perf_counter_ns())
                with self._lock:
                    self._latest = (self._session_id, frame)
                last_frame_at = now
                continue
            if time.monotonic() - last_frame_at > self._frame_timeout_s:
                return f"no frame for {self._frame_timeout_s:g} s"
            self._stop.wait(_READ_FAILURE_PAUSE_S)
        return "stopped"

    def _close(self, capture) -> None:
        self._release(capture)
        with self._lock:
            closed, self._session_id, self._latest = self._session_id, None, None
        if closed is not None:
            self._events.put(CameraEvent("session_closed", session_id=closed))

    @staticmethod
    def _release(capture) -> None:
        try:
            capture.release()
        except Exception:  # noqa: BLE001
            log.debug("camera release failed", exc_info=True)

    def _set_state(self, state: CameraState, detail: str) -> None:
        with self._lock:
            changed = state is not self._state
            self._state, self._detail = state, detail
        if changed:
            self._events.put(CameraEvent("state", state=state, detail=detail))
