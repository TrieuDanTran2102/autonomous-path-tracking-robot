"""Pose HTTP contract against a real PiHttpServer on an ephemeral port."""

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from robot_pi.api.http_server import PiHttpServer
from robot_pi.pose.pose_intake import PoseIntake
from robot_pi.pose.pose_store import PoseStore

TOKEN = "secret"


class FakeClock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


def sample(**overrides):
    payload = {
        "schema_version": 1,
        "camera_session_id": "cam-1",
        "seq": 1,
        "capture_time_ms": 1_700_000_000_000,
        "status": "VALID",
        "pose": {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5},
        "quality": 0.9,
    }
    payload.update(overrides)
    return payload


class PoseServerCase(unittest.TestCase):
    def start_server(self, intake):
        kwargs = {} if intake is None else {"pose_intake": intake}
        server = PiHttpServer(("127.0.0.1", 0), TOKEN, **kwargs)
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.addCleanup(stop)
        return server.server_address[1]

    def call(self, method, path, body=None, token=TOKEN, port=None, headers=None):
        client = http.client.HTTPConnection("127.0.0.1", port or self.port, timeout=2)
        try:
            sent = dict(headers or {})
            if token is not None:
                sent["Authorization"] = f"Bearer {token}"
            if body is not None and not isinstance(body, (bytes, str)):
                body = json.dumps(body)
            if isinstance(body, str):
                body = body.encode("utf-8")
            client.request(method, path, body=body, headers=sent)
            response = client.getresponse()
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)
        finally:
            client.close()


