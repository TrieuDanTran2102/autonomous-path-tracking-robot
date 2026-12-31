"""One-shot sequence tests using tagged replies through the UART parser."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from RaspberryPi.Workspace.test.motor_sequence_test import FakeSerial, SimulatedUart, run_sequence, wait_command
from robot_pi.uart.uart_protocol import Command, PacketParser, Status, StatusMsg, UartProtocol, encode, pack_rear_speed_percent, pack_speed_kp


class RearTelemetryTest(unittest.TestCase):
    def test_two_wire_frames_with_same_sample_sequence(self):
        uart = UartProtocol(serial_factory=FakeSerial)
        parser = PacketParser()
        try:
            left = encode(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, (-1234) & 0xFFFF, 255)
            right = encode(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 1234, 255)
            for message in parser.feed(left[:3]):
                uart._record_rear_speed(message)
            self.assertIsNone(uart.read_motor_telemetry())
            for message in parser.feed(left[3:] + right):
                uart._record_rear_speed(message)
            self.assertEqual(uart.read_motor_telemetry()["wheel_speed_mps"]["RL"], -1.234)
            self.assertEqual(uart.read_motor_telemetry()["wheel_speed_mps"]["RR"], 1.234)
            for message in parser.feed(encode(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, 10, 1) +
                                       encode(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 20, 1)):
                uart._record_rear_speed(message)
            self.assertEqual(uart.read_motor_telemetry()["sample_id"], 2)
        finally:
            uart._ser.close()

    def test_pairing_signed_speed_and_freshness(self):
        uart = UartProtocol(serial_factory=FakeSerial)
        try:
            with patch("robot_pi.uart.uart_protocol.time.monotonic", return_value=10.0):
                uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, 0xFB2E, 7))
                self.assertIsNone(uart.read_motor_telemetry())
                uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 1234, 8))
                self.assertIsNone(uart.read_motor_telemetry())
                uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, 0xFB2E, 8))
                sample = uart.read_motor_telemetry()
                self.assertEqual(sample["wheel_speed_mps"],
                                 {"FL": None, "FR": None, "RL": -1.234, "RR": 1.234})
                self.assertEqual(sample["sample_id"], 1)
                uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 999, 8))
                self.assertEqual(uart.read_motor_telemetry()["sample_id"], 1)
            with patch("robot_pi.uart.uart_protocol.time.monotonic", return_value=11.1):
                self.assertIsNone(uart.read_motor_telemetry())
                uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, 200, 9))
            with patch("robot_pi.uart.uart_protocol.time.monotonic", return_value=11.3):
                uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 300, 9))
                self.assertIsNone(uart.read_motor_telemetry())
            with patch("robot_pi.uart.uart_protocol.time.monotonic", return_value=11.4):
                uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, 400, 10))
                uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 500, 10))
                self.assertEqual(uart.read_motor_telemetry()["sample_id"], 2)
                uart.clear_motor_telemetry()
                self.assertIsNone(uart.read_motor_telemetry())
        finally:
            uart._ser.close()


    def test_payload_is_signed_int16_mm_per_second(self):
        uart = UartProtocol(serial_factory=FakeSerial)
        try:
            uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, 0x8000, 3))
            uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 0x7FFF, 3))
            wheels = uart.read_motor_telemetry()["wheel_speed_mps"]
            self.assertEqual((wheels["RL"], wheels["RR"]), (-32.768, 32.767))
            uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, 0, 4))
            uart._record_rear_speed(StatusMsg(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, 0xFFFF, 4))
            wheels = uart.read_motor_telemetry()["wheel_speed_mps"]
            self.assertEqual((wheels["RL"], wheels["RR"]), (0.0, -0.001))
        finally:
            uart._ser.close()


class RearSpeedPercentTest(unittest.TestCase):
    def test_pack_and_tracked_command_replies(self):
        class SpeedSerial(FakeSerial):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.commands = []

            def responses(self, message):
                if message.id != Command.HEARTBEAT:
                    self.commands.append(message)
                if message.id in (Command.SET_REAR_SPEED_PERCENT,
                                  Command.ENABLE_REAR_SPEED, Command.DISABLE_REAR_SPEED):
                    yield encode(Status.ACK_UART, message.data, message.seq)
                    yield encode(Status.ACK_MOTOR, message.data, message.seq)
                else:
                    yield from super().responses(message)

        self.assertEqual(pack_rear_speed_percent(-30, 100), 0x64E2)
        for invalid in ((-101, 0), (0, 101), (1.0, 0), (True, 0)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                pack_rear_speed_percent(*invalid)
        self.assertEqual(Command.SET_SPEED_KP, 0x73)
        self.assertEqual(pack_speed_kp(200), 200)
        for invalid in (0, 501, -1, 2.0, True):
            with self.subTest(kp=invalid), self.assertRaises(ValueError):
                pack_speed_kp(invalid)

        with SimulatedUart(SpeedSerial) as uart:
            result = wait_command(uart, uart.request_rear_speed_percent(-30, 100))
            self.assertEqual(result["state"], "executed")
            self.assertTrue(result["frame_ack"])
            self.assertEqual(wait_command(uart, uart.request_rear_speed_control(True))["state"], "executed")
            result = wait_command(uart, uart.request_rear_speed_percent(0, 0))
            self.assertEqual(result["state"], "executed")
            self.assertTrue(result["frame_ack"])
            self.assertEqual(wait_command(uart, uart.request_rear_speed_control(False))["state"], "executed")
            self.assertEqual(wait_command(uart, uart.request_stop())["state"], "executed")
            with self.assertRaisesRegex(RuntimeError, "confirmed_stop_and_sync_required"):
                uart.request_rear_speed_percent(10, 10)
            with self.assertRaisesRegex(RuntimeError, "confirmed_stop_and_sync_required"):
                uart.request_rear_speed_control(True)
        self.assertEqual([msg.id for msg in uart._ser.commands], [
            Command.SET_REAR_SPEED_PERCENT, Command.ENABLE_REAR_SPEED,
            Command.SET_REAR_SPEED_PERCENT, Command.DISABLE_REAR_SPEED, Command.STOP,
        ])
        self.assertEqual([uart._ser.commands[0].data, uart._ser.commands[2].data], [0x64E2, 0])

    def test_wrong_payload_reply_cannot_confirm_speed(self):
        class WrongPayloadSerial(FakeSerial):
            def responses(self, message):
                if message.id == Command.SET_REAR_SPEED_PERCENT:
                    wrong = message.data ^ 1
                    yield encode(Status.ACK_UART, wrong, message.seq)
                    yield encode(Status.ACK_MOTOR, wrong, message.seq)
                else:
                    yield from super().responses(message)

        with SimulatedUart(WrongPayloadSerial) as uart:
            result = wait_command(uart, uart.request_rear_speed_percent(20, -20))
        self.assertEqual(result["state"], "unconfirmed")
        self.assertFalse(result["frame_ack"])
        self.assertEqual(result["error"], "ack_timeout")

    def test_firmware_rejection_is_reported(self):
        class RejectedSerial(FakeSerial):
            def responses(self, message):
                if message.id == Command.ENABLE_REAR_SPEED:
                    yield encode(Status.ACK_UART, message.data, message.seq)
                    yield encode(Status.ERR_MOTOR_SPEED_NOT_READY, message.data, message.seq)
                else:
                    yield from super().responses(message)

        with SimulatedUart(RejectedSerial) as uart:
            result = wait_command(uart, uart.request_rear_speed_control(True))
        self.assertEqual(result["state"], "failed")
        self.assertTrue(result["frame_ack"])
        self.assertEqual(result["error"], "ERR_MOTOR_SPEED_NOT_READY")


class SequenceTest(unittest.TestCase):
    def test_prepare_requires_confirmation_before_motion(self):
        for reject_sync in (False, True):
            frames = []

            class PreparationSerial(FakeSerial):
                def responses(self, message):
                    if message.id != Command.HEARTBEAT:
                        frames.append(message.id)
                    if reject_sync and message.id == Command.SYNC:
                        yield encode(Status.ERR_UART_SYNC_REQUIRED, message.data, message.seq)
                    else:
                        yield from super().responses(message)

            with self.assertLogs(level="INFO"), UartProtocol(serial_factory=PreparationSerial) as uart:
                completed = run_sequence(
                    uart, Command.START_FRONT_LEFT, 0.02, threading.Event(), prepare=True
                )
            self.assertEqual(completed, not reject_sync)
            expected = [Command.STOP, Command.SYNC]
            if not reject_sync:
                expected += [Command.START, Command.START_FRONT_LEFT, Command.STOP]
            self.assertEqual(frames, expected)

    def exercise(self, scenario, *, hold=0.05):
        frames = []
        cancelled = threading.Event()
        timers = []

        class ScriptedSerial(FakeSerial):
            def responses(self, message):
                if message.id == Command.HEARTBEAT:
                    if scenario != "heartbeat_lost" or not frames:
                        yield from super().responses(message)
                    return
                frames.append(message.id)
                if scenario == "cancel_in_hold" and message.id == Command.START_FRONT_LEFT:
                    timer = threading.Timer(0.08, cancelled.set)
                    timers.append(timer)
                    timer.start()
                if scenario == "cancel_in_stop" and message.id == Command.STOP:
                    cancelled.set()
                yield encode(Status.ACK_UART, message.data, message.seq)
                if message.id == Command.STOP:
                    if scenario != "stop_timeout":
                        yield encode(Status.ACK_MOTOR, message.data, message.seq)
                elif scenario == "frame_ack_only":
                    return
                elif scenario == "wrong_sequence":
                    yield encode(Status.ACK_MOTOR, message.data, message.seq % 255 + 1)
                elif scenario == "rejected":
                    yield encode(Status.ERR_UART_SYNC_REQUIRED, message.data, message.seq)
                else:
                    yield encode(Status.ACK_MOTOR, message.data, message.seq)

        uart = (UartProtocol(serial_factory=ScriptedSerial) if scenario == "readiness_unverified"
                else SimulatedUart(ScriptedSerial))
        try:
            with self.assertLogs(level="INFO") as log, uart:
                completed = run_sequence(uart, Command.START_FRONT_LEFT, hold, cancelled)
        finally:
            for timer in timers:
                timer.cancel()
                timer.join()
        expected = [] if scenario == "readiness_unverified" else [Command.START_FRONT_LEFT, Command.STOP]
        self.assertEqual(frames, expected)
        self.assertFalse(uart._ser.is_open)
        return completed, "\n".join(log.output)

    def test_failure_and_cleanup_paths(self):
        for scenario, hold, expected in (
            ("frame_ack_only", 0.05, "ack_timeout"),
            ("wrong_sequence", 0.05, "wrong_sequence"),
            ("rejected", 0.05, "ERR_UART_SYNC_REQUIRED"),
            ("heartbeat_lost", 0.55, "heartbeat lost"),
            ("cancel_in_hold", 0.4, "interrupted"),
            ("cancel_in_stop", 0.05, "interrupted=True"),
            ("stop_timeout", 0.05, "STOP chưa được xác nhận"),
            ("readiness_unverified", 0.05, "motion readiness unverified"),
        ):
            with self.subTest(scenario=scenario):
                completed, log = self.exercise(scenario, hold=hold)
                self.assertFalse(completed)
                self.assertIn(expected, log)
                self.assertIn("Summary outcome=incomplete", log)
                if scenario in ("frame_ack_only", "wrong_sequence", "rejected"):
                    self.assertNotIn("Hold started", log)
                if scenario not in ("stop_timeout", "readiness_unverified"):
                    self.assertIn("Firmware confirmed STOP", log)

    def test_cli_success_logs_terminal_and_file(self):
        workspace = Path(__file__).resolve().parent
        environment = {**os.environ, "PYTHONPATH": str(workspace.parent)}
        with tempfile.TemporaryDirectory() as directory:
            process = subprocess.run(
                [sys.executable, str(workspace / "motor_sequence_test.py"), "--log-dir", directory],
                env=environment, capture_output=True, text=True, encoding="utf-8",
                timeout=5, check=True,
            )
            log, = Path(directory).glob("motor_sequence_*.log")
            contents = log.read_text(encoding="utf-8")
            for phrase in (
                str(log), "simulation", "hold_s=1.000", "Checking heartbeat ACK", "ACK_HEARTBEAT",
                "UART queued command=START_FRONT_LEFT opcode=0x43 seq=1",
                "UART written command=START_FRONT_LEFT opcode=0x43 seq=1",
                "UART matched ACK_UART code=0x10 seq=1", "UART matched ACK_MOTOR code=0x20 seq=1",
                "Hold started duration_s=1.000", "Hold ended", "Tracking STOP command_id=",
                "UART written command=STOP opcode=0x02 seq=2", "UART matched ACK_MOTOR code=0x20 seq=2",
                "Summary outcome=complete",
            ):
                self.assertIn(phrase, contents)
                self.assertIn(phrase, process.stderr)
            self.assertEqual(contents.count("UART written command=START_FRONT_LEFT"), 1)
            self.assertEqual(contents.count("UART written command=STOP"), 1)

    def test_cli_rejects_hold_outside_one_to_five_seconds(self):
        workspace = Path(__file__).resolve().parent
        environment = {**os.environ, "PYTHONPATH": str(workspace.parent)}
        for seconds in ("0.99", "5.01"):
            with self.subTest(seconds=seconds):
                process = subprocess.run(
                    [sys.executable, str(workspace / "motor_sequence_test.py"),
                     "--hold", seconds],
                    env=environment, capture_output=True, text=True, encoding="utf-8", timeout=5,
                )
                self.assertEqual(process.returncode, 2)
                self.assertIn("--hold must be between 1 and 5 seconds", process.stderr)

    def test_cli_sigint_sends_one_stop_and_exits_nonzero(self):
        workspace = Path(__file__).resolve().parent
        environment = {**os.environ, "PYTHONPATH": str(workspace.parent)}
        driver = """
