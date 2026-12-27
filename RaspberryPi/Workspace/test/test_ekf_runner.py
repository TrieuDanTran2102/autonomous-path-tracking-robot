"""EKF runner and the /v1/pose/estimate route: fake sources and a fake clock, no hardware."""

import http.client
import json
import threading
import unittest

from robot_pi.api.http_server import PiHttpServer
from robot_pi.ekf.ekf_config import EkfConfig
from robot_pi.ekf.ekf_runner import EkfRunner
from robot_pi.pose.pose_intake import PoseSample
from robot_pi.uart.uart_imu import ImuSample

TOKEN = "secret"


class FakeClock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


class FakeSources:
    """Stands in for PoseIntake.samples_since, UartProtocol.imu_samples_since and
    UartProtocol.read_motor_telemetry, keeping every sample so reads can repeat."""

    def __init__(self):
        self.poses: list[PoseSample] = []
        self.imu: list[ImuSample] = []
        self.wheel: dict | None = None

    def pose_source(self, last_id):
        return [p for p in self.poses if p.sample_id > last_id]

    def imu_source(self, last_id):
        return [s for s in self.imu if s.sample_id > last_id]

    def wheel_source(self):
        return self.wheel

    def add_pose(self, sample_id, at, x=0.0, y=0.0, heading=0.0):
        self.poses.append(PoseSample(sample_id, at, 1, x, y, heading, 0.9))

    def add_gz(self, sample_id, at, rate):
        self.imu.append(ImuSample(sample_id, at, rate))


