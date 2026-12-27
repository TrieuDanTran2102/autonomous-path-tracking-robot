#!/usr/bin/env python3
"""Start or stop a route that runs inside the STM32 firmware.

After the route is accepted the PC closes the port and the UART cable can be
removed: the STM32 owns all the timing.

  --tour   speed-controlled: forward, left 90, forward, right 90, forward,
           rotate 180 ("route tour"). It LOOPS until stopped; --once runs one pass. Turns are
           arcs by default (--inner-pct 20); --inner-pct -100 spins in place.
  --square forward, stop, left 90, stop, again and again ("route square"); loops too.
  --zigzag forward, stop, left 90, stop, forward, stop, right 90, stop; loops too.
  Routes drive open loop (fixed --duty, no encoder, a stop really stops) unless
  --closed-loop asks for the P speed controller (needs encoders reading + forward).
  default  the old open-loop "route demo" (about 100 % duty, 4 s segments).

Stop a looping tour with --stop (cable plugged back in) or the power switch.
"""

from __future__ import annotations

import argparse
import re
import sys
import time

# (option, firmware name, unit, min, max); the firmware checks the same ranges.
TOUR_SETTINGS = (
    ("duty", "duty", "%", 1, 100),
    ("turn_duty", "tduty", "%", 1, 100),
    ("speed_rpm", "speed", "rpm", 1, 500),
    ("turn_rpm", "turn", "rpm", 1, 500),
    ("inner_pct", "inner", "%", -100, 100),
    ("forward_ms", "fwd", "ms", 100, 10000),
    ("turn_ms", "turnms", "ms", 50, 10000),
    ("back_ms", "back", "ms", 50, 10000),
    ("pause_ms", "pause", "ms", 0, 5000),
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start the onboard STM32 route")
    parser.add_argument("--port", default="COM39", help="serial port (default: COM39)")
    parser.add_argument("--baud", type=int, default=921600,
                        help="UART baudrate (default: 921600)")
    parser.add_argument("--stop", action="store_true",
                        help="send 'route stop' instead of starting a route")
    parser.add_argument("--status", action="store_true",
                        help="only ask 'route status' and show the STM32 uptime (moves nothing)")
    parser.add_argument("--tour", action="store_true",
                        help="speed-controlled tour instead of the open-loop demo")
    parser.add_argument("--square", action="store_true",
                        help="forward --forward-ms, stop --pause-ms, left 90, stop, repeat")
    parser.add_argument("--zigzag", action="store_true",
                        help="forward, stop, left 90, stop, forward, stop, right 90, stop, repeat")
    parser.add_argument("--closed-loop", action="store_true",
                        help="use the P speed controller (--speed-rpm/--turn-rpm) instead of "
                             "open loop (--duty/--turn-duty)")
    parser.add_argument("--duty", type=int,
                        help="open loop: straight duty %% (firmware default 100)")
    parser.add_argument("--turn-duty", type=int,
                        help="open loop: outer wheel duty %% in a turn (default 100)")
    parser.add_argument("--once", action="store_true",
                        help="--tour: one pass then stop (default: loop until stopped)")
    parser.add_argument("--loop", action="store_true",
                        help="--tour: loop until stopped (already the default)")
    parser.add_argument("--speed-rpm", type=int, help="straight speed (firmware default 150)")
    parser.add_argument("--turn-rpm", type=int, help="turn speed (firmware default 200)")
    parser.add_argument("--inner-pct", type=int,
                        help="inner wheel in a turn, %% of turn speed: -100 spin in place, "
                             "0 pivot, 20 arc (firmware default 20)")
    parser.add_argument("--forward-ms", type=int, help="each straight (firmware default 5000)")
    parser.add_argument("--turn-ms", type=int, help="each 90 degree turn (default 800)")
    parser.add_argument("--back-ms", type=int, help="the 180 degree turn (default 1600)")
    parser.add_argument("--pause-ms", type=int, help="pause between moves (default 400)")
    parser.add_argument("--watch", type=float, default=0.0, metavar="SECONDS",
                        help="keep the port open this long and print what the STM32 does "
                             "(tour steps, warnings, P PWM); keep the cable plugged in")
    parser.add_argument("--yes", action="store_true",
                        help="skip the safety confirmation")
    args = parser.parse_args(argv)
    for option, _, unit, low, high in TOUR_SETTINGS:
        value = getattr(args, option)
        if value is not None and not low <= value <= high:
            parser.error(f"--{option.replace('_', '-')} must be {low}..{high} {unit}")
    if not 0 <= args.watch <= 600:
        parser.error("--watch must be 0..600 seconds")
    if args.tour + args.square + args.zigzag > 1:
        parser.error("choose one of --tour, --square, --zigzag")
    args.shape = "square" if args.square else "zigzag" if args.zigzag else "tour"
    args.tour = args.tour or args.square or args.zigzag   # same settings; only the shape differs
    if args.once and args.loop:
        parser.error("--once and --loop cannot be used together")
    if not args.tour and (args.loop or args.once or args.closed_loop or any(getattr(args, o) is not None
                                           for o, *_ in TOUR_SETTINGS)):
        parser.error("--loop, --once and the speed/time options need --tour")
    return args


def commands(args: argparse.Namespace) -> list[str]:
    if args.status:
        return ["route status"]
    if args.stop:
        return ["route stop"]
    if not args.tour:
        return ["route demo"]
    # The mode is always sent: the STM32 keeps the last one until it resets.
    sent = ["route set mode p" if args.closed_loop else "route set mode open"]
    sent += [f"route set {name} {getattr(args, option)}"
             for option, name, *_ in TOUR_SETTINGS if getattr(args, option) is not None]
    shape = f"route {args.shape}"
    return sent + ["route show", shape if args.once else f"{shape} loop"]


def read_replies(connection, seconds: float) -> list[str]:
    deadline = time.monotonic() + seconds
    buffer = b""
    while time.monotonic() < deadline:
        buffer += connection.read(256)
    lines = [line.decode("ascii", "replace").strip() for line in buffer.split(b"\n")]
    return [line for line in lines if line and "encoder rear" not in line]


PWM_RE = re.compile(r"p_l_pwm_pct=(-?\d+),p_r_pwm_pct=(-?\d+)")
STAMP_RE = re.compile(r"\[\s*(\d+)\]")


def watch(connection, seconds: float) -> None:
    """Print every non-encoder line, and the P PWM once a second."""
    deadline = time.monotonic() + seconds
    buffer = b""
    last_pwm = 0.0
    last_stamp = None
    while time.monotonic() < deadline:
        buffer += connection.read(512)
        *lines, buffer = buffer.split(b"\n")
        for raw in lines:
            line = raw.decode("ascii", "replace").strip()
            stamp = STAMP_RE.search(line)
            if stamp:
                value = int(stamp[1])
                if last_stamp is not None and value + 1000 < last_stamp:
                    print(f"[WATCH] firmware time went back {last_stamp} -> {value}: "
                          "the STM32 RESET (power dip?)")
                last_stamp = value
            pwm = PWM_RE.search(line)
            if "encoder rear" in line:
                if pwm and time.monotonic() - last_pwm >= 1.0:
                    last_pwm = time.monotonic()
                    print(f"[PWM] left {pwm[1]:>4} %  right {pwm[2]:>4} %")
            elif line:
                print(f"[RX] {line}")
    print("Watch ended; the port closes now (the route keeps running if not finished).")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)
    to_send = commands(args)

    if not args.stop and not args.status and not args.yes:
        print("WARNING: the STM32 keeps driving this route without the UART cable.")
        if args.tour and not args.once:
            print("The tour LOOPS until stopped: use --stop or the power switch.")
        print("Start with the chassis raised and keep an emergency power switch nearby.")
        print("Close the GUI/MobaXterm first so it releases the COM port.")
        if input("Type RUN to continue: ").strip().upper() != "RUN":
            print("Cancelled.")
            return 1

    import serial  # pyserial; imported here so the tests need no port

    try:
        with serial.Serial(
            port=args.port,
            baudrate=args.baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.05,
            write_timeout=1.0,
        ) as connection:
            time.sleep(0.2)
            connection.reset_input_buffer()
            replies: list[str] = []
            for command in to_send:
                connection.write(f"{command}\r\n".encode("ascii"))
                connection.flush()
                print(f"[TX] {command}")
                replies += read_replies(connection, 0.15)
            replies += read_replies(connection, 0.3)
            if args.watch > 0:
                for line in replies:
                    print(f"[RX] {line}")
                replies = [line for line in replies if "rejected" in line or "invalid" in line
                           or "route tour started" in line]
                watch(connection, args.watch)
    except (serial.SerialException, OSError) as exc:
        print(f"UART error: {exc}")
        return 2

    for line in replies:
        print(f"[RX] {line}")
    if any("rejected" in line or "invalid" in line for line in replies):
        print("The STM32 rejected a command: see the [RX] lines above.")
        return 3
    if args.status:
        stamps = [int(m[1]) for line in replies if (m := STAMP_RE.search(line))]
        if stamps:
            uptime = max(stamps) / 1000
            print(f"STM32 uptime {uptime:.1f} s since its last reset or power-on.")
            print("If that is shorter than the time since you started the route, the STM32 "
                  "RESET while the cable was out (power dip).")
        return 0
    if args.stop:
        print("Onboard route stop requested.")
    elif args.tour and not any("route tour started" in line for line in replies):
        print("No 'route tour started' reply: is the new firmware flashed?")
        return 3
    else:
        print("Onboard route started. The serial port is closed; the cable can be removed.")
        print("Looping until stopped (--stop or the power switch)."
              if args.tour and not args.once
              else "The STM32 stops all wheels when the route completes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
