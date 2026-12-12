"""Enter STM32 ROM DFU over USB CDC, then program and reset via USB DFU."""

from __future__ import annotations

import argparse
import subprocess
import time
from pathlib import Path

import serial

from usb_port import find_robot_usb_port


def dfu_ready(programmer: str, dfu_port: str) -> bool:
    result = subprocess.run(
        [programmer, "-c", f"port={dfu_port}"],
        capture_output=True, text=True, timeout=10, check=False,
    )
    return result.returncode == 0


def request_dfu(serial_port: str) -> None:
    with serial.Serial(serial_port, baudrate=115200, timeout=1, write_timeout=2) as connection:
        connection.write(b"dfu\r\n")
        connection.flush()


def flash(programmer: str, firmware: Path, dfu_port: str, serial_port: str | None) -> int:
    if not firmware.is_file():
        print(f"Firmware not found: {firmware}")
        return 2

    try:
        ready = dfu_ready(programmer, dfu_port)
        if not ready:
            serial_port = serial_port or find_robot_usb_port()
            print(f"Requesting DFU from {serial_port} ...")
            request_dfu(serial_port)
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                time.sleep(0.5)
                if dfu_ready(programmer, dfu_port):
                    ready = True
                    break
        if not ready:
            print("USB DFU did not appear. Check the USB cable and DFU driver.")
            return 2
        result = subprocess.run(
            [programmer, "-c", f"port={dfu_port}", "-w", str(firmware),
             "0x08000000", "-v", "-rstbl"],
            check=False,
        )
        return result.returncode
    except (OSError, serial.SerialException, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"USB flash failed: {exc}")
        print("If firmware cannot receive the DFU command, recover with BOOT0=1 or ST-Link.")
        return 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--programmer", required=True, help="STM32_Programmer_CLI executable")
    parser.add_argument("--firmware", required=True, type=Path, help="firmware .bin file")
    parser.add_argument("--dfu-port", default="USB1", help="CubeProgrammer DFU port")
    parser.add_argument("--port", help="USB CDC port; auto-detected by default")
    args = parser.parse_args()
    return flash(args.programmer, args.firmware, args.dfu_port, args.port)


if __name__ == "__main__":
    raise SystemExit(main())
