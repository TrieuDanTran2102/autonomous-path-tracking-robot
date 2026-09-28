"""Summarize key path-tracking metrics from a telemetry CSV file."""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("telemetry_csv", type=Path)
    args = parser.parse_args()

    with args.telemetry_csv.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise SystemExit("Telemetry file is empty")

    errors = [abs(float(row["cross_track_error_m"])) for row in rows]
    duration_s = (int(rows[-1]["timestamp_ms"]) - int(rows[0]["timestamp_ms"])) / 1000.0
    final_dx = float(rows[-1]["target_x_m"]) - float(rows[-1]["x_m"])
    final_dy = float(rows[-1]["target_y_m"]) - float(rows[-1]["y_m"])

    print(f"samples={len(rows)}")
    print(f"duration_s={duration_s:.3f}")
    print(f"cross_track_mean_m={sum(errors) / len(errors):.4f}")
    print(f"cross_track_max_m={max(errors):.4f}")
    print(f"cross_track_rmse_m={math.sqrt(sum(value * value for value in errors) / len(errors)):.4f}")
    print(f"final_position_error_m={math.hypot(final_dx, final_dy):.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
