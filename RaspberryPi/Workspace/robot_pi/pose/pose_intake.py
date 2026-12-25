"""Hold the newest vehicle pose sent by the PC, with its age on the Pi clock."""

from __future__ import annotations

import math
import re
import threading
import time
from typing import Callable

SCHEMA_VERSION = 1
STATUSES = frozenset((
    "VALID", "MARKER_MISSING", "OUTLIER_REJECTED", "POSE_LOST",
    "UNCALIBRATED", "INVALID_GEOMETRY", "CAMERA_OFFLINE",
))
# The id later names a directory on the Pi, so only a safe alphabet is accepted.
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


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
    if not math.isfinite(value):
        raise PoseRejected(400, "non_finite")
    return float(value)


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
    if not _is_int(payload.get("capture_time_ms")):
        raise _invalid()
    status = payload.get("status")
    if not isinstance(status, str) or status not in STATUSES:
        raise _invalid()
    pose = _parse_pose(payload.get("pose"))
    if status == "VALID" and pose is None:
        raise _invalid()
    quality = _number(payload.get("quality"))
    return {"camera_session_id": session_id, "seq": seq, "status": status,
            "pose": pose, "quality": quality}


class PoseIntake:
    """Pure state machine: no HTTP, no files; the clock is injected for tests."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._session_id: str | None = None
        self._latest: dict | None = None
        self._received_at: float | None = None

    def submit(self, payload: object) -> None:
        sample = parse_sample(payload)
        with self._lock:
            self._session_id = sample["camera_session_id"]
            self._latest = {key: sample[key] for key in ("seq", "status", "quality", "pose")}
            self._received_at = self._clock()

    def snapshot(self) -> dict:
        with self._lock:
            age = None
            if self._received_at is not None:
                age = int((self._clock() - self._received_at) * 1000)
            return {
                "state": "NO_SESSION" if self._session_id is None else "ACTIVE",
                "camera_session_id": self._session_id,
                "latest": self._latest,
                "sample_age_ms": age,
            }
