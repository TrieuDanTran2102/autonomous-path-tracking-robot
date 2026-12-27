"""Hold the newest vehicle pose sent by the PC, with its age on the Pi clock."""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections import OrderedDict, deque
from typing import Callable, NamedTuple

from robot_pi.pose.pose_config import PoseThresholds

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
MAX_REMEMBERED_SESSIONS = 64
POSE_BUFFER_SIZE = 128   # about 4 s at 30 Hz; provisional, not measured
STATUSES = frozenset((
    "VALID", "MARKER_MISSING", "OUTLIER_REJECTED", "POSE_LOST",
    "UNCALIBRATED", "INVALID_GEOMETRY", "CAMERA_OFFLINE",
))
# The id later names a directory on the Pi, so only a safe alphabet is accepted.
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class PoseSample(NamedTuple):
    """One accepted VALID pose, stamped on the Pi clock; the Bộ lọc vị trí reads these."""

    sample_id: int           # grows by one per buffered sample and is never reused
    received_at: float       # the injected monotonic clock when the Pi accepted it
    camera_session_epoch: int
    x_m: float
    y_m: float
    heading_rad: float
    quality: float


class PoseRejected(Exception):
    """A sample the Pi refuses; `status` and `code` become the HTTP answer."""

    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def _invalid() -> PoseRejected:
    return PoseRejected(400, "invalid_schema")


def _is_int(value: object) -> bool:
    return type(value) is int


def _number(value: object) -> float:
    if type(value) not in (int, float):
        raise _invalid()
    try:
        number = float(value)  # a huge JSON integer overflows here, like 1e999 does
    except OverflowError:
        raise PoseRejected(400, "non_finite") from None
    if not math.isfinite(number):
        raise PoseRejected(400, "non_finite")
    return number


def _wrap_heading(heading: float) -> float:
    """Map any angle into (-pi, pi]."""
    wrapped = math.fmod(heading + math.pi, 2 * math.pi)
    if wrapped <= 0:
        wrapped += 2 * math.pi
    return wrapped - math.pi


def _parse_pose(value: object) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _invalid()
    try:
        x, y, heading = (value["x_m"], value["y_m"], value["heading_rad"])
    except KeyError:
        raise _invalid() from None
    return {"x_m": _number(x), "y_m": _number(y),
            "heading_rad": _wrap_heading(_number(heading))}


def parse_sample(payload: object) -> dict:
    """Validate one pose sample and return the fields the Pi keeps."""
    if not isinstance(payload, dict):
        raise _invalid()
    version = payload.get("schema_version")
    if not _is_int(version):
        raise _invalid()
    if version != SCHEMA_VERSION:
        raise PoseRejected(400, "unsupported_schema")
    session_id = payload.get("camera_session_id")
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        raise _invalid()
    seq = payload.get("seq")
    if not _is_int(seq) or seq < 1:
        raise _invalid()
    capture_time_ms = payload.get("capture_time_ms")
    if not _is_int(capture_time_ms):
        raise _invalid()
    status = payload.get("status")
    if not isinstance(status, str) or status not in STATUSES:
        raise _invalid()
    pose = _parse_pose(payload.get("pose"))
    if status == "VALID" and pose is None:
        raise _invalid()
    quality = _number(payload.get("quality"))
    return {"camera_session_id": session_id, "seq": seq, "status": status,
            "pose": pose, "quality": quality, "capture_time_ms": capture_time_ms}


def parse_end(payload: object) -> str:
    """Return the session id a `/v1/pose/end` request names."""
    if not isinstance(payload, dict):
        raise _invalid()
    session_id = payload.get("camera_session_id")
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        raise _invalid()
    return session_id


