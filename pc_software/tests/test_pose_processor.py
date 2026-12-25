"""PoseProcessor: ArUco + PoseEstimator chạy ở luồng riêng, GUI chỉ nhận kết quả mới nhất."""

import threading
import time

import numpy as np
import pytest

from autonomous_robot_pc.camera.frame import CapturedFrame
from autonomous_robot_pc.camera.pose_processor import PoseProcessor
from autonomous_robot_pc.camera.pose_stream import (
    PoseEstimate,
    PoseSample,
    PoseStatus,
)


def wait_for(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


def frame(n: int) -> CapturedFrame:
    return CapturedFrame(np.zeros((4, 4, 3), np.uint8), 1000 + n, (1000 + n) * 1_000_000)


class FakeSource:
    """Giống LocalCameraWorker ở phần PoseProcessor dùng: take_frame_with_session()."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._latest = None

    def put(self, session_id: str, captured: CapturedFrame) -> None:
        with self._lock:
            self._latest = (session_id, captured)

    def take_frame_with_session(self):
        with self._lock:
            latest, self._latest = self._latest, None
            return latest


class FakeEstimator:
    def __init__(self, delay_s: float = 0.0) -> None:
        self.delay_s = delay_s
        self.calls: list[str] = []
        self.threads: set[int] = set()
        self.tracking_starts: list[int] = []
        self.timeouts: list[int] = []
        self.calibration = None
        self.timeout_sample: PoseSample | None = None
        self._seen: list[int] = []

    def start_tracking(self, monotonic_ns: int) -> None:
        self.threads.add(threading.get_ident())
        self.calls.append("start")
        self.tracking_starts.append(monotonic_ns)

    def estimate(self, captured: CapturedFrame) -> PoseEstimate:
        self.threads.add(threading.get_ident())
        self.calls.append("estimate")
        self._seen.append(captured.timestamp_ms)
        if self.delay_s:
            time.sleep(self.delay_s)
        sample = PoseSample(captured.timestamp_ms, captured.monotonic_ns, None,
                            PoseStatus.MARKER_MISSING, 0.0)
        return PoseEstimate(sample, None)

    def poll_timeout(self, monotonic_ns: int, timestamp_ms: int):
        self.threads.add(threading.get_ident())
        self.timeouts.append(timestamp_ms)
        sample, self.timeout_sample = self.timeout_sample, None
        return sample


@pytest.fixture
def make():
    created = []

    def build(source=None, estimator=None, **kwargs):
        processor = PoseProcessor(source or FakeSource(), estimator or FakeEstimator(), **kwargs)
        created.append(processor)
        return processor

    yield build
    for processor in created:
        processor.stop()
        processor.join(2.0)


def test_estimation_runs_on_its_own_thread_not_the_caller(make):
    source, estimator = FakeSource(), FakeEstimator()
    processor = make(source, estimator)
    processor.start()
    source.put("s1", frame(1))
    assert wait_for(lambda: processor.take_result() is not None)
    assert estimator.threads and threading.get_ident() not in estimator.threads
    assert len(estimator.threads) == 1


def test_result_carries_session_frame_and_estimate(make):
    source = FakeSource()
    processor = make(source)
    processor.start()
    source.put("s1", frame(7))
    results = []
    assert wait_for(lambda: results.append(processor.take_result()) or results[-1] is not None)
    result = results[-1]
    assert result.session_id == "s1"
    assert result.captured.timestamp_ms == 1007
    assert result.estimate.sample.capture_timestamp_ms == 1007
    assert processor.take_result() is None            # đã lấy thì không lấy lại


def test_new_session_resets_tracking_before_its_first_frame(make):
    source, estimator = FakeSource(), FakeEstimator()
    processor = make(source, estimator)
    processor.start()
    source.put("s1", frame(1))
    assert wait_for(lambda: estimator.calls == ["start", "estimate"])
    source.put("s1", frame(2))                        # cùng phiên: không reset
    assert wait_for(lambda: len(estimator.calls) == 3)
    source.put("s2", frame(3))                        # phiên mới: reset rồi mới ước lượng
    assert wait_for(lambda: len(estimator.calls) == 5)
    assert estimator.calls == ["start", "estimate", "estimate", "start", "estimate"]
    assert estimator.tracking_starts == [frame(1).monotonic_ns, frame(3).monotonic_ns]


def test_busy_gui_loses_old_results_but_never_blocks_the_processor(make):
    source, estimator = FakeSource(), FakeEstimator()
    processor = make(source, estimator)
    processor.start()
    for n in range(1, 31):                            # GUI không bao giờ lấy kết quả
        source.put("s1", frame(n))
        time.sleep(0.003)
    assert wait_for(lambda: 1030 in estimator._seen)  # khung cuối vẫn được xử lý
    result = processor.take_result()
    assert result is not None and result.captured.timestamp_ms == 1030
    assert processor.take_result() is None
    assert processor.dropped_results >= 1


def test_every_sample_is_kept_for_logging_even_when_results_are_dropped(make):
    source, estimator = FakeSource(), FakeEstimator()
    processor = make(source, estimator)
    processor.start()
    for n in range(1, 11):
        source.put("s1", frame(n))
        assert wait_for(lambda n=n: n in [s - 1000 for s in estimator._seen])
    samples = processor.drain_samples()
    assert [s.sample.capture_timestamp_ms for s in samples] == [1000 + n for n in range(1, 11)]
    assert all(s.has_frame and s.session_id == "s1" for s in samples)
    assert processor.drain_samples() == []


def test_pose_lost_timeout_is_published_without_a_frame(make):
    source, estimator = FakeSource(), FakeEstimator()
    processor = make(source, estimator)
    processor.start()
    source.put("s1", frame(1))
    assert wait_for(lambda: len(processor.drain_samples()) >= 1 or estimator._seen)
    lost = PoseSample(5000, 5_000_000_000, None, PoseStatus.POSE_LOST, 0.0)
    estimator.timeout_sample = lost
    assert wait_for(lambda: any(not s.has_frame for s in processor.drain_samples()))


def test_listeners_see_every_sample_on_the_processor_thread(make):
    source, estimator = FakeSource(), FakeEstimator()
    processor = make(source, estimator)
    seen = []
    processor.add_listener(lambda session_id, sample: seen.append((session_id, threading.get_ident())))
    processor.start()
    source.put("s9", frame(1))
    assert wait_for(lambda: seen)
    assert seen[0][0] == "s9" and seen[0][1] in estimator.threads


def test_a_failing_listener_does_not_stop_processing(make):
    source, estimator = FakeSource(), FakeEstimator()
    processor = make(source, estimator)

    def broken(session_id, sample):
        raise RuntimeError("listener bug")

    processor.add_listener(broken)
    processor.start()
    source.put("s1", frame(1))
    assert wait_for(lambda: processor.take_result() is not None)
    source.put("s1", frame(2))
    assert wait_for(lambda: processor.take_result() is not None)


def test_stop_ends_the_thread_promptly_even_with_a_slow_estimate(make):
    source, estimator = FakeSource(), FakeEstimator(delay_s=0.2)
    processor = make(source, estimator)
    processor.start()
    source.put("s1", frame(1))
    assert wait_for(lambda: estimator.calls)
    started = time.monotonic()
    processor.stop()
    assert processor.join(2.0)
    assert time.monotonic() - started < 1.0
    assert not processor.is_alive()


def test_configure_changes_the_estimator_between_frames(make):
    source, estimator = FakeSource(), FakeEstimator()
    processor = make(source, estimator)
    processor.start()
    processor.configure(lambda est: setattr(est, "calibration", "new"))
    assert estimator.calibration == "new"
    # sau khi đổi cấu hình, khung kế tiếp bắt đầu theo dõi lại từ đầu
    source.put("s1", frame(1))
    assert wait_for(lambda: estimator.calls[:2] == ["start", "estimate"])
