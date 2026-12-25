"""PiHttpClient pose calls against a fake transport; no socket, no Pi."""

from __future__ import annotations

import json

import pytest
import requests

from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient

TOKEN = "abc123"


def sample(**overrides):
    payload = {
        "schema_version": 1, "camera_session_id": "cam-1", "seq": 1,
        "capture_time_ms": 1_700_000_000_000, "status": "VALID",
        "pose": {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5}, "quality": 0.9,
    }
    payload.update(overrides)
    return payload


class FakeTransport:
    def __init__(self, status=200, body=None, raises=None):
        self.status, self.body, self.raises = status, body if body is not None else {}, raises
        self.calls = []

    def __call__(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.raises is not None:
            raise self.raises
        response = requests.Response()
        response.status_code = self.status
        response._content = json.dumps(self.body).encode("utf-8")
        return response


def client_for(transport):
    return PiHttpClient("127.0.0.1", 8000, TOKEN, transport=transport)


def test_post_pose_sends_the_sample_as_json_with_the_token():
    transport = FakeTransport(body={"accepted": True})
    with client_for(transport) as client:
        reply = client.post_pose(sample())
    (method, url, kwargs), = transport.calls
    assert (method, url) == ("POST", "http://127.0.0.1:8000/v1/pose")
    assert json.loads(kwargs["data"]) == sample()
    assert kwargs["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert kwargs["headers"]["Content-Type"] == "application/json"
    assert reply.data == {"accepted": True} and reply.latency_ms >= 0


def test_duplicate_acceptance_is_visible_to_the_caller():
    with client_for(FakeTransport(body={"accepted": True, "duplicate": True})) as client:
        assert client.post_pose(sample()).data["duplicate"] is True


def test_a_non_finite_value_never_leaves_the_pc():
    transport = FakeTransport()
    with client_for(transport) as client, pytest.raises(PiError) as caught:
        client.post_pose(sample(quality=float("nan")))
    assert caught.value.kind == "pose_rejected"
    assert transport.calls == []


def test_raw_post_sends_the_bytes_untouched_for_fault_injection():
    transport = FakeTransport(status=400, body={"error": "invalid_json"})
    with client_for(transport) as client, pytest.raises(PiError) as caught:
        client.post_pose_raw(b"{oops")
    assert transport.calls[0][2]["data"] == b"{oops"
    assert caught.value.kind == "pose_rejected" and caught.value.code == "invalid_json"


@pytest.mark.parametrize(("status", "error", "kind"), [
    (409, "session_superseded", "session_superseded"),
    (409, "session_ended", "session_ended"),
    (409, "stale_seq", "stale_seq"),
    (400, "invalid_schema", "pose_rejected"),
    (400, "unsupported_schema", "pose_rejected"),
    (400, "non_finite", "pose_rejected"),
    (400, "invalid_json", "pose_rejected"),
    (413, "too_large", "pose_rejected"),
])
def test_pose_rejections_get_their_own_error_kinds(status, error, kind):
    with client_for(FakeTransport(status, {"error": error})) as client, \
            pytest.raises(PiError) as caught:
        client.post_pose(sample())
    assert caught.value.kind == kind
    assert caught.value.code == error


@pytest.mark.parametrize(("status", "kind"), [(401, "unauthorized"), (503, "server_error"),
                                              (500, "server_error")])
def test_other_failures_keep_the_existing_kinds(status, kind):
    with client_for(FakeTransport(status, {"error": "pose_unavailable"})) as client, \
            pytest.raises(PiError) as caught:
        client.post_pose(sample())
    assert caught.value.kind == kind


@pytest.mark.parametrize(("raised", "kind"), [
    (requests.ReadTimeout(), "timeout"),
    (requests.ConnectTimeout(), "timeout"),
    (requests.ConnectionError(), "unreachable"),
])
def test_network_failures_keep_the_existing_kinds(raised, kind):
    with client_for(FakeTransport(raises=raised)) as client, pytest.raises(PiError) as caught:
        client.post_pose(sample())
    assert caught.value.kind == kind


def test_an_unknown_409_on_the_pose_route_is_still_a_bad_request():
    with client_for(FakeTransport(409, {"error": "something_new"})) as client, \
            pytest.raises(PiError) as caught:
        client.post_pose(sample())
    assert caught.value.kind == "bad_request"


def test_old_routes_do_not_gain_the_pose_error_kinds():
    with client_for(FakeTransport(409, {"error": "stale_seq"})) as client, \
            pytest.raises(PiError) as caught:
        client.echo("hello")
    assert caught.value.kind == "bad_request"


def test_end_pose_session_names_the_session():
    transport = FakeTransport(body={"ended": True})
    with client_for(transport) as client:
        reply = client.end_pose_session("cam-1")
    (method, url, kwargs), = transport.calls
    assert (method, url) == ("POST", "http://127.0.0.1:8000/v1/pose/end")
    assert json.loads(kwargs["data"]) == {"camera_session_id": "cam-1"}
    assert reply.data == {"ended": True}


def test_end_pose_session_reports_a_superseded_session_with_its_own_kind():
    with client_for(FakeTransport(409, {"error": "session_superseded"})) as client, \
            pytest.raises(PiError) as caught:
        client.end_pose_session("cam-1")
    assert caught.value.kind == "session_superseded"


def test_read_pose_returns_the_snapshot():
    snapshot = {"state": "ACTIVE", "usable": True, "storage_ok": True}
    transport = FakeTransport(body=snapshot)
    with client_for(transport) as client:
        assert client.read_pose().data == snapshot
    assert transport.calls[0][:2] == ("GET", "http://127.0.0.1:8000/v1/pose")
