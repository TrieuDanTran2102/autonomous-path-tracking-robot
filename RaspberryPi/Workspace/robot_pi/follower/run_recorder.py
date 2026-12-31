"""One CSV per mission run: pose, follower decision and wheel command every control tick.

Recording never stops the vehicle: any OSError turns the recorder off and is reported
in `fault`.
"""

from __future__ import annotations

import csv
import logging
import math
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from robot_pi.follower.run_report import new_run_id

log = logging.getLogger("mission")
COLUMNS = ("t_s", "x_m", "y_m", "heading_deg", "quality", "mode", "waypoint",
           "distance_m", "heading_error_deg", "left_pct", "right_pct",
           # last raw camera pose and source health; x_m, y_m, heading_deg are what was steered by
           "camera_x_m", "camera_y_m", "camera_heading_deg", "camera_age_ms", "gyro_ok", "wheel_ok",
           # newest STM32 rear-wheel telemetry (5 Hz, so one sample spans several ticks; a changed
           # wheel_sample is a new one): measured speed in m/s and the PWM percent the firmware applies
           "wheel_sample", "wheel_age_ms", "rl_mps", "rr_mps",
           "pwm_fl_pct", "pwm_fr_pct", "pwm_rl_pct", "pwm_rr_pct",
           # the follower's learned TURN early-exit angle for this error's direction
           "coast_deg")


def _rounded(value: float | None, digits: int):
    return "" if value is None else round(value, digits)


def _wheel_cells(wheels: dict | None) -> list:
    """The eight wheel columns of one row; empty when the STM32 sent no fresh sample."""
    if not wheels:
        return [""] * 8
    speed = wheels.get("wheel_speed_mps") or {}
    pwm = wheels.get("applied_pwm") or {}       # None for firmware that reports no PWM
    return [wheels.get("sample_id", ""), wheels.get("age_ms", ""),
            *(_rounded(speed.get(wheel), 3) for wheel in ("RL", "RR")),
            *(pwm.get(wheel, "") for wheel in ("FL", "FR", "RL", "RR"))]


class RunRecorder:
    def __init__(self, directory: Path | None, digest: str,
                 waypoints: Sequence[tuple[float, float]], start_pose: tuple[float, float],
                 clock: Callable[[], float] = time.monotonic, run_id: str | None = None):
        self.fault: str | None = None
        self.path: Path | None = None
        self._file = None
        self._writer = None
        self._clock = clock
        self._started = clock()
        if directory is None:
            return
        try:
            directory = Path(directory)
            directory.mkdir(parents=True, exist_ok=True)
            stem = run_id or new_run_id(digest)
            # The plan starts where the vehicle started, as the follower drives from there.
            with (directory / f"{stem}_waypoints.csv").open("w", newline="",
                                                            encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(("index", "x_m", "y_m"))
                writer.writerow(("start", round(start_pose[0], 4), round(start_pose[1], 4)))
                for index, (x, y) in enumerate(waypoints):
                    writer.writerow((index, x, y))
            self.path = directory / f"{stem}.csv"
            self._file = self.path.open("w", newline="", encoding="utf-8")
            self._writer = csv.writer(self._file)
            self._writer.writerow(COLUMNS)
            log.info("Mission log: %s", self.path)
        except OSError as exc:
            self._fail(exc)

    def record(self, pose: dict, quality, command, info: dict, wheels: dict | None = None) -> None:
        if self._writer is None:
            return
        try:
            self._writer.writerow((
                round(self._clock() - self._started, 3),
                round(pose["x_m"], 4), round(pose["y_m"], 4),
                round(math.degrees(pose["heading_rad"]), 2),
                "" if quality is None else quality,
                command.mode or "", command.waypoint_index,
                "" if command.distance_m is None else round(command.distance_m, 4),
                "" if command.heading_error_rad is None
                else round(math.degrees(command.heading_error_rad), 2),
                command.left, command.right,
                _rounded(info["camera_x_m"], 4), _rounded(info["camera_y_m"], 4),
                "" if info["camera_heading_rad"] is None
                else round(math.degrees(info["camera_heading_rad"]), 2),
                *("" if info[name] is None else int(info[name])
                  for name in ("camera_age_ms", "gyro_ok", "wheel_ok")),
                *_wheel_cells(wheels),
                "" if command.coast_deg is None else round(command.coast_deg, 1)))
        except OSError as exc:
            self._fail(exc)

    def close(self, state: str, reason: str) -> None:
        if self._file is None:
            return
        try:
            self._file.write(f"# end,{state},{reason}\n")
            self._file.close()
        except OSError as exc:
            self._fail(exc)
        self._file = self._writer = None

    def _fail(self, exc: OSError) -> None:
        self.fault = str(exc)
        log.error("Mission log disabled: %s", exc)
        if self._file is not None:
            try:
                self._file.close()
            except OSError:
                pass
        self._file = self._writer = None
