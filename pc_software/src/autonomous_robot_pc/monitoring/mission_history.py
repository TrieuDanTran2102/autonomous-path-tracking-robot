"""Mission history of the dashboard: one record per report folder in `mission_reports/`.

No Qt here. `mission_reports.py` saves `<run_id>/` folders from the Pi; this module reads them:

* `classify` turns the Pi's `state` and `reason` into a status and a *source* (who to look at).
  The source is a hint taken from the reason text, not a diagnosis: `pose_unusable` can come
  from the camera, the Wi-Fi or a covered marker.
* the accuracy numbers come from the report (`metrics`, computed by the Pi) and from the run's
  CSV: Hausdorff distance, length ratio and the largest heading error. All of them use the pose
  the vehicle steered by (EKF or camera, see `pose_source`), so they show how well the follower
  did what it believed, not where the vehicle really was.
"""

from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

RUN_ID = re.compile(r"run_(\d{8})_(\d{6})_[0-9a-f]{8}")
SAMPLE_SPACING_M = 0.01      # the plan is sampled this finely to measure distances to it

# Level drives the colour of the status cell: ok, info (operator action), error, unknown.
PC_REASONS = frozenset(("pose_unusable", "camera_session_changed"))
PI_REASONS = frozenset(("ekf_stalled", "ekf_unavailable", "runner_exception", "pi_stopping"))
FOLLOWER_REASONS = frozenset((
    "mission_timeout", "no_progress", "moving_away_from_waypoint", "turning_wrong_way",
    "invalid_pose"))

SOURCE_OPERATOR = "Người vận hành"
SOURCE_PC = "PC (camera, pose)"
SOURCE_PI = "Pi"
SOURCE_STM32 = "STM32 / UART"
SOURCE_FOLLOWER = "Bộ bám đường"
SOURCE_UNKNOWN = "Không rõ"


@dataclass(frozen=True)
class Outcome:
    label: str                 # Hoàn thành, Bị dừng tay, Lỗi, Chưa rõ
    source: str                # who to look at; empty when nothing went wrong
    level: str                 # ok, info, error, unknown
    warning: str | None = None


def classify(state: str | None, reason: str | None, stop_confirmed: bool | None) -> Outcome:
    """Status and source of one run, from the Pi's `state`, `reason` and `stop_confirmed`."""
    reason = reason or ""
    unconfirmed = ("STM32 chưa xác nhận lệnh STOP: kiểm tra xe đã dừng thật"
                   if stop_confirmed is not True else None)
    if state == "DONE":
        return Outcome("Hoàn thành", "", "ok", unconfirmed)
    if state != "STOPPED":
        return Outcome("Chưa rõ", SOURCE_UNKNOWN, "unknown")
    if reason == "operator_stop":
        # The STOP command, not the runner, owns this stop; only a False answer is a warning.
        return Outcome("Bị dừng tay", SOURCE_OPERATOR, "info",
                       unconfirmed if stop_confirmed is False else None)
    if reason in PC_REASONS:
        source = SOURCE_PC
    elif reason in PI_REASONS:
        source = SOURCE_PI
    elif reason == "motor_link_lost" or reason.startswith("uart_"):
        source = SOURCE_STM32
    elif reason in FOLLOWER_REASONS:
        source = SOURCE_FOLLOWER
    else:
        source = SOURCE_UNKNOWN
    return Outcome("Lỗi", source, "error", unconfirmed)


@dataclass(frozen=True)
class MissionRecord:
    run_id: str
    folder: Path
    started_at: datetime | None
    duration_s: float | None
    state: str | None
    reason: str | None
    stop_confirmed: bool | None
    outcome: Outcome
    waypoint_count: int
    waypoints_reached: int
    pose_source: str | None
    mission_sha256: str | None
    end_error_m: float | None = None
    cte_mean_m: float | None = None
    cte_max_m: float | None = None
    hausdorff_m: float | None = None
    length_ratio: float | None = None
    max_heading_error_deg: float | None = None
    turns: int | None = None
    plot_path: Path | None = None
    problems: tuple[str, ...] = ()


def _number(value) -> float | None:
    if type(value) in (int, float) and math.isfinite(value):
        return float(value)
    return None


def _started_at(report: dict, run_id: str) -> datetime | None:
    millis = _number(report.get("started_at_ms"))
    if millis is not None:
        try:
            return datetime.fromtimestamp(millis / 1000)
        except (OverflowError, OSError, ValueError):
            pass
    match = RUN_ID.fullmatch(run_id)
    try:
        return datetime.strptime(match[1] + match[2], "%Y%m%d%H%M%S") if match else None
    except ValueError:
        return None


def _sample(plan: np.ndarray) -> np.ndarray:
    """Points every SAMPLE_SPACING_M along the polyline `plan` (n x 2), ends included."""
    pieces = [plan[:1]]
    for a, b in zip(plan[:-1], plan[1:]):
        steps = max(1, math.ceil(float(np.linalg.norm(b - a)) / SAMPLE_SPACING_M))
        pieces.append(a + (b - a) * (np.arange(1, steps + 1) / steps)[:, None])
    return np.vstack(pieces)


