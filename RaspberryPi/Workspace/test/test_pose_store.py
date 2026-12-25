"""Pose samples are recorded per camera session in a temp directory; no HTTP, no hardware."""

import json
import logging
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from robot_pi.pose.pose_config import PoseThresholds
from robot_pi.pose.pose_intake import PoseIntake, PoseRejected
from robot_pi.pose.pose_store import PoseStore


class FakeClock:
    def __init__(self, now):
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


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data_root = Path(self.tmp.name)
        self.clock = FakeClock(100.0)       # Pi monotonic clock
        self.wall = FakeClock(1_800_000_000.0)  # Pi wall clock, seconds
        self.build()

    def build(self, **store_options):
        self.store = PoseStore(self.data_root, wall_clock=self.wall, **store_options)
        self.addCleanup(self.store.close)  # Windows cannot delete a directory with an open file
        self.intake = PoseIntake(clock=self.clock, wall_clock=self.wall,
                                 thresholds=PoseThresholds(300, 2000), recorder=self.store)

    def session_dir(self, session_id="cam-1"):
        return self.data_root / "pose_sessions" / session_id

    def lines(self, session_id="cam-1"):
        self.store.flush()
        text = (self.session_dir(session_id) / "pose.jsonl").read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]

    def meta(self, session_id="cam-1"):
        return json.loads((self.session_dir(session_id) / "session.json").read_text(encoding="utf-8"))

    def reject(self, payload):
        with self.assertRaises(PoseRejected):
            self.intake.submit(payload)


class RecordedContentTest(StoreTestCase):
    def test_every_accepted_sample_is_one_line_with_both_clocks(self):
        self.intake.submit(sample(seq=1))
        self.wall.now += 0.5
        self.intake.submit(sample(seq=2, status="POSE_LOST", pose=None, quality=0.0,
                                  capture_time_ms=1_700_000_000_050))
        self.intake.submit(sample(seq=3, status="CAMERA_OFFLINE", pose=None, quality=0.0))
        first, lost, offline = self.lines()
        self.assertEqual(first, {
            "seq": 1, "status": "VALID", "quality": 0.9,
            "pose": {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5},
            "capture_time_ms": 1_700_000_000_000, "received_at_ms": 1_800_000_000_000})
        self.assertEqual((lost["status"], lost["pose"], lost["received_at_ms"],
                          lost["capture_time_ms"]),
                         ("POSE_LOST", None, 1_800_000_000_500, 1_700_000_000_050))
        self.assertEqual((offline["seq"], offline["status"]), (3, "CAMERA_OFFLINE"))

    def test_duplicate_seq_is_not_written_twice(self):
        self.intake.submit(sample(seq=1))
        self.intake.submit(sample(seq=1))
        self.assertEqual(len(self.lines()), 1)

    def test_session_json_names_the_session_and_counts_samples_by_status(self):
        self.intake.submit(sample(seq=1))
        self.intake.submit(sample(seq=2))
        self.intake.submit(sample(seq=3, status="POSE_LOST", pose=None))
        self.store.flush()
        self.assertEqual(self.meta(), {
            "camera_session_id": "cam-1", "started_at_ms": 1_800_000_000_000,
            "ended_at_ms": None, "end_reason": None,
            "samples": {"VALID": 2, "POSE_LOST": 1}, "rejected": {}, "truncated": False})

    def test_nothing_is_written_before_the_first_sample(self):
        self.assertFalse((self.data_root / "pose_sessions").exists())


class RejectionCountTest(StoreTestCase):
    def test_rejected_samples_are_counted_by_code_and_never_written(self):
        self.intake.submit(sample(seq=5))
        self.reject(sample(seq=4))                       # stale_seq
        self.reject(sample(seq=4))
        self.reject(sample(seq=6, status="NOPE"))        # invalid_schema
        self.reject(sample(seq=7, quality=float("inf")))  # non_finite
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(self.meta()["rejected"],
                         {"stale_seq": 2, "invalid_schema": 1, "non_finite": 1})

    def test_rejection_before_any_session_has_nowhere_to_be_counted(self):
        self.reject({"junk": True})
        self.assertFalse((self.data_root / "pose_sessions").exists())


