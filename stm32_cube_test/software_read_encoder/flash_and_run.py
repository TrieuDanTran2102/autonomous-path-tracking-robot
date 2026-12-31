#!/usr/bin/env python3
"""Flash the firmware over the CH340 UART bootloader, wait for it to boot, then start a route.

One command for the whole bench cycle:
  1. you set BT0 to 3V3 and press RST, the script runs STM32_Programmer_CLI;
  2. you set BT0 back to GND and press RST, the script waits until the firmware logs;
  3. it hands every other option to start_onboard_route.py (for example --tour --loop).

    python flash_and_run.py --port COM21 --tour --speed-rpm 300 --turn-rpm 400
    python flash_and_run.py --port COM21 --skip-flash --tour --watch 25

The STM32 must have its own power on the car if you want to remove the cable after the
route starts: with power from the USB cable the car stops when it is unplugged.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

import start_onboard_route

HERE = Path(__file__).resolve().parent
DEFAULT_BIN = HERE.parent / "build" / "stm32_cube_test.bin"
DEFAULT_CLI = Path(r"C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer"
                   r"\bin\STM32_Programmer_CLI.exe")
CONSOLE_BAUD = 921600
STAMP_RE = re.compile(rb"\[\s*\d+\]\s+(INFO|WARN|ERROR)")


def parse_args(argv: list[str] | None = None) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog="Every other option goes to start_onboard_route.py (see its --help).",
        allow_abbrev=False)  # never swallow a route option such as --stop as --skip-flash
    parser.add_argument("--port", default="COM21", help="CH340 COM port (default COM21)")
    parser.add_argument("--bin", type=Path, default=DEFAULT_BIN, help="firmware .bin")
    parser.add_argument("--cli", type=Path, default=DEFAULT_CLI, help="STM32_Programmer_CLI.exe")
    parser.add_argument("--skip-flash", action="store_true",
                        help="do not flash; only wait for the firmware and start the route")
    parser.add_argument("--boot-timeout", type=float, default=60.0,
                        help="seconds to wait for the firmware after flashing (default 60)")
    args, route_args = parser.parse_known_args(argv)
    return args, ["--port", args.port, *route_args]


def flash(args: argparse.Namespace) -> bool:
    if not args.bin.is_file():
        print(f"Firmware not found: {args.bin}\nBuild it first: make -j4 in stm32_cube_test")
        return False
    if not args.cli.is_file():
        print(f"STM32_Programmer_CLI not found: {args.cli}")
        return False
    age_min = (time.time() - args.bin.stat().st_mtime) / 60
    print(f"Firmware: {args.bin} ({args.bin.stat().st_size} bytes, built {age_min:.0f} min ago)")
    input("1) Close COM_GUI. Set BT0 to 3V3, press RST, then press Enter here... ")
    command = [str(args.cli), "-c", f"port={args.port}", "br=115200", "P=EVEN",
               "-w", str(args.bin), "0x08000000", "-v"]
    print("[FLASH] " + " ".join(command))
    result = subprocess.run(command, check=False)
    if result.returncode != 0:
        print("Flash failed: check BT0 = 3V3, press RST and run again.")
        return False
    print("Flash and verify OK.")
    return True


def wait_for_firmware(port: str, timeout_s: float) -> bool:
    """True once the firmware's own log lines arrive at the console baud rate."""
    import serial  # pyserial

    print("2) Set BT0 back to GND and press RST. Waiting for the firmware...")
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with serial.Serial(port, CONSOLE_BAUD, timeout=0.1) as connection:
                data = b""
                started = time.monotonic()
                while time.monotonic() - started < 1.0:
                    data += connection.read(1024)
                if STAMP_RE.search(data):
                    print("Firmware is running.")
                    return True
        except (serial.SerialException, OSError):
            pass  # port busy for a moment after flashing, or the cable moved
        time.sleep(0.5)
    print(f"No firmware log after {timeout_s:.0f} s: is BT0 on GND, and did you press RST?")
    return False


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args, route_args = parse_args(argv)
    start_onboard_route.parse_args(route_args)   # reject bad route options before flashing
    if not args.skip_flash and not flash(args):
        return 2
    if not wait_for_firmware(args.port, args.boot_timeout):
        return 3
    print("3) Starting the route: " + " ".join(route_args))
    return start_onboard_route.main(route_args)


if __name__ == "__main__":
    raise SystemExit(main())
