"""Loopback HTTP checks for the test-only motor web and its fake UART."""

import http.client
import json
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch

from RaspberryPi.Workspace.test.motor_bench import Bench, BenchFakeSerial
from RaspberryPi.Workspace.test.motor_web import COMMANDS, Handler
from http.server import ThreadingHTTPServer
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
        self.bench = Bench(self.uart, real_uart=False)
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
        self.assertIn(b'id="hold"', page)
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
