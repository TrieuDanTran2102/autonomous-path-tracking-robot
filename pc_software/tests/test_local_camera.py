"""LocalCameraWorker against a fake capture: sessions, loss and reopen, exposure lock."""

from __future__ import annotations

import threading
import time
import uuid

import numpy as np
import pytest

from autonomous_robot_pc.camera.frame import CapturedFrame
from autonomous_robot_pc.camera.local_camera import (
    CameraState,
    LocalCameraWorker,
    lock_exposure_and_gain,
)


class FakeCapture:
    """Behaves like cv2.VideoCapture: read() blocks briefly, then returns a frame or fails."""

    CAP_AUTO_EXPOSURE, CAP_EXPOSURE, CAP_GAIN = 21, 15, 14

    def __init__(self, *, opens=True, frames=None, supports_lock=True):
        self.opens, self.supports_lock = opens, supports_lock
        self.frames_left = frames          # None means unlimited
        self.released = threading.Event()
        self.props = {21: 3.0, 15: -6.0, 14: 4.0}
        self.set_calls = []
        self.read_calls = 0

    def isOpened(self):
        return self.opens and not self.released.is_set()

    def read(self):
        time.sleep(0.002)
        self.read_calls += 1
        if self.released.is_set() or not self.opens:
            return False, None
        if self.frames_left is not None:
            if self.frames_left <= 0:
                return False, None
            self.frames_left -= 1
        return True, np.full((24, 32, 3), self.read_calls % 255, dtype=np.uint8)

    def set(self, prop, value):
        self.set_calls.append((prop, value))
        if not self.supports_lock:
            return False
        self.props[prop] = value
        return True

    def get(self, prop):
        return self.props.get(prop, 0.0) if self.supports_lock else -1.0

    def release(self):
        self.released.set()


class Factory:
    """Hands out scripted captures in order; the last one repeats."""

    def __init__(self, *captures):
        self.captures, self.devices = list(captures), []

    def __call__(self, device):
        self.devices.append(device)
        index = min(len(self.devices) - 1, len(self.captures) - 1)
        return self.captures[index]


def wait_for(condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.005)
    return condition()


@pytest.fixture
def workers():
    created = []

    def build(factory, **options):
        options.setdefault("frame_timeout_s", 0.1)
        options.setdefault("reopen_interval_s", 0.03)
        worker = LocalCameraWorker(2, capture_factory=factory, **options)
        created.append(worker)
        return worker

    yield build
    for worker in created:
        worker.stop()
    for worker in created:
        wait_for(lambda: not worker.is_alive())


def test_it_starts_closed_and_opens_the_chosen_device(workers):
    factory = Factory(FakeCapture())
    worker = workers(factory)
    assert worker.state is CameraState.CLOSED and worker.camera_session_id is None
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    assert factory.devices == [2]


def test_every_open_starts_a_new_uuid4_session(workers):
    worker = workers(Factory(FakeCapture()))
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    session = worker.camera_session_id
    assert uuid.UUID(session).version == 4
    events = worker.take_events()
    assert [e.kind for e in events if e.kind != "state"] == ["session_opened"]
    assert next(e for e in events if e.kind == "session_opened").session_id == session


def test_frames_are_stamped_and_only_the_newest_is_kept(workers):
    worker = workers(Factory(FakeCapture()))
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    time.sleep(0.1)                                   # many frames arrive; nobody takes them
    before_ns, before_ms = time.perf_counter_ns(), time.time_ns() // 1_000_000
    frame = worker.take_frame()
    assert isinstance(frame, CapturedFrame)
    assert frame.monotonic_ns <= before_ns and before_ns - frame.monotonic_ns < 500_000_000
    assert abs(frame.timestamp_ms - before_ms) < 500
    assert worker.take_frame() is None                # taken: no old frame is queued behind it
    assert wait_for(lambda: worker.take_frame() is not None)


def test_a_frame_comes_with_the_session_it_belongs_to(workers):
    worker = workers(Factory(FakeCapture()))
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    taken = []
    assert wait_for(lambda: taken.append(worker.take_frame_with_session()) or taken[-1] is not None)
    session_id, frame = taken[-1]
    assert session_id == worker.camera_session_id and isinstance(frame, CapturedFrame)


def test_silent_camera_is_lost_with_a_reason_and_reopens_into_a_new_session(workers):
    first = FakeCapture(frames=5)                     # then it stops delivering frames
    second = FakeCapture()
    worker = workers(Factory(first, second))
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    old_session = worker.camera_session_id
    assert wait_for(lambda: worker.state is CameraState.LOST)
    assert "no frame" in worker.detail
    assert first.released.is_set()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    assert worker.camera_session_id != old_session
    kinds = [(e.kind, e.session_id) for e in worker.take_events() if e.kind != "state"]
    assert kinds[0][0] == "session_opened" and kinds[1] == ("session_closed", old_session)
    assert kinds[2] == ("session_opened", worker.camera_session_id)


def test_states_are_announced_in_order(workers):
    worker = workers(Factory(FakeCapture(frames=3), FakeCapture()))
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    assert wait_for(lambda: worker.state is CameraState.LOST)
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    states = [e.state for e in worker.take_events() if e.kind == "state"]
    assert states[:2] == [CameraState.OPENING, CameraState.LIVE]
    assert CameraState.LOST in states and CameraState.REOPENING in states
    assert states.index(CameraState.LOST) < states.index(CameraState.REOPENING)


def test_a_camera_that_cannot_be_opened_keeps_being_retried(workers):
    worker = workers(Factory(FakeCapture(opens=False), FakeCapture(opens=False), FakeCapture()))
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LOST)
    assert "cannot open" in worker.detail and worker.camera_session_id is None
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    assert worker.camera_session_id is not None


