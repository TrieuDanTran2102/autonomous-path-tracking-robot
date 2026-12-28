"""MissionRunner in a closed loop: real PoseIntake and PathFollower, a fake STM32 and a
simulated vehicle, all on one simulated clock (the runner's sleep advances the world).

The vehicle model (speed per percent, track width, motor lag, wheel mismatch, pose noise)
is an assumption of this simulation, not a measurement of the real robot.
"""

import contextlib
import hashlib
import http.client
import io
import itertools
import json
import math
import random
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path

from robot_pi.api.http_server import PiHttpServer
from robot_pi.app.pi_service import robot_command
from robot_pi.ekf.ekf_config import EkfConfig
from robot_pi.ekf.ekf_runner import EkfRunner
from robot_pi.follower.follower_config import FollowerConfig
from robot_pi.follower.mission_runner import DONE, STOPPED, MissionRunner
from robot_pi.follower.run_report import RunArchive
from robot_pi.pose.pose_intake import PoseIntake
from robot_pi.uart.uart_frame import Command
from robot_pi.uart.uart_imu import ImuSample

SPEED_PER_PERCENT = 0.004     # m/s per percent (assumed): 10 % -> 4 cm/s
TRACK_M = 0.16
MOTOR_TAU_S = 0.15
POSE_PERIOD_S = 1 / 30
PHYSICS_DT = 0.005
CAMERA = FollowerConfig(pose_source="camera")


class FakeStm32:
    """Answers like the firmware: STOP/SYNC/START, then 0x70 and 0x71 while ready."""

    def __init__(self, world):
        self.world = world
        self.log = []                 # (sim time, command name, args)
        self.results = {}
        self.ready = False
        self.target_fresh = False
        self.silent = False
        self.heartbeat_ok = True
        self._next = 0

    def _queue(self, name, *args, ok=True, error=None):
        self._next += 1
        command_id = f"c{self._next}"
        self.log.append((self.world.now, name, args))
        state = "sent" if self.silent and name != "STOP" else "executed" if ok else "failed"
        self.results[command_id] = {"command_id": command_id, "command": name, "state": state,
                                    "error": error, "seq": self._next, "frame_ack": True}
        return command_id

    def heartbeat_ack_age_ms(self):
        return 40 if self.heartbeat_ok else None

    def request_stop(self):
        self.ready = False
        self.target_fresh = False
        self.world.set_wheels(0, 0)
        return self._queue("STOP")

    def request_bench_command(self, command):
        if command == Command.SYNC:
            return self._queue("SYNC")
        if command == Command.START:
            self.ready = True
            return self._queue("START")
        if command == Command.BRAKE:
            if not self.ready:
                raise RuntimeError("confirmed_stop_and_sync_required")
            self.target_fresh = False       # as motor_cmd.c: a new target must come before ENABLE
            if not self.silent:
                self.world.set_wheels(0, 0)
                self.world.actual = [0.0, 0.0]
            return self._queue("BRAKE")
        raise RuntimeError("unexpected_bench_command")

    def request_rear_speed_percent(self, left, right):
        if not self.ready:
            raise RuntimeError("confirmed_stop_and_sync_required")
        self.target_fresh = True
        if self.world.motors_enabled and not self.silent:
            # The firmware keeps the P loop enabled at a zero target (it brakes toward 0); only
            # STOP disables it.
            self.world.cmd = (float(left), float(right))
        self.world.target = (left, right)
        return self._queue("SPEED", left, right)

    def request_rear_speed_control(self, enabled):
        if not self.ready:
            raise RuntimeError("confirmed_stop_and_sync_required")
        ok = enabled and self.target_fresh and self.world.target != (0, 0)
        if ok:
            self.world.motors_enabled = True
            self.world.set_wheels(*self.world.target)
        return self._queue("ENABLE", enabled, ok=ok,
                           error=None if ok else "ERR_MOTOR_SPEED_NOT_READY")

    def command_result(self, command_id):
        result = self.results.get(command_id)
        if result and result["state"] == "sent" and self.world.now - self._sent_at(command_id) > 0.75:
            result = {**result, "state": "unconfirmed", "error": "ack_timeout"}
            self.results[command_id] = result
        return result

    def _sent_at(self, command_id):
        return self.log[int(command_id[1:]) - 1][0]

    def names(self):
        return [name for _, name, _ in self.log]


