"""Exercise the Pi entry point with loopback HTTP and simulated UART."""

import importlib
import queue
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient


def test_workspace_heartbeat_http_and_shutdown(monkeypatch, tmp_path):
    rx = queue.Queue()
    sent = queue.Queue()

    class FakeSerial:
        in_waiting = 0
        closed = False

        def __init__(self, port, baudrate, *, timeout, write_timeout):
            assert (port, baudrate) == ("/dev/serial0", 115200)
            self.timeout = timeout

        def read(self, _size):
            try:
                return rx.get(timeout=self.timeout)
            except queue.Empty:
                return b""

        def write(self, frame):
            sent.put(frame)
            return len(frame)

        def close(self):
            self.closed = True

    serial_objects = []

    def open_serial(*args, **kwargs):
        serial = FakeSerial(*args, **kwargs)
        serial_objects.append(serial)
        return serial

    workspace = Path(__file__).resolve().parents[2] / "RaspberryPi" / "Workspace"
    monkeypatch.syspath_prepend(str(workspace))
    monkeypatch.setitem(sys.modules, "serial", SimpleNamespace(
        Serial=open_serial, SerialException=OSError,
    ))
    main = importlib.import_module("main")
    uart = importlib.import_module("uart_protocol")
    servers = queue.Queue()
    led_stopped = threading.Event()

    def make_server(_address, token, age_ms):
        server = server_type(("127.0.0.1", 0), token, age_ms)
        servers.put(server)
        return server

    server_type = main.PiHttpServer
    monkeypatch.setattr(main, "PiHttpServer", make_server)
    monkeypatch.setattr(main, "TOKEN", "test")
    monkeypatch.setattr(main, "default_mission_directory", lambda: tmp_path)
    monkeypatch.setattr(main, "StatusLED", lambda: SimpleNamespace(
        start=lambda: None, stop=led_stopped.set,
    ))
    stop = threading.Event()
    release_http = threading.Event()
    status_client = None
    entry = threading.Thread(target=main.main, args=(stop,))
    entry.start()
    try:
        server = servers.get(timeout=2)
        port = server.server_port
        with PiHttpClient("127.0.0.1", port, "") as public:
            ping = public.ping().data
            assert ping["ok"] is True and type(ping["pi_time_ms"]) is int
            with pytest.raises(PiError, match="HTTP 401"):
                public.read_status()
        with PiHttpClient("127.0.0.1", port, "wrong") as wrong:
            with pytest.raises(PiError, match="HTTP 401"):
                wrong.read_status()

        expected_frame = uart.encode(uart.Command.HEARTBEAT, 0, uart.SEQ_NONE)
        assert sent.get(timeout=1) == expected_frame
        with PiHttpClient("127.0.0.1", port, "test") as client:
            def status():
                return client.read_status().data["motor_link"]

            assert client.echo("heartbeat").data == {"echo": "heartbeat", "len": 9}
            assert status() == {"online": False, "heartbeat_ack_age_ms": None}
            good_ack = uart.encode(uart.Status.ACK_HEARTBEAT, 84, uart.SEQ_NONE)
            bad_crc = good_ack[:6] + bytes([good_ack[6] ^ 1]) + good_ack[7:]
            rx.put(uart.encode(uart.Status.ACK_UART, 84, uart.SEQ_NONE))
            rx.put(uart.encode(uart.Status.ACK_MOTOR, 84, 1))
            rx.put(uart.encode(uart.Status.ACK_HEARTBEAT, 84, 1))
            rx.put(bad_crc)
            time.sleep(0.08)
            assert status() == {"online": False, "heartbeat_ack_age_ms": None}
            for _ in range(2):
                rx.put(good_ack[:3])
                rx.put(good_ack[3:])
                deadline = time.monotonic() + 0.4
                while not (sample := status())["online"] and time.monotonic() < deadline:
                    time.sleep(0.01)
                assert sample["online"] and 0 <= sample["heartbeat_ack_age_ms"] < 500
                time.sleep(0.51)
                sample = status()
                assert not sample["online"] and sample["heartbeat_ack_age_ms"] >= 500

            base = f"http://127.0.0.1:{port}/v1/commands"
            headers = {"Authorization": "Bearer test"}
            assert requests.post(base, json={"command": "STOP"}, timeout=1).status_code == 401
            for command, error in (("START", "mission_start_unavailable"), ("ARM", "arm_unsupported")):
                reply = requests.post(base, headers=headers, json={"command": command}, timeout=1)
                assert reply.status_code == 409 and reply.json()["error"] == error
            assert client.read_motor_telemetry().status_code == 204

            def stop_command():
                accepted = requests.post(base, headers=headers, json={"command": "STOP"}, timeout=1)
                assert accepted.status_code == 202 and accepted.json()["accepted"]
                url = f"{base}/{accepted.json()['command_id']}"
                assert requests.get(url, timeout=1).status_code == 401
                while (frame := sent.get(timeout=1)) == expected_frame:
                    pass
                assert frame[:3] == b"\xaa\x02\x02"
                tag = int.from_bytes(frame[3:5], "little")
                assert tag and frame == uart.encode(uart.Command.STOP, tag, frame[5])
                return frame[5], tag, lambda: requests.get(url, headers=headers, timeout=1).json()

            def wait_state(read, expected):
                deadline = time.monotonic() + 1
                while (state := read()["state"]) != expected and time.monotonic() < deadline:
                    time.sleep(0.01)
                assert state == expected

            seq, tag, read = stop_command()
            rx.put(uart.encode(uart.Status.ACK_UART, tag, seq))
            rx.put(uart.encode(uart.Status.ACK_MOTOR, tag, seq % 255 + 1))
            wait_state(read, "frame_received")
            assert read()["frame_ack"] is True
            wait_state(read, "unconfirmed")
            rx.put(uart.encode(uart.Status.ACK_MOTOR, tag, seq))

            next_seq, next_tag, read_next = stop_command()
            assert next_seq != seq
            rx.put(uart.encode(uart.Status.ACK_MOTOR, tag, seq))
            rx.put(uart.encode(uart.Status.ACK_UART, next_tag, next_seq))
            rx.put(uart.encode(uart.Status.ACK_MOTOR, tag, next_seq))
            wait_state(read_next, "frame_received")
            rx.put(uart.encode(uart.Status.ACK_MOTOR, next_tag, next_seq))
            wait_state(read_next, "executed")
            assert read()["state"] == "unconfirmed"
            rx.put(good_ack)
            time.sleep(0.1)
            assert status()["online"]
            while not sent.empty():
                assert sent.get_nowait() == expected_frame

        status_entered = threading.Event()
        status_checked = threading.Event()
        read_age = server.heartbeat_ack_age_ms

        def slow_status():
            status_entered.set()
            release_http.wait(3)
            return read_age()

        def request_status():
            with PiHttpClient("127.0.0.1", port, "test") as client:
                client.read_status(timeout=(0.35, 3))
            status_checked.set()

        server.heartbeat_ack_age_ms = slow_status
        status_client = threading.Thread(target=request_status)
        status_client.start()
        assert status_entered.wait(1)
        while not sent.empty():
            assert sent.get_nowait() == expected_frame
        with PiHttpClient("127.0.0.1", port, "") as public:
            assert public.ping().data["ok"]
        assert sent.get(timeout=1) == expected_frame
        assert not status_checked.is_set()
    finally:
        stop.set()
        entry.join(2)
        release_http.set()
        if status_client is not None:
            status_client.join(2)
    assert not entry.is_alive()
    assert led_stopped.is_set() and serial_objects[0].closed
    while not sent.empty():
        assert sent.get_nowait() == expected_frame
    assert server.socket.fileno() == -1
    assert status_checked.is_set()


