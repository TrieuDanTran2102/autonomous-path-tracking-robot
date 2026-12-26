"""Exercise tracked bench commands with a fake UART and no physical output."""
import queue
import time
import unittest
from unittest.mock import patch

from robot_pi.uart.uart_protocol import Command, Status, StatusMsg, UartProtocol, encode


class FakeSerial:
    in_waiting = 0
    is_open = True

    def __init__(self, *args, **kwargs):
        self.frames = queue.Queue()
        self.short_write = False

    def read(self, size):
        time.sleep(0.005)
        return b""

    def write(self, frame):
        self.frames.put(frame)
        return len(frame) - int(self.short_write)

    def close(self):
        self.is_open = False


@patch("robot_pi.uart.uart_protocol.serial.Serial", FakeSerial)
class BenchCommandTest(unittest.TestCase):
    def request_frame(self, uart, command):
        frame = uart._ser.frames.get(timeout=1)
        tag = int.from_bytes(frame[3:5], "little")
        self.assertTrue(tag)
        self.assertEqual(frame, encode(command, tag, frame[5]))
        return tag, frame[5]

    def wait_result(self, uart, command_id, state):
        deadline = time.monotonic() + 1
        while (result := uart.command_result(command_id))["state"] != state:
            self.assertLess(time.monotonic(), deadline, result)
            time.sleep(0.005)
        return result

    def test_link_blocked_event_rejects_matching_motor_command(self):
        with UartProtocol() as uart:
            uart._bench_ready = True
            command_id = uart.request_bench_command(Command.START_FRONT_LEFT)
            tag, seq = self.request_frame(uart, Command.START_FRONT_LEFT)
            uart._command_status(StatusMsg(Status.EVT_LINK_CMD_BLOCKED, tag, seq))
            result = self.wait_result(uart, command_id, "failed")
            self.assertEqual(result["error"], "EVT_LINK_CMD_BLOCKED")
            self.assertFalse(uart.bench_motion_ready())

    def test_stop_bypasses_full_queue_and_is_completed_only_by_motor_ack(self):
        uart = UartProtocol()
        for _ in range(16):
            self.assertNotEqual(uart.send(Command.SET_REAR_SPEED_PERCENT, 20), 0)
        self.assertEqual(uart.send(Command.START_FRONT_LEFT, 1), 0)
        command_id = uart.request_stop()
        self.assertEqual(uart.request_stop(), command_id)
        uart._command_status(StatusMsg(Status.ACK_MOTOR, uart._pending.tag, uart._pending.seq))
        self.assertEqual(uart.stop_result(command_id)["state"], "queued")
        self.assertEqual(uart.send(Command.SET_REAR_SPEED_PERCENT, 50), 0)
        with uart:
            tag, seq = self.request_frame(uart, Command.STOP)
            uart._command_status(StatusMsg(Status.ACK_UART, tag, seq))
            uart._command_status(StatusMsg(Status.ERR_UART_SEQ_BACK, tag, seq))
            self.wait_result(uart, command_id, "frame_received")
            uart._command_status(StatusMsg(Status.ACK_MOTOR, tag, seq))
            uart.alive()
            self.assertEqual(uart._ser.frames.get(timeout=1), encode(Command.HEARTBEAT, 0, 0))
            self.wait_result(uart, command_id, "executed")
            with self.assertRaisesRegex(RuntimeError, "confirmed_stop_and_sync_required"):
                uart.request_bench_command(Command.START_FRONT_LEFT)
        with self.assertRaisesRegex(RuntimeError, "uart_unavailable"):
            uart.request_stop()

    def test_short_write_and_firmware_error(self):
        with UartProtocol() as uart:
            uart._ser.short_write = True
            first = uart.request_stop()
            self.request_frame(uart, Command.STOP)
            self.assertEqual(self.wait_result(uart, first, "failed")["error"], "uart_write_failed")
            with self.assertRaises(queue.Empty):
                uart._ser.frames.get(timeout=0.05)
            uart._ser.short_write = False
            second = uart.request_stop()
            tag, seq = self.request_frame(uart, Command.STOP)
            uart._command_status(StatusMsg(Status.ERR_MOTOR_STOP_FAILED, tag, seq))
            self.assertEqual(self.wait_result(uart, second, "failed")["error"], "ERR_MOTOR_STOP_FAILED")

    def test_restart_wrap_and_explicit_sync(self):
        # Reuse the prior Pi process's first sequence with a different tag.
        with patch("robot_pi.uart.uart_protocol.randbelow", side_effect=[4031, 5004]):
            with UartProtocol(initial_sequence=255) as old:
                old_id = old.request_stop()
                stale_tag, stale_seq = self.request_frame(old, Command.STOP)
                self.wait_result(old, old_id, "unconfirmed")
            with UartProtocol(initial_sequence=255) as uart:
                stop_id = uart.request_stop()
                tag, seq = self.request_frame(uart, Command.STOP)
                self.assertEqual(seq, stale_seq)
                uart._command_status(StatusMsg(Status.ACK_MOTOR, stale_tag, seq))
                uart._command_status(StatusMsg(Status.ACK_UART, tag, seq))
                self.wait_result(uart, stop_id, "frame_received")
                uart._command_status(StatusMsg(Status.ACK_MOTOR, tag, seq))
                self.wait_result(uart, stop_id, "executed")

                sync = uart.request_bench_command(Command.SYNC)
                sync_tag, sync_seq = self.request_frame(uart, Command.SYNC)
                self.assertEqual((sync_tag, sync_seq), (tag, 1))
                uart._command_status(StatusMsg(Status.ACK_SYNC, sync_tag, sync_seq))
                self.wait_result(uart, sync, "executed")
                recovery = uart.request_bench_command(Command.START)
                recovery_tag, recovery_seq = self.request_frame(uart, Command.START)
                uart._command_status(StatusMsg(Status.ACK_LINK_RECOVERED, recovery_tag, recovery_seq))
                self.wait_result(uart, recovery, "executed")
                first_run = uart.request_bench_command(Command.START_FRONT_LEFT)
                first_tag, first_seq = self.request_frame(uart, Command.START_FRONT_LEFT)
                uart._command_status(StatusMsg(Status.ACK_MOTOR, first_tag, first_seq))
                self.wait_result(uart, first_run, "executed")
                run = uart.request_bench_command(Command.START_FRONT_LEFT)
                run_tag, run_seq = self.request_frame(uart, Command.START_FRONT_LEFT)
                new_stop = uart.request_stop()
                stop_tag, stop_seq = self.request_frame(uart, Command.STOP)
                uart._command_status(StatusMsg(Status.ACK_MOTOR, run_tag, run_seq))
                uart._command_status(StatusMsg(Status.ACK_MOTOR, stop_tag, stop_seq))
                self.wait_result(uart, new_stop, "executed")
                self.assertEqual(uart.command_result(run)["error"], "superseded_by_stop")
                with self.assertRaises(RuntimeError):
                    uart.request_bench_command(Command.START_FRONT_LEFT)


if __name__ == "__main__":
    unittest.main()