class EndReasonTest(StoreTestCase):
    def test_end_request_closes_the_session_as_end(self):
        self.intake.submit(sample())
        self.wall.now += 3
        self.intake.end({"camera_session_id": "cam-1"})
        meta = self.meta()
        self.assertEqual((meta["end_reason"], meta["ended_at_ms"]),
                         ("END", 1_800_000_003_000))

    def test_a_new_session_supersedes_the_running_one(self):
        self.intake.submit(sample())
        self.wall.now += 1
        self.intake.submit(sample(camera_session_id="cam-2"))
        old = self.meta("cam-1")
        self.assertEqual((old["end_reason"], old["ended_at_ms"]),
                         ("SUPERSEDED", 1_800_000_001_000))
        self.assertIsNone(self.meta("cam-2")["end_reason"])

    def test_late_packet_of_the_old_session_never_reaches_the_new_directory(self):
        self.intake.submit(sample(seq=1))
        self.intake.submit(sample(camera_session_id="cam-2", seq=1))
        self.reject(sample(camera_session_id="cam-1", seq=2))
        self.assertEqual([line["seq"] for line in self.lines("cam-1")], [1])
        self.assertEqual([line["seq"] for line in self.lines("cam-2")], [1])
        self.assertEqual(self.meta("cam-2")["rejected"], {"session_superseded": 1})

    def test_ended_session_keeps_its_end_when_replaced_later(self):
        self.intake.submit(sample())
        self.intake.end({"camera_session_id": "cam-1"})
        self.intake.submit(sample(camera_session_id="cam-2"))
        self.assertEqual(self.meta("cam-1")["end_reason"], "END")

    def test_silent_session_is_recorded_as_expired_by_tick(self):
        self.intake.submit(sample())
        self.clock.now += 1.9
        self.wall.now += 1.9
        self.intake.tick()
        self.assertIsNone(self.meta()["end_reason"])
        self.clock.now += 0.2
        self.wall.now += 0.2
        self.intake.tick()
        self.intake.tick()   # once only
        meta = self.meta()
        self.assertEqual((meta["end_reason"], meta["ended_at_ms"]),
                         ("EXPIRED", 1_800_000_002_100))

    def test_silent_session_replaced_later_is_expired_not_superseded(self):
        self.intake.submit(sample())
        self.clock.now += 5
        self.intake.submit(sample(camera_session_id="cam-2"))
        self.assertEqual(self.meta("cam-1")["end_reason"], "EXPIRED")

    def test_same_session_resuming_after_expiry_is_open_again(self):
        self.intake.submit(sample(seq=1))
        self.clock.now += 5
        self.intake.tick()
        self.assertEqual(self.meta()["end_reason"], "EXPIRED")
        self.intake.submit(sample(seq=2))
        meta = self.meta()
        self.assertEqual((meta["end_reason"], meta["ended_at_ms"]), (None, None))
        self.assertEqual([line["seq"] for line in self.lines()], [1, 2])

    def test_pi_stop_closes_the_running_session_and_flushes(self):
        self.intake.submit(sample())
        self.intake.close()
        self.assertEqual(self.meta()["end_reason"], "PI_STOPPED")
        text = (self.session_dir() / "pose.jsonl").read_text(encoding="utf-8")
        self.assertEqual(len(text.splitlines()), 1)

    def test_pi_stop_leaves_an_ended_session_as_end(self):
        self.intake.submit(sample())
        self.intake.end({"camera_session_id": "cam-1"})
        self.intake.close()
        self.assertEqual(self.meta()["end_reason"], "END")

    def test_pi_stop_of_a_silent_session_is_expired(self):
        self.intake.submit(sample())
        self.clock.now += 5
        self.intake.close()
        self.assertEqual(self.meta()["end_reason"], "EXPIRED")


