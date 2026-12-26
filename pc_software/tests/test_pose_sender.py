"""PoseSender: one request in flight, newest sample wins, reactions to Pi answers (D20)."""

from __future__ import annotations

import json
import threading
import time

import pytest
import requests

from autonomous_robot_pc.camera.pose_stream import PoseSample, PoseStatus
from autonomous_robot_pc.communication.http_client import PiHttpClient
from autonomous_robot_pc.communication.pose_sender import (
    PoseLinkState,
    PoseSender,
    summarize_latency_ms,
)
from autonomous_robot_pc.models import Pose


def valid(x=1.0, stamp=1000):
    return PoseSample(stamp, stamp * 1_000_000, Pose(x, 2.0, 0.5, stamp),
                      PoseStatus.VALID, 0.9)


def missing(stamp=1000):
    return PoseSample(stamp, stamp * 1_000_000, None, PoseStatus.MARKER_MISSING, 0.0)


class ScriptedTransport:
    """Answers like a Pi; `behaviour(call_number, method, url)` returns (status, body) or raises."""

    def __init__(self, behaviour=None):
        self.behaviour = behaviour or (lambda *_: (200, {"accepted": True}))
        self.posts, self.ends, self.in_flight, self.max_in_flight = [], [], 0, 0
        self._lock = threading.Lock()

    def __call__(self, method, url, **kwargs):
        with self._lock:
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
            number = len(self.posts) + len(self.ends) + 1
        try:
            if url.endswith("/v1/pose/end"):
                self.ends.append(json.loads(kwargs["data"]))
            else:
                self.posts.append(json.loads(kwargs["data"]))
            status, body = self.behaviour(number, method, url)
            response = requests.Response()
            response.status_code = status
            response._content = json.dumps(body).encode("utf-8")
            return response
        finally:
            with self._lock:
                self.in_flight -= 1


def make_sender(transport, **options):
    client = PiHttpClient("127.0.0.1", 8000, "abc123", transport=transport)
    states = []
    options.setdefault("on_state", states.append)
    sender = PoseSender(client, "cam-1", **options)
    sender.start()
    return sender, states


@pytest.fixture
def senders():
    created = []

    def build(transport, **options):
        sender, states = make_sender(transport, **options)
        created.append(sender)
        return sender, states

    yield build
    for sender in created:
        sender.close()


def wait_until(condition, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.005)
    return condition()


def test_samples_are_numbered_from_one_and_carry_the_session(senders):
    transport = ScriptedTransport()
    sender, states = senders(transport)
    for sample in (valid(1.0, 1000), missing(1033), valid(2.0, 1066)):
        sender.submit(sample)
        assert sender.drain()
    assert [p["seq"] for p in transport.posts] == [1, 2, 3]
    first, second, _ = transport.posts
    assert first == {
        "schema_version": 1, "camera_session_id": "cam-1", "seq": 1,
        "capture_time_ms": 1000, "status": "VALID",
        "pose": {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5}, "quality": 0.9}
    assert (second["status"], second["pose"]) == ("MARKER_MISSING", None)
    assert states == [PoseLinkState.SENDING]
    assert sender.state is PoseLinkState.SENDING


def test_only_one_request_is_in_flight_and_only_the_newest_sample_is_sent(senders):
    release = threading.Event()
    entered = threading.Event()

    def slow_first(number, *_):
        if number == 1:
            entered.set()
            release.wait(2)
        return 200, {"accepted": True}

    transport = ScriptedTransport(slow_first)
    sender, _ = senders(transport)
    sender.submit(valid(1.0, 1000))
    assert entered.wait(2)
    for index in range(2, 6):                      # four more arrive while the first is stuck
        sender.submit(valid(float(index), 1000 + index))
    release.set()
    assert sender.drain()
    assert [p["pose"]["x_m"] for p in transport.posts] == [1.0, 5.0]
    assert transport.max_in_flight == 1
    assert sender.stats()["dropped"] == 3


def test_seq_keeps_counting_while_the_link_is_retrying(senders):
    def flaky(number, *_):
        if number <= 2:
            raise requests.ConnectionError("down")
        return 200, {"accepted": True}

    transport = ScriptedTransport(flaky)
    sender, states = senders(transport)
    for index in range(3):
        sender.submit(valid(float(index), 1000 + index))
        assert sender.drain()
        if index < 2:
            assert sender.state is PoseLinkState.RETRYING
    assert [p["seq"] for p in transport.posts] == [1, 2, 3]
    assert sender.state is PoseLinkState.SENDING
    assert states == [PoseLinkState.RETRYING, PoseLinkState.SENDING]   # one call per change


@pytest.mark.parametrize("failure", [
    lambda *_: (_ for _ in ()).throw(requests.ReadTimeout()),
    lambda *_: (503, {"error": "pose_unavailable"}),
    lambda *_: (500, {}),
])
def test_timeout_and_server_errors_mean_retrying_not_stopping(senders, failure):
    answers = [failure]
    transport = ScriptedTransport(lambda *args: answers[0](*args))
    sender, _ = senders(transport)
    sender.submit(valid())
    assert sender.drain()
    assert sender.state is PoseLinkState.RETRYING
    answers[0] = lambda *_: (200, {"accepted": True})
    sender.submit(valid(2.0, 1100))
    assert sender.drain()
    assert sender.state is PoseLinkState.SENDING
    assert {p["camera_session_id"] for p in transport.posts} == {"cam-1"}


