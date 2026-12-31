"""Plot one mission run log (planned path vs driven path) and print the tracking errors.

    python -m robot_pi.diagnostics.plot_mission_run ~/.local/state/robot-pi/mission_runs/run_X.csv
    python -m robot_pi.diagnostics.plot_mission_run --latest

Reads run_X.csv and run_X_waypoints.csv, writes run_X.svg next to them.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from robot_pi.app.paths import MISSION_RUN_LOG_DIR
from robot_pi.follower.run_report import load_run, run_metrics, write_run_plot

# `load_run` stays importable from here: tests and notebooks use this path.
__all__ = ["load_run", "main"]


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
    stats = run_metrics(plan, rows)
    if stats is None:
        print(f"{run_csv} recorded no tick: nothing to plot", file=sys.stderr)
        return 2
    svg = write_run_plot(run_csv, plan, rows, ending, stats)
    print(f"Run           : {run_csv}")
    print(f"End           : {ending}")
    print(f"Duration      : {stats['duration_s']:.1f} s, {stats['ticks']} ticks, "
          f"{stats['turns']} turns")
    print(f"Cross-track   : max {stats['cte_max_m'] * 100:.1f} cm, "
          f"mean {stats['cte_mean_m'] * 100:.1f} cm")
    print(f"End error     : {stats['end_error_m'] * 100:.1f} cm")
    print(f"Plot          : {svg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