class PoseIntake:
    """State machine for the pose link: no HTTP; clocks and the recorder are injected.

    One camera session is active at a time. A session the Pi has not seen
    replaces it; a replaced session is remembered so its late packets are
    refused. `clock` is monotonic (ages); `wall_clock` stamps changes and the
    recorder's lines. The optional `recorder` (see `PoseStore`) is told what
    happened but can never change an answer: its failures are only logged.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], float] = time.time,
                 thresholds: PoseThresholds | None = None, recorder=None):
        self._clock = clock
        self._wall_clock = wall_clock
        self._thresholds = thresholds or PoseThresholds()
        self._recorder = recorder
        self._last_valid_at: float | None = None
        self._lock = threading.Lock()
        self._state = "NO_SESSION"
        self._session_id: str | None = None
        self._epoch = 0
        self._changed_at: int | None = None
        self._replaced: OrderedDict[str, None] = OrderedDict()
        self._last_seq: int | None = None
        self._latest: dict | None = None
        self._received_at: float | None = None
        self._expiry_recorded = False
        self._closed = False
        self._samples: deque[PoseSample] = deque(maxlen=POSE_BUFFER_SIZE)
        self._next_sample_id = 1

    def samples_since(self, sample_id: int) -> list[PoseSample]:
        """VALID poses newer than `sample_id`, oldest first. The reader keeps its own last id;
        a gap between ids means the buffer filled before the reader came back."""
        with self._lock:
            return [item for item in self._samples if item.sample_id > sample_id]

    def submit(self, payload: object) -> dict:
        try:
            return self._submit(payload)
        except PoseRejected as exc:
            self.count_rejection(exc.code)
            raise

    def _submit(self, payload: object) -> dict:
        sample = parse_sample(payload)
        session_id, seq = sample["camera_session_id"], sample["seq"]
        with self._lock:
            if session_id != self._session_id:
                if session_id in self._replaced:
                    raise PoseRejected(409, "session_superseded")
                self._start_session(session_id)
            elif self._state == "ENDED":
                raise PoseRejected(409, "session_ended")
            elif seq == self._last_seq:
                return {"duplicate": True}
            elif seq < self._last_seq:
                raise PoseRejected(409, "stale_seq")
            if self._expiry_recorded:
                self._expiry_recorded = False
                self._notify("resume_session")
            self._last_seq = seq
            self._latest = {key: sample[key] for key in ("seq", "status", "quality", "pose")}
            self._received_at = self._clock()
            if sample["status"] == "VALID":
                self._last_valid_at = self._received_at
                pose = sample["pose"]
                self._samples.append(PoseSample(
                    self._next_sample_id, self._received_at, self._epoch,
                    pose["x_m"], pose["y_m"], pose["heading_rad"], sample["quality"]))
                self._next_sample_id += 1
            self._notify("record_sample", {**self._latest,
                                           "capture_time_ms": sample["capture_time_ms"],
                                           "received_at_ms": self._wall_ms()})
            return {"duplicate": False}

    def end(self, payload: object) -> None:
        try:
            session_id = parse_end(payload)
            with self._lock:
                if session_id != self._session_id:
                    raise PoseRejected(409, "session_superseded")
                if self._state != "ENDED":
                    self._state = "ENDED"
                    self._notify("end_session", "END", self._wall_ms())
        except PoseRejected as exc:
            self.count_rejection(exc.code)
            raise

    def tick(self) -> None:
        """Let a silent session be recorded as EXPIRED even when nobody asks for the pose."""
        with self._lock:
            self._record_expiry()

    def close(self) -> None:
        """The Pi is stopping: close the running session and flush the recorder."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._finish_running("PI_STOPPED")
            self._notify("close")

    def _start_session(self, session_id: str) -> None:
        if self._session_id is not None:
            self._finish_running("SUPERSEDED")
            self._replaced[self._session_id] = None
            while len(self._replaced) > MAX_REMEMBERED_SESSIONS:
                self._replaced.popitem(last=False)
        self._session_id = session_id
        self._state = "ACTIVE"
        self._epoch += 1
        self._changed_at = self._wall_ms()
        self._last_seq = None
        self._last_valid_at = None
        self._expiry_recorded = False
        self._notify("begin_session", session_id, self._changed_at)

    def _silent_for_too_long(self) -> bool:
        return (self._state == "ACTIVE" and self._received_at is not None
                and (self._clock() - self._received_at) * 1000 > self._thresholds.session_expiry_ms)

    def _record_expiry(self) -> None:
        if self._silent_for_too_long() and not self._expiry_recorded:
            self._expiry_recorded = True
            self._notify("end_session", "EXPIRED", self._wall_ms())

    def _finish_running(self, reason: str) -> None:
        """Record why the running session stops, unless it already recorded an end."""
        if self._session_id is None or self._state == "ENDED" or self._expiry_recorded:
            return
        self._notify("end_session", "EXPIRED" if self._silent_for_too_long() else reason,
                     self._wall_ms())

    def count_rejection(self, code: str) -> None:
        """Count a refused request for the running session; the HTTP layer reports the
        ones it refuses before they reach `submit` (broken JSON, non-finite, too large)."""
        with self._lock:
            if self._session_id is not None:
                self._notify("count_rejection", code)

    def _wall_ms(self) -> int:
        return int(self._wall_clock() * 1000)

    def _notify(self, method: str, *args) -> None:
        if self._recorder is None:
            return
        try:
            getattr(self._recorder, method)(*args)
        except Exception:  # noqa: BLE001 - a recording fault must never touch the pose link
            log.exception("pose recorder %s failed", method)

    def snapshot(self) -> dict:
        """Current state; ages and EXPIRED are derived from the clock at call time."""
        with self._lock:
            self._record_expiry()
            now = self._clock()
            sample_ms = None if self._received_at is None else (now - self._received_at) * 1000
            pose_ms = None if self._last_valid_at is None else (now - self._last_valid_at) * 1000
            state = self._state
            if (state == "ACTIVE" and sample_ms is not None
                    and sample_ms > self._thresholds.session_expiry_ms):
                state = "EXPIRED"
            usable = bool(state == "ACTIVE" and self._latest is not None
                          and self._latest["status"] == "VALID"
                          and sample_ms <= self._thresholds.pose_timeout_ms)
            return {
                "state": state,
                "camera_session_id": self._session_id,
                "camera_session_epoch": self._epoch,
                "session_changed_at": self._changed_at,
                "latest": self._latest,
                "sample_age_ms": None if sample_ms is None else int(sample_ms),
                "pose_age_ms": None if pose_ms is None else int(pose_ms),
                "usable": usable,
                "storage_ok": True if self._recorder is None else self._recorder.storage_ok,
            }
