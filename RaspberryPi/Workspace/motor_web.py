"""Local browser bench for the Raspberry Pi STM32 UART."""

import argparse
from collections import deque
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import queue
from secrets import randbelow, token_urlsafe
import signal
import threading

from motor_sequence_test import FakeSerial, MIN_HOLD_S, MAX_HOLD_S, PORT, run_sequence, wait_command
from uart_protocol import Command, MOTOR_COMMANDS, UartProtocol


class Bench(logging.Handler):
    def __init__(self, uart, mode):
        super().__init__()
        self.uart = uart
        self.mode = mode
        self.token = token_urlsafe(32)
        self.commands = {command.name: command for command in sorted(MOTOR_COMMANDS)}
        self.events = deque(maxlen=80)
        self.guard = threading.Lock()
        self.jobs = queue.Queue()
        self.cancelled = threading.Event()
        self.closing = False
        self.job = None
        self.result = None
        self.worker = threading.Thread(target=self.work, name="motor-bench")
        self.worker.start()

    def emit(self, record):
        with self.guard:
            self.events.append(self.format(record))

    def snapshot(self):
        with self.guard:
            return {"mode": self.mode, "busy": self.job is not None, "result": self.result,
                    "heartbeat_age_ms": self.uart.heartbeat_ack_age_ms(),
                    "commands": list(self.commands), "events": list(self.events)}

    def submit(self, name, hold=None):
        with self.guard:
            if self.closing:
                return None
            if self.job is not None:
                if name == "STOP":
                    self.cancelled.set()
                    return "stop_requested"
                return None
            self.cancelled.clear()
            self.job = name
            self.result = None
            self.jobs.put((name, hold))
            return "queued"

    def work(self):
        while True:
            self.uart.alive()
            try:
                job = self.jobs.get(timeout=0.025)
            except queue.Empty:
                continue
            if job is None:
                return
            name, hold = job
            result = False
            try:
                if name == "STOP":
                    reply = wait_command(self.uart, self.uart.request_stop())
                    result = reply["state"] == "executed"
                    logging.info("STOP: %s", reply)
                else:
                    result = run_sequence(self.uart, self.commands[name], hold,
                                          self.cancelled, prepare=True)
            except Exception:
                logging.exception("Bench request failed")
            finally:
                with self.guard:
                    self.result = {"command": name, "confirmed": result}
                    self.job = None

    def finish(self):
        with self.guard:
            self.closing = True
            self.cancelled.set()
            self.jobs.put(None)
        self.worker.join()


class Handler(BaseHTTPRequestHandler):
    @property
    def bench(self):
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
        # The browser sees the SSH client's local port, which can differ from the Pi's.
        return (host == "127.0.0.1" and separator == ":" and 1 <= len(port) <= 5
                and port.isascii() and port.isdecimal() and 1 <= int(port) <= 65535)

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
        if self.path not in ("/run", "/stop"):
            return self.reply(404, error="not_found")
        supplied = self.headers.get("X-Bench-Token", "").encode()
        if not hmac.compare_digest(supplied, self.bench.token.encode()):
            return self.reply(403, error="invalid_session")
        if self.path == "/stop":
            result = self.bench.submit("STOP")
        else:
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 256:
                    raise ValueError
                payload = json.loads(self.rfile.read(size))
                name, hold = payload["command"], payload["hold"]
                if not isinstance(name, str) or name not in self.bench.commands:
                    raise ValueError
                if type(hold) not in (int, float) or not MIN_HOLD_S <= hold <= MAX_HOLD_S:
                    raise ValueError
            except (KeyError, TypeError, ValueError, TimeoutError, RecursionError):
                return self.reply(400, error="invalid_command_or_hold")
            result = self.bench.submit(name, hold)
        if result is None:
            return self.reply(409, error="bench_busy")
        self.reply(202, state=result)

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
                    if args.real_uart else UartProtocol("fake-uart", serial_factory=FakeSerial))
            with uart:
                bench = Bench(uart, PORT if args.real_uart else "Mô phỏng")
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
