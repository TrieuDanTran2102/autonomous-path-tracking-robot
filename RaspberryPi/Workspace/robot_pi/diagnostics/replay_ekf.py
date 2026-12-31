"""Replay an EKF run log through the filter, offline: no Pi, UART or camera needed.

    python -m robot_pi.diagnostics.replay_ekf <ekf.jsonl> [--set name=value ...] [--lag-scan]

`--set` overrides one EkfConfig value (e.g. --set pose_xy_noise_m=0.03) so noise can be
tuned against a real drive. The log holds each camera pose at its Pi receive time and the
replay moves it earlier by the config's `pose_delay_ms`, as the live filter does (`--set
pose_delay_ms=0` replays without compensation). `--lag-scan` replays with the poses moved
earlier by 0..300 ms and prints the residual for each: with the robot moving, the smallest
residual points at the pose delay to configure. A stationary robot gives no information.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import sys
from pathlib import Path

from robot_pi.ekf.ekf_config import EkfConfig
from robot_pi.ekf.ekf_core import (POSE_ACCEPTED, POSE_REINITIALIZED, POSE_REJECTED,
                                   PositionFilter, wrap_angle)

LAG_SCAN_MS = (0, 25, 50, 75, 100, 150, 200, 300)


def read_log(lines) -> tuple[dict, list[dict]]:
    """The config recorded in the log (empty when absent) and its input events."""
    config: dict = {}
    events = []
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            raise ValueError(f"line {number} is not JSON") from None
        if entry.get("k") == "start":
            config = entry.get("config", {})
        elif entry.get("k") in ("gyro", "wheel", "pose"):
            events.append(entry)
    return config, events


def config_from(recorded: dict, overrides: dict | None = None) -> EkfConfig:
    known = {field.name for field in dataclasses.fields(EkfConfig)}
    values = {key: value for key, value in recorded.items() if key in known}
    for key, value in (overrides or {}).items():
        if key not in known:
            raise ValueError(f"unknown config name: {key}")
        values[key] = value
    return EkfConfig(**values)


def replay(events: list[dict], config: EkfConfig, pose_delay_s: float | None = None) -> dict:
    """Run the events through a fresh filter; returns counts and how far the estimate sat
    from each camera pose it was about to accept (the innovation). Poses are moved earlier by
    `pose_delay_s`, by default the config's `pose_delay_ms`."""
    if pose_delay_s is None:
        pose_delay_s = config.pose_delay_ms / 1000.0
    def when(event):
        return event["at"] - (pose_delay_s if event["k"] == "pose" else 0.0)

    ordered = sorted(events, key=lambda event: (when(event), event["k"] != "gyro"))
    ekf = PositionFilter(config)
    outcomes = {POSE_ACCEPTED: 0, POSE_REJECTED: 0, POSE_REINITIALIZED: 0}
    residuals_xy: list[float] = []
    residuals_heading: list[float] = []
    counts = {"gyro": 0, "wheel": 0, "pose": 0}
    for event in ordered:
        at = when(event)
        counts[event["k"]] += 1
        if event["k"] == "gyro":
            ekf.update_yaw_rate(event["gz"], at)
        elif event["k"] == "wheel":
            ekf.update_wheel_speed(event["rl"], event["rr"], at)
        else:
            ekf.predict(at)
            before = ekf.estimate(at)
            outcome = ekf.update_pose(event["x"], event["y"], event["h"], at)
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
            if before is not None and outcome == POSE_ACCEPTED:
                residuals_xy.append(math.hypot(event["x"] - before.x_m, event["y"] - before.y_m))
                residuals_heading.append(abs(wrap_angle(event["h"] - before.heading_rad)))

    def rms(values):
        return math.sqrt(sum(v * v for v in values) / len(values)) if values else None

    span = (ordered[-1]["at"] - ordered[0]["at"]) if ordered else 0.0
    return {
        "duration_s": round(span, 3), "pose_delay_ms": round(pose_delay_s * 1000),
        "events": counts,
        "poses_accepted": outcomes[POSE_ACCEPTED], "poses_rejected": outcomes[POSE_REJECTED],
        "restarts": ekf.reinitializations,
        "rms_xy_m": rms(residuals_xy), "max_xy_m": max(residuals_xy, default=None),
        "rms_heading_rad": rms(residuals_heading),
    }


def lag_scan(events: list[dict], config: EkfConfig) -> list[tuple[int, dict]]:
    return [(delay_ms, replay(events, config, delay_ms / 1000.0)) for delay_ms in LAG_SCAN_MS]


def best_delay_ms(scan: list[tuple[int, dict]]) -> int | None:
    """The scanned delay with the smallest heading residual, or None without any residual."""
    usable = [(result["rms_heading_rad"], delay) for delay, result in scan
              if result["rms_heading_rad"] is not None]
    return min(usable)[1] if usable else None


def _parse_overrides(items: list[str]) -> dict:
    overrides = {}
    for item in items:
        name, _, raw = item.partition("=")
        if not raw:
            raise ValueError(f"--set expects name=value, got {item!r}")
        overrides[name] = int(raw) if raw.isdigit() else float(raw)
    return overrides


def _format(value) -> str:
    return "-" if value is None else f"{value:.4f}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log", type=Path)
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    parser.add_argument("--lag-scan", action="store_true")
    args = parser.parse_args(argv)
    try:
        recorded, events = read_log(args.log.read_text(encoding="utf-8").splitlines())
        config = config_from(recorded, _parse_overrides(args.set))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not events:
        print("error: the log has no gyro, wheel or pose events", file=sys.stderr)
        return 2
    summary = replay(events, config)
    for key, value in summary.items():
        print(f"{key}: {value}")
    if args.lag_scan:
        scan = lag_scan(events, config)
        print("pose delay (ms)  rms_xy_m  rms_heading_rad  rejected")
        for delay_ms, result in scan:
            print(f"{delay_ms:>15}  {_format(result['rms_xy_m']):>8}  "
                  f"{_format(result['rms_heading_rad']):>15}  {result['poses_rejected']:>8}")
        print(f"best pose delay by heading: {best_delay_ms(scan)} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