class World:
    """Skid-steer vehicle; the runner's sleep() advances it and posts poses to PoseIntake."""

    def __init__(self, x=0.0, y=0.0, heading=0.0, *, left_gain=0.92, right_gain=1.0, seed=1):
        self.now = 0.0
        self.x, self.y, self.heading = x, y, heading
        self.left_gain = left_gain
        self.right_gain = right_gain
        self.cmd = (0.0, 0.0)
        self.actual = [0.0, 0.0]
        self.target = (0, 0)
        self.motors_enabled = False
        self.random = random.Random(seed)
        self.intake = PoseIntake(clock=lambda: self.now, wall_clock=lambda: 1_000_000 + self.now)
        self.session = "cam-1"
        self.seq = 0
        self.pose_status = "VALID"
        self.next_pose_at = 0.0
        self.events = []          # (time, callback) run once when reached
        self.post_pose()

    def set_wheels(self, left, right):
        self.cmd = (float(left), float(right))
        if (left, right) == (0, 0):
            self.motors_enabled = False

    def at(self, time_s, callback):
        self.events.append((time_s, callback))

    def post_pose(self):
        self.seq += 1
        pose = None
        if self.pose_status == "VALID":
            pose = {"x_m": self.x + self.random.gauss(0, 0.004),
                    "y_m": self.y + self.random.gauss(0, 0.004),
                    "heading_rad": self.heading + self.random.gauss(0, math.radians(0.8))}
        self.intake.submit({"schema_version": 1, "camera_session_id": self.session,
                            "seq": self.seq, "capture_time_ms": int(self.now * 1000),
                            "status": self.pose_status, "pose": pose, "quality": 1.0})

    def sleep(self, seconds):
        end = self.now + max(seconds, 1e-4)
        while self.now < end:
            dt = min(PHYSICS_DT, end - self.now)
            alpha = dt / MOTOR_TAU_S
            for side in (0, 1):
                self.actual[side] += (self.cmd[side] - self.actual[side]) * alpha
            left = self.actual[0] * SPEED_PER_PERCENT * self.left_gain
            right = self.actual[1] * SPEED_PER_PERCENT * self.right_gain
            self.heading += (right - left) / TRACK_M * dt
            speed = (left + right) / 2
            self.x += speed * math.cos(self.heading) * dt
            self.y += speed * math.sin(self.heading) * dt
            self.now += dt
            if self.now >= self.next_pose_at:
                self.next_pose_at += POSE_PERIOD_S
                self.post_pose()
            for event in [e for e in self.events if e[0] <= self.now]:
                self.events.remove(event)
                event[1]()


def run_mission(points, world=None, config=None):
    world = world or World()
    stm32 = FakeStm32(world)
    runner = MissionRunner(stm32, world.intake, config or CAMERA,
                           clock=lambda: world.now, sleep=world.sleep)
    runner.set_mission({"waypoints": [{"x_m": x, "y_m": y} for x, y in points]}, "f" * 64)
    started = runner.start()
    return world, stm32, runner, started


def finish(test, runner):
    runner._thread.join(timeout=30)
    test.assertFalse(runner._thread.is_alive(), "runner thread did not finish")
    return runner.status()


class PathTest(unittest.TestCase):
    def check_path(self, points, tolerance=0.15):
        world, stm32, runner, started = run_mission(points)
        self.assertEqual(started, {"mission_state": "STARTING"})
        status = finish(self, runner)
        self.assertEqual(status["state"], DONE, status)
        self.assertEqual(status["reason"], "mission_complete")
        self.assertTrue(status["stop_confirmed"])
        self.assertEqual(stm32.names()[:3], ["STOP", "SYNC", "START"])
        self.assertEqual(stm32.names()[-1], "STOP")
        final = math.hypot(world.x - points[-1][0], world.y - points[-1][1])
        self.assertLessEqual(final, tolerance, f"final error {final:.3f} m")
        speeds = [args for _, name, args in stm32.log if name == "SPEED"]
        cap = FollowerConfig().max_percent
        self.assertTrue(all(max(abs(v) for v in args) <= cap for args in speeds))
        return world, stm32

    def test_one_point(self):
        self.check_path([(0.6, 0.0)])

    def test_l_shape(self):
        self.check_path([(0.5, 0.0), (0.5, 0.4)])

    def test_square(self):
        world, _ = self.check_path([(0.5, 0.0), (0.5, 0.5), (0.0, 0.5), (0.0, 0.0)])
        self.assertLess(world.now, 120)

    def test_point_behind_the_vehicle_turns_first(self):
        _, stm32 = self.check_path([(-0.4, 0.0)])
        first = next(args for _, name, args in stm32.log if name == "SPEED")
        self.assertLess(first[0] * first[1], 0, "should rotate in place first")

    def test_speed_commands_keep_coming_at_the_control_rate(self):
        _, stm32 = self.check_path([(0.6, 0.0)])
        times = [t for t, name, _ in stm32.log if name == "SPEED"]
        gaps = [b - a for a, b in itertools.pairwise(times)]
        self.assertLess(max(gaps), 0.2)


