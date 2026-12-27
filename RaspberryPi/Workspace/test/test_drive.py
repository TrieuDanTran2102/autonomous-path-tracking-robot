"""Drive runs against the in-memory STM32: sequence, PWM per movement, STOP and CSV."""

import contextlib
import csv
import http.client
import io
import json
from pathlib import Path
import re
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import drive as drive_cli
from robot_pi.api.http_server import MOTOR_LINK_MAX_ACK_AGE_MS, PiHttpServer
from robot_pi.app.pi_service import robot_command
from robot_pi.drive.drive_config import (
    ACTIONS, TURN_INNER_SCALE, DriveConfig, signed_targets,
)
from robot_pi.drive.runner import DriveManager
from robot_pi.drive.sim_serial import SimulatedStm32Serial
from robot_pi.uart.uart_frame import WHEELS, Command, Status, StatusMsg
from robot_pi.uart.uart_protocol import UartProtocol
from robot_pi.uart.uart_telemetry import TelemetryAssembler

REPO = Path(__file__).resolve().parents[3]
FIRMWARE = REPO / "stm32_cube_test" / "App"
SIGNS = {"forward": (1, 1, 1, 1), "reverse": (-1, -1, -1, -1),
         "rotate-left": (-1, 1, -1, 1), "rotate-right": (1, -1, 1, -1)}


class DriveCase(unittest.TestCase):
    sim_options: dict = {}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.config = DriveConfig(self.folder / "drive.json")
        self.stm32 = SimulatedStm32Serial(**self.sim_options)
        self.uart = UartProtocol("sim", serial_factory=lambda *a, **k: self.stm32)
        self.uart.__enter__()
        self.addCleanup(self.uart.__exit__, None, None, None)
        self.manager = DriveManager(self.uart, config=self.config, log_dir=self.folder / "runs",
                                    keep_alive=self.uart.alive)
        self.addCleanup(self.manager.close)

    def finish(self, timeout=6):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.manager.status()
            if status["state"] == "finished":
                return status["result"]
            time.sleep(0.01)
        self.fail("run did not finish")

    def wait_moving(self):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if any(command in ACTIONS.values() for command, _ in self.stm32.received):
                return
            time.sleep(0.005)
        self.fail("movement command not sent")

    def rows(self, result):
        with open(result["csv"], encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))


class DriveRunTest(DriveCase):
    def test_each_movement_uses_its_saved_pwm_and_ends_with_stop(self):
        for action, command in ACTIONS.items():
            with self.subTest(action):
                self.stm32.received.clear()
                self.manager.start(action, 1.1)
                result = self.finish()
                self.assertEqual(result["outcome"], "complete", result)
                percent = 90
                target = {w: s * percent for w, s in zip(WHEELS, SIGNS[action])}
                self.assertEqual(result["target_pwm"], target)
                self.assertEqual(result["applied_pwm"], target)
                self.assertEqual(result["pwm_check"], "match")
                self.assertEqual([c for c, _ in self.stm32.received],
                                 [Command.STOP, Command.SYNC, Command.START,
                                  *[Command.SET_WHEEL_DUTY] * 4, command, Command.STOP])

    def test_csv_keeps_target_applied_and_measured_apart(self):
        self.manager.start("rotate-left", 1.1)
        rows = self.rows(self.finish())
        move = next(r for r in rows if r["command"] == "ROTATE_LEFT" and r["event"] == "command")
        self.assertEqual((move["result"], move["error"]), ("executed", ""))
        samples = [r for r in rows if r["event"] == "sample" and r["command"] == "ROTATE_LEFT"]
        self.assertGreaterEqual(len(samples), 4)
        first, last = samples[0], samples[-1]
        self.assertEqual((last["target_pwm_fl_pct"], last["target_pwm_fr_pct"]), ("-90", "90"))
        self.assertLess(abs(int(first["applied_pwm_fr_pct"])), 90)   # the ramp is visible
        self.assertEqual(last["applied_pwm_fr_pct"], "90")
        self.assertLess(float(last["measured_mps_rl"]), 0)
        self.assertGreater(float(last["measured_mps_rr"]), 0)
        self.assertTrue(any(r["event"] == "sample" and r["command"] == "STOP" for r in rows))
        self.assertEqual((rows[-1]["event"], rows[-1]["result"]), ("summary", "complete"))

    def test_stop_interrupts_a_run_and_works_alone(self):
        self.manager.start("forward", 5)
        self.wait_moving()
        self.manager.stop()
        result = self.finish()
        self.assertEqual((result["outcome"], result["stop_confirmed"]), ("incomplete", True))
        self.assertEqual(self.stm32.received[-1][0], Command.STOP)
        self.assertFalse(any(self.stm32.applied.values()))
        self.stm32.received.clear()
        self.manager.stop()
        self.assertEqual(self.finish()["outcome"], "complete")
        self.assertEqual({c for c, _ in self.stm32.received}, {Command.STOP})

    def test_dashboard_stop_ends_the_run(self):
        self.manager.start("forward", 5)
        self.wait_moving()
        robot_command(self.uart, "STOP", drive=self.manager)
        self.assertEqual(self.finish()["error"], "interrupted")
        self.assertEqual(self.stm32.received[-1][0], Command.STOP)

    def test_lost_heartbeat_and_firmware_cut_end_the_run(self):
        self.manager.start("forward", 5)
        self.wait_moving()
        self.stm32.ack_heartbeat = False
        self.assertEqual(self.finish()["error"], "heartbeat lost")
        self.stm32.ack_heartbeat = True
        self.stm32.received.clear()
        self.manager.start("forward", 5)
        self.wait_moving()
        self.stm32.cut_motors()
        self.assertIn("0 % PWM", self.finish()["error"])

    def test_busy_and_bad_requests_do_not_move(self):
        for action, duration in (("sideways", 1), ("forward", 0), ("forward", 11),
                                 ("forward", True), ("forward", float("nan"))):
            with self.assertRaises(ValueError):
                self.manager.start(action, duration)
        self.config.path.write_text('{"pwm_percent": {"forward": {"FL": 300}}}')
        with self.assertRaises(ValueError):
            self.manager.start("forward", 1)
        self.config.path.unlink()
        self.manager.log_dir = self.config.path   # a file, so no CSV can be created
        self.config.ensure_saved()
        with self.assertRaises(OSError):
            self.manager.start("forward", 1)
        self.assertEqual(self.stm32.received, [])
        self.manager.stop()   # STOP must work even when it cannot be recorded
        self.assertTrue(self.finish()["stop_confirmed"])
        self.manager.log_dir = self.folder / "runs"
        self.manager.start("forward", 2)
        with self.assertRaisesRegex(RuntimeError, "drive_busy"):
            self.manager.start("reverse", 1)

    def test_changed_config_applies_to_the_next_run(self):
        self.config.update("forward", {"FL": 96, "RR": 100})
        self.manager.start("forward", 1.1)
        self.assertEqual(self.finish()["applied_pwm"], {"FL": 96, "FR": 90, "RL": 90, "RR": 100})


