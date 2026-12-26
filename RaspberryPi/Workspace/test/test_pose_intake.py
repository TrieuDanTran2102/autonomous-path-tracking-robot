"""Pose intake state machine with an injected clock; no HTTP, no hardware."""

import math
import unittest

from robot_pi.pose.pose_config import PoseThresholds
from robot_pi.pose.pose_intake import POSE_BUFFER_SIZE, PoseIntake, PoseRejected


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


class FirstSampleTest(unittest.TestCase):
    def test_before_any_sample_there_is_no_session(self):
        snapshot = PoseIntake(clock=FakeClock()).snapshot()
        self.assertEqual(snapshot["state"], "NO_SESSION")
        self.assertIsNone(snapshot["camera_session_id"])
        self.assertIsNone(snapshot["latest"])
        self.assertIsNone(snapshot["sample_age_ms"])

    def test_valid_sample_is_returned_with_its_age_from_the_pi_clock(self):
        clock = FakeClock(100.0)
        intake = PoseIntake(clock=clock)
        intake.submit(sample())
        clock.now = 100.25
        snapshot = intake.snapshot()
        self.assertEqual(snapshot["state"], "ACTIVE")
        self.assertEqual(snapshot["camera_session_id"], "cam-1")
        self.assertEqual(snapshot["latest"], {
            "seq": 1, "status": "VALID", "quality": 0.9,
            "pose": {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5},
        })
        self.assertEqual(snapshot["sample_age_ms"], 250)


class SampleValidationTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.intake = PoseIntake(clock=self.clock)

    def assertRejected(self, payload, code, status=400):
        with self.assertRaises(PoseRejected) as caught:
            self.intake.submit(payload)
        self.assertEqual((caught.exception.status, caught.exception.code), (status, code))

    def test_malformed_samples_are_rejected_with_their_own_codes(self):
        valid_pose = {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5}
        cases = [
            ("not an object", ["x"], "invalid_schema"),
            ("schema_version missing", {k: v for k, v in sample().items()
                                        if k != "schema_version"}, "invalid_schema"),
            ("schema_version is a bool", sample(schema_version=True), "invalid_schema"),
            ("schema_version is a string", sample(schema_version="1"), "invalid_schema"),
            ("schema_version 2", sample(schema_version=2), "unsupported_schema"),
            ("session id missing", {k: v for k, v in sample().items()
                                    if k != "camera_session_id"}, "invalid_schema"),
            ("session id empty", sample(camera_session_id=""), "invalid_schema"),
            ("session id not a string", sample(camera_session_id=7), "invalid_schema"),
            ("session id path traversal", sample(camera_session_id="../x"), "invalid_schema"),
            ("session id too long", sample(camera_session_id="a" * 65), "invalid_schema"),
            ("seq zero", sample(seq=0), "invalid_schema"),
            ("seq negative", sample(seq=-1), "invalid_schema"),
            ("seq float", sample(seq=1.5), "invalid_schema"),
            ("seq string", sample(seq="1"), "invalid_schema"),
            ("seq bool", sample(seq=True), "invalid_schema"),
            ("capture time float", sample(capture_time_ms=1.5), "invalid_schema"),
            ("capture time missing", {k: v for k, v in sample().items()
                                      if k != "capture_time_ms"}, "invalid_schema"),
            ("unknown status", sample(status="WHATEVER"), "invalid_schema"),
            ("status not a string", sample(status=5), "invalid_schema"),
            ("VALID without pose", sample(pose=None), "invalid_schema"),
            ("pose not an object", sample(pose=[1, 2, 3]), "invalid_schema"),
            ("pose field missing", sample(pose={"x_m": 1.0, "y_m": 2.0}), "invalid_schema"),
            ("pose field is a string", sample(pose={**valid_pose, "x_m": "1"}), "invalid_schema"),
            ("pose field is a bool", sample(pose={**valid_pose, "y_m": True}), "invalid_schema"),
            ("quality missing", {k: v for k, v in sample().items()
                                 if k != "quality"}, "invalid_schema"),
            ("quality is a string", sample(quality="high"), "invalid_schema"),
            ("x is infinite", sample(pose={**valid_pose, "x_m": float("inf")}), "non_finite"),
            ("y is NaN", sample(pose={**valid_pose, "y_m": float("nan")}), "non_finite"),
            ("heading is infinite",
             sample(pose={**valid_pose, "heading_rad": float("-inf")}), "non_finite"),
            ("quality is NaN", sample(quality=float("nan")), "non_finite"),
        ]
        for name, payload, code in cases:
            with self.subTest(name):
                self.assertRejected(payload, code)

    def test_integers_too_large_for_a_float_are_rejected_as_non_finite(self):
        huge = 10 ** 400
        valid_pose = {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5}
        for name, payload in (
                ("quality", sample(quality=huge)),
                ("negative quality", sample(quality=-huge)),
                ("x", sample(pose={**valid_pose, "x_m": huge})),
                ("heading", sample(pose={**valid_pose, "heading_rad": -huge}))):
            with self.subTest(name):
                self.assertRejected(payload, "non_finite")

    def test_rejected_sample_does_not_replace_the_one_already_held(self):
        self.intake.submit(sample(seq=1))
        self.assertRejected(sample(seq=2, status="WHATEVER"), "invalid_schema")
        self.assertEqual(self.intake.snapshot()["latest"]["seq"], 1)

    def test_status_other_than_valid_may_carry_no_pose(self):
        statuses = ("MARKER_MISSING", "OUTLIER_REJECTED", "POSE_LOST",
                    "UNCALIBRATED", "INVALID_GEOMETRY", "CAMERA_OFFLINE")
        for seq, status in enumerate(statuses, start=1):
            with self.subTest(status):
                self.intake.submit(sample(seq=seq, status=status, pose=None, quality=0.0))
                latest = self.intake.snapshot()["latest"]
                self.assertEqual(latest["status"], status)
                self.assertIsNone(latest["pose"])

    def test_heading_is_normalised_into_minus_pi_exclusive_to_pi_inclusive(self):
        cases = [(0.0, 0.0), (math.pi, math.pi), (-math.pi, math.pi),
                 (3 * math.pi / 2, -math.pi / 2), (-3 * math.pi / 2, math.pi / 2),
                 (7.0, 7.0 - 2 * math.pi), (-7.0, -7.0 + 2 * math.pi)]
        for seq, (given, expected) in enumerate(cases, start=1):
            with self.subTest(given):
                self.intake.submit(sample(
                    seq=seq, pose={"x_m": 0.0, "y_m": 0.0, "heading_rad": given}))
                stored = self.intake.snapshot()["latest"]["pose"]["heading_rad"]
                self.assertAlmostEqual(stored, expected, places=9)


class CameraSessionTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.wall = FakeClock(1_700_000_000.0)
        self.intake = PoseIntake(clock=self.clock, wall_clock=self.wall)

    def assertRejected(self, payload, code, status=409):
        with self.assertRaises(PoseRejected) as caught:
            self.intake.submit(payload)
        self.assertEqual((caught.exception.status, caught.exception.code), (status, code))

    def test_first_session_is_epoch_one_and_the_same_session_keeps_it(self):
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["camera_session_epoch"], 0)
        self.assertIsNone(snapshot["session_changed_at"])
        self.intake.submit(sample(seq=1))
        self.wall.now += 5
        self.intake.submit(sample(seq=2))
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["camera_session_epoch"], 1)
        self.assertEqual(snapshot["session_changed_at"], 1_700_000_000_000)

    def test_a_new_session_replaces_the_active_one(self):
        self.intake.submit(sample(camera_session_id="cam-1", seq=1))
        self.wall.now += 10
        self.intake.submit(sample(camera_session_id="cam-2", seq=1))
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["state"], "ACTIVE")
        self.assertEqual(snapshot["camera_session_id"], "cam-2")
        self.assertEqual(snapshot["camera_session_epoch"], 2)
        self.assertEqual(snapshot["session_changed_at"], 1_700_000_010_000)

    def test_late_packets_of_a_replaced_session_are_refused(self):
        self.intake.submit(sample(camera_session_id="cam-1", seq=1))
        self.intake.submit(sample(camera_session_id="cam-2", seq=1))
        self.assertRejected(sample(camera_session_id="cam-1", seq=2), "session_superseded")
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["camera_session_id"], "cam-2")
        self.assertEqual(snapshot["camera_session_epoch"], 2)
        self.intake.submit(sample(camera_session_id="cam-2", seq=2))
        self.assertEqual(self.intake.snapshot()["latest"]["seq"], 2)

    def test_a_repeated_seq_is_ignored_without_refreshing_the_sample(self):
        self.intake.submit(sample(seq=1))
        self.clock.now += 1.0
        result = self.intake.submit(sample(seq=1, status="MARKER_MISSING", pose=None))
        self.assertTrue(result["duplicate"])
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["latest"]["status"], "VALID")
        self.assertEqual(snapshot["sample_age_ms"], 1000)

    def test_an_older_seq_is_refused_and_does_not_replace_the_sample(self):
        self.intake.submit(sample(seq=5))
        self.assertRejected(sample(seq=4, status="POSE_LOST", pose=None), "stale_seq")
        self.assertEqual(self.intake.snapshot()["latest"]["seq"], 5)

    def test_a_newer_seq_is_accepted_even_with_a_gap(self):
        self.intake.submit(sample(seq=1))
        result = self.intake.submit(sample(seq=9))
        self.assertFalse(result["duplicate"])
        self.assertEqual(self.intake.snapshot()["latest"]["seq"], 9)

    def test_a_session_may_start_at_any_seq(self):
        self.intake.submit(sample(seq=7))
        self.assertEqual(self.intake.snapshot()["latest"]["seq"], 7)


