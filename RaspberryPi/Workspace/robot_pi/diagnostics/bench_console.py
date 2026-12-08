"""Optional terminal controls for a supervised UART bench session."""

import select
import sys

from robot_pi.api.http_server import heartbeat_online
from robot_pi.uart.uart_protocol import Command


def run_bench_console(uart, stop):
    commands = {"sync": Command.SYNC, "recover": Command.START,
                "front-left": Command.START_FRONT_LEFT}
    print("Bench commands: stop, sync, recover, front-left, quit", flush=True)
    while not stop.is_set():
        readable, _, _ = select.select([sys.stdin], [], [], 0.1)
        if not readable:
            continue
        line = sys.stdin.readline()
        if not line:
            stop.set()
            return
        name = line.strip().lower()
        if name == "quit":
            stop.set()
            return
        try:
            if name == "stop":
                command_id = uart.request_stop()
            elif name in commands:
                if name == "front-left" and not heartbeat_online(uart.heartbeat_ack_age_ms()):
                    raise RuntimeError("heartbeat_unavailable")
                command_id = uart.request_bench_command(commands[name])
            else:
                continue
        except RuntimeError as exc:
            print(str(exc), flush=True)
            continue
        while not stop.is_set():
            result = uart.command_result(command_id)
            if result["state"] in ("executed", "failed", "unconfirmed"):
                if result["state"] == "unconfirmed":
                    print("Chưa xác nhận", flush=True)
                print(result, flush=True)
                break
            stop.wait(0.02)
