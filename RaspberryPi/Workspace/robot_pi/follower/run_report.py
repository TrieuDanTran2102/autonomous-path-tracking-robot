"""The report of one finished mission run: CSV, waypoints, SVG plot and a JSON summary.

A run `run_<date>_<time>_<hash8>` owns up to four files in the mission log folder:

    <id>.csv            every control tick (RunRecorder)
    <id>_waypoints.csv  start pose and waypoints (RunRecorder)
    <id>.svg            planned path against driven path (the plot_mission_run plot)
    <id>_report.json    state, reason and the numbers plot_mission_run prints

The JSON is written last and atomically, so a run is listed by `RunArchive` only once every
other file is complete. `RunArchive` is what the HTTP server uses to hand the files to the PC.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path

from robot_pi.follower.run_plot import summary, write_svg

log = logging.getLogger("mission")

SCHEMA = 1
RUN_ID = re.compile(r"run_\d{8}_\d{6}_[0-9a-f]{8}")
CSV_SUFFIX, WAYPOINTS_SUFFIX, SVG_SUFFIX, REPORT_SUFFIX = (
    ".csv", "_waypoints.csv", ".svg", "_report.json")
FILE_SUFFIXES = (CSV_SUFFIX, WAYPOINTS_SUFFIX, SVG_SUFFIX, REPORT_SUFFIX)
MAX_LISTED = 50
CONTENT_TYPES = {CSV_SUFFIX: "text/csv", WAYPOINTS_SUFFIX: "text/csv",
                 SVG_SUFFIX: "image/svg+xml", REPORT_SUFFIX: "application/json"}


def new_run_id(digest: str, now: datetime | None = None) -> str:
    return f"run_{(now or datetime.now()):%Y%m%d_%H%M%S}_{digest[:8]}"


def load_run(run_csv: Path) -> tuple[list[tuple[float, float]], list[dict], str]:
    """The plan (start pose first), the CSV rows and the `# end,...` line of a run."""
    waypoints_csv = run_csv.with_name(run_csv.stem + "_waypoints.csv")
    with waypoints_csv.open(encoding="utf-8") as stream:
        plan = [(float(row["x_m"]), float(row["y_m"])) for row in csv.DictReader(stream)]
    ending = "no end line (Pi stopped while recording?)"
    with run_csv.open(encoding="utf-8") as stream:
        lines = []
        for line in stream:
            if line.startswith("# end,"):
                ending = line.strip()[len("# end,"):]
            else:
                lines.append(line)
    return plan, list(csv.DictReader(lines)), ending


def run_metrics(plan, rows: list[dict]) -> dict | None:
    """What plot_mission_run prints; None when the run recorded no tick."""
    if not rows:
        return None
    driven = [(float(r["x_m"]), float(r["y_m"])) for r in rows]
    turns = sum(1 for a, b in itertools.pairwise(rows)
                if a["mode"] != "TURN" and b["mode"] == "TURN")
    return {"duration_s": float(rows[-1]["t_s"]), "ticks": len(rows), "turns": turns,
            **summary(plan, driven)}


def plot_title(run_csv: Path, ending: str, metrics: dict) -> str:
    return (f"{run_csv.stem}: {ending}, t={metrics['duration_s']:.1f} s, "
            f"CTE max={metrics['cte_max_m'] * 100:.1f} cm, "
            f"end={metrics['end_error_m'] * 100:.1f} cm")


def write_run_plot(run_csv: Path, plan, rows: list[dict], ending: str, metrics: dict) -> Path:
    svg = run_csv.with_suffix(SVG_SUFFIX)
    driven = [(float(r["x_m"]), float(r["y_m"])) for r in rows]
    write_svg(svg, plan, driven, plot_title(run_csv, ending, metrics))
    return svg


def write_run_report(directory: Path, run_id: str, status: dict, waypoints,
                     recorder_fault: str | None = None) -> Path:
    """Plot the run if it recorded anything, then write `<id>_report.json`. Returns its path."""
    run_csv = directory / f"{run_id}{CSV_SUFFIX}"
    report = {
        "schema": SCHEMA, "run_id": run_id,
        "state": status.get("state"), "reason": status.get("reason"),
        "stop_confirmed": status.get("stop_confirmed"),
        "mission_sha256": status.get("mission_sha256"),
        "pose_source": status.get("pose_source"),
        "waypoint_count": status.get("waypoint_count"),
        "waypoint_index": status.get("waypoint_index"),
        "started_at_ms": status.get("started_at_ms"),
        "ended_at_ms": status.get("ended_at_ms"),
        "waypoints": [{"x_m": x, "y_m": y} for x, y in waypoints],
        "recorder_fault": recorder_fault,
        "start_pose": None, "end_line": None, "metrics": None, "plot": False,
        "report_error": None,
    }
    try:
        if run_csv.exists() and run_csv.with_name(f"{run_id}{WAYPOINTS_SUFFIX}").exists():
            plan, rows, ending = load_run(run_csv)
            report["end_line"] = ending
            report["start_pose"] = {"x_m": plan[0][0], "y_m": plan[0][1]}
            report["metrics"] = run_metrics(plan, rows)
            if report["metrics"] is not None:
                write_run_plot(run_csv, plan, rows, ending, report["metrics"])
                report["plot"] = True
    except (OSError, ValueError, KeyError, IndexError) as exc:
        report["report_error"] = f"{type(exc).__name__}: {exc}"
        log.error("Mission report for %s is incomplete: %s", run_id, exc)
    path = directory / f"{run_id}{REPORT_SUFFIX}"
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
    return path


class RunArchive:
    """Read-only view of the finished, reported runs in the mission log folder."""

    def __init__(self, directory: Path) -> None:
        self._directory = Path(directory)

    def list_runs(self, limit: int = MAX_LISTED) -> list[str]:
        """Run ids, newest first."""
        ids = (path.name[:-len(REPORT_SUFFIX)] for path in self._directory.glob("run_*_report.json"))
        return sorted((run for run in ids if RUN_ID.fullmatch(run)), reverse=True)[:limit]

    def manifest(self, run_id: str) -> dict | None:
        if not RUN_ID.fullmatch(run_id) or not self._path(run_id, REPORT_SUFFIX).is_file():
            return None
        files = []
        for suffix in FILE_SUFFIXES:
            path = self._path(run_id, suffix)
            if path.is_file():
                data = path.read_bytes()
                files.append({"name": path.name, "size": len(data),
                              "sha256": hashlib.sha256(data).hexdigest()})
        return {"run_id": run_id, "files": files}

    def read(self, run_id: str, name: str) -> tuple[bytes, str] | None:
        """(content, content type) of one file of a reported run, or None."""
        if not RUN_ID.fullmatch(run_id) or not name.startswith(run_id):
            return None
        for suffix in FILE_SUFFIXES:
            if name == f"{run_id}{suffix}":
                if not self._path(run_id, REPORT_SUFFIX).is_file():
                    return None
                try:
                    return self._path(run_id, suffix).read_bytes(), CONTENT_TYPES[suffix]
                except OSError:
                    return None
        return None

    def _path(self, run_id: str, suffix: str) -> Path:
        return self._directory / f"{run_id}{suffix}"