class EndSessionTest(unittest.TestCase):
    def setUp(self):
        self.intake = PoseIntake(clock=FakeClock(), wall_clock=FakeClock(1_700_000_000.0))

    def end(self, session_id):
        return self.intake.end({"camera_session_id": session_id})

    def assertEndRejected(self, payload, code, status):
        with self.assertRaises(PoseRejected) as caught:
            self.intake.end(payload)
        self.assertEqual((caught.exception.status, caught.exception.code), (status, code))

    def test_ending_the_active_session_keeps_its_last_sample(self):
        self.intake.submit(sample(seq=1))
        self.end("cam-1")
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["state"], "ENDED")
        self.assertEqual(snapshot["camera_session_id"], "cam-1")
        self.assertEqual(snapshot["latest"]["seq"], 1)
        self.assertEqual(snapshot["camera_session_epoch"], 1)

    def test_samples_after_the_end_are_refused_and_never_resume_it(self):
        self.intake.submit(sample(seq=1))
        self.end("cam-1")
        with self.assertRaises(PoseRejected) as caught:
            self.intake.submit(sample(seq=2))
        self.assertEqual((caught.exception.status, caught.exception.code),
                         (409, "session_ended"))
        self.assertEqual(self.intake.snapshot()["state"], "ENDED")

    def test_ending_twice_is_harmless(self):
        self.intake.submit(sample(seq=1))
        self.end("cam-1")
        self.end("cam-1")
        self.assertEqual(self.intake.snapshot()["state"], "ENDED")

    def test_ending_a_session_that_is_not_the_active_one_is_refused(self):
        self.intake.submit(sample(camera_session_id="cam-1", seq=1))
        self.intake.submit(sample(camera_session_id="cam-2", seq=1))
        self.assertEndRejected({"camera_session_id": "cam-1"}, "session_superseded", 409)
        self.assertEqual(self.intake.snapshot()["state"], "ACTIVE")
        self.assertEqual(self.intake.snapshot()["camera_session_id"], "cam-2")

    def test_ending_when_nothing_is_active_is_refused(self):
        self.assertEndRejected({"camera_session_id": "cam-1"}, "session_superseded", 409)
        self.assertEqual(self.intake.snapshot()["state"], "NO_SESSION")

    def test_a_new_session_after_the_end_starts_a_new_epoch(self):
        self.intake.submit(sample(camera_session_id="cam-1", seq=1))
        self.end("cam-1")
        self.intake.submit(sample(camera_session_id="cam-2", seq=1))
        snapshot = self.intake.snapshot()
        self.assertEqual((snapshot["state"], snapshot["camera_session_id"],
                          snapshot["camera_session_epoch"]), ("ACTIVE", "cam-2", 2))

    def test_the_end_request_must_name_a_valid_session(self):
        for payload in ({}, [], {"camera_session_id": 7}, {"camera_session_id": ""},
                        {"camera_session_id": "../x"}):
            with self.subTest(payload):
                self.assertEndRejected(payload, "invalid_schema", 400)


