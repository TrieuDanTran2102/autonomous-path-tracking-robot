"""Pi lifecycle and shutdown checks with in-memory UART and HTTP fakes."""

import json
import http.client
import queue
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import main as pi_main
import robot_pi.app.pi_service as pi_service
from robot_pi.diagnostics.bench_console import run_bench_console
from robot_pi.app.shutdown import ShutdownReport, shutdown_uart
from robot_pi.api.http_server import PiHttpServer
from robot_pi.uart.uart_protocol import Command, Status, UartProtocol, encode


class FakeSerial:
    is_open = True

    def __init__(self, mode="motor_ack"):
        self.mode = mode
        self.rx = queue.Queue()
        self.frames = []
        self.fail_read = False

    @property
    def in_waiting(self):
        return self.rx.qsize()

    def read(self, size):
        if self.fail_read:
            raise OSError("fake_read_failed")
        try:
            first = self.rx.get(timeout=0.01)
        except queue.Empty:
            return b""
        chunk = bytearray((first,))
        while len(chunk) < size:
            try:
                chunk.append(self.rx.get_nowait())
            except queue.Empty:
                break
        return bytes(chunk)

    def write(self, frame):
        self.frames.append(bytes(frame))
        command = frame[1]
        tag = int.from_bytes(frame[3:5], "little")
        seq = frame[5]
        if command == Command.STOP:
            if self.mode in ("motor_ack", "uart_ack", "wrong_seq"):
                self.rx_frame(Status.ACK_UART, tag, seq)
            if self.mode == "motor_ack":
                self.rx_frame(Status.ACK_MOTOR, tag, seq)
            if self.mode == "wrong_seq":
                self.rx_frame(Status.ACK_MOTOR, tag, seq % 255 + 1)
        elif command == Command.HEARTBEAT:
            self.rx_frame(Status.ACK_HEARTBEAT, 0, 0)
        return len(frame) - int(self.mode == "short_write")

    def rx_frame(self, status, data, seq):
        for byte in encode(status, data, seq):
            self.rx.put(byte)

    def close(self):
        self.is_open = False


class LiveHttpThread:
    def is_alive(self):
        return True


class DeadHttpThread:
    def is_alive(self):
        return False