class TurnBrakeTest(unittest.TestCase):
    """SETTLE brakes with 0x62; the speed loop must be enabled again before the next motion."""

    POINTS = [(0.0, 0.5)]            # 90 deg to the left of the start pose

    def test_brake_once_per_stop_then_speed_and_enable(self):
        _, stm32, runner, _ = run_mission(self.POINTS)
        self.assertEqual(finish(self, runner)["state"], DONE)
        names = stm32.names()
        self.assertIn("BRAKE", names)
        for index, name in enumerate(names):
            if name == "BRAKE":
                self.assertEqual(names[index + 1:index + 3], ["SPEED", "ENABLE"])

    def test_no_wheel_command_while_settling(self):
        _, stm32, runner, _ = run_mission(self.POINTS)
        finish(self, runner)
        at = next(t for t, name, _ in stm32.log if name == "BRAKE")
        after = next(t for t, name, _ in stm32.log if t >= at and name == "SPEED")
        self.assertGreaterEqual(after - at, CAMERA.turn_settle_s - 0.11)

    def test_operator_stop_while_braking(self):
        world, stm32, runner, _ = run_mission(self.POINTS)
        real = stm32.request_bench_command

        def brake_then_stop(command):
            command_id = real(command)
            if command == Command.BRAKE:
                world.at(world.now + 0.05, runner_stop)
            return command_id

        def runner_stop():
            runner.abort("operator_stop")
            stm32.request_stop()

        stm32.request_bench_command = brake_then_stop
        status = finish(self, runner)
        self.assertEqual((status["state"], status["reason"]), (STOPPED, "operator_stop"))
        last = len(stm32.names()) - 1 - stm32.names()[::-1].index("BRAKE")
        self.assertEqual(set(stm32.names()[last + 1:]), {"STOP"})

    def test_unanswered_brake_stops_the_mission(self):
        _, stm32, runner, _ = run_mission(self.POINTS)
        real = stm32.request_bench_command

        def mute(command):
            stm32.silent = stm32.silent or command == Command.BRAKE
            return real(command)

        stm32.request_bench_command = mute
        status = finish(self, runner)
        self.assertEqual(status["state"], STOPPED)
        self.assertTrue(status["reason"].startswith("uart_brake_"), status["reason"])

    def test_switched_off_it_sends_a_zero_target_as_before(self):
        _, stm32, runner, _ = run_mission(self.POINTS, config=replace(CAMERA, turn_brake=False))
        self.assertEqual(finish(self, runner)["state"], DONE)
        self.assertNotIn("BRAKE", stm32.names())
        self.assertIn((0, 0), [args for _, name, args in stm32.log if name == "SPEED"])


class StopTest(unittest.TestCase):
    def stop_after(self, change, *, at=3.0, reason, points=((1.5, 0.0),)):
        world, stm32, runner, _ = run_mission(list(points))
        world.at(at, lambda: change(world, stm32, runner))
        status = finish(self, runner)
        self.assertEqual(status["state"], STOPPED, status)
        self.assertEqual(status["reason"], reason)
        stop_time = [t for t, name, _ in stm32.log if name == "STOP"][-1]
        self.assertLessEqual(stop_time - at, 0.5, "STOP must follow within 0.5 s")
        later = [name for t, name, _ in stm32.log if t > stop_time and name != "STOP"]
        self.assertEqual(later, [], "no motion command after STOP")
        return world, stm32, status

    def test_marker_lost(self):
        def lose(world, *_):
            world.pose_status = "MARKER_MISSING"
        self.stop_after(lose, reason="pose_unusable")

    def test_pose_stream_stops(self):
        def silence(world, *_):
            world.next_pose_at = float("inf")
        self.stop_after(silence, reason="pose_unusable")

    def test_camera_session_changes(self):
        def reopen(world, *_):
            world.session, world.seq = "cam-2", 0
        self.stop_after(reopen, reason="camera_session_changed")

    def test_motor_link_lost(self):
        def unplug(_, stm32, __):
            stm32.heartbeat_ok = False
        self.stop_after(unplug, reason="motor_link_lost")

    def test_operator_stop_blocks_every_later_runner_command(self):
        def press_stop(_, stm32, runner):
            self.assertEqual(set(robot_command(stm32, "STOP", runner)), {"command_id"})
        _, _, status = self.stop_after(press_stop, reason="operator_stop")
        self.assertEqual(status["state"], STOPPED)

    def test_uart_stops_answering(self):
        world, stm32, runner, _ = run_mission([(1.5, 0.0)])
        world.at(3.0, lambda: setattr(stm32, "silent", True))
        status = finish(self, runner)
        self.assertEqual(status["state"], STOPPED)
        self.assertEqual(status["reason"], "uart_speed_ack_timeout")
        self.assertEqual(stm32.names()[-1], "STOP")

    def test_stalled_vehicle_stops_with_no_progress(self):
        world, stm32, runner, _ = run_mission([(1.0, 0.0)], World(left_gain=0.0, right_gain=0.0))
        status = finish(self, runner)
        self.assertEqual((status["state"], status["reason"]), (STOPPED, "no_progress"))
        self.assertLess(world.now, 6.0)
        self.assertEqual(stm32.names()[-1], "STOP")