class LimitedTest(DriveCase):
    sim_options = {"limit": 50}

    def test_firmware_limit_is_reported_as_mismatch(self):
        self.manager.start("forward", 1.1)
        result = self.finish()
        self.assertEqual(result["pwm_check"], "mismatch")
        self.assertEqual(result["applied_pwm"], dict.fromkeys(WHEELS, 50))


class OldFirmwareTest(DriveCase):
    sim_options = {"supports_duty": False}

    def test_old_firmware_is_refused_before_motion(self):
        self.manager.start("rotate-left", 1)
        self.assertIn("flash the new build", self.finish()["error"])
        self.assertNotIn(Command.ROTATE_LEFT, [c for c, _ in self.stm32.received])


class SharedUartTest(DriveCase):
    """Missions and timed runs share one UART: one at a time, and any STOP ends both."""

    class Runner:
        enabled = True

        def __init__(self):
            self.state = "IDLE"
            self.aborted = []

        def status(self):
            return {"state": self.state}

        def start(self):
            self.state = "STARTING"
            return {"mission_state": "STARTING"}

        def abort(self, reason):
            self.aborted.append(reason)
            self.state = "STOPPED"

    def setUp(self):
        super().setUp()
        self.runner = self.manager.mission = self.Runner()

    def command(self, name):
        return robot_command(self.uart, name, self.runner, self.manager)

    def test_mission_is_refused_during_a_run_and_a_run_during_a_mission(self):
        self.manager.start("forward", 0.5)
        self.assertEqual(self.command("START"), "drive_busy")
        self.assertEqual(self.finish()["outcome"], "complete")
        self.stm32.received.clear()
        self.assertEqual(self.command("START"), {"mission_state": "STARTING"})
        with self.assertRaisesRegex(RuntimeError, "mission_running"):
            self.manager.start("forward", 0.5)
        self.assertEqual(self.stm32.received, [])

    def test_either_stop_ends_mission_and_run(self):
        self.runner.start()
        self.manager.stop()
        self.assertEqual(self.runner.aborted, ["operator_stop"])
        self.assertTrue(self.finish()["stop_confirmed"])
        self.manager.start("forward", 5)
        self.wait_moving()
        self.command("STOP")
        self.assertFalse(self.finish()["outcome"] == "complete")
        self.assertEqual(len(self.runner.aborted), 2)
        self.assertEqual(self.stm32.received[-1][0], Command.STOP)