class FreshnessTest(unittest.TestCase):
    """Timeout 250 ms and expiry 2 s; ages use binary-exact seconds for exact edges."""

    def setUp(self):
        self.clock = FakeClock(100.0)
        self.intake = PoseIntake(
            clock=self.clock, wall_clock=FakeClock(1_700_000_000.0),
            thresholds=PoseThresholds(pose_timeout_ms=250, session_expiry_ms=2000))

    def test_a_fresh_valid_sample_is_usable_up_to_the_timeout_inclusive(self):
        self.intake.submit(sample(seq=1))
        self.clock.now = 100.25
        snapshot = self.intake.snapshot()
        self.assertTrue(snapshot["usable"])
        self.assertEqual(snapshot["pose_age_ms"], 250)
        self.clock.now = 100.5
        snapshot = self.intake.snapshot()
        self.assertFalse(snapshot["usable"])
        self.assertEqual(snapshot["pose_age_ms"], 500)
        self.assertEqual(snapshot["state"], "ACTIVE")

    def test_nothing_is_usable_before_any_sample(self):
        snapshot = self.intake.snapshot()
        self.assertFalse(snapshot["usable"])
        self.assertIsNone(snapshot["pose_age_ms"])

    def test_a_sample_without_a_pose_makes_it_unusable_at_once(self):
        for seq, status in enumerate(("MARKER_MISSING", "OUTLIER_REJECTED", "POSE_LOST",
                                      "UNCALIBRATED", "INVALID_GEOMETRY", "CAMERA_OFFLINE"),
                                     start=2):
            with self.subTest(status):
                self.intake.submit(sample(seq=seq * 2 - 1))
                self.assertTrue(self.intake.snapshot()["usable"])
                self.intake.submit(sample(seq=seq * 2, status=status, pose=None, quality=0.0))
                self.assertFalse(self.intake.snapshot()["usable"])

    def test_pose_age_keeps_counting_from_the_last_valid_pose(self):
        self.intake.submit(sample(seq=1))
        self.clock.now = 100.5
        self.intake.submit(sample(seq=2, status="MARKER_MISSING", pose=None))
        self.clock.now = 100.75
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["pose_age_ms"], 750)
        self.assertEqual(snapshot["sample_age_ms"], 250)

    def test_a_session_whose_first_sample_has_no_pose_has_no_pose_age(self):
        self.intake.submit(sample(seq=1, status="MARKER_MISSING", pose=None))
        self.assertIsNone(self.intake.snapshot()["pose_age_ms"])

    def test_a_new_session_does_not_inherit_the_old_pose_age(self):
        self.intake.submit(sample(camera_session_id="cam-1", seq=1))
        self.intake.submit(sample(camera_session_id="cam-2", seq=1,
                                  status="MARKER_MISSING", pose=None))
        self.assertIsNone(self.intake.snapshot()["pose_age_ms"])

    def test_a_silent_session_expires_only_after_the_limit(self):
        self.intake.submit(sample(seq=1))
        self.clock.now = 102.0
        self.assertEqual(self.intake.snapshot()["state"], "ACTIVE")
        self.clock.now = 102.25
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["state"], "EXPIRED")
        self.assertFalse(snapshot["usable"])
        self.assertEqual(snapshot["camera_session_id"], "cam-1")
        self.assertEqual(snapshot["latest"]["seq"], 1)

    def test_the_same_session_resumes_after_expiry_without_a_new_epoch(self):
        self.intake.submit(sample(seq=1))
        self.clock.now = 105.0
        self.assertEqual(self.intake.snapshot()["state"], "EXPIRED")
        self.intake.submit(sample(seq=2))
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["state"], "ACTIVE")
        self.assertEqual(snapshot["camera_session_epoch"], 1)
        self.assertTrue(snapshot["usable"])

    def test_seq_rules_still_apply_when_a_session_resumes(self):
        self.intake.submit(sample(seq=5))
        self.clock.now = 105.0
        with self.assertRaises(PoseRejected) as caught:
            self.intake.submit(sample(seq=4))
        self.assertEqual(caught.exception.code, "stale_seq")
        self.assertEqual(self.intake.snapshot()["state"], "EXPIRED")

    def test_another_session_replaces_an_expired_one(self):
        self.intake.submit(sample(camera_session_id="cam-1", seq=1))
        self.clock.now = 105.0
        self.intake.submit(sample(camera_session_id="cam-2", seq=1))
        snapshot = self.intake.snapshot()
        self.assertEqual((snapshot["state"], snapshot["camera_session_id"],
                          snapshot["camera_session_epoch"]), ("ACTIVE", "cam-2", 2))

    def test_an_ended_session_is_never_usable_and_never_expires(self):
        self.intake.submit(sample(seq=1))
        self.intake.end({"camera_session_id": "cam-1"})
        self.assertFalse(self.intake.snapshot()["usable"])
        self.clock.now = 200.0
        self.assertEqual(self.intake.snapshot()["state"], "ENDED")


