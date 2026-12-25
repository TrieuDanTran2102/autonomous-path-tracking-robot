"""PoseUplink: one PoseSender per camera session, against the real Pi pose server in-process."""

from __future__ import annotations

import threading
import time

import pytest

from autonomous_robot_pc.camera.pose_stream import PoseSample, PoseStatus
from autonomous_robot_pc.communication.http_client import PiHttpClient
from autonomous_robot_pc.communication.pose_uplink import PoseUplink
from autonomous_robot_pc.models import Pose
from test_pose_simulator import TOKEN, InProcessPi


def valid(stamp=1000):
    return PoseSample(stamp, stamp * 1_000_000, Pose(1.0, 2.0, 0.5, stamp), PoseStatus.VALID, 0.9)


def wait_for(condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


@pytest.fixture
def pi(monkeypatch, tmp_path):
    server = InProcessPi(monkeypatch, tmp_path)
    yield server
    server.close()


@pytest.fixture
def uplinks(pi):
    created = []

    def build(token=TOKEN, transport=None):
        def factory():
            return PiHttpClient("127.0.0.1", pi.port, token, transport=transport or pi._transport)

        uplink = PoseUplink(factory)
        created.append(uplink)
        return uplink

    yield build
    for uplink in created:
        uplink.shutdown()


def read(pi):
    client = PiHttpClient("127.0.0.1", pi.port, TOKEN, transport=pi._transport)
    return client.read_pose().data


def test_a_session_sends_pose_and_the_pi_sees_it_as_usable(pi, uplinks):
    uplink = uplinks()
    assert uplink.status().state == "OFF"
    uplink.open_session("cam-a")
    uplink.submit("cam-a", valid())
    assert wait_for(lambda: uplink.status().state == "SENDING")
    snapshot = read(pi)
    assert snapshot["state"] == "ACTIVE" and snapshot["camera_session_id"] == "cam-a"
    assert snapshot["usable"] is True and snapshot["latest"]["status"] == "VALID"


def test_samples_for_another_session_are_ignored(pi, uplinks):
    uplink = uplinks()
    uplink.open_session("cam-a")
    uplink.submit("cam-old", valid())                    # mẫu muộn của phiên đã đóng
    time.sleep(0.2)
    assert read(pi)["state"] == "NO_SESSION"                # Pi chưa nhận gì, kể cả cam-old


def test_a_lost_camera_tells_the_pi_camera_offline(pi, uplinks):
    uplink = uplinks()
    uplink.open_session("cam-a")
    uplink.submit("cam-a", valid())
    assert wait_for(lambda: uplink.status().state == "SENDING")
    uplink.camera_lost("cam-a")
    assert wait_for(lambda: read(pi)["latest"]["status"] == "CAMERA_OFFLINE")
    assert read(pi)["usable"] is False
    uplink.submit("cam-a", valid(2000))                   # có khung lại: hết offline
    assert wait_for(lambda: read(pi)["latest"]["status"] == "VALID")


def test_reopening_makes_a_new_session_and_the_epoch_grows(pi, uplinks):
    uplink = uplinks()
    uplink.open_session("cam-a")
    uplink.submit("cam-a", valid())
    assert wait_for(lambda: read(pi)["camera_session_id"] == "cam-a")
    epoch = read(pi)["camera_session_epoch"]
    uplink.camera_lost("cam-a")
    uplink.open_session("cam-b")
    uplink.submit("cam-b", valid(3000))
    assert wait_for(lambda: read(pi)["camera_session_id"] == "cam-b")
    assert read(pi)["camera_session_epoch"] == epoch + 1
    assert wait_for(lambda: uplink.status().state == "SENDING")


def test_closing_the_camera_ends_the_session_on_the_pi_without_blocking_the_caller(pi, uplinks):
    ending = threading.Event()

    def slow_end(method, url, **kwargs):
        if url.endswith("/v1/pose/end"):
            ending.set()
            time.sleep(0.4)
        return pi._transport(method, url, **kwargs)

    uplink = uplinks(transport=slow_end)
    uplink.open_session("cam-a")
    uplink.submit("cam-a", valid())
    assert wait_for(lambda: uplink.status().state == "SENDING")
    started = time.monotonic()
    uplink.close_session()
    assert time.monotonic() - started < 0.2               # không chặn luồng gọi (GUI)
    assert uplink.status().state == "OFF"
    assert wait_for(lambda: read(pi)["state"] == "ENDED", timeout=3)
    uplink.shutdown()                                     # đợi hết các luồng đóng


def test_without_pi_credentials_nothing_is_sent_and_the_status_says_so(pi):
    client = {"value": None}
    uplink = PoseUplink(lambda: client["value"])
    try:
        uplink.open_session("cam-a")
        uplink.submit("cam-a", valid())
        status = uplink.status()
        assert status.state == "NOT CONFIGURED" and "IP" in status.detail
        client["value"] = PiHttpClient("127.0.0.1", pi.port, TOKEN, transport=pi._transport)
        uplink.submit("cam-a", valid(1100))               # có cấu hình thì tự nối, cùng phiên
        assert wait_for(lambda: uplink.status().state == "SENDING")
        assert read(pi)["camera_session_id"] == "cam-a"
    finally:
        uplink.shutdown()


def test_another_dashboard_taking_over_is_superseded_and_never_reclaims(pi, uplinks):
    first = uplinks()
    first.open_session("cam-a")
    first.submit("cam-a", valid())
    assert wait_for(lambda: first.status().state == "SENDING")
    second = uplinks()
    second.open_session("cam-b")
    second.submit("cam-b", valid(2000))
    assert wait_for(lambda: read(pi)["camera_session_id"] == "cam-b")
    first.submit("cam-a", valid(2100))
    assert wait_for(lambda: first.status().state == "SUPERSEDED")
    assert "reopen" in first.status().detail.lower()
    epoch = read(pi)["camera_session_epoch"]
    for stamp in range(2200, 2500, 50):
        first.submit("cam-a", valid(stamp))
    time.sleep(0.2)
    snapshot = read(pi)
    assert snapshot["camera_session_id"] == "cam-b" and snapshot["camera_session_epoch"] == epoch


def test_a_wrong_token_is_unauthorized_with_a_reason(pi, uplinks):
    uplink = uplinks(token="wrong")
    uplink.open_session("cam-a")
    uplink.submit("cam-a", valid())
    assert wait_for(lambda: uplink.status().state == "UNAUTHORIZED")
    assert "token" in uplink.status().detail.lower()


def test_an_unreachable_pi_is_retrying_and_recovers(pi, uplinks):
    uplink = uplinks()
    uplink.open_session("cam-a")
    uplink.submit("cam-a", valid())
    assert wait_for(lambda: uplink.status().state == "SENDING")
    pi.network_up = False
    uplink.submit("cam-a", valid(1100))
    assert wait_for(lambda: uplink.status().state == "RETRYING")
    assert uplink.status().detail
    pi.network_up = True
    uplink.submit("cam-a", valid(1200))
    assert wait_for(lambda: uplink.status().state == "SENDING")


def test_a_bad_pi_address_is_reported_not_raised(pi):
    from autonomous_robot_pc.communication.http_client import PiError

    def bad_factory():
        raise PiError("bad_config", "địa chỉ Pi không hợp lệ")

    uplink = PoseUplink(bad_factory)
    try:
        uplink.open_session("cam-a")
        uplink.submit("cam-a", valid())
        assert uplink.status().state == "NOT CONFIGURED"
    finally:
        uplink.shutdown()


def test_shutdown_is_safe_to_repeat_and_without_a_session(uplinks):
    uplink = uplinks()
    uplink.shutdown()
    uplink.shutdown()
    assert uplink.status().state == "OFF"


def test_an_automatic_reopen_does_not_retake_a_superseded_session_only_the_operator_does(pi, uplinks):
    first = uplinks()
    first.open_session("cam-a")
    first.submit("cam-a", valid())
    assert wait_for(lambda: first.status().state == "SENDING")
    second = uplinks()
    second.open_session("cam-b")
    second.submit("cam-b", valid(2000))
    assert wait_for(lambda: read(pi)["camera_session_id"] == "cam-b")
    first.submit("cam-a", valid(2100))
    assert wait_for(lambda: first.status().state == "SUPERSEDED")
    epoch = read(pi)["camera_session_epoch"]

    first.camera_lost("cam-a")                    # camera rút rồi tự mở lại: phiên mới do worker tạo
    first.open_session("cam-a2")
    first.submit("cam-a2", valid(2200))
    time.sleep(0.3)
    assert first.status().state == "SUPERSEDED"
    snapshot = read(pi)
    assert snapshot["camera_session_id"] == "cam-b" and snapshot["camera_session_epoch"] == epoch

    first.close_session()                         # người vận hành đóng rồi mở lại camera
    first.open_session("cam-a3")
    first.submit("cam-a3", valid(2300))
    assert wait_for(lambda: read(pi)["camera_session_id"] == "cam-a3")
    assert wait_for(lambda: first.status().state == "SENDING")


def test_a_wrong_token_also_stays_stopped_across_an_automatic_reopen(pi, uplinks):
    uplink = uplinks(token="wrong")
    uplink.open_session("cam-a")
    uplink.submit("cam-a", valid())
    assert wait_for(lambda: uplink.status().state == "UNAUTHORIZED")
    uplink.camera_lost("cam-a")
    uplink.open_session("cam-a2")
    uplink.submit("cam-a2", valid(1100))
    time.sleep(0.2)
    assert uplink.status().state == "UNAUTHORIZED"
