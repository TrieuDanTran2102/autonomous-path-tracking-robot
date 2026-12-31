"""Loopback HTTP checks for the test-only motor web and its fake UART."""

import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from RaspberryPi.Workspace.test.motor_bench import Bench, BenchFakeSerial
from RaspberryPi.Workspace.test.motor_web import COMMANDS, Handler
from http.server import ThreadingHTTPServer
from robot_pi.drive.drive_config import DriveConfig
from robot_pi.uart.uart_protocol import Command, MOTOR_COMMANDS, UartProtocol


class RecordingSerial(BenchFakeSerial):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.frames = []
        self.ack_heartbeat = True
        self.reject_enable = False

    def write(self, frame):
        self.frames.append(bytes(frame))
        return super().write(frame)

    def responses(self, message):
        if message.id == Command.HEARTBEAT and not self.ack_heartbeat:
            return
        if message.id == Command.ENABLE_REAR_SPEED and self.reject_enable:
            from robot_pi.uart.uart_protocol import Status, encode
            yield encode(Status.ACK_UART, message.data, message.seq)
            yield encode(Status.ERR_MOTOR_SPEED_NOT_READY, message.data, message.seq)
            return
        yield from super().responses(message)


class MotorWebTest(unittest.TestCase):
    def setUp(self):
        self.serial = RecordingSerial("fake", 115200, timeout=0.02, write_timeout=0.1)
        self.uart = UartProtocol("fake", serial_factory=lambda *args, **kwargs: self.serial)
        self.uart.__enter__()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.bench = Bench(self.uart, real_uart=False, log_dir=self.folder / "runs",
                           config=DriveConfig(self.folder / "drive.json"))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.bench = self.bench
        self.server.page = Path(__file__).with_name("motor_web.html").read_text(encoding="utf-8")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()
        self.bench.finish()
        self.uart.__exit__(None, None, None)

    def request(self, method, path, payload=None, *, token=True):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        try:
            headers = {}
            body = None
            if method == "POST":
                headers["X-Bench-Token"] = self.bench.token if token else "wrong"
                headers["Content-Type"] = "application/json"
                body = json.dumps(payload if payload is not None else {}).encode()
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read()
            return response.status, json.loads(raw) if raw and path != "/" else raw
        finally:
            connection.close()

    def wait_for(self, predicate, timeout=2.5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = self.bench.snapshot()
            if predicate(state):
                return state
            time.sleep(0.01)
        self.fail(f"timed out waiting for bench state: {self.bench.snapshot()}")

    def commands(self):
        return [frame[1] for frame in self.serial.frames if frame[1] != Command.HEARTBEAT]

    def test_buttons_contract_and_input_validation(self):
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b'id="wheels"', page)
        self.assertIn(b'id="drive-hold"', page)
        self.assertNotIn(b'id="hold"', page)
        self.assertIn(b'id="rl"', page)
        self.assertIn(b'id="rr"', page)
        self.assertEqual(set(COMMANDS.values()), MOTOR_COMMANDS)
        status, state = self.request("GET", "/state")
        self.assertEqual(status, 200)
        self.assertEqual(sum(map(len, state["command_groups"].values())), len(MOTOR_COMMANDS))
        self.assertEqual(self.request("POST", "/run", {"command": "FORWARD", "hold": 1}, token=False)[0], 403)
        for payload in ({"command": "FORWARD", "hold": 0.9},
                        {"command": "FORWARD", "hold": 5.1},
                        {"command": "FORWARD", "hold": True},
                        {"command": "UNKNOWN", "hold": 1}):
            self.assertEqual(self.request("POST", "/run", payload)[0], 400)
        for left, right in ((101, 0), (-101, 0), (0.5, 0), (True, 0)):
            self.assertEqual(self.request("POST", "/rear-speed", {"left": left, "right": right})[0], 400)
        self.assertEqual(self.request("POST", "/rear-control", {"enabled": True, "hold": 1})[0], 409)
        self.assertEqual(self.commands(), [])

    def test_rear_speed_target_enable_update_and_auto_stop(self):
        self.assertEqual(self.request("POST", "/rear-speed", {"left": -30, "right": 40})[0], 202)
        target = self.wait_for(lambda state: state["phase"] == "target_set" and not state["busy"])
        self.assertEqual(target["target"], {"RL": -30, "RR": 40})
        self.assertEqual(self.commands(), [Command.STOP, Command.SYNC, Command.START,
                                           Command.SET_REAR_SPEED_PERCENT])
        self.assertEqual(self.request("POST", "/rear-control", {"enabled": True, "hold": 1})[0], 202)
        active = self.wait_for(lambda state: state["phase"] == "active" and not state["busy"])
        first_deadline = active["remaining_ms"]
        time.sleep(0.15)
        self.assertEqual(self.request("POST", "/rear-speed", {"left": 0, "right": -20})[0], 202)
        updated = self.wait_for(lambda state: state["phase"] == "active" and not state["busy"]
                                and state["target"] == {"RL": 0, "RR": -20})
        self.assertLess(updated["remaining_ms"], first_deadline)
        stopped = self.wait_for(lambda state: state["phase"] == "idle" and not state["busy"]
                                and state["result"] and state["result"]["command"] == "AUTO_STOP")
        self.assertTrue(stopped["result"]["confirmed"])
        commands = self.commands()
        # The bench repeats the active target every 0.2 s for the firmware's 500 ms
        # target watchdog; collapse those repeats before checking the sequence.
        collapsed = [c for i, c in enumerate(commands)
                     if not (c == Command.SET_REAR_SPEED_PERCENT
                             and commands[i - 1] == Command.SET_REAR_SPEED_PERCENT)]
        self.assertEqual(collapsed, [Command.STOP, Command.SYNC, Command.START,
                                     Command.SET_REAR_SPEED_PERCENT, Command.ENABLE_REAR_SPEED,
                                     Command.SET_REAR_SPEED_PERCENT, Command.STOP])
        self.assertGreaterEqual(commands.count(Command.SET_REAR_SPEED_PERCENT), 5,
                                "an active 1 s hold must refresh the target")

    def test_zero_target_and_disable_stop(self):
        self.assertEqual(self.request("POST", "/rear-speed", {"left": 0, "right": 0})[0], 202)
        self.wait_for(lambda state: state["phase"] == "target_set" and not state["busy"])
        self.assertEqual(self.request("POST", "/rear-control", {"enabled": True, "hold": 1})[0], 409)
        self.assertEqual(self.request("POST", "/rear-speed", {"left": 50, "right": 0})[0], 202)
        self.wait_for(lambda state: state["target"] == {"RL": 50, "RR": 0} and not state["busy"])
        self.assertEqual(self.request("POST", "/rear-control", {"enabled": True, "hold": 2})[0], 202)
        self.wait_for(lambda state: state["phase"] == "active" and not state["busy"])
        self.assertEqual(self.request("POST", "/rear-control", {"enabled": False})[0], 202)
        stopped = self.wait_for(lambda state: state["phase"] == "idle" and not state["busy"])
        self.assertTrue(stopped["result"]["confirmed"])
        self.assertEqual(self.commands()[-2:], [Command.DISABLE_REAR_SPEED, Command.STOP])

    def test_manual_stop_during_motor_hold_and_heartbeat_loss(self):
        self.assertEqual(self.request("POST", "/run", {"command": "START_FRONT_LEFT", "hold": 2})[0], 202)
        self.wait_for(lambda state: Command.START_FRONT_LEFT in self.commands())
        self.assertEqual(self.request("POST", "/stop")[0], 202)
        stopped = self.wait_for(lambda state: not state["busy"] and state["result"] is not None)
        self.assertFalse(stopped["result"]["confirmed"])
        self.assertEqual(self.commands(), [Command.STOP, Command.SYNC, Command.START,
                                           *[Command.SET_WHEEL_DUTY] * 4,
                                           Command.START_FRONT_LEFT, Command.STOP])

        self.assertEqual(self.request("POST", "/rear-speed", {"left": 20, "right": 20})[0], 202)
        self.wait_for(lambda state: state["phase"] == "target_set" and not state["busy"])
        self.assertEqual(self.request("POST", "/rear-control", {"enabled": True, "hold": 2})[0], 202)
        self.wait_for(lambda state: state["phase"] == "active" and not state["busy"])
        self.serial.ack_heartbeat = False
        stopped = self.wait_for(lambda state: state["phase"] == "idle" and not state["busy"]
                                and state["result"] and state["result"]["command"] == "AUTO_STOP",
                                timeout=1.5)
        self.assertEqual(stopped["result"]["reason"], "heartbeat_lost")
        self.assertEqual(self.commands()[-1], Command.STOP)

    def test_target_expiry_and_firmware_rejection(self):
        with patch("RaspberryPi.Workspace.test.motor_bench.TARGET_WAIT_S", 0.15):
            self.assertEqual(self.request("POST", "/rear-speed", {"left": 10, "right": 20})[0], 202)
            self.wait_for(lambda state: state["phase"] == "target_set" and not state["busy"])
            expired = self.wait_for(lambda state: state["phase"] == "idle" and state["result"]
                                    and state["result"]["command"] == "AUTO_STOP")
        self.assertEqual(expired["result"]["reason"], "deadline_expired")
        self.assertEqual(self.request("POST", "/rear-control", {"enabled": True, "hold": 1})[0], 409)
        self.serial.reject_enable = True
        self.assertEqual(self.request("POST", "/rear-speed", {"left": 10, "right": 20})[0], 202)
        self.wait_for(lambda state: state["phase"] == "target_set" and not state["busy"])
        self.assertEqual(self.request("POST", "/rear-control", {"enabled": True, "hold": 1})[0], 202)
        failed = self.wait_for(lambda state: state["phase"] == "idle" and not state["busy"])
        self.assertFalse(failed["result"]["confirmed"])
        self.assertEqual(self.commands()[-2:], [Command.ENABLE_REAR_SPEED, Command.STOP])

    def collapsed(self):
        commands = self.commands()
        return [c for i, c in enumerate(commands)
                if not (c == Command.SET_REAR_SPEED_PERCENT
                        and commands[i - 1] == Command.SET_REAR_SPEED_PERCENT)]

    def test_drive_pad_validation(self):
        _, page = self.request("GET", "/")
        self.assertIn(b'data-direction="forward"', page)
        self.assertIn(b'id="drive-hold"', page)
        for payload in ({"direction": "sideways", "percent": 20, "hold": 3},
                        {"direction": "forward", "percent": 0, "hold": 3},
                        {"direction": "forward", "percent": 101, "hold": 3},
                        {"direction": "forward", "percent": 20.5, "hold": 3},
                        {"direction": "forward", "percent": 20, "hold": 0.4},
                        {"direction": "forward", "percent": 20, "hold": 30.5},
                        {"direction": "forward", "percent": 20, "hold": True},
                        {"direction": "forward", "percent": 20}):
            with self.subTest(payload=payload):
                self.assertEqual(self.request("POST", "/drive", payload)[0], 400)
        self.assertEqual(self.commands(), [])

    # Heartbeat loss has its own test; a loaded test machine can delay the simulated
    # heartbeat ACK past 300 ms, so the drive tests use a looser threshold.
    @patch("RaspberryPi.Workspace.test.motor_bench.HEARTBEAT_FRESH_MS", 2000)
    def test_drive_one_click_then_change_direction_then_auto_stop(self):
        self.assertEqual(self.request("POST", "/drive",
                                      {"direction": "forward", "percent": 20, "hold": 1})[0], 202)
        active = self.wait_for(lambda state: state["phase"] == "active" and not state["busy"])
        self.assertEqual(active["target"], {"RL": 20, "RR": 20})
        self.assertEqual(self.collapsed(), [Command.STOP, Command.SYNC, Command.START,
                                            Command.SET_REAR_SPEED_PERCENT,
                                            Command.ENABLE_REAR_SPEED])
        time.sleep(0.3)
        self.assertEqual(self.request("POST", "/drive",
                                      {"direction": "rotate_left", "percent": 25, "hold": 1})[0], 202)
        turned = self.wait_for(lambda state: state["target"] == {"RL": -25, "RR": 25}
                               and not state["busy"])
        self.assertEqual(turned["phase"], "active")
        self.assertGreater(turned["remaining_ms"], 800, "a new direction restarts the hold")
        self.assertEqual(self.serial.target, (-25, 25))
        stopped = self.wait_for(lambda state: state["phase"] == "idle" and not state["busy"]
                                and state["result"] and state["result"]["command"] == "AUTO_STOP")
        self.assertEqual(stopped["result"]["reason"], "deadline_expired")
        # Changing direction sends only a new target: no second STOP/SYNC/START or enable.
        self.assertEqual(self.collapsed(), [Command.STOP, Command.SYNC, Command.START,
                                            Command.SET_REAR_SPEED_PERCENT,
                                            Command.ENABLE_REAR_SPEED,
                                            Command.SET_REAR_SPEED_PERCENT, Command.STOP])
        self.assertGreaterEqual(self.commands().count(Command.SET_REAR_SPEED_PERCENT), 6,
                                "an active drive must keep refreshing the target")

    @patch("RaspberryPi.Workspace.test.motor_bench.HEARTBEAT_FRESH_MS", 2000)
    def test_every_drive_from_idle_sends_its_own_stop(self):
        for run in (1, 2):
            sent = self.commands().count(Command.STOP)
            self.assertEqual(self.request("POST", "/drive",
                                          {"direction": "forward", "percent": 20, "hold": 0.5})[0], 202)
            self.wait_for(lambda state: state["phase"] == "active")
            self.wait_for(lambda state: state["phase"] == "idle" and not state["busy"])
            self.assertEqual(self.commands()[-1], Command.STOP, f"run {run}")
            self.assertEqual(self.commands().count(Command.STOP), sent + 2)

    @patch("RaspberryPi.Workspace.test.motor_bench.HEARTBEAT_FRESH_MS", 2000)
    def test_drive_directions_and_stop_button(self):
        for direction, expected in (("reverse", (-30, -30)), ("rotate_right", (30, -30))):
            with self.subTest(direction=direction):
                self.assertEqual(self.request("POST", "/drive",
                                              {"direction": direction, "percent": 30,
                                               "hold": 5})[0], 202)
                self.wait_for(lambda state: state["phase"] == "active" and not state["busy"])
                self.assertEqual(self.serial.target, expected)
                self.assertEqual(self.request("POST", "/stop")[0], 202)
                stopped = self.wait_for(lambda state: state["phase"] == "idle" and not state["busy"])
                self.assertTrue(stopped["result"]["confirmed"])
                self.assertEqual(self.commands()[-1], Command.STOP)

    def kp_frames(self):
        return [int.from_bytes(frame[3:5], "little") for frame in self.serial.frames
                if frame[1] == Command.SET_SPEED_KP]

    def test_kp_validation(self):
        _, page = self.request("GET", "/")
        self.assertIn(b'id="kp"', page)
        self.assertIn(b'id="send-kp"', page)
        for kp in (0, 0.00004, 0.0501, -0.01, True, "0.02", None):
            with self.subTest(kp=kp):
                self.assertEqual(self.request("POST", "/kp", {"kp": kp})[0], 400)
        for raw in (b'{"kp": NaN}', b'{"kp": Infinity}'):
            with self.subTest(raw=raw):
                self.assertEqual(self.raw_post("/kp", raw)[0], 400)
        self.assertEqual(self.request("POST", "/kp", {})[0], 400)
        self.assertEqual(self.commands(), [])
        self.assertIsNone(self.bench.snapshot()["kp"])

    def raw_post(self, path, body):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        try:
            connection.request("POST", path, body=body, headers={
                "Host": f"127.0.0.1:{self.server.server_port}",
                "X-Bench-Token": self.bench.token, "Content-Type": "application/json"})
            reply = connection.getresponse()
            return reply.status, reply.read()
        finally:
            connection.close()

    def test_kp_from_idle_prepares_and_does_not_move(self):
        self.assertEqual(self.request("POST", "/kp", {"kp": 0.02})[0], 202)
        done = self.wait_for(lambda state: not state["busy"] and state["result"] is not None)
        self.assertTrue(done["result"]["confirmed"])
        self.assertEqual(done["result"]["command"], "SET_SPEED_KP")
        self.assertEqual(done["kp"], 0.02)
        self.assertEqual(done["phase"], "idle")
        self.assertEqual(self.commands(), [Command.STOP, Command.SYNC, Command.START,
                                           Command.SET_SPEED_KP])
        self.assertEqual(self.kp_frames(), [200])

    @patch("RaspberryPi.Workspace.test.motor_bench.HEARTBEAT_FRESH_MS", 2000)
    def test_kp_while_driving_keeps_the_drive_running(self):
        self.assertEqual(self.request("POST", "/drive",
                                      {"direction": "rotate_left", "percent": 40, "hold": 2})[0], 202)
        self.wait_for(lambda state: state["phase"] == "active" and not state["busy"])
        self.assertEqual(self.request("POST", "/kp", {"kp": 0.035})[0], 202)
        tuned = self.wait_for(lambda state: state["kp"] == 0.035 and not state["busy"])
        self.assertEqual(tuned["phase"], "active", "Kp must not stop the drive")
        self.assertEqual(tuned["target"], {"RL": -40, "RR": 40})
        self.assertEqual(self.kp_frames(), [350])
        before = self.commands().count(Command.SET_REAR_SPEED_PERCENT)
        time.sleep(0.5)
        self.assertGreater(self.commands().count(Command.SET_REAR_SPEED_PERCENT), before,
                           "the target refresh keeps running after a Kp change")
        commands = self.commands()
        self.assertEqual(commands[:3], [Command.STOP, Command.SYNC, Command.START])
        self.assertNotIn(Command.STOP, commands[3:], "no STOP between the drive and the Kp change")
        self.assertEqual(self.request("POST", "/stop")[0], 202)
        self.wait_for(lambda state: state["phase"] == "idle" and not state["busy"])

    def test_saved_duty_is_sent_before_the_next_run(self):
        duty = {"FL": 96, "FR": 100, "RL": 96, "RR": 100}   # largest body the page can send
        self.assertEqual(self.request("POST", "/duty", {"movement": "rotate-right", "duty": duty})[0], 200)
        self.assertEqual(self.request("POST", "/duty", {"movement": "forward", "duty": {"FL": 80}})[0], 200)
        for payload in ({"movement": "forward", "duty": {"FL": 101}},
                        {"movement": "forward", "duty": {"FL": 0.9}},
                        {"movement": "forward", "duty": {"XX": 50}},
                        {"movement": "sideways", "duty": {"FL": 50}},
                        {"movement": "forward", "duty": {}}):
            self.assertEqual(self.request("POST", "/duty", payload)[0], 400)
        self.assertEqual(self.request("POST", "/duty", {"movement": "forward", "duty": duty},
                                      token=False)[0], 403)
        pwm = self.request("GET", "/state")[1]["drive_pwm"]
        self.assertEqual(pwm["rotate-right"], duty)
        self.assertEqual(pwm["forward"], {"FL": 80, "FR": 90, "RL": 90, "RR": 90})
        self.assertEqual(self.commands(), [])   # saving never touches the motors

        self.assertEqual(self.request("POST", "/run", {"command": "ROTATE_RIGHT", "hold": 1})[0], 202)
        done = self.wait_for(lambda state: not state["busy"] and state["result"] is not None)
        self.assertTrue(done["result"]["confirmed"])
        sent = [int.from_bytes(f[3:5], "little") for f in self.serial.frames
                if f[1] == Command.SET_WHEEL_DUTY]
        self.assertEqual(sent, [0x100 | 96, 0x200 | 100, 0x300 | 96, 0x400 | 100])
        text = Path(done["csv"]).read_text(encoding="utf-8")
        self.assertIn("ROTATE_RIGHT", text)
        self.assertIn("summary", text)

    def test_halt_button_and_shutdown_active_session(self):
        self.assertEqual(self.request("POST", "/run", {"command": "BRAKE"})[0], 202)
        self.wait_for(lambda state: not state["busy"] and state["result"] is not None)
        self.assertEqual(self.commands(), [Command.STOP, Command.SYNC, Command.START,
                                           Command.BRAKE, Command.STOP])
        self.assertEqual(self.request("POST", "/rear-speed", {"left": 30, "right": -30})[0], 202)
        self.wait_for(lambda state: state["phase"] == "target_set" and not state["busy"])
        self.assertEqual(self.request("POST", "/rear-control", {"enabled": True, "hold": 2})[0], 202)
        self.wait_for(lambda state: state["phase"] == "active" and not state["busy"])
        self.bench.finish()
        self.assertEqual(self.commands()[-1], Command.STOP)
        self.assertEqual(self.bench.snapshot()["phase"], "idle")


if __name__ == "__main__":
    unittest.main()