class StartRulesTest(unittest.TestCase):
    def runner(self, config=None, *, mission=True, world=None):
        config = config or CAMERA
        world = world or World()
        stm32 = FakeStm32(world)
        runner = MissionRunner(stm32, world.intake, config, clock=lambda: world.now,
                               sleep=world.sleep)
        if mission:
            runner.set_mission({"waypoints": [{"x_m": 0.5, "y_m": 0.0}]}, "a" * 64)
        return world, stm32, runner

    def test_disabled_follower_keeps_the_old_answer(self):
        _, stm32, runner = self.runner(FollowerConfig(enabled=False))
        self.assertEqual(robot_command(stm32, "START", runner), "mission_start_unavailable")
        self.assertEqual(robot_command(stm32, "START", None), "mission_start_unavailable")
        self.assertEqual(stm32.log, [])

    def test_refusals(self):
        _, stm32, runner = self.runner(mission=False)
        self.assertEqual(runner.start(), "no_mission")
        world, stm32, runner = self.runner()
        world.pose_status = "MARKER_MISSING"
        world.post_pose()
        self.assertEqual(runner.start(), "pose_unusable")
        _, stm32, runner = self.runner()
        stm32.heartbeat_ok = False
        self.assertEqual(runner.start(), "motor_link_offline")
        self.assertEqual(stm32.log, [])
        self.assertEqual(MissionRunner(None, World().intake, CAMERA).start(),
                         "uart_unavailable")

    def test_second_start_while_running_is_refused_and_no_auto_restart(self):
        world, stm32, runner = self.runner()
        replies = []
        world.at(1.0, lambda: replies.append(runner.start()))
        self.assertEqual(runner.start(), {"mission_state": "STARTING"})
        status = finish(self, runner)
        self.assertEqual(replies, ["mission_running"])
        self.assertEqual(status["state"], DONE)
        self.assertEqual(stm32.names().count("START"), 1)

    def test_start_failure_in_preparation_stops(self):
        _, stm32, runner = self.runner()
        original = stm32.request_bench_command

        def refuse_start(command):
            if command == Command.START:
                return stm32._queue("START", ok=False, error="ERR_UART_SYNC_REQUIRED")
            return original(command)
        stm32.request_bench_command = refuse_start
        runner.start()
        status = finish(self, runner)
        self.assertEqual(status["state"], STOPPED)
        self.assertEqual(status["reason"], "uart_start_ERR_UART_SYNC_REQUIRED")
        self.assertNotIn("SPEED", stm32.names())

    def test_close_aborts_a_running_mission(self):
        world, _, runner = self.runner()
        world.at(1.0, runner.close)
        runner.start()
        status = finish(self, runner)
        self.assertEqual((status["state"], status["reason"]), (STOPPED, "pi_stopping"))
        self.assertEqual(runner.start(), "mission_runner_closed")


class HttpTest(unittest.TestCase):
    def test_mission_upload_feeds_the_runner_and_status_is_served(self):
        world = World()
        runner = MissionRunner(FakeStm32(world), world.intake, CAMERA)
        server = PiHttpServer(("127.0.0.1", 0), "secret", mission_status=runner.status,
                              on_mission_accepted=runner.set_mission)

        class Store:
            def accept(self, body, digest):
                return "b" * 64
        server.mission_store = Store()
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02},
                                  daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(2)))

        def call(method, path, body=None):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=2)
            try:
                connection.request(method, path, body=None if body is None else json.dumps(body),
                                   headers={"Authorization": "Bearer secret"})
                reply = connection.getresponse()
                return reply.status, json.loads(reply.read() or b"{}")
            finally:
                connection.close()

        mission = {"waypoints": [{"index": 0, "x_m": 0.0, "y_m": 0.0, "target_speed_mps": 0.1},
                                 {"index": 1, "x_m": 0.5, "y_m": 0.0, "target_speed_mps": 0.1}]}
        self.assertEqual(call("POST", "/v1/mission", mission)[0], 200)
        status, body = call("GET", "/v1/mission/status")
        self.assertEqual(status, 200)
        self.assertEqual((body["state"], body["mission_ready"], body["enabled"]),
                         ("IDLE", "b" * 64, True))


