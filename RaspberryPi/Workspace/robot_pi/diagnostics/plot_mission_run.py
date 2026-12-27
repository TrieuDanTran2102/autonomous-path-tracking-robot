"""Plot one mission run log (planned path vs driven path) and print the tracking errors.

    python -m robot_pi.diagnostics.plot_mission_run ~/.local/state/robot-pi/mission_runs/run_X.csv
    python -m robot_pi.diagnostics.plot_mission_run --latest

Reads run_X.csv and run_X_waypoints.csv, writes run_X.svg next to them.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import sys
from pathlib import Path

from robot_pi.app.paths import MISSION_RUN_LOG_DIR
from robot_pi.follower.run_plot import summary, write_svg


def load_run(run_csv: Path) -> tuple[list[tuple[float, float]], list[dict], str]:
    waypoints_csv = run_csv.with_name(run_csv.stem + "_waypoints.csv")
    with waypoints_csv.open(encoding="utf-8") as stream:
        plan = [(float(row["x_m"]), float(row["y_m"])) for row in csv.DictReader(stream)]
    rows, ending = [], "no end line (Pi stopped while recording?)"
    with run_csv.open(encoding="utf-8") as stream:
        lines = []
        for line in stream:
            if line.startswith("# end,"):
                ending = line.strip()[len("# end,"):]
            else:
                lines.append(line)
    rows = list(csv.DictReader(lines))
    return plan, rows, ending


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_csv", nargs="?", type=Path)
    parser.add_argument("--latest", action="store_true",
                        help=f"newest run in {MISSION_RUN_LOG_DIR}")
    args = parser.parse_args(argv)
    if args.latest:
        runs = sorted(p for p in MISSION_RUN_LOG_DIR.glob("run_*.csv")
                      if not p.stem.endswith("_waypoints"))
        if not runs:
            print(f"No run logs in {MISSION_RUN_LOG_DIR}", file=sys.stderr)
            return 2
        run_csv = runs[-1]
    elif args.run_csv is not None:
        run_csv = args.run_csv
    else:
        parser.error("give a run CSV or --latest")
    plan, rows, ending = load_run(run_csv)
    driven = [(float(r["x_m"]), float(r["y_m"])) for r in rows]
    stats = summary(plan, driven)
    duration = float(rows[-1]["t_s"]) if rows else 0.0
    turns = sum(1 for a, b in itertools.pairwise(rows)
                if a["mode"] != "TURN" and b["mode"] == "TURN")
    svg = run_csv.with_suffix(".svg")
    write_svg(svg, plan, driven,
              f"{run_csv.stem}: {ending}, t={duration:.1f} s, "
              f"CTE max={stats['cte_max_m'] * 100:.1f} cm, end={stats['end_error_m'] * 100:.1f} cm")
    print(f"Run           : {run_csv}")
    print(f"End           : {ending}")
    print(f"Duration      : {duration:.1f} s, {len(rows)} ticks, {turns} turns")
    print(f"Cross-track   : max {stats['cte_max_m'] * 100:.1f} cm, "
          f"mean {stats['cte_mean_m'] * 100:.1f} cm")
    print(f"End error     : {stats['end_error_m'] * 100:.1f} cm")
    print(f"Plot          : {svg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