def make_runner(sources, clock, config=None, recorder=None):
    # most tests feed poses stamped at the moment they happened, so they run without the
    # camera delay; PoseDelayTest sets one explicitly
    config = EkfConfig(pose_delay_ms=0) if config is None else config
    return EkfRunner(sources.pose_source, sources.imu_source, sources.wheel_source,
                     config=config, clock=clock, recorder=recorder)


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock(100.0)
        self.sources = FakeSources()
        self.runner = make_runner(self.sources, self.clock)

    def test_there_is_no_estimate_until_the_first_camera_pose(self):
        self.sources.add_gz(1, 100.0, 0.3)
        self.runner.step()
        self.assertIsNone(self.runner.estimate())
        self.assertIsNone(self.runner.read_estimate())

    def test_the_first_pose_gives_an_estimate_with_every_field(self):
        self.sources.add_pose(1, 100.0, x=1.0, y=2.0, heading=0.5)
        self.runner.step()
        reading = self.runner.read_estimate()
        self.assertEqual(set(reading), {"x_m", "y_m", "heading_rad", "v_mps", "usable",
                                        "age_ms", "camera_age_ms", "sources"})
        self.assertEqual((reading["x_m"], reading["y_m"], reading["heading_rad"]), (1.0, 2.0, 0.5))
        self.assertTrue(reading["usable"])
        self.assertEqual(set(reading["sources"]), {"gyro", "wheel", "camera"})
        self.assertEqual(reading["sources"], {"gyro": False, "wheel": False, "camera": True})

    def test_each_event_is_applied_exactly_once(self):
        self.sources.add_pose(1, 100.0, heading=0.0)
        self.sources.add_gz(1, 100.0, 1.0)
        self.runner.step()
        self.clock.now = 100.1
        self.runner.step()
        first = self.runner.estimate().heading_rad
        self.runner.step()                                # nothing new: same instant, same state
        self.assertAlmostEqual(self.runner.estimate().heading_rad, first, places=9)
        self.assertAlmostEqual(first, 0.1, delta=0.01)    # 1 rad/s for 0.1 s, not applied twice

    def test_events_are_applied_in_receive_time_order_across_sources(self):
        """gz arrives first in the lists but is stamped after the pose: order is by time."""
        self.sources.add_gz(1, 100.04, 0.0)
        self.sources.add_pose(1, 100.02, heading=0.0)
        self.sources.add_pose(2, 100.06, heading=0.0)
        self.clock.now = 100.1
        self.runner.step()                                # would raise if time ran backwards
        self.assertIsNotNone(self.runner.estimate())

    def test_the_wheel_sample_is_stamped_with_its_age_and_used_once(self):
        self.sources.add_pose(1, 100.0)
        self.runner.step()
        self.clock.now = 100.5
        self.sources.wheel = {"sample_id": 1, "age_ms": 100,
                              "wheel_speed_mps": {"FL": None, "FR": None, "RL": -0.2, "RR": -0.2}}   # default wheel_sign -1
        self.runner.step()
        v_once = self.runner.estimate().v_mps
        self.assertGreater(v_once, 0.0)
        self.runner.step()                                # same sample_id: ignored
        self.assertAlmostEqual(self.runner.estimate().v_mps, v_once, places=9)
        self.assertTrue(self.runner.estimate().wheel_ok)

    def test_usable_drops_when_the_camera_goes_quiet(self):
        self.sources.add_pose(1, 100.0)
        self.runner.step()
        self.clock.now = 100.9
        self.runner.step()
        self.assertTrue(self.runner.read_estimate()["usable"])
        self.clock.now = 101.2
        self.runner.step()
        reading = self.runner.read_estimate()
        self.assertFalse(reading["usable"])
        self.assertEqual(reading["camera_age_ms"], 1200)

    def test_samples_lost_from_the_imu_buffer_are_counted_and_the_filter_goes_on(self):
        self.sources.add_pose(1, 100.0)
        self.sources.add_gz(10, 100.0, 0.2)
        self.runner.step()
        self.sources.add_gz(20, 100.1, 0.2)               # ids 11..19 never reached us
        self.clock.now = 100.1
        with self.assertLogs("robot_pi.ekf.ekf_runner", level="WARNING"):
            self.runner.step()
        self.assertEqual(self.runner.lost_imu_samples, 9)
        self.assertIsNotNone(self.runner.estimate())

    def test_a_failing_recorder_never_stops_the_filter(self):
        class BrokenRecorder:
            def __getattr__(self, name):
                def fail(*args):
                    raise OSError("disk gone")
                return fail
        runner = make_runner(self.sources, self.clock, recorder=BrokenRecorder())
        self.sources.add_pose(1, 100.0, x=3.0)
        runner.step()
        self.assertEqual(runner.read_estimate()["x_m"], 3.0)

    def test_the_run_loop_survives_a_failing_source(self):
        calls = {"n": 0}

        def flaky_imu(_last):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("uart hiccup")
            return []
        runner = EkfRunner(self.sources.pose_source, flaky_imu, self.sources.wheel_source,
                           clock=self.clock)
        stop = threading.Event()
        steps = {"n": 0}
        original = runner.step

        def counting_step():
            steps["n"] += 1
            if steps["n"] >= 3:
                stop.set()
            original()
        runner.step = counting_step
        with self.assertLogs("robot_pi.ekf.ekf_runner", level="ERROR"):
            runner.run(stop, period_s=0.001)
        self.assertGreaterEqual(steps["n"], 3)
        self.assertEqual(runner.step_failures, 1)