class RunLogTest(unittest.TestCase):
    def run_logged(self, directory, points=((0.6, 0.0), (0.6, 0.4))):
        world = World()
        stm32 = FakeStm32(world)
        runner = MissionRunner(stm32, world.intake, CAMERA,
                               clock=lambda: world.now, sleep=world.sleep, log_dir=directory)
        runner.set_mission({"waypoints": [{"x_m": x, "y_m": y} for x, y in points]}, "c" * 64)
        self.assertEqual(runner.start(), {"mission_state": "STARTING"})
        return finish(self, runner)

    def test_a_run_writes_one_csv_and_the_plot_tool_reads_it(self):
        from robot_pi.diagnostics.plot_mission_run import load_run
        from robot_pi.diagnostics.plot_mission_run import main as plot_main
        with tempfile.TemporaryDirectory() as tmp:
            status = self.run_logged(Path(tmp))
            self.assertEqual(status["state"], DONE)
            run_csv = Path(status["log_file"])
            self.assertTrue(run_csv.name.startswith("run_") and "_cccccccc" in run_csv.name)
            plan, rows, ending = load_run(run_csv)
            self.assertEqual(plan[1:], [(0.6, 0.0), (0.6, 0.4)])
            self.assertEqual(ending, "DONE,mission_complete")
            self.assertGreater(len(rows), 10)
            self.assertEqual(rows[0]["t_s"], "0.0")
            self.assertIn("TURN", {row["mode"] for row in rows})
            self.assertTrue(all(abs(int(r["left_pct"])) <= 30 for r in rows))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(plot_main([str(run_csv)]), 0)
            self.assertIn("<polyline", run_csv.with_suffix(".svg").read_text(encoding="utf-8"))

    def test_a_stopped_run_records_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            world = World()
            stm32 = FakeStm32(world)
            runner = MissionRunner(stm32, world.intake, CAMERA,
                                   clock=lambda: world.now, sleep=world.sleep,
                                   log_dir=Path(tmp))
            runner.set_mission({"waypoints": [{"x_m": 1.5, "y_m": 0.0}]}, "d" * 64)
            world.at(2.0, lambda: setattr(world, "pose_status", "MARKER_MISSING"))
            runner.start()
            status = finish(self, runner)
            self.assertEqual((status["state"], status["reason"]), (STOPPED, "pose_unusable"))
            from robot_pi.diagnostics.plot_mission_run import load_run
            self.assertEqual(load_run(Path(status["log_file"]))[2], "STOPPED,pose_unusable")

    def test_an_unwritable_folder_does_not_stop_the_mission(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "file"
            blocker.write_text("x")
            status = self.run_logged(blocker / "runs")
            self.assertEqual(status["state"], DONE)
            self.assertIsNone(status["log_file"])

    def test_no_folder_no_log(self):
        self.assertIsNone(self.run_logged(None)["log_file"])


class WheelColumnsTest(unittest.TestCase):
    """The CSV keeps the STM32's rear-wheel speed and PWM beside every control tick."""

    def run_with(self, directory, read_wheel_pwm=None):
        world = World()
        stm32 = FakeStm32(world)
        if read_wheel_pwm is not None:
            stm32.read_wheel_pwm = lambda: read_wheel_pwm(world)
        runner = MissionRunner(stm32, world.intake, CAMERA, clock=lambda: world.now,
                               sleep=world.sleep, log_dir=directory)
        runner.set_mission({"waypoints": [{"x_m": 0.6, "y_m": 0.0}]}, "c" * 64)
        self.assertEqual(runner.start(), {"mission_state": "STARTING"})
        status = finish(self, runner)
        self.assertEqual(status["state"], DONE)
        return load_run_rows(Path(status["log_file"]))

    def test_every_tick_carries_the_newest_wheel_sample(self):
        def sample(world):
            return {"sample_id": int(world.now * 5) + 1, "age_ms": 40,
                    "wheel_speed_mps": {"FL": None, "FR": None, "RL": 0.41234, "RR": 0.3},
                    "applied_pwm": {"FL": 31, "FR": 30, "RL": 29, "RR": -3}}
        with tempfile.TemporaryDirectory() as tmp:
            rows = self.run_with(Path(tmp), sample)
            first = rows[0]
            self.assertEqual((first["rl_mps"], first["rr_mps"], first["wheel_age_ms"]),
                             ("0.412", "0.3", "40"))
            self.assertEqual((first["pwm_fl_pct"], first["pwm_fr_pct"], first["pwm_rl_pct"],
                              first["pwm_rr_pct"]), ("31", "30", "29", "-3"))
            self.assertEqual(first["coast_deg"], "25.0")            # the learned exit angle is logged
            ids = [row["wheel_sample"] for row in rows]
            self.assertGreater(len(set(ids)), 1)             # new samples show up as new ids
            self.assertLess(len(set(ids)), len(ids))         # 5 Hz telemetry spans several ticks

    def test_no_sample_leaves_the_cells_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            for reader in (None, lambda world: None):
                rows = self.run_with(Path(tmp), reader)
                self.assertTrue(all(row["rl_mps"] == row["pwm_rl_pct"] == row["wheel_sample"] == ""
                                    for row in rows))

    def test_firmware_without_pwm_still_logs_the_speeds(self):
        def sample(world):
            return {"sample_id": 1, "age_ms": 10, "applied_pwm": None,
                    "wheel_speed_mps": {"RL": 0.2, "RR": 0.19}}
        with tempfile.TemporaryDirectory() as tmp:
            row = self.run_with(Path(tmp), sample)[0]
            self.assertEqual((row["rl_mps"], row["rr_mps"], row["pwm_rl_pct"]), ("0.2", "0.19", ""))

    def test_a_failing_telemetry_read_does_not_stop_the_mission(self):
        def broken(world):
            raise RuntimeError("uart gone")
        with tempfile.TemporaryDirectory() as tmp:
            rows = self.run_with(Path(tmp), broken)     # run_with asserts the mission is DONE
            self.assertGreater(len(rows), 5)


def load_run_rows(run_csv):
    from robot_pi.diagnostics.plot_mission_run import load_run
    return load_run(run_csv)[1]


class RunReportTest(unittest.TestCase):
    """Every started run leaves a JSON report; the archive and the HTTP routes serve it."""

    def run_logged(self, directory, points=((0.6, 0.0), (0.6, 0.4))):
        return RunLogTest.run_logged(self, directory, points)

    def serve(self, directory):
        server = PiHttpServer(("127.0.0.1", 0), "secret", mission_runs=RunArchive(directory))
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02},
                                  daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(2)))

        def get(path, token="secret"):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1],
                                                    timeout=2)
            try:
                connection.request("GET", path, headers={"Authorization": f"Bearer {token}"})
                reply = connection.getresponse()
                return reply.status, reply.getheader("Content-Type"), reply.read()
            finally:
                connection.close()
        return get

    def test_a_finished_run_has_a_report_with_the_plot_tool_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = self.run_logged(Path(tmp))
            run_id = status["run_id"]
            self.assertRegex(run_id, r"^run_\d{8}_\d{6}_cccccccc$")
            self.assertEqual(Path(status["log_file"]).stem, run_id)
            self.assertIsNotNone(status["ended_at_ms"])
            report = json.loads((Path(tmp) / f"{run_id}_report.json").read_text(encoding="utf-8"))
            self.assertEqual((report["state"], report["reason"], report["stop_confirmed"]),
                             ("DONE", "mission_complete", True))
            self.assertEqual(report["end_line"], "DONE,mission_complete")
            self.assertEqual(report["waypoints"], [{"x_m": 0.6, "y_m": 0.0},
                                                   {"x_m": 0.6, "y_m": 0.4}])
            self.assertEqual(report["mission_sha256"], "c" * 64)
            self.assertEqual(report["pose_source"], "camera")
            metrics = report["metrics"]
            self.assertGreater(metrics["ticks"], 10)
            self.assertGreaterEqual(metrics["turns"], 1)
            self.assertLess(metrics["end_error_m"], 0.15)
            self.assertTrue(report["plot"])
            self.assertIn("<polyline", (Path(tmp) / f"{run_id}.svg").read_text(encoding="utf-8"))
            self.assertIsNone(report["report_error"])

    def test_the_report_numbers_equal_what_the_plot_tool_prints(self):
        from robot_pi.diagnostics.plot_mission_run import main as plot_main
        with tempfile.TemporaryDirectory() as tmp:
            status = self.run_logged(Path(tmp))
            report = json.loads(
                (Path(tmp) / f"{status['run_id']}_report.json").read_text(encoding="utf-8"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                plot_main([status["log_file"]])
            metrics = report["metrics"]
            self.assertIn(f"max {metrics['cte_max_m'] * 100:.1f} cm", out.getvalue())
            self.assertIn(f"End error     : {metrics['end_error_m'] * 100:.1f} cm", out.getvalue())

    def test_a_run_that_fails_before_any_tick_still_has_a_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            world = World()
            stm32 = FakeStm32(world)
            original = stm32.request_bench_command
            stm32.request_bench_command = lambda command: (
                stm32._queue("START", ok=False, error="ERR_UART_SYNC_REQUIRED")
                if command == Command.START else original(command))
            runner = MissionRunner(stm32, world.intake, CAMERA, clock=lambda: world.now,
                                   sleep=world.sleep, log_dir=Path(tmp))
            runner.set_mission({"waypoints": [{"x_m": 0.6, "y_m": 0.0}]}, "e" * 64)
            runner.start()
            status = finish(self, runner)
            report = json.loads(
                (Path(tmp) / f"{status['run_id']}_report.json").read_text(encoding="utf-8"))
            self.assertEqual((report["state"], report["reason"]),
                             ("STOPPED", "uart_start_ERR_UART_SYNC_REQUIRED"))
            self.assertIsNone(report["metrics"])
            self.assertFalse(report["plot"])
            self.assertEqual(sorted(p.suffix for p in Path(tmp).iterdir()), [".json"])
            self.assertEqual(RunArchive(Path(tmp)).manifest(status["run_id"])["files"][0]["name"],
                             f"{status['run_id']}_report.json")

    def test_a_stopped_run_has_a_report_with_the_reason_and_a_plot(self):
        with tempfile.TemporaryDirectory() as tmp:
            world = World()
            stm32 = FakeStm32(world)
            runner = MissionRunner(stm32, world.intake, CAMERA, clock=lambda: world.now,
                                   sleep=world.sleep, log_dir=Path(tmp))
            runner.set_mission({"waypoints": [{"x_m": 1.5, "y_m": 0.0}]}, "d" * 64)
            world.at(2.0, lambda: setattr(world, "pose_status", "MARKER_MISSING"))
            runner.start()
            status = finish(self, runner)
            report = json.loads(
                (Path(tmp) / f"{status['run_id']}_report.json").read_text(encoding="utf-8"))
            self.assertEqual((report["state"], report["reason"]), ("STOPPED", "pose_unusable"))
            self.assertEqual(report["end_line"], "STOPPED,pose_unusable")
            self.assertTrue(report["plot"])

    def test_no_log_folder_means_no_report(self):
        self.assertIsNone(self.run_logged(None)["log_file"])   # must not raise

    def test_the_archive_lists_only_complete_runs_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            older = "run_20261228_080000_aaaaaaaa"
            newer = "run_20261228_090000_bbbbbbbb"
            for run_id in (older, newer):
                (directory / f"{run_id}_report.json").write_text("{}", encoding="utf-8")
            (directory / "run_20261228_100000_cccccccc.csv").write_text("x", encoding="utf-8")
            (directory / "run_20261228_100000_cccccccc_report.json.tmp").write_text("{")
            (directory / "run_evil_report.json").write_text("{}", encoding="utf-8")
            self.assertEqual(RunArchive(directory).list_runs(), [newer, older])
            self.assertEqual(RunArchive(directory / "missing").list_runs(), [])

    def test_http_serves_the_list_the_manifest_and_the_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = self.run_logged(Path(tmp))
            run_id = status["run_id"]
            get = self.serve(Path(tmp))
            code, _, body = get("/v1/mission/runs")
            self.assertEqual((code, json.loads(body)), (200, {"runs": [run_id]}))
            code, _, body = get(f"/v1/mission/runs/{run_id}")
            manifest = json.loads(body)
            self.assertEqual(code, 200)
            self.assertEqual([f["name"] for f in manifest["files"]],
                             [f"{run_id}{suffix}" for suffix in
                              (".csv", "_waypoints.csv", ".svg", "_report.json")])
            for entry in manifest["files"]:
                code, content_type, data = get(f"/v1/mission/runs/{run_id}?file={entry['name']}")
                self.assertEqual(code, 200)
                self.assertEqual(len(data), entry["size"])
                self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])
            self.assertEqual(get(f"/v1/mission/runs/{run_id}?file={run_id}.svg")[1], "image/svg+xml")

    def test_http_refuses_unknown_runs_odd_names_and_a_bad_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_id = self.run_logged(Path(tmp))["run_id"]
            (Path(tmp).parent / "secret.txt").write_text("nope", encoding="utf-8")
            self.addCleanup((Path(tmp).parent / "secret.txt").unlink)
            get = self.serve(Path(tmp))
            self.assertEqual(get("/v1/mission/runs", token="wrong")[0], 401)
            self.assertEqual(get(f"/v1/mission/runs/{run_id}", token="wrong")[0], 401)
            self.assertEqual(get("/v1/mission/runs/run_20200101_000000_00000000")[0], 404)
            for odd in (f"/v1/mission/runs/{run_id}?file=secret.txt",
                        f"/v1/mission/runs/{run_id}?file=..%2Fsecret.txt",
                        f"/v1/mission/runs/{run_id}?file=../secret.txt",
                        f"/v1/mission/runs/{run_id}?file={run_id}.csv&file={run_id}.svg",
                        f"/v1/mission/runs/{run_id}?file=",
                        f"/v1/mission/runs/{run_id}/{run_id}.csv",
                        "/v1/mission/runs/..", "/v1/mission/runs/",
                        f"/v1/mission/runs/{run_id}?file={run_id}.json"):
                with self.subTest(odd):
                    self.assertEqual(get(odd)[0], 404)

    def test_http_without_an_archive_says_so(self):
        server = PiHttpServer(("127.0.0.1", 0), "secret")
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02},
                                  daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(2)))
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=2)
        connection.request("GET", "/v1/mission/runs", headers={"Authorization": "Bearer secret"})
        reply = connection.getresponse()
        self.assertEqual((reply.status, json.loads(reply.read())["error"]),
                         (503, "mission_runs_unavailable"))
        connection.close()


