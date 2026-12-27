"""Local browser bench for simulated or explicit real STM32 UART testing."""

from __future__ import annotations

import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import math
from pathlib import Path
from secrets import randbelow
import signal

from RaspberryPi.Workspace.test.motor_bench import (
    Bench, BenchAction, COMMAND_GROUPS, DRIVE_DIRECTIONS, HALT_COMMANDS,
    MAX_DRIVE_HOLD_S, MIN_DRIVE_HOLD_S,
)
from RaspberryPi.Workspace.test.motor_sequence_test import MIN_HOLD_S, MAX_HOLD_S, PORT
from robot_pi.drive.sim_serial import SimulatedStm32Serial
from robot_pi.uart.uart_protocol import MAX_SPEED_KP_X10000, SPEED_KP_SCALE, UartProtocol

COMMANDS = {command.name: command for commands in COMMAND_GROUPS.values() for command in commands}
MAX_BODY = 256


class Handler(BaseHTTPRequestHandler):
    @property
    def bench(self) -> Bench:
        return self.server.bench

    def setup(self):
        self.request.settimeout(2)
        super().setup()

    def send_body(self, code, body, content_type="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def reply(self, code, **payload):
        self.send_body(code, json.dumps(payload).encode())

    def valid_host(self):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1:
            return False
        host, separator, port = hosts[0].partition(":")
        # The SSH client's local port may differ from the Pi's port.
        return (host == "127.0.0.1" and separator == ":" and 1 <= len(port) <= 5
                and port.isascii() and port.isdecimal() and 1 <= int(port) <= 65535)

    def read_payload(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= MAX_BODY:
            raise ValueError("invalid_body_size")
        payload = json.loads(self.rfile.read(size))
        if not isinstance(payload, dict):
            raise ValueError("invalid_body")
        return payload

    @staticmethod
    def hold_seconds(value):
        if type(value) not in (int, float) or not MIN_HOLD_S <= value <= MAX_HOLD_S:
            raise ValueError("invalid_hold")
        return float(value)

    @staticmethod
    def percent(value):
        if type(value) is not int or not -100 <= value <= 100:
            raise ValueError("invalid_percent")
        return value

    @staticmethod
    def drive_action(payload):
        direction, speed, hold = payload["direction"], payload["percent"], payload["hold"]
        if type(direction) is not str or direction not in DRIVE_DIRECTIONS:
            raise ValueError("invalid_direction")
        if type(speed) is not int or not 1 <= speed <= 100:
            raise ValueError("invalid_percent")
        if type(hold) not in (int, float) or not MIN_DRIVE_HOLD_S <= hold <= MAX_DRIVE_HOLD_S:
            raise ValueError("invalid_hold")
        left_sign, right_sign = DRIVE_DIRECTIONS[direction]
        return BenchAction("drive", left=left_sign * speed, right=right_sign * speed,
                           hold=float(hold))

    @staticmethod
    def kp_action(payload):
        kp = payload["kp"]
        if type(kp) not in (int, float) or not math.isfinite(kp):
            raise ValueError("invalid_kp")
        scaled = round(kp * SPEED_KP_SCALE)
        if not 1 <= scaled <= MAX_SPEED_KP_X10000:
            raise ValueError("invalid_kp")
        return BenchAction("kp", kp=scaled)

    def do_GET(self):
        if not self.valid_host():
            return self.reply(403, error="invalid_host")
        if self.path == "/":
            page = self.server.page.replace("BENCH_TOKEN", self.bench.token)
            self.send_body(200, page.encode(), "text/html")
        elif self.path == "/state":
            self.reply(200, **self.bench.snapshot())
        else:
            self.reply(404, error="not_found")

    def do_POST(self):
        if not self.valid_host():
            return self.reply(403, error="invalid_host")
        if self.path not in ("/run", "/rear-speed", "/rear-control", "/drive", "/kp", "/duty",
                             "/stop"):
            return self.reply(404, error="not_found")
        supplied = self.headers.get("X-Bench-Token", "").encode()
        if not hmac.compare_digest(supplied, self.bench.token.encode()):
            return self.reply(403, error="invalid_session")
        try:
            if self.path == "/duty":
                payload = self.read_payload()
                try:
                    saved = self.bench.config.update(payload["movement"], payload["duty"])
                except OSError as exc:
                    return self.reply(500, error=f"config_not_saved: {exc}")
                return self.reply(200, state="saved", drive_pwm=saved)
            if self.path == "/stop":
                state = self.bench.stop()
            else:
                payload = self.read_payload()
                if self.path == "/run":
                    name = payload["command"]
                    if type(name) is not str or name not in COMMANDS:
                        raise ValueError("invalid_command")
                    command = COMMANDS[name]
                    action = BenchAction(
                        "run", command=command,
                        hold=None if command in HALT_COMMANDS else self.hold_seconds(payload["hold"]),
                    )
                elif self.path == "/drive":
                    action = self.drive_action(payload)
                elif self.path == "/kp":
                    action = self.kp_action(payload)
                elif self.path == "/rear-speed":
                    action = BenchAction("set_speed", left=self.percent(payload["left"]),
                                         right=self.percent(payload["right"]))
                else:
                    enabled = payload["enabled"]
                    if type(enabled) is not bool:
                        raise ValueError("invalid_enabled")
                    action = BenchAction("enable" if enabled else "disable",
                                         hold=self.hold_seconds(payload["hold"]) if enabled else None)
                state = self.bench.submit(action)
        except (KeyError, TypeError, ValueError, TimeoutError, RecursionError, json.JSONDecodeError) as exc:
            return self.reply(400, error=str(exc) or "invalid_request")
        if state != "queued" and state != "stop_requested":
            return self.reply(503 if state == "uart_unavailable" else 409, error=state)
        self.reply(202, state=state)

    def log_message(self, *_args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--real-uart", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    page = Path(__file__).with_name("motor_web.html").read_text(encoding="utf-8")
    try:
        with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
            uart = (UartProtocol(PORT, initial_sequence=randbelow(255) + 1)
                    if args.real_uart else UartProtocol("fake-uart", serial_factory=SimulatedStm32Serial))
            with uart:
                bench = Bench(uart, real_uart=args.real_uart)
                server.bench, server.page = bench, page
                bench.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
                logging.getLogger().addHandler(bench)
                try:
                    print(f"Motor bench: http://127.0.0.1:{server.server_port}", flush=True)
                    server.serve_forever()
                finally:
                    bench.finish()
                    logging.getLogger().removeHandler(bench)
    except OSError as exc:
        parser.exit(1, f"Motor bench unavailable: {exc}\n")


if __name__ == "__main__":
    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except KeyboardInterrupt:
        pass
