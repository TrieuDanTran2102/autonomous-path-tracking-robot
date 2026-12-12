#!/usr/bin/env python3
"""Run the open-loop demonstration route through the STM32 USB CDC console.

The GUI/MobaXterm must release the COM port before this script starts.  This
host-side version requires the USB cable to stay connected for the complete
route.  Ctrl+C sends an immediate ``stop`` before closing the port.
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass

import serial
from usb_port import find_robot_usb_port


@dataclass(frozen=True)
class RouteStep:
    command: str
    duration_s: float
    description: str


def send_command(port: serial.Serial, command: str) -> None:
    payload = f"{command}\r\n".encode("ascii")
    port.write(payload)
    port.flush()
    print(f"[TX] {command}")


def wait_for_step(duration_s: float) -> None:
    deadline = time.monotonic() + duration_s
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0.0:
            return
        time.sleep(min(0.05, remaining))


def build_route(args: argparse.Namespace) -> list[RouteStep]:
    return [
        RouteStep("forward", 4.0, "forward 1/4"),
        RouteStep("turn left", args.turn_left, "turn left"),
        RouteStep("forward", 4.0, "forward 2/4"),
        RouteStep("turn right", args.turn_right, "turn right"),
        RouteStep("forward", 4.0, "forward 3/4"),
        RouteStep("rotate left", args.rotate_180, "timed 180-degree turn"),
        RouteStep("forward", args.final_forward, "final forward 4/4"),
    ]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the STM32 demo route over USB CDC")
    parser.add_argument("--port", help="USB CDC serial port (default: auto-detect)")
    parser.add_argument("--baud", type=int, default=921600,
                        help="CDC line rate (USB ignores this value)")
    parser.add_argument("--turn-left", type=float, default=1.0,
                        help="left curve duration in seconds (default: 1.0)")
    parser.add_argument("--turn-right", type=float, default=1.0,
                        help="right curve duration in seconds (default: 1.0)")
    parser.add_argument("--rotate-180", type=float, default=2.0,
                        help="timed rotate-left duration in seconds (default: 2.0)")
    parser.add_argument("--final-forward", type=float, default=4.0,
                        help="final forward duration before stop (default: 4.0)")
    parser.add_argument("--yes", action="store_true",
                        help="skip the safety confirmation")
    args = parser.parse_args()
    for name in ("turn_left", "turn_right", "rotate_180", "final_forward"):
        if getattr(args, name) <= 0.0:
            parser.error(f"--{name.replace('_', '-')} must be greater than zero")
    return args


def main() -> int:
    args = parse_args()
    route = build_route(args)
    try:
        port_name = args.port or find_robot_usb_port()
    except RuntimeError as exc:
        print(exc)
        return 2

    if not args.yes:
        print("WARNING: this route moves all four wheels using open-loop timing.")
        print("Start with the chassis raised, keep an emergency power switch nearby,")
        print("and close the GUI/MobaXterm so it releases the COM port.")
        if input("Type RUN to continue: ").strip().upper() != "RUN":
            print("Cancelled.")
            return 1

    connection: serial.Serial | None = None
    try:
        connection = serial.Serial(
            port=port_name,
            baudrate=args.baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.1,
            write_timeout=1.0,
        )
        time.sleep(0.2)
        send_command(connection, "stop")
        time.sleep(0.1)

        for index, step in enumerate(route, start=1):
            print(f"[{index}/{len(route)}] {step.description}: {step.duration_s:.2f} s")
            send_command(connection, step.command)
            wait_for_step(step.duration_s)

        send_command(connection, "stop")
        print("Route complete; all wheels stopped.")
        return 0
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        return 130
    except (serial.SerialException, OSError) as exc:
        print(f"USB CDC error: {exc}")
        return 2
    finally:
        if connection is not None:
            try:
                send_command(connection, "stop")
            except (serial.SerialException, OSError):
                pass
            connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