class EkfWorld(World):
    """World plus gyro (50 Hz), wheel speeds (5 Hz), a late camera and the real EkfRunner."""

    DELAY_S = 0.17

    def __init__(self, *args, **kwargs):
        self.pending = []                # (arrival time, pose) still on the way from the PC
        self.imu, self.imu_id, self.next_imu_at = [], 0, 0.0
        self.wheel, self.next_wheel_at, self.next_step_at = None, 0.0, 0.0
        self.gyro_on = self.wheels_on = self.camera_on = self.ekf_on = True
        super().__init__(*args, **kwargs)
        self.ekf = EkfRunner(self.intake.samples_since,
                             lambda last: [s for s in self.imu if s.sample_id > last],
                             lambda: self.wheel and {**self.wheel, "age_ms": 0},
                             config=EkfConfig(), clock=lambda: self.now)
        self.sleep(1.0)                  # the car stands still while the filter settles

    def post_pose(self):
        if not self.camera_on:
            return
        self.pending.append((self.now + self.DELAY_S, self.x, self.y, self.heading))
        while self.pending and self.pending[0][0] <= self.now:
            _, *pose = self.pending.pop(0)
            current = self.x, self.y, self.heading
            self.x, self.y, self.heading = pose
            super().post_pose()
            self.x, self.y, self.heading = current

    def sleep(self, seconds):
        end = self.now + max(seconds, 1e-4)
        while self.now < end - 1e-9:
            before = self.heading, self.x, self.y, self.now
            super().sleep(min(PHYSICS_DT, end - self.now))
            dt = self.now - before[3]
            if self.gyro_on and self.now >= self.next_imu_at:
                self.next_imu_at = self.now + 0.02
                self.imu_id += 1
                self.imu = [*self.imu[-50:], ImuSample(self.imu_id, self.now,
                                                       (self.heading - before[0]) / dt)]
            if self.wheels_on and self.now >= self.next_wheel_at:
                self.next_wheel_at = self.now + 0.2
                sides = [self.actual[0] * SPEED_PER_PERCENT * self.left_gain,
                         self.actual[1] * SPEED_PER_PERCENT * self.right_gain]
                self.wheel = {"sample_id": (self.wheel or {"sample_id": 0})["sample_id"] + 1,
                              "wheel_speed_mps": {"RL": sides[0], "RR": sides[1]}}
            if self.ekf_on and self.now >= self.next_step_at:
                self.next_step_at = self.now + 0.02
                self.ekf.step()