class PoseHttpTest(PoseServerCase):
    def setUp(self):
        self.clock = FakeClock()
        self.port = self.start_server(PoseIntake(clock=self.clock))

    def test_sample_is_accepted_and_read_back_with_its_age(self):
        status, body = self.call("GET", "/v1/pose")
        self.assertEqual(status, 200)
        self.assertEqual(body["state"], "NO_SESSION")
        self.assertIsNone(body["latest"])

        status, _ = self.call("POST", "/v1/pose", sample())
        self.assertEqual(status, 200)
        self.clock.now = 100.5
        status, body = self.call("GET", "/v1/pose")
        self.assertEqual(status, 200)
        self.assertEqual(body["state"], "ACTIVE")
        self.assertEqual(body["camera_session_id"], "cam-1")
        self.assertEqual(body["latest"]["status"], "VALID")
        self.assertEqual(body["latest"]["pose"],
                         {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5})
        self.assertEqual(body["sample_age_ms"], 500)

    def test_the_removed_pi_camera_routes_are_not_found(self):
        for method, path in (("GET", "/v1/camera/frame"), ("GET", "/v1/camera/aruco"),
                             ("GET", "/v1/camera/captures/s/c/image"),
                             ("POST", "/v1/camera/captures")):
            with self.subTest(path):
                self.assertEqual(self.call(method, path, {} if method == "POST" else None)[0], 404)

    def test_status_reports_only_the_motor_link(self):
        status, body = self.call("GET", "/v1/status")
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"motor_link"})

    def test_pose_routes_require_the_bearer_token(self):
        for token in (None, "wrong"):
            with self.subTest(token):
                self.assertEqual(self.call("GET", "/v1/pose", token=token)[0], 401)
                self.assertEqual(
                    self.call("POST", "/v1/pose", sample(), token=token)[0], 401)
        self.assertEqual(self.call("GET", "/v1/pose")[1]["state"], "NO_SESSION")

    def test_bad_requests_get_their_own_error_code_and_keep_the_held_sample(self):
        self.assertEqual(self.call("POST", "/v1/pose", sample(seq=1))[0], 200)
        cases = [
            ("not json", b"{nope", 400, "invalid_json"),
            ("empty body", b"", 400, "invalid_json"),
            ("NaN literal", b'{"schema_version":1,"quality":NaN}', 400, "non_finite"),
            ("Infinity literal", b'{"schema_version":1,"quality":Infinity}', 400, "non_finite"),
            ("overflowing number", json.dumps(sample(quality=0)).replace(
                '"quality": 0', '"quality": 1e999').encode(), 400, "non_finite"),
            ("wrong schema", json.dumps(sample(schema_version=2)).encode(),
             400, "unsupported_schema"),
            ("bad field", json.dumps(sample(seq="2")).encode(), 400, "invalid_schema"),
            ("VALID without pose", json.dumps(sample(seq=2, pose=None)).encode(),
             400, "invalid_schema"),
        ]
        for name, body, status, code in cases:
            with self.subTest(name):
                got_status, got_body = self.call("POST", "/v1/pose", body)
                self.assertEqual((got_status, got_body["error"]), (status, code))
        self.assertEqual(self.call("GET", "/v1/pose")[1]["latest"]["seq"], 1)

    def test_an_integer_too_big_for_a_float_is_a_400_and_the_server_keeps_serving(self):
        body = json.dumps(sample()).replace('"quality": 0.9', f'"quality": {"9" * 400}')
        status, answer = self.call("POST", "/v1/pose", body)
        self.assertEqual((status, answer["error"]), (400, "non_finite"))
        self.assertEqual(self.call("POST", "/v1/pose", sample(seq=2))[0], 200)

    def test_oversized_body_is_refused(self):
        status, body = self.call("POST", "/v1/pose", b" " * 5000)
        self.assertEqual((status, body["error"]), (413, "too_large"))

    def test_pose_is_unavailable_when_no_intake_is_attached(self):
        port = self.start_server(None)
        status, body = self.call("GET", "/v1/pose", port=port)
        self.assertEqual((status, body["error"]), (503, "pose_unavailable"))
        status, body = self.call("POST", "/v1/pose", sample(), port=port)
        self.assertEqual((status, body["error"]), (503, "pose_unavailable"))

    def test_camera_session_rules_are_visible_over_http(self):
        status, body = self.call("POST", "/v1/pose", sample(seq=1))
        self.assertEqual((status, body), (200, {"accepted": True}))
        status, body = self.call("POST", "/v1/pose", sample(seq=1))
        self.assertEqual((status, body), (200, {"accepted": True, "duplicate": True}))
        status, body = self.call("POST", "/v1/pose", sample(seq=3))
        self.assertEqual(status, 200)
        status, body = self.call("POST", "/v1/pose", sample(seq=2))
        self.assertEqual((status, body["error"]), (409, "stale_seq"))

        status, _ = self.call("POST", "/v1/pose", sample(camera_session_id="cam-2", seq=1))
        self.assertEqual(status, 200)
        status, body = self.call("POST", "/v1/pose", sample(camera_session_id="cam-1", seq=4))
        self.assertEqual((status, body["error"]), (409, "session_superseded"))

        status, body = self.call("GET", "/v1/pose")
        self.assertEqual(body["camera_session_id"], "cam-2")
        self.assertEqual(body["camera_session_epoch"], 2)
        self.assertIsInstance(body["session_changed_at"], int)
        self.assertEqual(body["latest"]["seq"], 1)

    def test_ending_a_session_over_http(self):
        self.call("POST", "/v1/pose", sample(seq=1))
        status, body = self.call("POST", "/v1/pose/end", {"camera_session_id": "cam-1"})
        self.assertEqual((status, body), (200, {"ended": True}))
        self.assertEqual(self.call("GET", "/v1/pose")[1]["state"], "ENDED")
        status, body = self.call("POST", "/v1/pose", sample(seq=2))
        self.assertEqual((status, body["error"]), (409, "session_ended"))
        status, body = self.call("POST", "/v1/pose/end", {"camera_session_id": "cam-1"})
        self.assertEqual(status, 200)
        status, body = self.call("POST", "/v1/pose/end", {"camera_session_id": "other"})
        self.assertEqual((status, body["error"]), (409, "session_superseded"))

    def test_end_request_errors_and_authentication(self):
        self.assertEqual(self.call("POST", "/v1/pose/end", {"camera_session_id": "cam-1"},
                                   token=None)[0], 401)
        self.assertEqual(self.call("POST", "/v1/pose/end", {"camera_session_id": "cam-1"},
                                   token="wrong")[0], 401)
        cases = [
            ("not json", b"{nope", 400, "invalid_json"),
            ("no session id", b"{}", 400, "invalid_schema"),
            ("unsafe id", b'{"camera_session_id": "../x"}', 400, "invalid_schema"),
            ("oversized", b" " * 5000, 413, "too_large"),
        ]
        for name, body, status, code in cases:
            with self.subTest(name):
                got_status, got_body = self.call("POST", "/v1/pose/end", body)
                self.assertEqual((got_status, got_body["error"]), (status, code))
        port = self.start_server(None)
        status, body = self.call("POST", "/v1/pose/end", {"camera_session_id": "cam-1"},
                                 port=port)
        self.assertEqual((status, body["error"]), (503, "pose_unavailable"))

    def test_freshness_fields_follow_the_pi_clock_over_http(self):
        self.call("POST", "/v1/pose", sample(seq=1))
        body = self.call("GET", "/v1/pose")[1]
        self.assertEqual((body["usable"], body["pose_age_ms"], body["state"]),
                         (True, 0, "ACTIVE"))

        self.clock.now = 100.5
        body = self.call("GET", "/v1/pose")[1]
        self.assertEqual((body["usable"], body["pose_age_ms"]), (False, 500))

        self.call("POST", "/v1/pose", sample(seq=2))
        self.assertTrue(self.call("GET", "/v1/pose")[1]["usable"])
        self.call("POST", "/v1/pose", sample(seq=3, status="MARKER_MISSING", pose=None))
        self.assertFalse(self.call("GET", "/v1/pose")[1]["usable"])

        self.clock.now = 105.0
        body = self.call("GET", "/v1/pose")[1]
        self.assertEqual((body["state"], body["usable"]), ("EXPIRED", False))
        self.assertEqual(body["camera_session_id"], "cam-1")

        self.call("POST", "/v1/pose", sample(seq=4))
        body = self.call("GET", "/v1/pose")[1]
        self.assertEqual((body["state"], body["usable"], body["camera_session_epoch"]),
                         ("ACTIVE", True, 1))

    def test_existing_routes_are_unchanged(self):
        status, body = self.call("GET", "/v1/ping", token=None)
        self.assertEqual((status, body["ok"]), (200, True))
        status, body = self.call("GET", "/v1/status")
        self.assertEqual(status, 200)
        self.assertIn("motor_link", body)
        status, body = self.call("POST", "/v1/echo", {"text": "hi"})
        self.assertEqual((status, body["echo"]), (200, "hi"))
        self.assertEqual(self.call("GET", "/v1/nope")[0], 404)


