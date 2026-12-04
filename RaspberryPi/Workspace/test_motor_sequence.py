"""One-shot sequence tests using tagged replies through the UART parser."""

from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from motor_sequence_test import FakeSerial, SimulatedUart, run_sequence
from uart_protocol import Command, Status, UartProtocol, encode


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
        with tempfile.TemporaryDirectory() as directory:
            process = subprocess.run(
                [sys.executable, str(workspace / "motor_sequence_test.py"), "--log-dir", directory],
                capture_output=True, text=True, encoding="utf-8", timeout=5, check=True,
            )
            log, = Path(directory).glob("motor_sequence_*.log")
            contents = log.read_text(encoding="utf-8")
            for phrase in (
                str(log), "simulation", "Checking heartbeat ACK", "ACK_HEARTBEAT",
                "UART queued command=START_FRONT_LEFT opcode=0x43 seq=1",
                "UART written command=START_FRONT_LEFT opcode=0x43 seq=1",
                "UART matched ACK_UART code=0x10 seq=1", "UART matched ACK_MOTOR code=0x20 seq=1",
                "Hold started", "Hold ended", "Tracking STOP command_id=",
                "UART written command=STOP opcode=0x02 seq=2", "UART matched ACK_MOTOR code=0x20 seq=2",
                "Summary outcome=complete",
            ):
                self.assertIn(phrase, contents)
                self.assertIn(phrase, process.stderr)
            self.assertEqual(contents.count("UART written command=START_FRONT_LEFT"), 1)
            self.assertEqual(contents.count("UART written command=STOP"), 1)

    def test_cli_sigint_sends_one_stop_and_exits_nonzero(self):
        workspace = Path(__file__).resolve().parent
        driver = """
import signal
import threading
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
                [sys.executable, "-X", "utf8", "-c", driver, "--hold", "0.5",
                 "--log-dir", directory],
                cwd=workspace, capture_output=True, text=True, encoding="utf-8", timeout=5,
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
