#!/usr/bin/env python3
"""Start or stop the demo route implemented inside the STM32 firmware.

After ``route demo`` is accepted, the PC can close the port or the USB cable
can be removed; the STM32 state machine owns all route timing and stops after
the final four-second forward segment.
"""

from __future__ import annotations

import argparse
import time

import serial
from usb_port import find_robot_usb_port


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start the onboard STM32 demo route")
    parser.add_argument("--port", help="USB CDC serial port (default: auto-detect)")
    parser.add_argument("--baud", type=int, default=921600,
                        help="CDC line rate (USB ignores this value)")
    parser.add_argument("--stop", action="store_true",
                        help="send 'route stop' instead of starting the route")
    parser.add_argument("--yes", action="store_true",
                        help="skip the safety confirmation")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    command = "route stop" if args.stop else "route demo"
    try:
        port_name = args.port or find_robot_usb_port()
    except RuntimeError as exc:
        print(exc)
        return 2

    if not args.stop and not args.yes:
        print("WARNING: the STM32 will continue this open-loop route without USB.")
        print("Start with the chassis raised and keep an emergency power switch nearby.")
        print("Close the GUI/MobaXterm first so it releases the COM port.")
        if input("Type RUN to continue: ").strip().upper() != "RUN":
            print("Cancelled.")
            return 1

    try:
        with serial.Serial(
            port=port_name,
            baudrate=args.baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.2,
            write_timeout=1.0,
        ) as connection:
            time.sleep(0.2)
            connection.write(f"{command}\r\n".encode("ascii"))
            connection.flush()
            print(f"[TX] {command}")
            time.sleep(0.2)
    except (serial.SerialException, OSError) as exc:
        print(f"USB CDC error: {exc}")
        return 2

    if args.stop:
        print("Onboard route stop requested.")
    else:
        print("Onboard route started. The serial port is now closed.")
        print("The STM32 will stop all wheels automatically when the route completes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
