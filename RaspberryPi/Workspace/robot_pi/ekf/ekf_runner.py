"""Feed the Bộ lọc vị trí from the three live sources at a fixed 50 Hz.

Each step gathers every new event (gz, camera pose, wheel speed), sorts them by the time they
happened, and applies them in that order, so the sources need no shared clock beyond the Pi's
own. That time is the Pi receive time, except for the camera pose, which is `pose_delay_ms`
older: the camera saw the robot before the pose reached the Pi. A pose therefore lands in the
past, so the runner keeps a short journal of applied events with the filter state before each,
rolls back to just before the pose, applies it and replays what came after.
Sources are plain callables, so tests need no UART, HTTP or camera:

    pose_source(last_id)  -> [PoseSample]      PoseIntake.samples_since
    imu_source(last_id)   -> [ImuSample]       UartProtocol.imu_samples_since
    wheel_source()        -> dict | None       UartProtocol.read_motor_telemetry

A fault in the filter or in a recorder is logged and never raised: the filter must not take
the Pi down or touch motor safety.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from robot_pi.ekf.ekf_config import EkfConfig
from robot_pi.ekf.ekf_core import Estimate, PositionFilter

log = logging.getLogger(__name__)

STEP_PERIOD_S = 0.02            # 50 Hz
HISTORY_MARGIN_S = 0.5          # journal length beyond the pose delay
_GYRO, _WHEEL, _POSE = 0, 1, 2  # tie-break at the same receive time: gz, wheel, then pose


class _Entry:
    """One applied event, with the filter state from just before it."""

    __slots__ = ("key", "kind", "payload", "before", "fresh")

    def __init__(self, key: tuple, kind: str, payload):
        self.key = key            # (event time, tie-break order)
        self.kind = kind
        self.payload = payload
        self.before = None
        self.fresh = True         # not yet seen by the recorder


class EkfRunner:
    """`recorder` (optional, see ekf_log.EkfRecorder) is told what the filter saw and did."""

    def __init__(self, pose_source: Callable, imu_source: Callable, wheel_source: Callable,
                 *, config: EkfConfig | None = None,
                 clock: Callable[[], float] = time.monotonic, recorder=None):
        self._pose_source = pose_source
        self._imu_source = imu_source
        self._wheel_source = wheel_source
        self._clock = clock
        self._recorder = recorder
        self._lock = threading.Lock()
        self._filter = PositionFilter(config)
        self._pose_delay_s = self._filter.config.pose_delay_ms / 1000.0
        self._history_s = self._pose_delay_s + HISTORY_MARGIN_S
        self._journal: list[_Entry] = []
        self._last_pose_id = 0
        self._last_imu_id = 0
        self._last_wheel_id = 0
        self.lost_pose_samples = 0
        self.lost_imu_samples = 0
        self.step_failures = 0
        self.last_step_at: float | None = None

    # -- one iteration ---------------------------------------------------------

    def step(self) -> None:
        now = self._clock()
        events = self._gather(now)
        with self._lock:
            if events:
                self._integrate(events)
            self._filter.predict(now)
            self._prune(now)
            estimate = self._filter.estimate(now)
            sigma = self._filter.sigma()
        self.last_step_at = now
        if estimate is not None:
            self._notify("estimate", now, estimate, sigma)

    def _gather(self, now: float) -> list:
        events = []
        imu = self._imu_source(self._last_imu_id)
        if imu:
            if self._last_imu_id and imu[0].sample_id > self._last_imu_id + 1:
                self._count_loss("imu", imu[0].sample_id - self._last_imu_id - 1)
            self._last_imu_id = imu[-1].sample_id
            events += [(s.received_at, _GYRO, "gyro", s) for s in imu]
        poses = self._pose_source(self._last_pose_id)
        if poses:
            if self._last_pose_id and poses[0].sample_id > self._last_pose_id + 1:
                self._count_loss("pose", poses[0].sample_id - self._last_pose_id - 1)
            self._last_pose_id = poses[-1].sample_id
            events += [(s.received_at - self._pose_delay_s, _POSE, "pose", s) for s in poses]
        wheel = self._wheel_source()
        if wheel is not None and wheel["sample_id"] != self._last_wheel_id:
            self._last_wheel_id = wheel["sample_id"]
            speeds = wheel["wheel_speed_mps"]
            events.append((now - wheel["age_ms"] / 1000.0, _WHEEL, "wheel",
                           (speeds["RL"], speeds["RR"])))
        events.sort(key=lambda event: event[:2])
        return events

    def _integrate(self, events: list) -> None:
        """Insert the new events into the journal; an event that belongs before applied ones
        rolls the filter back to just before them and replays them after it."""
        fresh = [_Entry((at, order), kind, payload) for at, order, kind, payload in events]
        index = len(self._journal)
        while index > 0 and self._journal[index - 1].key > fresh[0].key:
            index -= 1
        replayed = self._journal[index:]
        if replayed:
            self._filter.restore(replayed[0].before)
            del self._journal[index:]
            for entry in replayed:
                entry.fresh = False
        for entry in sorted(replayed + fresh, key=lambda e: e.key):
            self._apply(entry)
            self._journal.append(entry)

    def _prune(self, now: float) -> None:
        horizon = now - self._history_s
        drop = 0
        while drop < len(self._journal) and self._journal[drop].key[0] < horizon:
            drop += 1
        if drop:
            del self._journal[:drop]

    def _apply(self, entry: _Entry) -> None:
        at, payload = entry.key[0], entry.payload
        entry.before = self._filter.snapshot()
        if entry.kind == "gyro":
            self._filter.update_yaw_rate(payload.yaw_rate_rad_s, at)
            if entry.fresh:
                self._notify("gyro", at, payload.yaw_rate_rad_s)
        elif entry.kind == "wheel":
            left, right = payload
            self._filter.update_wheel_speed(left, right, at)
            if entry.fresh:
                self._notify("wheel", at, left, right)
        else:
            resets = self._filter.reinitializations
            outcome = self._filter.update_pose(payload.x_m, payload.y_m, payload.heading_rad, at)
            if entry.fresh:
                if self._filter.reinitializations != resets:
                    log.warning("EKF restarted from the camera pose after repeated rejections")
                # logged at its receive time: replay_ekf applies the delay itself
                self._notify("pose", payload.received_at, payload, outcome)
        entry.fresh = False

    def _count_loss(self, source: str, count: int) -> None:
        if source == "imu":
            self.lost_imu_samples += count
        else:
            self.lost_pose_samples += count
        log.warning("EKF fell behind: %d %s samples were dropped from the buffer", count, source)

    def _notify(self, method: str, *args) -> None:
        if self._recorder is None:
            return
        try:
            getattr(self._recorder, method)(*args)
        except Exception:  # noqa: BLE001 - a recording fault must never touch the filter
            log.debug("EKF recorder %s failed", method, exc_info=True)

    # -- reading the result ------------------------------------------------------

    def estimate(self) -> Estimate | None:
        """The Pose ước lượng for in-process readers such as the future Bộ bám đường."""
        with self._lock:
            return self._filter.estimate(self._clock())

    def read_estimate(self) -> dict | None:
        """The same, shaped for `GET /v1/pose/estimate`; None before the first camera pose."""
        estimate = self.estimate()
        if estimate is None:
            return None
        return {
            "x_m": estimate.x_m, "y_m": estimate.y_m, "heading_rad": estimate.heading_rad,
            "v_mps": estimate.v_mps, "usable": estimate.usable,
            "age_ms": estimate.age_ms, "camera_age_ms": estimate.camera_age_ms,
            "sources": {"gyro": estimate.gyro_ok, "wheel": estimate.wheel_ok,
                        "camera": estimate.camera_ok},
        }

    # -- the loop -------------------------------------------------------------------

    def run(self, stop: threading.Event, period_s: float = STEP_PERIOD_S) -> None:
        while not stop.is_set():
            started = time.monotonic()
            try:
                self.step()
            except Exception:  # noqa: BLE001 - the filter must never take the Pi down
                self.step_failures += 1
                if self.step_failures == 1 or self.step_failures % 500 == 0:
                    log.exception("EKF step failed (%d so far)", self.step_failures)
            stop.wait(max(0.0, period_s - (time.monotonic() - started)))