def hausdorff_m(plan, driven) -> float:
    """Largest distance from either path to the other.

    The driven-to-plan half is the biggest cross-track error; the plan-to-driven half also
    catches a segment the vehicle never drove, which the cross-track error cannot see.
    """
    samples = _sample(np.asarray(plan, dtype=float))
    points = _sample(np.asarray(driven, dtype=float))     # a polyline: sparse ticks do not inflate it
    distances = np.linalg.norm(points[:, None, :] - samples[None, :, :], axis=2)
    return float(max(distances.min(axis=1).max(), distances.min(axis=0).max()))


def _path_length(points: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum()) if len(points) > 1 else 0.0


def _csv_metrics(csv_path: Path, report: dict) -> dict:
    """Metrics that need the tick log; empty when the CSV or the start pose is missing."""
    start = report.get("start_pose")
    if not csv_path.is_file() or not isinstance(start, dict):
        return {}
    with csv_path.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(line for line in stream if not line.startswith("#")))
    if not rows:
        return {}
    plan = np.array([[start["x_m"], start["y_m"]]]
                    + [[w["x_m"], w["y_m"]] for w in report["waypoints"]], dtype=float)
    driven = np.array([[float(r["x_m"]), float(r["y_m"])] for r in rows], dtype=float)
    errors = [abs(float(r["heading_error_deg"])) for r in rows if r.get("heading_error_deg")]
    plan_length = _path_length(plan)
    return {
        "hausdorff_m": hausdorff_m(plan, driven),
        "length_ratio": _path_length(driven) / plan_length if plan_length > 0 else None,
        "max_heading_error_deg": max(errors) if errors else None,
    }


def load_record(folder: Path) -> MissionRecord | None:
    """The record of one `<run_id>/` folder; None if the name is not a run id or has no report."""
    folder = Path(folder)
    run_id = folder.name
    if RUN_ID.fullmatch(run_id) is None:
        return None
    report_path = folder / f"{run_id}_report.json"
    if not report_path.is_file():
        return None
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as exc:
        return MissionRecord(
            run_id, folder, _started_at({}, run_id), None, None, None, None,
            Outcome("Báo cáo hỏng", SOURCE_UNKNOWN, "error"), 0, 0, None, None,
            problems=(f"Không đọc được báo cáo: {exc}",))

    problems = []
    for key, text in (("report_error", "Báo cáo của Pi thiếu số liệu"),
                      ("recorder_fault", "Pi không ghi được log")):
        if report.get(key):
            problems.append(f"{text}: {report[key]}")
    metrics = report.get("metrics") if isinstance(report.get("metrics"), dict) else {}
    try:
        extra = _csv_metrics(folder / f"{run_id}.csv", report)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        extra = {}
        problems.append(f"Không tính được số liệu từ CSV: {exc}")

    state, reason = report.get("state"), report.get("reason")
    stop_confirmed = report.get("stop_confirmed")
    count = report.get("waypoint_count")
    count = count if type(count) is int else 0
    index = report.get("waypoint_index")
    index = index if type(index) is int else 0
    duration = _number(metrics.get("duration_s"))
    started_ms, ended_ms = _number(report.get("started_at_ms")), _number(report.get("ended_at_ms"))
    if duration is None and started_ms is not None and ended_ms is not None:
        duration = (ended_ms - started_ms) / 1000
    plot = folder / f"{run_id}.svg"
    turns = metrics.get("turns")
    return MissionRecord(
        run_id, folder, _started_at(report, run_id), duration, state, reason,
        stop_confirmed if isinstance(stop_confirmed, bool) else None,
        classify(state, reason, stop_confirmed if isinstance(stop_confirmed, bool) else None),
        count, count if state == "DONE" else min(index, count), report.get("pose_source"),
        report.get("mission_sha256"),
        end_error_m=_number(metrics.get("end_error_m")),
        cte_mean_m=_number(metrics.get("cte_mean_m")), cte_max_m=_number(metrics.get("cte_max_m")),
        hausdorff_m=extra.get("hausdorff_m"), length_ratio=extra.get("length_ratio"),
        max_heading_error_deg=extra.get("max_heading_error_deg"),
        turns=turns if type(turns) is int else None,
        plot_path=plot if plot.is_file() else None, problems=tuple(problems))


def summary_line(record: MissionRecord) -> str:
    """One sentence for the status bar when a run has just been saved."""
    outcome = record.outcome
    text = f"Mission kết thúc: {outcome.label}"
    if outcome.source and outcome.level == "error":
        text += f" ({outcome.source}: {record.reason})"
    if record.end_error_m is not None:
        text += f", sai số điểm cuối {record.end_error_m * 100:.1f} cm"
    return f"{text} [{record.run_id}]"


class MissionHistory:
    """The records under `root`, loaded once each; `refresh` picks up folders that appeared."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self._records: dict[str, MissionRecord] = {}

    def refresh(self) -> list[MissionRecord]:
        """Load new folders; return them newest first. A folder without a report is retried."""
        try:
            folders = [p for p in self.root.iterdir()
                       if p.is_dir() and RUN_ID.fullmatch(p.name) and p.name not in self._records]
        except OSError:
            return []
        new = []
        for folder in sorted(folders, key=lambda p: p.name, reverse=True):
            record = load_record(folder)
            if record is not None:
                self._records[record.run_id] = record
                new.append(record)
        return new

    def records(self) -> list[MissionRecord]:
        return [self._records[key] for key in sorted(self._records, reverse=True)]