class ServiceRouteTest(DriveCase):
    def setUp(self):
        super().setUp()
        self.server = PiHttpServer(("127.0.0.1", 0), "secret", drive=self.manager)
        thread = threading.Thread(target=self.server.serve_forever,
                                  kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close(),
                                 thread.join(timeout=2)))
        self.address = self.server.server_address
        self.client = drive_cli.ServiceDrive(self.address, "secret")

    def cli(self, action, duration, interrupted):
        with contextlib.redirect_stdout(io.StringIO()):
            return drive_cli.follow(self.client, action, duration, interrupted)

    def test_cli_runs_and_interrupts_through_the_service(self):
        self.assertTrue(self.client.running())
        self.assertEqual(self.cli("forward", 0.5, threading.Event())["outcome"], "complete")
        interrupted = threading.Event()
        threading.Timer(0.5, interrupted.set).start()
        started = time.monotonic()
        result = self.cli("forward", 8, interrupted)
        self.assertLess(time.monotonic() - started, 4)
        self.assertEqual((result["error"], result["stop_confirmed"]), ("interrupted", True))
        self.assertEqual(self.cli("stop", 0, threading.Event())["outcome"], "complete")

    def test_refused_request_does_not_stop_another_run(self):
        self.manager.start("forward", 1.5)
        self.wait_moving()
        with self.assertRaisesRegex(drive_cli.ServiceError, "drive_busy"):
            self.cli("reverse", 1, threading.Event())
        self.assertEqual(self.finish()["outcome"], "complete")

    def test_bad_bodies_and_remote_clients(self):
        def post(body):
            connection = http.client.HTTPConnection(*self.address, timeout=2)
            try:
                connection.request("POST", "/v1/drive", body,
                                   {"Authorization": "Bearer secret"})
                return connection.getresponse().status
            finally:
                connection.close()
        for body in (b"[]", b"{}", b"x", b'{"action": 1}', b'{"action": "forward"}',
                     b'{"action": "forward", "duration_s": NaN}',
                     b'{"action": "forward", "duration_s": 60}'):
            self.assertEqual(post(body), 400, body)
        with patch("robot_pi.api.http_server.LOOPBACK", frozenset()):
            self.assertEqual(post(json.dumps({"action": "forward", "duration_s": 1})), 403)
        self.assertEqual(self.stm32.received, [])


class HeartbeatTest(DriveCase):
    def test_steady_speed_commands_do_not_starve_the_heartbeat(self):
        """The path follower sends 0x70 at 10 Hz; its link check needs fresh heartbeat ACKs."""
        oldest = 0
        end = time.monotonic() + 1.5
        while time.monotonic() < end:
            self.uart.alive()
            self.uart.send(Command.SET_REAR_SPEED_PERCENT, 0x1919)
            time.sleep(0.05)
            if time.monotonic() > end - 1.0:
                age = self.uart.heartbeat_ack_age_ms()
                self.assertIsNotNone(age)
                oldest = max(oldest, age)
        self.assertLess(oldest, MOTOR_LINK_MAX_ACK_AGE_MS)


class ContractTest(unittest.TestCase):
    def test_telemetry_pairs_pwm_with_speed_and_accepts_old_firmware(self):
        telemetry = TelemetryAssembler()
        for status, data in ((Status.TELEMETRY_LEFT_PWM, 0xA6A6), (Status.TELEMETRY_RIGHT_PWM, 0x5A54),
                             (Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, 65536 - 972),
                             (Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 1165)):
            telemetry.accept(StatusMsg(status, data, 1))
        sample = telemetry.read_with_pwm()
        self.assertEqual(sample["applied_pwm"], {"FL": -90, "FR": 84, "RL": -90, "RR": 90})
        self.assertEqual((sample["wheel_speed_mps"]["RL"], sample["wheel_speed_mps"]["RR"]),
                         (-0.972, 1.165))
        self.assertNotIn("applied_pwm", telemetry.read())   # HTTP telemetry is unchanged
        telemetry.accept(StatusMsg(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, 0, 2))
        telemetry.accept(StatusMsg(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 0, 2))
        self.assertIsNone(telemetry.read_with_pwm()["applied_pwm"])

    def test_turns_scale_the_inner_side(self):
        duty = dict.fromkeys(WHEELS, 84)
        self.assertEqual(signed_targets(Command.TURN_LEFT, duty),
                         {"FL": 67, "FR": 84, "RL": 67, "RR": 84})

    @unittest.skipUnless(FIRMWARE.is_dir(), "firmware source not on this machine")
    def test_values_match_the_firmware_source(self):
        def source(name):
            return (FIRMWARE / name).read_text(encoding="utf-8")
        header = source("Inc/uart_protocol.h")
        self.assertRegex(header, r"CMD_SET_WHEEL_DUTY\s*=\s*0x74")
        self.assertRegex(header, r"CMD_SET_SPEED_KP\s*=\s*0x73")
        status = source("Inc/status.h")
        for item in (Status.TELEMETRY_LEFT_PWM, Status.TELEMETRY_RIGHT_PWM):
            self.assertRegex(status, rf"{item.name}\s*=\s*0x{item:02X}")
        app = source("Src/app_main.c")
        for wheel in ("LEFT", "RIGHT"):
            self.assertIn(f"encoder_set_counts_per_wheel_rev(MOTOR_REAR_{wheel}, 2142.0F)", app)
        self.assertIn("encoder_set_wheel_diameter_m(0.065F)", app)
        scale = re.search(r"TURN_INNER_SCALE\s+([\d.]+)F", source("Src/motor_console.c"))
        self.assertEqual(float(scale[1]), TURN_INNER_SCALE)


if __name__ == "__main__":
    unittest.main()