class SamplesSinceTest(unittest.TestCase):
    """Each accepted VALID pose is readable once, with its Pi receive time (EKF input)."""

    def setUp(self):
        self.clock = FakeClock(100.0)
        self.intake = PoseIntake(clock=self.clock)

    def test_nothing_is_buffered_before_a_sample(self):
        self.assertEqual(self.intake.samples_since(0), [])

    def test_a_valid_sample_carries_its_receive_time_epoch_and_pose(self):
        self.clock.now = 101.5
        self.intake.submit(sample(seq=1))
        [item] = self.intake.samples_since(0)
        self.assertEqual((item.sample_id, item.received_at, item.camera_session_epoch),
                         (1, 101.5, 1))
        self.assertEqual((item.x_m, item.y_m, item.heading_rad, item.quality),
                         (1.0, 2.0, 0.5, 0.9))

    def test_reading_from_a_known_id_neither_skips_nor_repeats(self):
        for seq in (1, 2, 3):
            self.intake.submit(sample(seq=seq))
        self.assertEqual([s.sample_id for s in self.intake.samples_since(0)], [1, 2, 3])
        self.assertEqual([s.sample_id for s in self.intake.samples_since(2)], [3])
        self.assertEqual(self.intake.samples_since(3), [])

    def test_samples_that_are_not_valid_poses_are_not_buffered(self):
        self.intake.submit(sample(seq=1, status="MARKER_MISSING", pose=None))
        self.intake.submit(sample(seq=2, status="POSE_LOST", pose=None))
        self.intake.submit(sample(seq=3, status="OUTLIER_REJECTED"))
        self.assertEqual(self.intake.samples_since(0), [])

    def test_rejected_duplicate_and_stale_samples_are_not_buffered(self):
        self.intake.submit(sample(seq=5))
        self.intake.submit(sample(seq=5))                  # duplicate, accepted as a no-op
        with self.assertRaises(PoseRejected):
            self.intake.submit(sample(seq=4))              # stale
        with self.assertRaises(PoseRejected):
            self.intake.submit(sample(seq=0))              # invalid
        self.assertEqual([s.sample_id for s in self.intake.samples_since(0)], [1])

    def test_a_full_buffer_drops_the_oldest_and_ids_keep_growing(self):
        total = POSE_BUFFER_SIZE + 5
        for seq in range(1, total + 1):
            self.intake.submit(sample(seq=seq))
        ids = [s.sample_id for s in self.intake.samples_since(0)]
        self.assertEqual(len(ids), POSE_BUFFER_SIZE)
        self.assertEqual((ids[0], ids[-1]), (6, total))    # the gap tells the reader it lost some

    def test_ids_are_never_reused_across_camera_sessions(self):
        self.intake.submit(sample(camera_session_id="cam-1", seq=1))
        self.intake.submit(sample(camera_session_id="cam-1", seq=2))
        self.intake.submit(sample(camera_session_id="cam-2", seq=1))
        items = self.intake.samples_since(0)
        self.assertEqual([s.sample_id for s in items], [1, 2, 3])
        self.assertEqual([s.camera_session_epoch for s in items], [1, 1, 2])

    def test_the_snapshot_does_not_change(self):
        self.intake.submit(sample(seq=1))
        keys = set(self.intake.snapshot())
        self.assertEqual(keys, {"state", "camera_session_id", "camera_session_epoch",
                                "session_changed_at", "latest", "sample_age_ms",
                                "pose_age_ms", "usable", "storage_ok"})


if __name__ == "__main__":
    unittest.main()
