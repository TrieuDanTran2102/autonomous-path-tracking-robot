#!/usr/bin/env python3
"""Start the repeating square route in STM32 firmware over CH340 UART.

The host closes the port after acknowledgement. The STM32 keeps timing the
route until power is removed, ``route stop`` is sent, or a motor fault occurs.
By default each corner uses the MPU6050 for a relative 90-degree turn.
"""

from __future__ import annotations

import argparse
import time

import serial


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start/stop the STM32 square route")
    parser.add_argument("--port", default="COM13", help="CH340 UART port (default: COM13)")
    parser.add_argument("--baud", type=int, default=921600, help="UART baud (default: 921600)")
    parser.add_argument("--turn-ms", type=int, default=None,
                        help="legacy timed turn, 100..5000 ms (default: use MPU6050)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--stop", action="store_true", help="stop the onboard route immediately")
    action.add_argument("--status", action="store_true", help="read the current onboard route step")
    action.add_argument("--probe", action="store_true",
                        help="send three read-only status queries and show firmware help")
    args = parser.parse_args(argv)
    if args.turn_ms is not None and not 100 <= args.turn_ms <= 5000:
        parser.error("--turn-ms must be between 100 and 5000")
    if args.baud <= 0:
        parser.error("--baud must be positive")
    return args


def send_and_wait(connection: serial.Serial, command: str, marker: str) -> bool:
    connection.reset_input_buffer()
    connection.write(f"{command}\r\n".encode("ascii"))
    connection.flush()
    print(f"[TX] {command}")
    deadline = time.monotonic() + 3.0
    pending = ""
    recent_lines: list[str] = []
    received_bytes = 0
    while time.monotonic() < deadline:
        chunk = connection.read(max(1, connection.in_waiting))
        if not chunk:
            continue
        received_bytes += len(chunk)
        pending += chunk.decode("utf-8", errors="replace")
        while "\n" in pending:
            line, pending = pending.split("\n", 1)
            line = line.strip()
            recent_lines.append(line)
            recent_lines = recent_lines[-3:]
            if marker in line:
                print(f"[STM32] {line}")
                return True
            if ("route square rejected" in line or "route square error;" in line or
                    f"unknown command: {command}" in line):
                print(f"[STM32] {line}")
                return False
        pending = pending[-4096:]
    if received_bytes:
        print("No matching STM32 acknowledgement; last UART output:")
        for line in (recent_lines + ([pending.strip()] if pending.strip() else []))[-3:]:
            print(f"[RX] {line.strip()}")
    else:
        print("No bytes received from STM32 within 3 seconds")
    return False


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.probe:
        try:
            with serial.Serial(
                port=args.port,
                baudrate=args.baud,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=0.2,
                write_timeout=1.0,
            ) as connection:
                time.sleep(0.2)
                responses = sum(send_and_wait(connection, "route status", "route status:")
                                for _ in range(3))
                firmware_help = send_and_wait(connection, "help", "auto route:")
                print(f"Status replies: {responses}/3")
                return 0 if responses == 3 and firmware_help else 2
        except (serial.SerialException, OSError) as exc:
            print(f"UART error: {exc}")
            return 2
    square_command = "route square" if args.turn_ms is None else f"route square {args.turn_ms}"
    command = "route stop" if args.stop else "route status" if args.status else square_command
    marker = "route stopped by command" if args.stop else "route status:" if args.status else "route square started:"
    try:
        with serial.Serial(
            port=args.port,
            baudrate=args.baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.2,
            write_timeout=1.0,
        ) as connection:
            time.sleep(0.2)
            if not args.stop and not args.status:
                if not send_and_wait(connection, "route status", "route status:"):
                    print("Route not started: check BOOT0=0, reset, 921600 8N1, STM32 power,")
                    print("and CH340 RX <- STM32 PA9/TX plus common GND.")
                    return 2
            if not send_and_wait(connection, command, marker):
                if not args.stop and not args.status:
                    send_and_wait(connection, "route stop", "route stopped by command")
                return 2
    except (serial.SerialException, OSError) as exc:
        print(f"UART error: {exc}")
        return 2
    if not args.stop and not args.status:
        print("Route repeats onboard after this port closes. Use --stop to end it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
