#!/usr/bin/env python3
"""Speed-controlled demo moves (straight, turn left, turn right) over the STM32 console.

Runs from the PC through the CH340 cable (USART1, the COM_GUI port), no Pi needed.
Unlike auto_route_uart.py (open loop, about 100 % duty, 4 s segments) every move here
uses the firmware P speed controller: ``p target <L_rpm> <R_rpm>`` then ``p on``, so the
speed stays the same as the battery drops. 100 % on the Pi side = 500 RPM.

The script always ends with ``p off`` and ``stop``, also on Ctrl+C or a UART error.
If the cable is pulled out mid-route the firmware keeps the last target: keep the
battery switch within reach.

Examples:
    python demo_moves.py --port COM39 --route left --dry-run
    python demo_moves.py --port COM39 --route demo
    python demo_moves.py --port COM39 --route square --forward-s 1.2 --turn-s 0.7
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from dataclasses import dataclass

MAX_RPM = 500
CONSOLE_LINE_MAX = 31          # firmware MOTOR_CONSOLE_LINE_SIZE is 32 with the terminator
ROUTES = ("forward", "reverse", "left", "right", "demo", "square", "tour")
WHEEL_DIAMETER_M = 0.065      # com_gui.py; distance estimates ignore wheel slip


@dataclass(frozen=True)
class Move:
    name: str
    left_rpm: int
    right_rpm: int
    seconds: float


def turn_rpm(args: argparse.Namespace, direction: str) -> tuple[int, int]:
    """(L, R) RPM for a left or right turn. spin: in place; arc: inner side slow."""
    outer = args.turn_rpm
    inner = -outer if args.turn_mode == "spin" else round(outer * args.arc_inner)
    return (inner, outer) if direction == "left" else (outer, inner)


def build_moves(args: argparse.Namespace) -> list[Move]:
    fwd = Move("đi thẳng", args.speed_rpm, args.speed_rpm, args.forward_s)
    rev = Move("lùi", -args.speed_rpm, -args.speed_rpm, args.forward_s)
    left = Move("rẽ trái", *turn_rpm(args, "left"), args.turn_s)
    right = Move("rẽ phải", *turn_rpm(args, "right"), args.turn_s)
    back = Move("quay 180°", *turn_rpm(args, "left"),
                args.rotate180_s if args.rotate180_s is not None else 2 * args.turn_s)
    return {
        "forward": [fwd],
        "reverse": [rev],
        "left": [fwd, left, fwd],
        "right": [fwd, right, fwd],
        "demo": [fwd, left, fwd, right, fwd],
        "square": [fwd, left] * 4,
        "tour": [fwd, left, fwd, right, fwd, back],
    }[args.route]


Script = list[tuple[str, float]]   # (command, seconds to wait after it)
FOOTER: Script = [("p off", 0.1), ("stop", 0.0)]


def header(args: argparse.Namespace) -> Script:
    kp = f"{args.kp:.4f}"
    return [("stop", 0.2), (f"p gain {kp} {kp}", 0.1)]


def cycle(args: argparse.Namespace, moves: list[Move], *, first: bool) -> Script:
    """One pass of the route. The first pass turns P on after its first target; later
    passes start with a pause so a repeat does not run straight into the next move."""
    out: Script = []
    for index, move in enumerate(moves):
        if args.pause_s > 0 and (index > 0 or not first):
            # Target 0 keeps P on and actively holds the wheels at zero between moves.
            out.append(("p target 0 0", args.pause_s))
        target = f"p target {move.left_rpm} {move.right_rpm}"
        if first and index == 0:
            out += [(target, 0.0), ("p on", move.seconds)]
        else:
            out.append((target, move.seconds))
    for command, _ in out:
        assert len(command) <= CONSOLE_LINE_MAX, command
    return out


def console_script(args: argparse.Namespace, moves: list[Move]) -> Script:
    """The whole run for a finite --repeat (1 pass by default)."""
    script = header(args) + cycle(args, moves, first=True)
    for _ in range(max(1, args.repeat) - 1):
        script += cycle(args, moves, first=False)
    return script + FOOTER


def run_commands(args: argparse.Namespace, moves: list[Move]):
    """Yield (command, wait, loop number) for the real run; --repeat 0 never ends."""
    for command, wait in header(args):
        yield command, wait, 0
    loop = 0
    while args.repeat == 0 or loop < args.repeat:
        loop += 1
        for command, wait in cycle(args, moves, first=loop == 1):
            yield command, wait, loop
    for command, wait in FOOTER:
        yield command, wait, loop


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", default="COM39", help="CH340 COM port (default COM39)")
    parser.add_argument("--baud", type=int, default=921600)
    parser.add_argument("--route", choices=ROUTES, default="demo",
                        help="forward | reverse | left | right | demo (thẳng-trái-thẳng-phải-thẳng)"
                             " | square (4 cạnh, rẽ trái)"
                             " | tour (thẳng, trái 90°, thẳng, phải 90°, thẳng, quay 180°)")
    parser.add_argument("--speed-rpm", type=int, default=150,
                        help="đi thẳng, RPM (150 = 30%%; mặc định 150)")
    parser.add_argument("--forward-s", type=float, default=1.0, help="thời gian mỗi đoạn thẳng (s)")
    parser.add_argument("--turn-rpm", type=int, default=200,
                        help="bánh ngoài khi rẽ, RPM (200 = 40%%; mặc định 200)")
    parser.add_argument("--turn-s", type=float, default=0.8,
                        help="thời gian rẽ (s); chỉnh tới khi được khoảng 90 độ")
    parser.add_argument("--rotate180-s", type=float, default=None,
                        help="thời gian quay 180° (s); mặc định 2 x turn-s")
    parser.add_argument("--turn-mode", choices=("spin", "arc"), default="spin",
                        help="spin: xoay tại chỗ (L=-R); arc: quay vòng cung, bánh trong chậm")
    parser.add_argument("--arc-inner", type=float, default=0.2,
                        help="arc: tốc độ bánh trong = tỉ lệ này x turn-rpm (mặc định 0.2)")
    parser.add_argument("--pause-s", type=float, default=0.4, help="nghỉ giữa các động tác (s)")
    parser.add_argument("--repeat", type=int, default=1,
                        help="số vòng lặp lộ trình (mặc định 1); 0 = lặp mãi tới khi Ctrl+C")
    parser.add_argument("--kp", type=float, default=0.02, help="Kp gửi trước khi chạy")
    parser.add_argument("--dry-run", action="store_true", help="chỉ in lệnh, không mở cổng COM")
    parser.add_argument("--yes", action="store_true", help="bỏ qua câu hỏi xác nhận")
    args = parser.parse_args(argv)
    for name in ("speed_rpm", "turn_rpm"):
        if not 1 <= getattr(args, name) <= MAX_RPM:
            parser.error(f"--{name.replace('_', '-')} must be 1..{MAX_RPM}")
    if args.rotate180_s is not None and not 0 < args.rotate180_s <= 10:
        parser.error("--rotate180-s must be in (0, 10] seconds")
    for name in ("forward_s", "turn_s"):
        if not 0 < getattr(args, name) <= 10:
            parser.error(f"--{name.replace('_', '-')} must be in (0, 10] seconds")
    if not 0 <= args.pause_s <= 5:
        parser.error("--pause-s must be 0..5")
    if not 0 <= args.arc_inner < 1:
        parser.error("--arc-inner must be in [0, 1)")
    if not 0 <= args.repeat <= 100:
        parser.error("--repeat must be 0..100 (0 = until Ctrl+C)")
    if not 0 < args.kp <= 0.05:
        parser.error("--kp must be in (0, 0.05]")
    return args


def print_plan(args: argparse.Namespace, moves: list[Move]) -> None:
    loops = "lặp mãi tới khi Ctrl+C" if args.repeat == 0 else f"{args.repeat} vòng"
    print(f"Route {args.route}, turn {args.turn_mode}, Kp {args.kp:.4f}, {loops}")
    for index, move in enumerate(moves, 1):
        print(f"  {index}. {move.name:9s} L={move.left_rpm:5d} R={move.right_rpm:5d} RPM"
              f"  ({move.left_rpm * 100 // MAX_RPM:4d}% / {move.right_rpm * 100 // MAX_RPM:4d}%)"
              f"  {move.seconds:.2f} s")
    straight_m = args.speed_rpm * 3.141592653589793 * WHEEL_DIAMETER_M / 60 * args.forward_s
    print(f"  Mỗi đoạn thẳng khoảng {straight_m:.2f} m (bánh 65 mm, chưa tính trượt);"
          f" sân 0,90 x 0,64 m")


def echo_replies(port, stop: threading.Event) -> None:
    """Print firmware replies, skipping the 10 Hz encoder stream."""
    buffer = b""
    while not stop.is_set():
        try:
            buffer += port.read(256)
        except OSError:          # SerialException is an OSError; port closed while reading
            return
        *lines, buffer = buffer.split(b"\n")
        for raw in lines:
            line = raw.decode("ascii", "replace").strip()
            if line and "encoder rear" not in line:
                print(f"    [RX] {line}")


def main(argv: list[str] | None = None) -> int:
    # A Windows console in cp1252 cannot print Vietnamese; never let a print stop the run.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)
    moves = build_moves(args)
    print_plan(args, moves)
    if args.dry_run:
        if args.repeat == 0:
            print("(Chỉ in vòng 1 và vòng 2; khi chạy thật sẽ lặp tới khi Ctrl+C)")
            script = header(args) + cycle(args, moves, first=True) + cycle(args, moves, first=False)
        else:
            script = console_script(args, moves)
        for command, wait in script:
            print(f"[TX] {command:24s} wait {wait:.2f} s")
        return 0
    if not args.yes:
        print("Kê bánh lên cho lần đầu. Đóng COM_GUI trước để nhả cổng COM.")
        if input("Gõ RUN để chạy: ").strip().upper() != "RUN":
            print("Đã huỷ.")
            return 1

    import serial  # pyserial; imported here so --dry-run and the tests need no port

    stop_echo = threading.Event()
    try:
        with serial.Serial(args.port, args.baud, timeout=0.1, write_timeout=1.0) as port:
            reader = threading.Thread(target=echo_replies, args=(port, stop_echo), daemon=True)
            reader.start()
            try:
                shown = 0
                for command, wait, loop in run_commands(args, moves):
                    if loop != shown and loop > 0:
                        shown = loop
                        total = "∞" if args.repeat == 0 else args.repeat
                        print(f"--- Vòng {loop}/{total} (Ctrl+C để dừng) ---")
                    port.write(f"{command}\r\n".encode("ascii"))
                    port.flush()
                    print(f"[TX] {command}")
                    time.sleep(wait)
                time.sleep(0.2)
                print("Xong: P đã tắt, xe dừng.")
                return 0
            except KeyboardInterrupt:
                print("\nCtrl+C: dừng xe.")
                return 130
            finally:
                for command in ("p off", "stop"):
                    try:
                        port.write(f"{command}\r\n".encode("ascii"))
                        port.flush()
                    except (serial.SerialException, OSError):
                        pass
                stop_echo.set()
                reader.join(timeout=0.5)
    except (serial.SerialException, OSError) as exc:
        print(f"Lỗi UART: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