class PoseDelayTest(unittest.TestCase):
    """The camera pose is older than the gz that arrives with it; the runner lands it in the past."""

    class Spy:
        def __init__(self):
            self.calls = []

        def __getattr__(self, name):
            def record(*args):
                self.calls.append((name, args))
            return record

    def turn(self, delay_ms, seconds=1.6, recorder=None):
        """Turn left at 1 rad/s from heading 0 at t=100; the camera sees it 150 ms late."""
        clock = FakeClock(100.0)
        sources = FakeSources()
        runner = make_runner(sources, clock, EkfConfig(pose_delay_ms=delay_ms), recorder)
        pose_id = gz_id = 0
        next_capture = 100.0
        for tick in range(1, int(seconds / 0.02) + 1):
            now = 100.0 + tick * 0.02
            clock.now = now
            gz_id += 1
            sources.add_gz(gz_id, now, 1.0)
            while next_capture + 0.15 <= now + 1e-9:
                pose_id += 1
                sources.add_pose(pose_id, next_capture + 0.15, heading=next_capture - 100.0)
                next_capture += 0.1
            runner.step()
        return runner, now - 100.0

    def test_compensation_removes_the_lag_a_late_pose_would_cause(self):
        compensated, truth = self.turn(150)
        uncompensated, _ = self.turn(0)
        self.assertAlmostEqual(compensated.estimate().heading_rad, truth, delta=0.02)
        self.assertGreater(abs(uncompensated.estimate().heading_rad - truth), 0.05)

    def test_a_pose_that_lands_in_the_past_is_not_rejected_by_the_gate(self):
        spy = self.Spy()
        self.turn(150, recorder=spy)
        outcomes = [args[2] for name, args in spy.calls if name == "pose"]
        self.assertGreater(len(outcomes), 10)
        self.assertEqual(set(outcomes[1:]), {"accepted"})

    def test_the_recorder_sees_each_event_once_and_the_pose_at_its_receive_time(self):
        spy = self.Spy()
        self.turn(150, seconds=0.8, recorder=spy)
        gyro_times = [args[0] for name, args in spy.calls if name == "gyro"]
        self.assertEqual(len(gyro_times), len(set(gyro_times)))
        self.assertEqual(len(gyro_times), 40)
        pose_times = [args[0] for name, args in spy.calls if name == "pose"]
        self.assertEqual(len(pose_times), len(set(pose_times)))
        self.assertAlmostEqual(pose_times[0], 100.15, places=6)   # received, not captured

    def test_the_history_is_pruned(self):
        runner, _ = self.turn(150, seconds=3.0)
        self.assertLess(len(runner._journal), 80)

    def test_a_pose_older_than_the_whole_history_is_still_applied(self):
        clock = FakeClock(100.0)
        sources = FakeSources()
        runner = make_runner(sources, clock, EkfConfig(pose_delay_ms=1000))
        sources.add_pose(1, 100.0, x=2.0)             # captured at 99.0, before anything
        runner.step()
        self.assertEqual(runner.read_estimate()["x_m"], 2.0)


class EstimateRouteTest(unittest.TestCase):
    def serve(self, read_pose_estimate):
        server = PiHttpServer(("127.0.0.1", 0), TOKEN, read_pose_estimate=read_pose_estimate)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        return server.server_address[1]

    def get(self, port, token=TOKEN):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        connection.request("GET", "/v1/pose/estimate", headers=headers)
        response = connection.getresponse()
        return response.status, response.read()

    def test_the_route_needs_a_token(self):
        port = self.serve(lambda: {"x_m": 1.0})
        self.assertEqual(self.get(port, token=None)[0], 401)
        self.assertEqual(self.get(port, token="wrong")[0], 401)

    def test_204_before_the_filter_has_an_estimate(self):
        status, body = self.get(self.serve(lambda: None))
        self.assertEqual((status, body), (204, b""))

    def test_200_carries_the_runner_reading_without_sigma(self):
        sources = FakeSources()
        sources.add_pose(1, 100.0, x=1.0, y=2.0, heading=0.5)
        runner = make_runner(sources, FakeClock(100.0))
        runner.step()
        status, body = self.get(self.serve(runner.read_estimate))
        self.assertEqual(status, 200)
        reading = json.loads(body)
        self.assertEqual(reading["x_m"], 1.0)
        self.assertTrue(reading["usable"])
        self.assertFalse(any("sigma" in key or "cov" in key for key in reading))


class LoadedConfigTest(unittest.TestCase):
    def test_a_runner_uses_the_config_it_is_given(self):
        sources = FakeSources()
        sources.add_pose(1, 100.0)
        clock = FakeClock(100.0)
        runner = make_runner(sources, clock, config=EkfConfig(pose_max_age_ms=100))
        runner.step()
        clock.now = 100.2
        runner.step()
        self.assertFalse(runner.read_estimate()["usable"])


if __name__ == "__main__":
    unittest.main()
