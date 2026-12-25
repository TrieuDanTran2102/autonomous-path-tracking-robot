"""Chạy nhận dạng marker và PoseEstimator ở luồng riêng, tách khỏi GUI.

Nguồn khung (LocalCameraWorker) chỉ giữ khung mới nhất; PoseProcessor lấy khung đó, ước lượng
Pose xe rồi để lại kết quả mới nhất cho GUI. GUI bận thì kết quả cũ bị bỏ, bộ xử lý không bao giờ
phải chờ GUI. Mọi mẫu (PoseSample) vẫn được giữ trong hàng đợi có giới hạn để ghi log và đo tần
số, và được báo cho các listener (ví dụ PoseSender) ngay trên luồng xử lý.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from autonomous_robot_pc.camera.frame import CapturedFrame
from autonomous_robot_pc.camera.pose_stream import PoseEstimate, PoseSample

log = logging.getLogger(__name__)

IDLE_WAIT_S = 0.005
SAMPLE_CAPACITY = 512


class FrameSource(Protocol):
    def take_frame_with_session(self) -> tuple[str, CapturedFrame] | None: ...


@dataclass(frozen=True, slots=True)
class ProcessedFrame:
    session_id: str
    captured: CapturedFrame
    estimate: PoseEstimate


@dataclass(frozen=True, slots=True)
class ProcessedSample:
    session_id: str | None
    sample: PoseSample
    has_frame: bool    # False: mẫu POSE_LOST do hết thời gian, không đi kèm khung hình


class PoseProcessor:
    def __init__(self, source: FrameSource, estimator, *,
                 sample_capacity: int = SAMPLE_CAPACITY) -> None:
        self._source = source
        self._estimator = estimator
        self._lock = threading.Lock()              # bảo vệ kết quả/mẫu/listener
        self._estimator_lock = threading.Lock()    # estimator chỉ dùng bởi một luồng một lúc
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="Pose processor", daemon=True)
        self._result: ProcessedFrame | None = None
        self._samples: deque[ProcessedSample] = deque(maxlen=sample_capacity)
        self._listeners: list[Callable[[str | None, PoseSample], None]] = []
        self._session_id: str | None = None
        self._restart_tracking = False
        self.dropped_results = 0

    # -- vòng đời -------------------------------------------------------------------

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> bool:
        if self._thread.is_alive():
            self._thread.join(timeout)
        return not self._thread.is_alive()

    def is_alive(self) -> bool:
        return self._thread.is_alive()

    # -- giao diện cho GUI ----------------------------------------------------------

    def take_result(self) -> ProcessedFrame | None:
        with self._lock:
            result, self._result = self._result, None
            return result

    def drain_samples(self) -> list[ProcessedSample]:
        with self._lock:
            samples = list(self._samples)
            self._samples.clear()
            return samples

    def add_listener(self, listener: Callable[[str | None, PoseSample], None]) -> None:
        """Gọi trên luồng xử lý cho mỗi mẫu; listener phải trả về nhanh và không chặn."""
        with self._lock:
            self._listeners.append(listener)

    def configure(self, change: Callable[[object], None]) -> None:
        """Đổi cấu hình estimator (ví dụ hiệu chuẩn) một cách an toàn với luồng xử lý.

        Khung kế tiếp sẽ bắt đầu theo dõi lại, giống như khi đổi phiên camera."""
        with self._estimator_lock:
            change(self._estimator)
            self._restart_tracking = True

    # -- luồng xử lý ----------------------------------------------------------------

    def _run(self) -> None:
        while not self._stop.is_set():
            taken = self._source.take_frame_with_session()
            if taken is None:
                self._poll_timeout()
                self._stop.wait(IDLE_WAIT_S)
                continue
            try:
                self._process(*taken)
            except Exception:  # noqa: BLE001 - một khung hỏng không được làm dừng luồng
                log.exception("pose estimation failed for one frame")

    def _process(self, session_id: str, captured: CapturedFrame) -> None:
        with self._estimator_lock:
            if session_id != self._session_id or self._restart_tracking:
                self._estimator.start_tracking(captured.monotonic_ns)
                self._session_id = session_id
                self._restart_tracking = False
            estimate = self._estimator.estimate(captured)
        with self._lock:
            if self._result is not None:
                self.dropped_results += 1
            self._result = ProcessedFrame(session_id, captured, estimate)
        self._publish(session_id, estimate.sample, has_frame=True)

    def _poll_timeout(self) -> None:
        with self._estimator_lock:
            if self._session_id is None:
                return
            # cùng đồng hồ với dấu thời gian khung của LocalCameraWorker (perf_counter_ns)
            sample = self._estimator.poll_timeout(time.perf_counter_ns(), time.time_ns() // 1_000_000)
            session_id = self._session_id
        if sample is not None:
            self._publish(session_id, sample, has_frame=False)

    def _publish(self, session_id: str | None, sample: PoseSample, *, has_frame: bool) -> None:
        with self._lock:
            self._samples.append(ProcessedSample(session_id, sample, has_frame))
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(session_id, sample)
            except Exception:  # noqa: BLE001
                log.exception("pose listener failed")
