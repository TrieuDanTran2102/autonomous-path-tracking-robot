"""Write one pose result per row and summarize a complete camera run."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from autonomous_robot_pc.camera.pose_stream import PoseSample, PoseStatus


POSE_LOG_FIELDS = (
    "capture_timestamp_ms",
    "capture_monotonic_ns",
    "has_frame",
    "status",
    "valid",
    "quality",
    "x_m",
    "y_m",
    "heading_rad",
)


class PoseCsvLogger:
    """A fresh CSV per camera session; flush each result for crash tolerance."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = path.open("x", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=POSE_LOG_FIELDS)
        self._writer.writeheader()
        self._file.flush()

    @classmethod
    def start(cls, directory: Path, *, demo: bool) -> PoseCsvLogger:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        prefix = "pose_demo" if demo else "pose_real"
        for suffix in range(100):
            path = directory / f"{prefix}_{stamp}_{suffix:02d}.csv"
            try:
                return cls(path)
            except FileExistsError:
                continue
        raise FileExistsError("Could not allocate a unique pose log name")

    def write(self, sample: PoseSample, *, has_frame: bool) -> None:
        pose = sample.pose if sample.valid else None
        self._writer.writerow(
            {
                "capture_timestamp_ms": sample.capture_timestamp_ms,
                "capture_monotonic_ns": sample.capture_monotonic_ns,
                "has_frame": int(has_frame),
                "status": sample.status.value,
                "valid": int(sample.valid),
                "quality": sample.quality,
                "x_m": "" if pose is None else pose.x_m,
                "y_m": "" if pose is None else pose.y_m,
                "heading_rad": "" if pose is None else pose.heading_rad,
            }
        )
        self._file.flush()

    def close(self) -> None:
        self._file.close()


@dataclass(frozen=True, slots=True)
class PoseRunSummary:
    frame_count: int
    valid_count: int
    duration_s: float
    valid_hz: float
    frame_hz: float

    @property
    def valid_ratio(self) -> float:
        return self.valid_count / self.frame_count if self.frame_count else 0.0


def summarize_pose_csv(path: Path) -> PoseRunSummary:
    """Use only frame rows; loss/offline timer events do not add to frame count."""
    frame_count = 0
    valid_count = 0
    first_ns: int | None = None
    last_ns: int | None = None
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if not set(POSE_LOG_FIELDS).issubset(reader.fieldnames or ()):
            raise ValueError("Not a pose CSV log")
        for row in reader:
            if row["has_frame"] != "1":
                continue
            timestamp_ns = int(row["capture_monotonic_ns"])
            if last_ns is not None and timestamp_ns < last_ns:
                raise ValueError("Frame timestamps are out of order")
            if first_ns is None:
                first_ns = timestamp_ns
            last_ns = timestamp_ns
            frame_count += 1
            valid_count += row["status"] == PoseStatus.VALID.value and row["valid"] == "1"
    duration_s = (last_ns - first_ns) / 1_000_000_000 if frame_count >= 2 else 0.0
    frame_hz = (frame_count - 1) / duration_s if duration_s > 0 else 0.0
    valid_hz = frame_hz * valid_count / frame_count if frame_count else 0.0
    return PoseRunSummary(frame_count, valid_count, duration_s, valid_hz, frame_hz)


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize a camera pose CSV log")
    parser.add_argument("csv_path", type=Path)
    args = parser.parse_args()
    summary = summarize_pose_csv(args.csv_path)
    print(
        f"Frames: {summary.frame_count} | valid: {summary.valid_count} "
        f"({summary.valid_ratio:.1%}) | valid Hz: {summary.valid_hz:.2f} | "
        f"frame Hz: {summary.frame_hz:.2f} | duration: {summary.duration_s:.2f} s"
    )


if __name__ == "__main__":
    main()