class StorageLimitTest(StoreTestCase):
    def test_a_session_stops_recording_at_the_size_limit_but_keeps_accepting(self):
        self.build(max_session_bytes=400)
        for seq in range(1, 8):
            self.intake.submit(sample(seq=seq))        # never raises
        self.store.flush()
        written = self.session_dir() / "pose.jsonl"
        self.assertLessEqual(written.stat().st_size, 400)
        self.assertGreaterEqual(len(self.lines()), 1)
        self.assertLess(len(self.lines()), 7)
        meta = self.meta()
        self.assertTrue(meta["truncated"])
        self.assertEqual(meta["samples"], {"VALID": 7})   # accepted, not necessarily recorded
        snapshot = self.intake.snapshot()
        self.assertFalse(snapshot["storage_ok"])
        self.assertEqual(snapshot["latest"]["seq"], 7)

    def test_the_next_session_starts_with_a_fresh_budget(self):
        self.build(max_session_bytes=400)
        for seq in range(1, 8):
            self.intake.submit(sample(seq=seq))
        self.intake.submit(sample(camera_session_id="cam-2", seq=1))
        self.assertTrue(self.intake.snapshot()["storage_ok"])
        self.assertFalse(self.meta("cam-2")["truncated"])
        self.assertEqual(len(self.lines("cam-2")), 1)

    def test_a_session_resumed_after_a_pi_restart_counts_its_old_bytes(self):
        self.build(max_session_bytes=500)
        for seq in range(1, 3):
            self.intake.submit(sample(seq=seq))
        self.intake.close()
        before = (self.session_dir() / "pose.jsonl").stat().st_size
        self.build(max_session_bytes=500)               # the Pi restarts
        for seq in range(1, 8):
            self.intake.submit(sample(seq=seq))
        self.store.flush()
        self.assertLessEqual((self.session_dir() / "pose.jsonl").stat().st_size, 500)
        self.assertGreater((self.session_dir() / "pose.jsonl").stat().st_size, before)


class RetentionTest(StoreTestCase):
    def start_sessions(self, count):
        for number in range(1, count + 1):
            self.wall.now += 10
            self.intake.submit(sample(camera_session_id=f"cam-{number}"))

    def test_oldest_sessions_are_deleted_beyond_the_limit_when_one_starts(self):
        self.build(max_sessions=3)
        self.start_sessions(5)
        names = sorted(path.name for path in (self.data_root / "pose_sessions").iterdir())
        self.assertEqual(names, ["cam-3", "cam-4", "cam-5"])

    def test_directories_the_store_did_not_create_are_left_alone(self):
        self.build(max_sessions=2)
        foreign = self.data_root / "pose_sessions" / "notes"
        foreign.mkdir(parents=True)
        (foreign / "keep.txt").write_text("x", encoding="utf-8")
        self.start_sessions(4)
        self.assertTrue((foreign / "keep.txt").exists())
        names = sorted(path.name for path in (self.data_root / "pose_sessions").iterdir())
        self.assertEqual(names, ["cam-3", "cam-4", "notes"])


class FlakyOpener:
    """Opens real files, but can be told to fail like a full or read-only disk."""

    def __init__(self):
        self.fail_open = False
        self.fail_write = False

    def __call__(self, path, mode="r", **kwargs):
        if self.fail_open:
            raise OSError(28, "No space left on device")
        handle = open(path, mode, **kwargs)
        if not self.fail_write:
            return handle
        outer = self

        class Wrapped:
            def write(self, text):
                if outer.fail_write:
                    raise OSError(28, "No space left on device")
                return handle.write(text)

            def flush(self):
                return handle.flush()

            def close(self):
                return handle.close()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                handle.close()

        return Wrapped()


class StorageFaultTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.opener = FlakyOpener()
        self.build(opener=self.opener)

    def test_a_pose_is_accepted_while_the_file_cannot_be_opened(self):
        self.opener.fail_open = True
        with self.assertLogs("robot_pi.pose.pose_store", logging.WARNING) as logs:
            for seq in range(1, 6):
                self.intake.submit(sample(seq=seq))
        snapshot = self.intake.snapshot()
        self.assertEqual(snapshot["latest"]["seq"], 5)
        self.assertTrue(snapshot["usable"])
        self.assertFalse(snapshot["storage_ok"])
        self.assertEqual(len(logs.records), 1)             # one warning per transition

    def test_storage_returns_to_ok_when_writing_works_again(self):
        self.opener.fail_open = True
        with self.assertLogs("robot_pi.pose.pose_store", logging.WARNING):
            self.intake.submit(sample(seq=1))
        self.opener.fail_open = False
        self.intake.submit(sample(seq=2))
        self.assertTrue(self.intake.snapshot()["storage_ok"])
        self.assertEqual([line["seq"] for line in self.lines()], [2])

    def test_a_failing_write_is_absorbed_and_warned_once_per_transition(self):
        self.intake.submit(sample(seq=1))
        self.store.close()                       # drop the healthy handle; the next one is wrapped
        self.opener.fail_write = True
        with self.assertLogs("robot_pi.pose.pose_store", logging.WARNING) as logs:
            for seq in range(2, 6):
                self.intake.submit(sample(seq=seq))
        self.assertFalse(self.intake.snapshot()["storage_ok"])
        self.assertEqual(len(logs.records), 1)
        self.opener.fail_write = False
        self.intake.submit(sample(seq=6))
        self.assertTrue(self.intake.snapshot()["storage_ok"])
        with self.assertLogs("robot_pi.pose.pose_store", logging.WARNING) as again:
            self.opener.fail_open = True
            self.store.close()
            self.intake.submit(sample(seq=7))
        self.assertEqual(len(again.records), 1)

    def test_an_unusable_data_directory_never_stops_the_pose(self):
        blocker = self.data_root / "not-a-directory"
        blocker.write_text("file", encoding="utf-8")
        self.store = PoseStore(blocker, wall_clock=self.wall)
        self.intake = PoseIntake(clock=self.clock, wall_clock=self.wall, recorder=self.store)
        with self.assertLogs("robot_pi.pose.pose_store", logging.WARNING):
            self.intake.submit(sample())
        snapshot = self.intake.snapshot()
        self.assertTrue(snapshot["usable"])
        self.assertFalse(snapshot["storage_ok"])

    def test_no_data_directory_at_all_is_a_storage_fault_not_a_crash(self):
        self.store = PoseStore(None, wall_clock=self.wall)
        self.intake = PoseIntake(clock=self.clock, wall_clock=self.wall, recorder=self.store)
        self.intake.submit(sample())
        snapshot = self.intake.snapshot()
        self.assertTrue(snapshot["usable"])
        self.assertFalse(snapshot["storage_ok"])

    def test_a_recorder_that_raises_cannot_change_the_answer(self):
        class Broken:
            storage_ok = False

            def __getattr__(self, name):
                def fail(*_args):
                    raise RuntimeError("boom")
                return fail

        intake = PoseIntake(clock=self.clock, wall_clock=self.wall, recorder=Broken())
        with self.assertLogs("robot_pi.pose.pose_intake", logging.ERROR):
            self.assertEqual(intake.submit(sample()), {"duplicate": False})
        self.assertEqual(intake.snapshot()["latest"]["seq"], 1)

    @unittest.skipIf(os.name == "nt", "Windows cannot delete a directory holding an open file")
    def test_a_vanished_session_directory_is_noticed_and_recreated(self):
        self.intake.submit(sample(seq=1))
        self.store.flush()
        shutil.rmtree(self.session_dir())
        with self.assertLogs("robot_pi.pose.pose_store", logging.WARNING):
            self.store.flush()
        self.assertFalse(self.intake.snapshot()["storage_ok"])
        self.intake.submit(sample(seq=2))
        self.assertTrue(self.intake.snapshot()["storage_ok"])
        self.assertEqual([line["seq"] for line in self.lines()], [2])
        self.assertEqual(self.meta()["samples"], {"VALID": 2})


if __name__ == "__main__":
    unittest.main()
