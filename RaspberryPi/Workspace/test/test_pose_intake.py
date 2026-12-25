"""Pose intake state machine with an injected clock; no HTTP, no hardware."""

import math
import unittest

from robot_pi.pose.pose_intake import PoseIntake, PoseRejected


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

    def test_rejected_sample_does_not_replace_the_one_already_held(self):
        self.intake.submit(sample(seq=1))
        self.assertRejected(sample(seq=2, status="WHATEVER"), "invalid_schema")
        self.assertEqual(self.intake.snapshot()["latest"]["seq"], 1)

    def test_status_other_than_valid_may_carry_no_pose(self):
        for status in ("MARKER_MISSING", "OUTLIER_REJECTED", "POSE_LOST",
                       "UNCALIBRATED", "INVALID_GEOMETRY", "CAMERA_OFFLINE"):
            with self.subTest(status):
                self.intake.submit(sample(status=status, pose=None, quality=0.0))
                latest = self.intake.snapshot()["latest"]
                self.assertEqual(latest["status"], status)
                self.assertIsNone(latest["pose"])

    def test_heading_is_normalised_into_minus_pi_exclusive_to_pi_inclusive(self):
        cases = [(0.0, 0.0), (math.pi, math.pi), (-math.pi, math.pi),
                 (3 * math.pi / 2, -math.pi / 2), (-3 * math.pi / 2, math.pi / 2),
                 (7.0, 7.0 - 2 * math.pi), (-7.0, -7.0 + 2 * math.pi)]
        for given, expected in cases:
            with self.subTest(given):
                self.intake.submit(sample(
                    pose={"x_m": 0.0, "y_m": 0.0, "heading_rad": given}))
                stored = self.intake.snapshot()["latest"]["pose"]["heading_rad"]
                self.assertAlmostEqual(stored, expected, places=9)


if __name__ == "__main__":
    unittest.main()