import signal
import sys
import threading
from pathlib import Path
sys.path.insert(0, str(Path.cwd().parent))
import motor_sequence_test as test

class InterruptedSerial(test.FakeSerial):
    def responses(self, message):
        if message.id == test.Command.START_FRONT_LEFT:
            threading.Timer(0.08, signal.raise_signal, (signal.SIGINT,)).start()
        yield from super().responses(message)

class InterruptedUart(test.SimulatedUart):
    def __init__(self):
        super().__init__(InterruptedSerial)

test.SimulatedUart = InterruptedUart
raise SystemExit(test.main())
"""
        with tempfile.TemporaryDirectory() as directory:
            process = subprocess.run(
                [sys.executable, "-X", "utf8", "-c", driver, "--hold", "1",
                 "--log-dir", directory],
                cwd=workspace, env=environment, capture_output=True, text=True,
                encoding="utf-8", timeout=5,
            )
            self.assertEqual(process.returncode, 1, process.stderr)
            log, = Path(directory).glob("motor_sequence_*.log")
            contents = log.read_text(encoding="utf-8")
            self.assertIn("Summary outcome=incomplete", process.stderr)
            self.assertIn("interrupted=True", contents)
            self.assertIn("Firmware confirmed STOP", contents)
            self.assertEqual(contents.count("UART written command=START_FRONT_LEFT"), 1)
            self.assertEqual(contents.count("UART written command=STOP"), 1)


if __name__ == "__main__":
    unittest.main()
