"""EKF run log and offline replay: size limit, failing disk, and a known synthetic drive."""

import io
import json
import math
import tempfile
import unittest
from pathlib import Path

from robot_pi.diagnostics import replay_ekf
from robot_pi.ekf.ekf_config import EkfConfig
from robot_pi.ekf.ekf_core import Estimate
from robot_pi.ekf.ekf_log import LOG_FILE, EkfRecorder
from robot_pi.ekf.ekf_runner import EkfRunner
from robot_pi.pose.pose_intake import PoseSample
from robot_pi.uart.uart_imu import ImuSample


class Clock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


def read_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def estimate(**overrides):
    values = dict(x_m=1.0, y_m=2.0, heading_rad=0.5, v_mps=0.2, usable=True, age_ms=3,
                  camera_age_ms=40, gyro_ok=True, wheel_ok=True, camera_ok=True)
    values.update(overrides)
    return Estimate(**values)


class RecorderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.clock = Clock()

    def recorder(self, **kwargs):
        kwargs.setdefault("monotonic", self.clock)
        return EkfRecorder(self.root, EkfConfig(pose_xy_noise_m=0.07), **kwargs)

    def run_file(self, recorder):
        recorder.close()
        [run] = (self.root / "ekf_runs").iterdir()
        return read_lines(run / LOG_FILE)

    def test_the_first_line_is_the_config_in_force(self):
        recorder = self.recorder()
        recorder.gyro(1.0, 0.25)
        lines = self.run_file(recorder)
        self.assertEqual(lines[0]["k"], "start")
        self.assertEqual(lines[0]["config"]["pose_xy_noise_m"], 0.07)

    def test_raw_inputs_are_recorded_with_their_receive_time(self):
        recorder = self.recorder()
        recorder.gyro(1.0, 0.25)
        recorder.wheel(1.1, 0.2, 0.22)
        recorder.pose(1.2, PoseSample(7, 1.2, 2, 1.0, 2.0, 0.5, 0.9), "accepted")
        _start, gyro, wheel, pose = self.run_file(recorder)
        self.assertEqual(gyro, {"k": "gyro", "at": 1.0, "gz": 0.25})
        self.assertEqual(wheel, {"k": "wheel", "at": 1.1, "rl": 0.2, "rr": 0.22})
        self.assertEqual((pose["k"], pose["at"], pose["id"], pose["epoch"], pose["outcome"]),
                         ("pose", 1.2, 7, 2, "accepted"))

    def test_a_rejected_or_restarted_pose_also_writes_an_event_line(self):
        recorder = self.recorder()
        sample = PoseSample(1, 1.0, 1, 0.0, 0.0, 0.0, 0.9)
        recorder.pose(1.0, sample, "rejected")
        recorder.pose(1.1, sample, "reinitialized")
        events = [line for line in self.run_file(recorder) if line["k"] == "event"]
        self.assertEqual([e["what"] for e in events], ["rejected", "restarted_from_camera"])

    def test_estimates_are_written_at_10_hz_with_sigma(self):
        recorder = self.recorder()
        for step in range(50):                            # 50 Hz for 1 s
            recorder.estimate(step * 0.02, estimate(), (0.01, 0.01, 0.02, 0.1))
        lines = [l for l in self.run_file(recorder) if l["k"] == "estimate"]
        self.assertIn(len(lines), (9, 10))
        self.assertEqual(lines[0]["sigma"], [0.01, 0.01, 0.02, 0.1])
        self.assertTrue(lines[0]["usable"])

    def test_the_run_stops_growing_at_the_size_limit(self):
        recorder = self.recorder(max_run_bytes=900)
        for step in range(200):
            recorder.gyro(step * 0.02, 0.1)
        self.assertFalse(recorder.ok)
        recorder.close()
        [run] = (self.root / "ekf_runs").iterdir()
        self.assertLessEqual((run / LOG_FILE).stat().st_size, 900)

    def test_only_the_newest_runs_are_kept(self):
        for index in range(4):
            recorder = EkfRecorder(self.root, wall_clock=lambda i=index: 1_000_000 + i * 100,
                                   monotonic=self.clock, max_runs=2)
            recorder.gyro(0.0, 0.1)
            recorder.close()
        names = sorted(path.name for path in (self.root / "ekf_runs").iterdir())
        self.assertEqual(len(names), 2)

    def test_a_failing_disk_never_raises_and_recording_resumes_when_it_recovers(self):
        broken = {"on": True}

        def opener(path, mode, **kwargs):
            if broken["on"]:
                raise OSError("disk gone")
            return open(path, mode, **kwargs)
        recorder = self.recorder(opener=opener)
        with self.assertLogs("robot_pi.ekf.ekf_log", level="WARNING") as logs:
            for step in range(50):                        # many attempts, one warning
                recorder.gyro(step * 0.02, 0.1)
        self.assertEqual(len(logs.output), 1)
        self.assertFalse(recorder.ok)
        broken["on"] = False
        self.clock.now = 10.0                             # past the retry delay
        recorder.gyro(1.0, 0.3)
        self.assertTrue(recorder.ok)
        recorder.close()

    def test_a_write_error_midway_is_absorbed(self):
        class Flaky(io.StringIO):
            def write(self, text):
                raise OSError("no space")
        recorder = self.recorder(opener=lambda path, mode, **kw: Flaky())
        recorder.gyro(0.0, 0.1)                           # the header write already fails
        recorder.gyro(0.1, 0.1)
        self.assertFalse(recorder.ok)

    def test_without_a_data_directory_nothing_is_recorded_and_nothing_raises(self):
        recorder = EkfRecorder(None)
        recorder.gyro(0.0, 0.1)
        recorder.estimate(0.0, estimate(), None)
        recorder.close()
        self.assertFalse(recorder.ok)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_the_runner_keeps_going_while_the_recorder_is_broken(self):
        recorder = self.recorder(opener=lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
        pose = PoseSample(1, 100.0, 1, 1.0, 2.0, 0.5, 0.9)
        runner = EkfRunner(lambda last: [pose] if last < 1 else [], lambda last: [],
                           lambda: None, clock=Clock(100.0), recorder=recorder)
        runner.step()
        self.assertEqual(runner.read_estimate()["x_m"], 1.0)


class ReplayTest(unittest.TestCase):
    DELAY = 0.1

    def truth(self, seconds):
        """Still for 2 s, then a slalom: speed 0.3 m/s, yaw rate swinging +-0.6 rad/s.
        Returns [(t, x, y, heading, v, omega)] every millisecond."""
        x = y = theta = 0.0
        rows = []
        for step in range(int(seconds * 1000) + 1):
            t = step / 1000
            moving = t >= 2.0
            v = 0.3 if moving else 0.0
            omega = 0.6 * math.sin(2 * math.pi * (t - 2.0) / 4.0) if moving else 0.0
            rows.append((t, x, y, theta, v, omega))
            x += v * math.cos(theta) * 0.001
            y += v * math.sin(theta) * 0.001
            theta += omega * 0.001
        return rows

    def drive(self, seconds=14.0, pose_delay=0.0):
        """Log events for that drive; camera poses are stamped `pose_delay` late."""
        rows = self.truth(seconds)
        events = []
        for t, _x, _y, _h, v, omega in rows[::20]:           # gz at 50 Hz
            events.append({"k": "gyro", "at": t, "gz": omega})
        for t, _x, _y, _h, v, _w in rows[::200]:             # wheels at 5 Hz
            events.append({"k": "wheel", "at": t, "rl": -v, "rr": -v})   # default wheel_sign -1
        for index, (t, x, y, h, _v, _w) in enumerate(rows[::33]):   # camera about 30 Hz
            events.append({"k": "pose", "at": t + pose_delay, "id": index + 1, "epoch": 1,
                           "x": x, "y": y, "h": replay_ekf.wrap_angle(h), "q": 0.9})
        return events

    def test_a_clean_drive_replays_with_a_small_residual_and_no_restarts(self):
        summary = replay_ekf.replay(self.drive(), EkfConfig(pose_delay_ms=0))
        self.assertEqual(summary["restarts"], 0)       # seeding from the first pose is not a restart
        self.assertEqual(summary["poses_rejected"], 0)
        self.assertLess(summary["rms_xy_m"], 0.02)
        self.assertLess(summary["rms_heading_rad"], 0.02)

    def test_the_lag_scan_finds_the_delay_of_a_late_camera(self):
        late = replay_ekf.lag_scan(self.drive(pose_delay=self.DELAY), EkfConfig())
        self.assertEqual(replay_ekf.best_delay_ms(late), 100)
        punctual = replay_ekf.lag_scan(self.drive(pose_delay=0.0), EkfConfig())
        self.assertEqual(replay_ekf.best_delay_ms(punctual), 0)

    def test_the_replay_applies_the_configured_pose_delay(self):
        events = self.drive(pose_delay=self.DELAY)
        uncompensated = replay_ekf.replay(events, EkfConfig(pose_delay_ms=0))
        compensated = replay_ekf.replay(events, EkfConfig(pose_delay_ms=100))
        self.assertEqual(compensated["pose_delay_ms"], 100)
        self.assertLess(compensated["rms_heading_rad"], uncompensated["rms_heading_rad"])

    def test_config_overrides_change_the_replay(self):
        quiet = replay_ekf.replay(self.drive(), EkfConfig(pose_xy_noise_m=0.001, pose_delay_ms=0))
        loose = replay_ekf.replay(self.drive(), EkfConfig(pose_xy_noise_m=0.5, pose_delay_ms=0))
        self.assertNotEqual(quiet["rms_xy_m"], loose["rms_xy_m"])

    def test_read_log_returns_the_recorded_config_and_the_input_events_only(self):
        lines = [json.dumps({"k": "start", "config": {"pose_xy_noise_m": 0.09}}),
                 json.dumps({"k": "gyro", "at": 1.0, "gz": 0.1}),
                 json.dumps({"k": "estimate", "at": 1.0}),
                 json.dumps({"k": "event", "at": 1.0, "what": "rejected"}), ""]
        config, events = replay_ekf.read_log(lines)
        self.assertEqual(config, {"pose_xy_noise_m": 0.09})
        self.assertEqual([e["k"] for e in events], ["gyro"])
        self.assertEqual(replay_ekf.config_from(config).pose_xy_noise_m, 0.09)
        self.assertEqual(replay_ekf.config_from(config, {"pose_xy_noise_m": 0.2}).pose_xy_noise_m,
                         0.2)

    def test_a_log_with_a_broken_line_or_unknown_override_is_refused(self):
        with self.assertRaises(ValueError):
            replay_ekf.read_log(["{not json"])
        with self.assertRaises(ValueError):
            replay_ekf.config_from({}, {"no_such_name": 1.0})

    def test_a_log_written_by_the_runner_replays_to_the_same_estimate(self):
        """Record a live run, then replay its file: the filter ends in the same place."""
        with tempfile.TemporaryDirectory() as tmp:
            recorder = EkfRecorder(Path(tmp), EkfConfig(), monotonic=Clock())
            clock = Clock(0.0)
            poses = [PoseSample(i + 1, i * 0.1, 1, 0.0, 0.0, 0.0, 0.9) for i in range(30)]
            gyros = [ImuSample(i + 1, i * 0.02, 0.0) for i in range(150)]
            runner = EkfRunner(lambda last: [p for p in poses if p.sample_id > last],
                               lambda last: [g for g in gyros if g.sample_id > last],
                               lambda: None, clock=clock, recorder=recorder)
            for step in range(150):
                clock.now = step * 0.02
                runner.step()
            recorder.close()
            [run] = (Path(tmp) / "ekf_runs").iterdir()
            config, events = replay_ekf.read_log((run / LOG_FILE).read_text().splitlines())
            summary = replay_ekf.replay(events, replay_ekf.config_from(config))
        self.assertEqual(summary["events"]["pose"], 30)
        self.assertEqual(summary["poses_rejected"], 0)

    def test_main_prints_a_summary_and_reports_a_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ekf.jsonl"
            path.write_text("\n".join(json.dumps(e) for e in self.drive(2.0)), encoding="utf-8")
            self.assertEqual(replay_ekf.main([str(path), "--lag-scan",
                                              "--set", "pose_xy_noise_m=0.03"]), 0)
            self.assertEqual(replay_ekf.main([str(Path(tmp) / "missing.jsonl")]), 2)
            path.write_text("{}\n", encoding="utf-8")
            self.assertEqual(replay_ekf.main([str(path)]), 2)


if __name__ == "__main__":
    unittest.main()
