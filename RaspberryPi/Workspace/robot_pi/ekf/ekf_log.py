"""Record the filter's raw inputs and estimate so the noise can be tuned offline.

One JSON line per event, outside the source tree, beside `pose_sessions/`:

    ekf_runs/<run_id>/ekf.jsonl

    {"k":"start", "wall_ms", "config":{...}}               first line, the config in force
    {"k":"gyro",  "at", "gz"}                              rad/s, as the filter received it
    {"k":"wheel", "at", "rl", "rr"}                        m/s
    {"k":"pose",  "at", "id", "epoch", "x", "y", "h", "q", "outcome"}
    {"k":"event", "at", "what"}                            a pose the gate rejected or a restart
    {"k":"estimate", "at", "x","y","h","v","usable","gyro","wheel","camera",
                     "age_ms","camera_age_ms","sigma":[x,y,h,v]}      at 10 Hz

`at` is the Pi's monotonic receive time. Like `PoseStore`, recording must never block or
break the filter: every file error is absorbed, logged once per transition, and surfaced
through `ok`. The size limits are provisional (about 2 hours at the expected event rate).
"""

from __future__ import annotations

import dataclasses
import json
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

from robot_pi.ekf.ekf_config import EkfConfig
from robot_pi.ekf.ekf_core import Estimate, POSE_ACCEPTED, POSE_REINITIALIZED
from robot_pi.pose.pose_intake import PoseSample

log = logging.getLogger(__name__)

EKF_RUNS_DIR = "ekf_runs"
LOG_FILE = "ekf.jsonl"
# Provisional guesses, not measured.
MAX_RUN_BYTES = 50 * 1024 * 1024
MAX_RUNS_KEPT = 5
ESTIMATE_PERIOD_S = 0.1
FLUSH_PERIOD_S = 1.0
RETRY_PERIOD_S = 5.0


def _number(value: float) -> float:
    return round(value, 6)