class ShutdownTest(unittest.TestCase):
    def setUp(self):
        class FakeCameraFeed:
            def __init__(self, _config):
                self.config = _config

            def start(self):
                pass

            def stop(self):
                pass

            def failure(self):
                return None

            def status(self):
                return {"online": False, "frame_id": None, "frame_age_ms": None}

            def latest(self):
                return None

            def latest_raw(self):
                return None

        patcher = patch.object(pi_service, "CameraFeed", FakeCameraFeed)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_uart(self, mode):
        serial = FakeSerial(mode)
        uart = UartProtocol(serial_factory=lambda *args, **kwargs: serial)
        return uart, serial

    def test_removed_historical_opcodes_are_rejected(self):
        uart, serial = self.make_uart("motor_ack")
        self.assertNotIn(0x03, set(Command))
        self.assertNotIn(0x04, set(Command))
        initial_sequence = uart._next_seq
        self.assertEqual(uart.send(0x03), 0)
        self.assertEqual(uart.send(0x04), 0)
        self.assertEqual(uart._next_seq, initial_sequence)
        self.assertEqual(serial.frames, [])

    def test_bench_console_exits_when_service_stops(self):
        stop = threading.Event()
        left, right = socket.socketpair()
        try:
            with left.makefile("r") as reader, patch("robot_pi.diagnostics.bench_console.sys.stdin", reader):
                thread = threading.Thread(target=run_bench_console, args=(object(), stop))
                thread.start()
                stop.set()
                thread.join(timeout=0.5)
                self.assertFalse(thread.is_alive())
        finally:
            left.close()
            right.close()

    def test_confirmed_stop_and_only_one_stop(self):
        uart, serial = self.make_uart("motor_ack")
        with uart:
            uart.alive()
            report = ShutdownReport(shutdown_reason="SIGTERM")
            shutdown_uart(uart, report, LiveHttpThread())
            self.assertEqual(report.stop_result, "executed")
            self.assertEqual(report.last_ack, "ACK_MOTOR")
            self.assertEqual(report.stop_seq, 1)
            self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)
            with self.assertRaisesRegex(RuntimeError, "motion_inhibited"):
                uart.request_bench_command(Command.START_FRONT_LEFT)
        self.assertFalse(serial.is_open)

    def test_frame_ack_does_not_confirm_stop(self):
        uart, serial = self.make_uart("uart_ack")
        with patch("robot_pi.uart.uart_protocol.COMMAND_TIMEOUT_S", 0.12):
            with uart:
                report = ShutdownReport()
                shutdown_uart(uart, report, LiveHttpThread())
                self.assertEqual(report.stop_result, "unconfirmed")
                self.assertEqual(report.last_ack, "ACK_UART")
                self.assertEqual(report.error, "ack_timeout")
                self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)

    def test_wrong_sequence_and_original_deadline(self):
        uart, serial = self.make_uart("wrong_seq")
        with patch("robot_pi.uart.uart_protocol.COMMAND_TIMEOUT_S", 0.16):
            with uart:
                old_id = uart.request_stop()
                deadline = uart.command_deadline(old_id)
                while not serial.frames:
                    time.sleep(0.001)
                time.sleep(0.06)
                report = ShutdownReport()
                start = time.monotonic()
                shutdown_uart(uart, report, LiveHttpThread())
                self.assertEqual(report.stop_command_id, old_id)
                self.assertEqual(report.stop_result, "unconfirmed")
                self.assertLess(time.monotonic() - start, 0.14)
                self.assertLessEqual(deadline, time.monotonic())
                self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)

    def test_dead_http_does_not_refresh_alive_during_stop(self):
        uart, _ = self.make_uart("uart_ack")
        with patch("robot_pi.uart.uart_protocol.COMMAND_TIMEOUT_S", 0.12):
            with uart:
                before = uart._last_alive
                report = ShutdownReport()
                shutdown_uart(uart, report, DeadHttpThread())
                self.assertEqual(uart._last_alive, before)
                self.assertEqual(report.failure_stage, "http_task")

    def test_uart_worker_failure_is_visible(self):
        uart, _ = self.make_uart("motor_ack")
        with uart:
            self.assertIsNone(uart.runtime_failure())
            uart._tx_fault = "uart_write_failed"
            self.assertEqual(uart.runtime_failure(), "uart_write_failed")

    def test_rx_failure_stops_worker_and_shutdown_still_tries_stop(self):
        uart, serial = self.make_uart("motor_ack")
        with uart:
            uart.alive()
            serial.fail_read = True
            deadline = time.monotonic() + 0.5
            while uart.runtime_failure() is None and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertEqual(uart.runtime_failure(), "uartRxTask_stopped")
            before = uart._last_alive
            report = ShutdownReport(shutdown_reason="task_failure")
            shutdown_uart(uart, report, LiveHttpThread())
            self.assertEqual(uart._last_alive, before)
            self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)
            self.assertEqual(report.stop_result, "unconfirmed")
            self.assertEqual(report.failure_stage, "uart_task")

    def test_no_ack_is_unconfirmed(self):
        uart, serial = self.make_uart("none")
        with patch("robot_pi.uart.uart_protocol.COMMAND_TIMEOUT_S", 0.12):
            with uart:
                report = ShutdownReport()
                shutdown_uart(uart, report, LiveHttpThread())
                self.assertEqual(report.stop_result, "unconfirmed")
                self.assertIsNone(report.last_ack)
                self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)

    def test_write_failure_reports_unhealthy_uart(self):
        uart, serial = self.make_uart("short_write")
        with uart:
            report = ShutdownReport()
            shutdown_uart(uart, report, LiveHttpThread())
            self.assertEqual(report.stop_result, "failed")
            self.assertEqual(report.error, "uart_write_failed")
            self.assertEqual(uart.runtime_failure(), "uart_write_failed")
            self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)

    def test_integrated_log_and_http_contract(self):
        uart, serial = self.make_uart("motor_ack")
        stop = threading.Event()
        report = ShutdownReport(shutdown_reason="SIGINT")

        class FakeServer:
            def __init__(self, *_):
                self.done = threading.Event()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def serve_forever(self, **_):
                self.done.wait()

            def shutdown(self):
                self.done.set()

        class FakeLed:
            def start(self):
                pass

            def stop(self):
                pass

        def make_uart(*_, **__):
            return uart

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pi_uart_shutdown.log"
            with patch.object(pi_main, "TOKEN", "test-token"), \
                 patch.object(pi_service, "UartProtocol", make_uart), \
                 patch.object(pi_service, "PiHttpServer", FakeServer), \
                 patch.object(pi_service, "StatusLED", FakeLed):
                thread = threading.Thread(target=pi_main.main,
                                          args=(stop,),
                                          kwargs={"report": report, "shutdown_log": path})
                thread.start()
                deadline = time.monotonic() + 1
                while uart._last_alive == float("-inf") and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertNotEqual(uart._last_alive, float("-inf"))
                self.assertEqual(pi_service.robot_command(uart, "ARM"), "arm_unsupported")
                self.assertEqual(pi_service.robot_command(uart, "START"),
                                 "mission_start_unavailable")
                stop.set()
                thread.join(timeout=2)
                self.assertFalse(thread.is_alive())
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            saved = json.loads(lines[0])
            self.assertEqual(saved["shutdown_reason"], "SIGINT")
            self.assertEqual(saved["stop_result"], "executed")
            self.assertEqual(saved["last_ack"], "ACK_MOTOR")
            self.assertTrue(saved["uart_closed"])
            self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)
            self.assertNotIn("test-token", lines[0])

    def test_dead_http_task_triggers_shutdown_and_summary(self):
        uart, serial = self.make_uart("motor_ack")

        class DeadServer:
            def __init__(self, *_):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def serve_forever(self, **_):
                return

        class FakeLed:
            def start(self):
                pass

            def stop(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pi_uart_shutdown.log"
            report = ShutdownReport()
            with patch.object(pi_main, "TOKEN", "test-token"), \
                 patch.object(pi_service, "UartProtocol", lambda *_, **__: uart), \
                 patch.object(pi_service, "PiHttpServer", DeadServer), \
                 patch.object(pi_service, "StatusLED", FakeLed):
                with self.assertRaisesRegex(RuntimeError, "http_task failed: http_server_stopped"):
                    pi_main.main(threading.Event(), report=report, shutdown_log=path)
            self.assertEqual(report.shutdown_reason, "task_failure")
            self.assertEqual(report.failure_stage, "http_task")
            self.assertEqual(report.stop_result, "executed")
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)
            self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)

    def test_partial_start_closes_uart_and_writes_one_summary(self):
        uart, serial = self.make_uart("motor_ack")

        class FakeLed:
            def start(self):
                pass

            def stop(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pi_uart_shutdown.log"
            report = ShutdownReport()
            with patch.object(pi_main, "TOKEN", "test-token"), \
                 patch.object(pi_service, "UartProtocol", lambda *_, **__: uart), \
                 patch.object(pi_service, "PiHttpServer", side_effect=OSError("bind_failed")), \
                 patch.object(pi_service, "StatusLED", FakeLed):
                with self.assertRaisesRegex(OSError, "bind_failed"):
                    pi_main.main(threading.Event(), report=report, shutdown_log=path)
            self.assertEqual(report.failure_stage, "service_start")
            self.assertEqual(report.stop_result, "executed")
            self.assertTrue(report.uart_closed)
            self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)

    def test_uart_unavailable_keeps_http_running(self):
        stop = threading.Event()
        seen = {}

        class FakeServer:
            def __init__(self, *args):
                seen["age"] = args[2]
                self.done = threading.Event()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def serve_forever(self, **_):
                self.done.wait()

            def shutdown(self):
                self.done.set()

        class FakeLed:
            def start(self):
                pass

            def stop(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pi_uart_shutdown.log"
            report = ShutdownReport()
            with patch.object(pi_main, "TOKEN", "test-token"), \
                 patch.object(pi_service, "UartProtocol", side_effect=OSError("no_uart")), \
                 patch.object(pi_service, "PiHttpServer", FakeServer), \
                 patch.object(pi_service, "StatusLED", FakeLed):
                thread = threading.Thread(target=pi_main.main, args=(stop,),
                                          kwargs={"report": report, "shutdown_log": path})
                thread.start()
                deadline = time.monotonic() + 1
                while "age" not in seen and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertIsNone(seen["age"]())
                self.assertEqual(pi_service.robot_command(None, "STOP"), "uart_unavailable")
                stop.set()
                thread.join(timeout=2)
                self.assertFalse(thread.is_alive())
            self.assertEqual(report.failure_stage, "uart_open")
            self.assertEqual(report.stop_result, "uart_unavailable")
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)

    def test_extra_component_order_health_and_idempotent_stop(self):
        uart, serial = self.make_uart("motor_ack")
        events = []

        class FakeServer:
            def __init__(self, *_):
                self.done = threading.Event()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def serve_forever(self, **_):
                self.done.wait()

            def shutdown(self):
                events.append("http_stop")
                self.done.set()

        class FakeLed:
            def start(self):
                pass

            def stop(self):
                events.append("led_stop")

        class ModelWorker:
            name = "model"
            depends_on = ("uart_task",)
            before = ("http_task",)

            def start(self, service):
                events.append("model_start")

            def health(self):
                return pi_service.ComponentHealth("stalled", time.monotonic() - 1)

            def stop(self):
                events.append("model_stop")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pi_uart_shutdown.log"
            report = ShutdownReport()
            with patch.object(pi_service, "UartProtocol", lambda *_, **__: uart), \
                 patch.object(pi_service, "PiHttpServer", FakeServer), \
                 patch.object(pi_service, "StatusLED", FakeLed):
                service = pi_service.PiService(threading.Event(), report, token="test-token",
                                               shutdown_log=path,
                                               extra_components=(ModelWorker(),))
                self.assertEqual([part.name for part in service._components],
                                 ["led", "uart_task", "camera_task", "pose_intake",
                                  "model", "http_task"])
                service.start()
                with self.assertRaisesRegex(RuntimeError, "model failed: stalled"):
                    service.wait()
                service.stop()
                service.stop()
            self.assertEqual(report.failure_stage, "model")
            self.assertEqual(report.stop_result, "executed")
            self.assertEqual(events, ["model_start", "http_stop", "model_stop", "led_stop"])
            self.assertEqual(sum(frame[1] == Command.STOP for frame in serial.frames), 1)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)

    def test_http_arm_and_mission_start_remain_unavailable(self):
        uart, serial = self.make_uart("motor_ack")
        with uart, PiHttpServer(("127.0.0.1", 0), "test-token") as server:
            server.command_backend = lambda command: pi_service.robot_command(uart, command)
            thread = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.01})
            thread.start()
            try:
                for command, expected in (("ARM", "arm_unsupported"),
                                          ("START", "mission_start_unavailable")):
                    connection = http.client.HTTPConnection("127.0.0.1", server.server_port,
                                                            timeout=1)
                    try:
                        connection.request("POST", "/v1/commands",
                                           body=json.dumps({"command": command}),
                                           headers={"Authorization": "Bearer test-token",
                                                    "Content-Type": "application/json"})
                        response = connection.getresponse()
                        self.assertEqual(response.status, 409)
                        self.assertEqual(json.loads(response.read())["error"], expected)
                    finally:
                        connection.close()
                self.assertEqual(serial.frames, [])
            finally:
                server.shutdown()
                thread.join(timeout=1)

    def test_optional_worker_fault_keeps_heartbeat_running(self):
        uart, _ = self.make_uart("motor_ack")
        stop = threading.Event()

        class FakeServer:
            def __init__(self, *_):
                self.done = threading.Event()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def serve_forever(self, **_):
                self.done.wait()

            def shutdown(self):
                self.done.set()

        class FakeLed:
            def start(self):
                pass

            def stop(self):
                pass

        class OptionalCamera:
            name = "camera"
            depends_on = ("uart_task",)

            def start(self, service):
                pass

            def health(self):
                return pi_service.ComponentHealth("frame_late", time.monotonic() - 1)

            def essential_when(self, service):
                return False

            def stop(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            report = ShutdownReport()
            with patch.object(pi_service, "UartProtocol", lambda *_, **__: uart), \
                 patch.object(pi_service, "PiHttpServer", FakeServer), \
                 patch.object(pi_service, "StatusLED", FakeLed):
                service = pi_service.PiService(
                    stop, report, token="test-token",
                    shutdown_log=Path(directory) / "pi_uart_shutdown.log",
                    extra_components=(OptionalCamera(),)
                )
                service.start()
                runner = threading.Thread(target=service.wait)
                runner.start()
                deadline = time.monotonic() + 1
                while uart._last_alive == float("-inf") and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertNotEqual(uart._last_alive, float("-inf"))
                self.assertIsNone(report.failure_stage)
                stop.set()
                runner.join(timeout=1)
                self.assertFalse(runner.is_alive())
                service.stop()
            self.assertEqual(report.stop_result, "executed")


if __name__ == "__main__":
    unittest.main()