class PoseStorageHttpTest(PoseServerCase):
    """Same server, now with a recorder behind the intake."""

    def serve_with(self, store):
        self.clock = FakeClock()
        intake = PoseIntake(clock=self.clock, recorder=store)
        self.addCleanup(store.close)
        return self.start_server(intake)

    def test_get_pose_reports_storage_ok_and_a_working_disk_records_the_sample(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PoseStore(Path(directory))
            self.port = self.serve_with(store)
            self.assertEqual(self.call("POST", "/v1/pose", sample())[0], 200)
            status, body = self.call("GET", "/v1/pose")
            self.assertEqual((status, body["storage_ok"]), (200, True))
            store.close()   # Windows cannot remove the directory while the file is open
            self.assertTrue((Path(directory) / "pose_sessions" / "cam-1" / "pose.jsonl").exists())

    def test_bodies_refused_by_the_http_layer_are_counted_like_any_other_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PoseStore(Path(directory))
            self.port = self.serve_with(store)
            self.call("POST", "/v1/pose", sample())
            refused = [(b"{oops", 400, "invalid_json"),
                       (b'{"quality": NaN}', 400, "non_finite"),
                       (b'{"quality": Infinity}', 400, "non_finite"),
                       (b" " * 5000, 413, "too_large")]
            for body, status, error in refused:
                self.assertEqual(self.call("POST", "/v1/pose", body), (status, {"error": error}))
            self.call("POST", "/v1/pose/end", b"{oops")
            store.flush()
            meta = json.loads((Path(directory) / "pose_sessions" / "cam-1" / "session.json")
                              .read_text(encoding="utf-8"))
            store.close()
            self.assertEqual(meta["rejected"],
                             {"invalid_json": 2, "non_finite": 2, "too_large": 1})
            self.assertEqual(meta["samples"], {"VALID": 1})

    def test_a_broken_disk_never_makes_the_pi_refuse_a_pose(self):
        self.port = self.serve_with(PoseStore(None))
        status, body = self.call("POST", "/v1/pose", sample())
        self.assertEqual((status, body), (200, {"accepted": True}))
        status, body = self.call("GET", "/v1/pose")
        self.assertEqual(status, 200)
        self.assertFalse(body["storage_ok"])
        self.assertEqual(body["latest"]["seq"], 1)
        self.assertTrue(body["usable"])


if __name__ == "__main__":
    unittest.main()