class EkfRecorder:
    """`data_root` is the ArUco data directory, or None when there is none (then nothing is
    recorded and `ok` is false). `opener` replaces `open` so tests can inject a failing disk."""

    def __init__(self, data_root: Path | None, config: EkfConfig | None = None, *,
                 wall_clock: Callable[[], float] = time.time,
                 monotonic: Callable[[], float] = time.monotonic,
                 max_run_bytes: int = MAX_RUN_BYTES, max_runs: int = MAX_RUNS_KEPT,
                 opener: Callable = open):
        self._base = None if data_root is None else Path(data_root) / EKF_RUNS_DIR
        self._config = config or EkfConfig()
        self._wall_clock = wall_clock
        self._monotonic = monotonic
        self._max_bytes = max_run_bytes
        self._max_runs = max_runs
        self._open = opener
        self._lock = threading.Lock()
        self._file = None
        self._dir: Path | None = None
        self._bytes = 0
        self._truncated = False
        self._fault = self._base is None
        self._retry_at = 0.0
        self._last_estimate_at: float | None = None
        self._last_flush = 0.0
        if self._fault:
            log.warning("EKF recording is off: no usable ArUco data directory")

    @property
    def ok(self) -> bool:
        return not self._fault and not self._truncated

    @property
    def directory(self) -> Path | None:
        return self._dir

    # -- calls from EkfRunner ------------------------------------------------------

    def gyro(self, at: float, gz_rad_s: float) -> None:
        self._write({"k": "gyro", "at": _number(at), "gz": _number(gz_rad_s)})

    def wheel(self, at: float, left_mps: float, right_mps: float) -> None:
        self._write({"k": "wheel", "at": _number(at),
                     "rl": _number(left_mps), "rr": _number(right_mps)})

    def pose(self, at: float, sample: PoseSample, outcome: str) -> None:
        self._write({"k": "pose", "at": _number(at), "id": sample.sample_id,
                     "epoch": sample.camera_session_epoch, "x": _number(sample.x_m),
                     "y": _number(sample.y_m), "h": _number(sample.heading_rad),
                     "q": _number(sample.quality), "outcome": outcome})
        if outcome not in (POSE_ACCEPTED,):
            what = "restarted_from_camera" if outcome == POSE_REINITIALIZED else outcome
            self._write({"k": "event", "at": _number(at), "what": what})

    def estimate(self, at: float, estimate: Estimate, sigma) -> None:
        if self._last_estimate_at is not None and at - self._last_estimate_at < ESTIMATE_PERIOD_S:
            return
        self._last_estimate_at = at
        self._write({
            "k": "estimate", "at": _number(at), "x": _number(estimate.x_m),
            "y": _number(estimate.y_m), "h": _number(estimate.heading_rad),
            "v": _number(estimate.v_mps), "usable": estimate.usable,
            "gyro": estimate.gyro_ok, "wheel": estimate.wheel_ok, "camera": estimate.camera_ok,
            "age_ms": estimate.age_ms, "camera_age_ms": estimate.camera_age_ms,
            "sigma": [_number(value) for value in (sigma or ())],
        })

    def flush(self) -> None:
        with self._lock:
            self._flush_locked()

    def close(self) -> None:
        with self._lock:
            self._flush_locked()
            self._close_file()

    # -- internals (lock held where noted) -------------------------------------------

    def _write(self, entry: dict) -> None:
        if self._base is None:
            return
        with self._lock:
            if self._truncated:
                return
            now = self._monotonic()
            if self._file is None and not self._begin_locked(now):
                return
            line = json.dumps(entry, separators=(",", ":")) + "\n"
            size = len(line.encode("utf-8"))
            if self._bytes + size > self._max_bytes:
                self._truncated = True
                log.warning("EKF run log reached %d bytes; no more is recorded for this run",
                            self._max_bytes)
                self._flush_locked()
                return
            try:
                self._file.write(line)
                self._bytes += size
                if now - self._last_flush >= FLUSH_PERIOD_S:
                    self._flush_locked()
                self._recovered()
            except OSError as exc:
                self._failed(exc, now)

    def _begin_locked(self, now: float) -> bool:
        """Open the run file, at most once per RETRY_PERIOD_S while the disk is failing."""
        if now < self._retry_at:
            return False
        try:
            if self._dir is None:
                stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(self._wall_clock()))
                self._dir = self._base / f"run-{stamp}"
            self._dir.mkdir(parents=True, exist_ok=True)
            fresh = not (self._dir / LOG_FILE).exists()
            self._file = self._open(self._dir / LOG_FILE, "a", encoding="utf-8")
            self._bytes = (self._dir / LOG_FILE).stat().st_size
            if fresh:
                header = json.dumps({"k": "start", "wall_ms": int(self._wall_clock() * 1000),
                                     "config": dataclasses.asdict(self._config)},
                                    separators=(",", ":")) + "\n"
                self._file.write(header)
                self._bytes += len(header.encode("utf-8"))
                self._prune(keep=self._dir.name)
            self._last_flush = now
            self._recovered()
            return True
        except OSError as exc:
            self._failed(exc, now)
            return False

    def _flush_locked(self) -> None:
        if self._file is None:
            return
        try:
            self._file.flush()
            self._last_flush = self._monotonic()
        except OSError as exc:
            self._failed(exc, self._monotonic())

    def _failed(self, exc: OSError, now: float) -> None:
        self._close_file()
        self._retry_at = now + RETRY_PERIOD_S
        if not self._fault:
            self._fault = True
            log.warning("EKF recording failed; the filter keeps running: %s", exc)

    def _recovered(self) -> None:
        if self._fault and self._base is not None:
            self._fault = False
            log.info("EKF recording is writing again")

    def _close_file(self) -> None:
        handle, self._file = self._file, None
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass

    def _prune(self, keep: str) -> None:
        """Delete the oldest runs this recorder created once more than the limit exist."""
        try:
            runs = []
            for directory in self._base.iterdir():
                if directory.name.startswith("run-") and (directory / LOG_FILE).is_file():
                    runs.append(directory)
            runs.sort(key=lambda path: path.name)
            excess = len(runs) - self._max_runs
            for directory in runs:
                if excess <= 0:
                    break
                if directory.name != keep:
                    shutil.rmtree(directory, ignore_errors=True)
                    excess -= 1
        except OSError:
            log.warning("EKF run cleanup failed", exc_info=True)
