"""Host-side checks for the onboard square-route launcher."""

import contextlib
import io
import unittest
from unittest.mock import patch

from square_route_uart import main, parse_args, send_and_wait


class FakeSerial:
    def __init__(self, response: bytes | list[bytes]):
        self.chunks = [response] if isinstance(response, bytes) else list(response)
        self.written = b""

    @property
    def in_waiting(self) -> int:
        return len(self.chunks[0]) if self.chunks else 0

    def reset_input_buffer(self) -> None:
        pass

    def write(self, payload: bytes) -> None:
        self.written += payload

    def flush(self) -> None:
        pass

    def read(self, count: int) -> bytes:
        if not self.chunks:
            return b""
        chunk = self.chunks.pop(0)
        if len(chunk) > count:
            self.chunks.insert(0, chunk[count:])
        return chunk[:count]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


class ReplySerial(FakeSerial):
    def __init__(self, status=b"idle", start_reply=b"route square started: forward=10000 ms"):
        super().__init__(b"")
        self.status = status
        self.start_reply = start_reply

    def write(self, payload: bytes) -> None:
        super().write(payload)
        if payload == b"route status\r\n":
            self.chunks.append(b"[123] INFO: route status: " + self.status + b"\r\n")
        elif payload.startswith(b"route square "):
            self.chunks.append(b"[124] INFO: " + self.start_reply + b"\r\n")
        elif payload == b"help\r\n":
            self.chunks.append(b"[123] INFO: auto route: route square <turn_ms>\r\n")


class SquareRouteTest(unittest.TestCase):
    def test_start_command_and_acknowledgement(self):
        connection = FakeSerial(b"[123] INFO: route square started: forward=10000 ms\r\n")
        self.assertTrue(send_and_wait(connection, "route square 850", "route square started:"))
        self.assertEqual(connection.written, b"route square 850\r\n")

    def test_rejection_is_not_reported_as_started(self):
        connection = FakeSerial(b"[123] WARN: route square rejected: motor not initialized\r\n")
        self.assertFalse(send_and_wait(connection, "route square 850", "route square started:"))

    def test_status_acknowledgement_is_a_complete_line(self):
        connection = FakeSerial([b"[123] INFO: route status:", b" idle\r\n"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertTrue(send_and_wait(connection, "route status", "route status:"))
        self.assertIn("route status: idle", output.getvalue())

    def test_turn_duration_is_bounded(self):
        self.assertEqual(parse_args(["--turn-ms", "850"]).turn_ms, 850)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                parse_args(["--turn-ms", "99"])
            with self.assertRaises(SystemExit):
                parse_args(["--turn-ms", "5001"])

    def test_no_start_when_stm32_does_not_answer_probe(self):
        connection = FakeSerial(b"")
        with (patch("square_route_uart.serial.Serial", return_value=connection),
              patch("square_route_uart.time.sleep"),
              patch("square_route_uart.time.monotonic", side_effect=[0.0, 1.0, 2.0, 3.1]),
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(main(["--port", "COM13"]), 2)
        self.assertEqual(connection.written, b"route status\r\n")

    def test_probe_only_sends_read_only_commands(self):
        connection = ReplySerial()
        with (patch("square_route_uart.serial.Serial", return_value=connection),
              patch("square_route_uart.time.sleep"),
              contextlib.redirect_stdout(io.StringIO()) as output):
            self.assertEqual(main(["--probe"]), 0)
        self.assertEqual(connection.written, b"route status\r\n" * 3 + b"help\r\n")
        self.assertIn("Status replies: 3/3", output.getvalue())

    def test_main_starts_route_after_preflight(self):
        connection = ReplySerial()
        with (patch("square_route_uart.serial.Serial", return_value=connection),
              patch("square_route_uart.time.sleep"),
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(main(["--port", "COM13", "--turn-ms", "2000"]), 0)
        self.assertEqual(connection.written,
                         b"route status\r\nroute square 2000\r\n")

    def test_start_does_not_interrupt_an_existing_square(self):
        for connection, commands in (
            (ReplySerial(status=b"square forward, side=2/4, turn=1000 ms"),
             b"route status\r\n"),
            (ReplySerial(start_reply=b"route square already active: turn=1000 ms"),
             b"route status\r\nroute square 2000\r\n"),
        ):
            with (self.subTest(commands=commands),
                  patch("square_route_uart.serial.Serial", return_value=connection),
                  patch("square_route_uart.time.sleep"),
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(main(["--turn-ms", "2000"]), 0)
                self.assertEqual(connection.written, commands)


if __name__ == "__main__":
    unittest.main()