def test_lost_clears_the_old_frame_so_nothing_stale_is_served(workers):
    worker = workers(Factory(FakeCapture(frames=3), FakeCapture(opens=False)))
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LOST)
    assert worker.take_frame() is None and worker.take_frame_with_session() is None


def test_stop_during_reopen_does_not_hang_and_closes_the_session(workers):
    worker = workers(Factory(FakeCapture(frames=3), FakeCapture(opens=False)),
                     reopen_interval_s=30.0)
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LOST)
    started = time.monotonic()
    worker.stop()
    assert wait_for(lambda: not worker.is_alive(), timeout=1.0)
    assert time.monotonic() - started < 1.0
    assert worker.state is CameraState.CLOSED


def test_stop_releases_the_camera_and_ends_the_session(workers):
    capture = FakeCapture()
    worker = workers(Factory(capture))
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    session = worker.camera_session_id
    worker.stop()
    assert wait_for(lambda: not worker.is_alive())
    assert capture.released.is_set() and worker.state is CameraState.CLOSED
    assert worker.camera_session_id is None
    assert ("session_closed", session) in [(e.kind, e.session_id) for e in worker.take_events()]


def test_a_factory_that_raises_is_a_lost_camera_not_a_crash(workers):
    calls = []

    def factory(device):
        calls.append(device)
        if len(calls) == 1:
            raise OSError("driver exploded")
        return FakeCapture()

    worker = workers(factory)
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LOST)
    assert "driver exploded" in worker.detail
    assert wait_for(lambda: worker.state is CameraState.LIVE)


# -- exposure and gain lock -----------------------------------------------------------

def test_exposure_and_gain_are_locked_when_the_driver_supports_it():
    capture = FakeCapture()
    result = lock_exposure_and_gain(capture)
    assert result.exposure_locked and result.gain_locked
    assert "exposure locked" in result.text and "gain locked" in result.text
    assert capture.props[15] == -6.0 and capture.props[14] == 4.0   # kept at their values


def test_the_worker_sets_the_configured_exposure_and_gain(workers):
    capture = FakeCapture()
    worker = workers(Factory(capture), exposure=-7, gain=10)
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    assert capture.props[15] == -7.0 and capture.props[14] == 10.0
    assert "exposure locked at -7" in worker.detail and "gain locked at 10" in worker.detail


def test_an_unsupported_driver_is_reported_not_pretended():
    result = lock_exposure_and_gain(FakeCapture(supports_lock=False))
    assert not result.exposure_locked and not result.gain_locked
    assert "not locked" in result.text


def test_the_worker_reports_the_lock_in_its_status(workers):
    worker = workers(Factory(FakeCapture()))
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    assert "exposure locked" in worker.detail
    other = workers(Factory(FakeCapture(supports_lock=False)))
    other.start()
    assert wait_for(lambda: other.state is CameraState.LIVE)
    assert "not locked" in other.detail


def test_locking_can_be_switched_off(workers):
    capture = FakeCapture()
    worker = workers(Factory(capture), lock_exposure_gain=False)
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    assert capture.set_calls == [] and "left automatic" in worker.detail


def test_a_driver_that_raises_from_isopened_is_a_lost_camera_not_a_dead_thread(workers):
    class Broken(FakeCapture):
        def isOpened(self):
            raise OSError("driver exploded")

    broken, good = Broken(), FakeCapture()
    worker = workers(Factory(broken, good), reopen_interval_s=0.05)
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)    # lần mở thứ hai thành công
    assert worker.is_alive() and broken.released.is_set()

class SlowCapture(FakeCapture):
    """Giống DirectShow sau khi rút dây: read() vẫn ok=True nhưng chỉ ra khung mỗi `delay` giây."""

    def __init__(self, *, fast_frames, delay, **kwargs):
        super().__init__(**kwargs)
        self.fast_frames, self.delay = fast_frames, delay

    def read(self):
        ok, image = super().read()
        if ok and self.read_calls > self.fast_frames:
            time.sleep(self.delay)
        return ok, image


def test_frames_that_keep_coming_but_slow_to_a_crawl_are_a_lost_camera(workers):
    """Rút camera DirectShow: khung đen vẫn đến, nhưng chậm; không phải 'không có khung'."""
    stalled, good = SlowCapture(fast_frames=10, delay=0.12), FakeCapture()
    worker = workers(Factory(stalled, good), frame_timeout_s=5.0, max_frame_gap_s=0.05)
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    old_session = worker.camera_session_id
    assert wait_for(lambda: worker.state is CameraState.LOST)
    assert "slow" in worker.detail and stalled.released.is_set()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    assert worker.camera_session_id != old_session


def test_a_single_slow_frame_is_a_hiccup_not_a_loss(workers):
    class Hiccup(FakeCapture):
        def read(self):
            ok, image = super().read()
            if self.read_calls == 20:
                time.sleep(0.2)
            return ok, image

    worker = workers(Factory(Hiccup()), frame_timeout_s=5.0, max_frame_gap_s=0.05)
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    time.sleep(0.6)                                   # đã qua khung chậm
    assert worker.state is CameraState.LIVE


def test_a_slow_first_frame_after_opening_is_not_counted(workers):
    class SlowStart(FakeCapture):
        def read(self):
            if self.read_calls == 0:
                time.sleep(0.3)
            return super().read()

    worker = workers(Factory(SlowStart()), frame_timeout_s=5.0, max_frame_gap_s=0.05)
    worker.start()
    assert wait_for(lambda: worker.state is CameraState.LIVE)
    time.sleep(0.5)
    assert worker.state is CameraState.LIVE
