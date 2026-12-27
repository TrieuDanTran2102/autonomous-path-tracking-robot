#!/usr/bin/env python3
"""Start the repeating square route in STM32 firmware over CH340 UART.

The host closes the port after acknowledgement. The STM32 keeps timing the
route until power is removed, ``route stop`` is sent, or a motor fault occurs.
The right-angle turn is timed and must be calibrated on the actual floor.
"""

from __future__ import annotations

import argparse
import time

import serial


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start/stop the STM32 square route")
    parser.add_argument("--port", default="COM13", help="CH340 UART port (default: COM13)")
    parser.add_argument("--baud", type=int, default=921600, help="UART baud (default: 921600)")
    parser.add_argument("--turn-ms", type=int, default=1000,
                        help="timed in-place right turn, 100..5000 ms (default: 1000)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--stop", action="store_true", help="stop the onboard route immediately")
    action.add_argument("--status", action="store_true", help="read the current onboard route step")
    action.add_argument("--probe", action="store_true",
                        help="send three read-only status queries and show firmware help")
    args = parser.parse_args(argv)
    if not 100 <= args.turn_ms <= 5000:
        parser.error("--turn-ms must be between 100 and 5000")
    if args.baud <= 0:
        parser.error("--baud must be positive")
    return args


def send_and_wait(connection: serial.Serial, command: str, marker: str,
                  alternate_marker: str | None = None) -> str | None:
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
            if marker in line or (alternate_marker is not None and alternate_marker in line):
                print(f"[STM32] {line}")
                return line
            if ("route square rejected" in line or "route square error;" in line or
                    f"unknown command: {command}" in line):
                print(f"[STM32] {line}")
                return None
        pending = pending[-4096:]
    if received_bytes:
        print("No matching STM32 acknowledgement; last UART output:")
        for line in (recent_lines + ([pending.strip()] if pending.strip() else []))[-3:]:
            print(f"[RX] {line.strip()}")
    else:
        print("No bytes received from STM32 within 3 seconds")
    return None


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
                responses = sum(send_and_wait(connection, "route status", "route status:") is not None
                                for _ in range(3))
                firmware_help = send_and_wait(connection, "help", "auto route:")
                print(f"Status replies: {responses}/3")
                return 0 if responses == 3 and firmware_help else 2
        except (serial.SerialException, OSError) as exc:
            print(f"UART error: {exc}")
            return 2
    command = "route stop" if args.stop else "route status" if args.status else f"route square {args.turn_ms}"
    marker = "route stopped by command" if args.stop else "route status:" if args.status else "route square started:"
    starting = not args.stop and not args.status
    already_active_marker = "route square already active:"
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
            if starting:
                status = send_and_wait(connection, "route status", "route status:")
                if status is None:
                    print("Route not started: check BOOT0=0, reset, 921600 8N1, STM32 power,")
                    print("and CH340 RX <- STM32 PA9/TX plus common GND.")
                    return 2
                if "route status: square " in status:
                    print("Square route is already running. Use --stop before changing the turn duration.")
                    return 0
            reply = send_and_wait(connection, command, marker,
                                  already_active_marker if starting else None)
            if reply is None:
                if starting:
                    send_and_wait(connection, "route stop", "route stopped by command")
                return 2
            if starting and already_active_marker in reply:
                print("Square route is already running. Use --stop before changing the turn duration.")
                return 0
    except (serial.SerialException, OSError) as exc:
        print(f"UART error: {exc}")
        return 2
    if starting:
        print("Route repeats onboard after this port closes. Use --stop to end it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