class EkfPoseTest(unittest.TestCase):
    """pose_source="ekf": steer by the filter and drive through short camera gaps."""

    def start(self, points, world=None, log_dir=None):
        world = world or EkfWorld()
        stm32 = FakeStm32(world)
        runner = MissionRunner(stm32, world.intake, FollowerConfig(), clock=lambda: world.now,
                               sleep=world.sleep, log_dir=log_dir, estimate=world.ekf.estimate)
        runner.set_mission({"waypoints": [{"x_m": x, "y_m": y} for x, y in points]}, "e" * 64)
        return world, stm32, runner

    @staticmethod
    def camera_gap(world, start, length):
        world.at(start, lambda: setattr(world, "camera_on", False))
        world.at(start + length, lambda: setattr(world, "camera_on", True))

    def test_the_ekf_is_the_default_source(self):
        self.assertEqual(FollowerConfig().pose_source, "ekf")

    def test_square_with_a_late_camera(self):
        world, stm32, runner = self.start([(0.5, 0.0), (0.5, 0.5), (0.0, 0.5), (0.0, 0.0)])
        self.assertEqual(runner.start(), {"mission_state": "STARTING"})
        status = finish(self, runner)
        self.assertEqual((status["state"], status["pose_source"]), (DONE, "ekf"), status)
        self.assertLessEqual(math.hypot(world.x, world.y), 0.15)
        self.assertEqual(stm32.names()[-1], "STOP")

    def test_short_camera_gaps_do_not_stop_the_mission(self):
        world, _, runner = self.start([(0.8, 0.0), (0.8, 0.5)])
        for start in (3.0, 5.5, 8.0):
            self.camera_gap(world, start, 0.6)
        runner.start()
        status = finish(self, runner)
        self.assertEqual(status["state"], DONE, status)
        self.assertLessEqual(math.hypot(world.x - 0.8, world.y - 0.5), 0.15)

    def stop_after(self, change, reason, within, at=3.0):
        world, stm32, runner = self.start([(1.5, 0.0)])
        world.at(at, lambda: change(world))
        runner.start()
        status = finish(self, runner)
        self.assertEqual((status["state"], status["reason"]), (STOPPED, reason), status)
        stop_time = [t for t, name, _ in stm32.log if name == "STOP"][-1]
        self.assertLessEqual(stop_time - at, within)

    def test_a_long_camera_gap_stops_within_the_ekf_limit(self):
        self.stop_after(lambda w: setattr(w, "camera_on", False), "pose_unusable", 1.15)

    def test_without_gyro_or_wheels_a_gap_stops_at_the_camera_timeout(self):
        for source in ("gyro_on", "wheels_on"):
            with self.subTest(missing=source):
                world, stm32, runner = self.start([(1.5, 0.0)])
                world.at(2.0, lambda w=world, s=source: setattr(w, s, False))
                world.at(3.5, lambda w=world: setattr(w, "camera_on", False))
                runner.start()
                status = finish(self, runner)
                self.assertEqual((status["state"], status["reason"]), (STOPPED, "pose_unusable"))
                stop_time = [t for t, name, _ in stm32.log if name == "STOP"][-1]
                self.assertTrue(0 < stop_time - 3.5 <= 0.5, stop_time)

    def test_a_frozen_filter_stops_the_vehicle(self):
        self.stop_after(lambda w: setattr(w, "ekf_on", False), "ekf_stalled", 0.5)

    def test_the_end_of_the_camera_session_stops_at_once(self):
        def end(world):
            world.camera_on = False
            world.intake.end({"schema_version": 1, "camera_session_id": world.session})
        self.stop_after(end, "pose_unusable", 0.25)

    def test_start_is_refused_without_a_usable_filter(self):
        world = EkfWorld()
        stm32 = FakeStm32(world)
        runner = MissionRunner(stm32, world.intake, FollowerConfig(), clock=lambda: world.now)
        runner.set_mission({"waypoints": [{"x_m": 0.5, "y_m": 0.0}]}, "a" * 64)
        self.assertEqual(runner.start(), "ekf_unavailable")
        runner = MissionRunner(stm32, world.intake, FollowerConfig(), clock=lambda: world.now,
                               estimate=lambda: None)
        runner.set_mission({"waypoints": [{"x_m": 0.5, "y_m": 0.0}]}, "a" * 64)
        self.assertEqual(runner.start(), "pose_unusable")
        self.assertEqual(stm32.log, [])

    def test_the_log_keeps_the_raw_camera_pose_beside_the_estimate(self):
        from robot_pi.diagnostics.plot_mission_run import load_run
        with tempfile.TemporaryDirectory() as tmp:
            world, _, runner = self.start([(0.5, 0.0)], log_dir=Path(tmp))
            runner.start()
            status = finish(self, runner)
            _, rows, _ = load_run(Path(status["log_file"]))
        self.assertTrue(all(row["gyro_ok"] == row["wheel_ok"] == "1" for row in rows))
        self.assertTrue(any(row["camera_x_m"] != row["x_m"] for row in rows))


if __name__ == "__main__":
    unittest.main()
