"""Closed-loop simulation of the Pi path follower on a virtual differential-drive car.

PathFollower -> wheel percent -> virtual car (lag, dead band, skid) -> pose -> PathFollower.
No Pi, STM32 or camera is needed. Writes a CSV log and an SVG plot of the run.

    python RaspberryPi/Workspace/test/sim_path_follower.py --path square --size 1.0
    python RaspberryPi/Workspace/test/sim_path_follower.py --points "0,0;1,0;1,1" --noise-cm 1
"""

from __future__ import annotations

import argparse
import csv
import itertools
import math
import random
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from robot_pi.follower.follower_config import FollowerConfig
from robot_pi.follower.path_follower import PathFollower, wrap_angle
from robot_pi.follower.run_plot import summary, write_svg

MAX_RPM = 500.0            # 100 % of a 0x70 command
WHEEL_DIAMETER_M = 0.065
TRACK_M = 0.152            # left-right wheel centre distance (estimate)


def preset(name: str, size: float) -> list[tuple[float, float]]:
    s = size
    shapes = {
        "line": [(0, 0), (s, 0)],
        "square": [(0, 0), (s, 0), (s, s), (0, s), (0, 0)],
        "zigzag": [(0, 0), (s, 0), (s, s / 2), (2 * s, s / 2), (2 * s, s)],
        "triangle": [(0, 0), (s, 0), (s / 2, s * 0.866), (0, 0)],
    }
    return [(float(x), float(y)) for x, y in shapes[name]]


def parse_points(text: str) -> list[tuple[float, float]]:
    points = []
    for part in text.split(";"):
        x, y = part.split(",")
        points.append((float(x), float(y)))
    return points


def simulate(points, cfg: FollowerConfig, args) -> tuple[list[dict], str]:
    rng = random.Random(args.seed)
    x, y = points[0]
    heading = math.radians(args.start_heading_deg)
    vl = vr = 0.0                       # actual wheel surface speeds, m/s
    track = TRACK_M * args.skid
    rpm_to_mps = math.pi * WHEEL_DIAMETER_M / 60.0
    # The first waypoint is the start position; follow the rest.
    targets = points[1:] if len(points) > 1 else points
    follower = PathFollower(targets, cfg, 0.0)
    rows, t, result = [], 0.0, "time_limit"
    sub_steps = 10
    dt = cfg.period_s / sub_steps
    while t < args.max_time_s:
        noise = args.noise_cm / 100.0
        mx = x + rng.gauss(0, noise)
        my = y + rng.gauss(0, noise)
        mh = wrap_angle(heading + rng.gauss(0, math.radians(args.noise_deg)))
        cmd = follower.step(mx, my, mh, t)
        rows.append({"t_s": round(t, 2), "x_m": round(x, 4), "y_m": round(y, 4),
                     "heading_deg": round(math.degrees(heading), 1),
                     "mode": cmd.mode or "", "waypoint": cmd.waypoint_index,
                     "left_pct": cmd.left, "right_pct": cmd.right,
                     "distance_m": "" if cmd.distance_m is None else round(cmd.distance_m, 3),
                     "heading_error_deg": "" if cmd.heading_error_rad is None
                     else round(math.degrees(cmd.heading_error_rad), 1)})
        if cmd.fault:
            result = f"fault: {cmd.fault}"
            break
        if cmd.done:
            result = "done"
            break
        # Undo the wiring signs so the virtual car sees the physical side command.
        left, right = cmd.left, cmd.right
        if cfg.swap_sides:
            left, right = right, left
        left *= cfg.left_sign
        right *= cfg.right_sign
        targets_mps = []
        for pct in (left, right):
            if abs(pct) < args.deadband_pct:
                pct = 0
            targets_mps.append(pct / 100.0 * MAX_RPM * rpm_to_mps * args.speed_scale)
        for _ in range(sub_steps):
            alpha = dt / (args.lag_s + dt)
            vl += (targets_mps[0] - vl) * alpha
            vr += (targets_mps[1] - vr) * alpha
            v = (vl + vr) / 2.0
            w = (vr - vl) / track
            x += v * math.cos(heading) * dt
            y += v * math.sin(heading) * dt
            heading = wrap_angle(heading + w * dt)
        t += cfg.period_s
    return rows, result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    shape = parser.add_mutually_exclusive_group()
    shape.add_argument("--path", choices=("line", "square", "zigzag", "triangle"),
                       default="square")
    shape.add_argument("--points", help='waypoints "x,y;x,y;..." in metres; first = start')
    parser.add_argument("--size", type=float, default=1.0, help="preset size in metres")
    parser.add_argument("--start-heading-deg", type=float, default=0.0)
    parser.add_argument("--noise-cm", type=float, default=0.0, help="camera position noise")
    parser.add_argument("--noise-deg", type=float, default=0.0, help="camera heading noise")
    parser.add_argument("--lag-s", type=float, default=0.15, help="wheel speed time constant")
    parser.add_argument("--deadband-pct", type=float, default=0.0,
                        help="commands below this percent do not move the wheel")
    parser.add_argument("--skid", type=float, default=1.5,
                        help="effective track width factor for a 4-wheel skid-steer car")
    parser.add_argument("--speed-scale", type=float, default=1.0,
                        help="real wheel speed / commanded speed (weak battery < 1)")
    parser.add_argument("--max-time-s", type=float, default=120.0)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", default="sim_out", help="output folder for CSV and SVG")
    for name, default in (("drive", None), ("turn", None), ("min", None), ("max", None)):
        parser.add_argument(f"--{name}-pct", type=int, default=default)
    parser.add_argument("--steer-gain", type=float)
    parser.add_argument("--steer-max-pct", type=int)
    args = parser.parse_args(argv)

    points = parse_points(args.points) if args.points else preset(args.path, args.size)
    overrides = {k: v for k, v in {
        "drive_percent": args.drive_pct, "turn_percent": args.turn_pct,
        "min_percent": args.min_pct, "max_percent": args.max_pct,
        "steer_gain": args.steer_gain, "steer_max_percent": args.steer_max_pct,
        "mission_timeout_s": args.max_time_s + 1}.items() if v is not None}
    cfg = replace(FollowerConfig(), **overrides)

    rows, result = simulate(points, cfg, args)
    stats = summary(points, [(r["x_m"], r["y_m"]) for r in rows])
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = args.path if not args.points else "custom"
    csv_path, svg_path = out / f"sim_{name}.csv", out / f"sim_{name}.svg"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    last = rows[-1]
    title = (f"{name}: {result}, t={last['t_s']} s, CTE max={stats['cte_max_m'] * 100:.1f} cm, "
             f"end={stats['end_error_m'] * 100:.1f} cm")
    write_svg(svg_path, points, [(r["x_m"], r["y_m"]) for r in rows], title)

    turns = sum(1 for a, b in itertools.pairwise(rows) if a["mode"] != "TURN" and b["mode"] == "TURN")
    print(f"Ket qua        : {result}")
    print(f"Thoi gian      : {last['t_s']} s, {len(rows)} chu ky")
    print(f"Sai so ngang   : max {stats['cte_max_m'] * 100:.1f} cm, "
          f"trung binh {stats['cte_mean_m'] * 100:.1f} cm")
    print(f"Sai so diem cuoi: {stats['end_error_m'] * 100:.1f} cm")
    print(f"So lan vao TURN: {turns}")
    print(f"CSV            : {csv_path.resolve()}")
    print(f"Hinh (mo bang trinh duyet): {svg_path.resolve()}")
    return 0 if result == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
