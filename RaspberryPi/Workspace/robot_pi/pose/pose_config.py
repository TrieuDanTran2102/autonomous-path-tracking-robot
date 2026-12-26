"""Time limits for the vehicle pose; provisional values, not yet measured."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Mapping

TIMEOUT_VARIABLE = "PI_POSE_TIMEOUT_MS"
EXPIRY_VARIABLE = "PI_POSE_SESSION_EXPIRY_MS"
# Keep these equal to pose_timeout_ms / pose_session_expiry_ms in config/safety.yaml.
DEFAULT_POSE_TIMEOUT_MS = 300
DEFAULT_SESSION_EXPIRY_MS = 2000
_POSITIVE_INTEGER = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class PoseThresholds:
    """`pose_timeout_ms`: newest sample older than this is not usable.
    `session_expiry_ms`: a silent camera session older than this is EXPIRED."""

    pose_timeout_ms: int = DEFAULT_POSE_TIMEOUT_MS
    session_expiry_ms: int = DEFAULT_SESSION_EXPIRY_MS


def _read_limit(environ: Mapping[str, str], name: str, default: int) -> int:
    raw = environ.get(name)
    if raw is None:
        return default
    text = raw.strip()
    if not _POSITIVE_INTEGER.fullmatch(text) or int(text) <= 0:
        raise ValueError(f"{name} must be a positive whole number of milliseconds, got {raw!r}")
    return int(text)


def load_pose_thresholds(environ: Mapping[str, str] | None = None) -> PoseThresholds:
    """Read the limits from the environment; a bad value raises ValueError."""
    environ = os.environ if environ is None else environ
    return PoseThresholds(
        _read_limit(environ, TIMEOUT_VARIABLE, DEFAULT_POSE_TIMEOUT_MS),
        _read_limit(environ, EXPIRY_VARIABLE, DEFAULT_SESSION_EXPIRY_MS),
    )