def test_stop_reports_uart_unavailable_after_serial_open_failure(monkeypatch, tmp_path):
    workspace = Path(__file__).resolve().parents[2] / "RaspberryPi" / "Workspace"
    monkeypatch.syspath_prepend(str(workspace))
    monkeypatch.setitem(sys.modules, "serial", SimpleNamespace())
    main = importlib.import_module("main")
    make_server = main.PiHttpServer
    listening = queue.Queue()

    def fail_open(*args, **kwargs):
        raise OSError("fake UART open failure")

    def loopback_server(_address, token, heartbeat_age):
        server = make_server(("127.0.0.1", 0), token, heartbeat_age)
        listening.put(server.server_port)
        return server

    monkeypatch.setattr(main, "UartProtocol", fail_open)
    monkeypatch.setattr(main, "TOKEN", "test")
    monkeypatch.setattr(main, "PiHttpServer", loopback_server)
    monkeypatch.setattr(main, "default_mission_directory", lambda: tmp_path)
    monkeypatch.setattr(main, "StatusLED", lambda: SimpleNamespace(
        start=lambda: None, stop=lambda: None,
    ))
    stop = threading.Event()
    entry = threading.Thread(target=main.main, args=(stop,))
    entry.start()
    try:
        port = listening.get(timeout=2)
        with PiHttpClient("127.0.0.1", port, "test") as client:
            assert client.ping().data["ok"]
            assert client.read_status().data["motor_link"]["online"] is False
            with pytest.raises(PiError, match="HTTP 503: uart_unavailable"):
                client.send_command("STOP")
    finally:
        stop.set()
        entry.join(timeout=2)
    assert not entry.is_alive()