def test_a_wrong_token_stops_sending(senders):
    transport = ScriptedTransport(lambda *_: (401, {"error": "unauthorized"}))
    sender, states = senders(transport)
    sender.submit(valid())
    assert sender.drain()
    assert sender.state is PoseLinkState.UNAUTHORIZED
    sender.submit(valid(2.0, 1100))
    assert sender.drain()
    assert len(transport.posts) == 1
    assert states == [PoseLinkState.UNAUTHORIZED]


@pytest.mark.parametrize("error", ["session_superseded", "session_ended", "stale_seq"])
def test_a_refused_session_stops_sending_and_never_opens_a_new_one(senders, error):
    transport = ScriptedTransport(lambda *_: (409, {"error": error}))
    sender, _ = senders(transport)
    sender.submit(valid())
    assert sender.drain()
    assert sender.state is PoseLinkState.SUPERSEDED
    for index in range(3):
        sender.submit(valid(float(index), 1100 + index))
    sender.set_camera_offline(True)
    time.sleep(0.05)
    assert sender.drain()
    assert len(transport.posts) == 1


def test_a_malformed_sample_is_counted_but_does_not_stop_the_link(senders):
    answers = [(400, {"error": "invalid_schema"})]
    transport = ScriptedTransport(lambda *_: answers[0])
    sender, _ = senders(transport)
    sender.submit(valid())
    assert sender.drain()
    assert sender.stats()["rejected"] == 1
    answers[0] = (200, {"accepted": True})
    sender.submit(valid(2.0, 1100))
    assert sender.drain()
    assert sender.state is PoseLinkState.SENDING


def test_camera_offline_samples_repeat_until_a_real_sample_arrives(senders):
    transport = ScriptedTransport()
    sender, _ = senders(transport, offline_interval_s=0.02)
    sender.set_camera_offline(True)
    assert wait_until(lambda: len(transport.posts) >= 3)
    offline = list(transport.posts)
    assert all(p["status"] == "CAMERA_OFFLINE" and p["pose"] is None for p in offline)
    assert [p["seq"] for p in offline] == list(range(1, len(offline) + 1))
    sender.submit(valid(3.0, 2000))
    assert sender.drain()
    sent = len(transport.posts)
    time.sleep(0.15)
    assert len(transport.posts) == sent               # offline samples stopped
    assert transport.posts[-1]["status"] == "VALID"


def test_closing_ends_the_session_once_and_ignores_failures(senders):
    def end_fails(number, method, url):
        if url.endswith("/pose/end"):
            raise requests.ConnectionError("gone")
        return 200, {"accepted": True}

    transport = ScriptedTransport(end_fails)
    sender, _ = senders(transport)
    sender.submit(valid())
    assert sender.drain()
    sender.close()
    sender.close()
    assert transport.ends == [{"camera_session_id": "cam-1"}]
    assert sender.state is PoseLinkState.CLOSED


def test_closing_a_refused_session_still_tries_the_end_once(senders):
    transport = ScriptedTransport(lambda *_: (409, {"error": "session_superseded"}))
    sender, _ = senders(transport)
    sender.submit(valid())
    assert sender.drain()
    sender.close()
    assert len(transport.ends) == 1


def test_a_faulty_state_callback_cannot_stop_sending(senders):
    def explode(_state):
        raise RuntimeError("ui bug")

    transport = ScriptedTransport()
    sender, _ = senders(transport, on_state=explode)
    sender.submit(valid())
    assert sender.drain()
    sender.submit(valid(2.0, 1100))
    assert sender.drain()
    assert len(transport.posts) == 2


def test_a_request_finishing_after_close_cannot_reopen_the_link_state(senders, monkeypatch):
    monkeypatch.setattr("autonomous_robot_pc.communication.pose_sender.CLOSE_JOIN_TIMEOUT_S", 0.05)
    release, entered = threading.Event(), threading.Event()

    def stuck_first(number, *_):
        if number == 1:
            entered.set()
            release.wait(2)
        return 200, {"accepted": True}

    transport = ScriptedTransport(stuck_first)
    sender, states = senders(transport)
    sender.submit(valid())
    assert entered.wait(2)
    sender.close()                                  # the join gives up while the POST is stuck
    release.set()
    assert wait_until(lambda: not sender._thread.is_alive())
    assert sender.state is PoseLinkState.CLOSED
    assert states[-1] is PoseLinkState.CLOSED


def test_latency_history_is_bounded(senders, monkeypatch):
    monkeypatch.setattr("autonomous_robot_pc.communication.pose_sender.MAX_LATENCY_SAMPLES", 5)
    sender, _ = senders(ScriptedTransport())
    for index in range(8):
        sender.submit(valid(float(index), 1000 + index))
        assert sender.drain()
    stats = sender.stats()
    assert stats["sent"] == 8 and len(stats["latencies_ms"]) == 5


def test_round_trip_latencies_are_collected(senders):
    transport = ScriptedTransport()
    sender, _ = senders(transport)
    for index in range(3):
        sender.submit(valid(float(index), 1000 + index))
        assert sender.drain()
    stats = sender.stats()
    assert stats["sent"] == 3
    assert len(stats["latencies_ms"]) == 3 and all(v >= 0 for v in stats["latencies_ms"])


def test_latency_summary_uses_nearest_rank_percentiles():
    summary = summarize_latency_ms([float(v) for v in range(1, 101)])
    assert summary == {"count": 100, "median_ms": 50.5, "p95_ms": 95.0, "max_ms": 100.0}
    assert summarize_latency_ms([]) == {"count": 0, "median_ms": None, "p95_ms": None,
                                        "max_ms": None}
