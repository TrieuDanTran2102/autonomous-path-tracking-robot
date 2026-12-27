"""Noise and limits of the Bộ lọc vị trí (EKF).

Almost every value here is PROVISIONAL: it was chosen to start from, not measured on the
robot (see .scratch/ekf-pose-fusion/spec.md). The one measured number is the idle gyro
noise. Each value can be overridden with a PI_EKF_<NAME> environment variable; a bad value
raises ValueError so the Pi refuses to start with a clear reason.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, fields
from typing import Mapping

ENV_PREFIX = "PI_EKF_"


@dataclass(frozen=True)
class EkfConfig:
    # -- gyro ----------------------------------------------------------------
    gyro_sign: float = 1.0                 # +1 or -1; flips gz if hardware shows it opposite
    gyro_noise_rad_s: float = 0.002        # MEASURED: gz idle spread, about +-0.002 rad/s
    heading_drift_noise_rad_s: float = 0.03        # provisional: bias drift, scale error and
                                                   # vibration the idle noise above misses
    gyro_missing_noise_rad_s: float = 1.0  # provisional: heading process noise without gz
    gyro_max_age_s: float = 0.2            # no gz newer than this -> gyro is missing
    # -- wheels ----------------------------------------------------------------
    wheel_sign: float = -1.0               # TEMPORARY: the rear encoders currently read negative when
                                           # the robot drives forward (STM32 left as is); set +1 once
                                           # the encoder wiring/firmware reads positive going forward
    # -- process noise (provisional) -----------------------------------------
    position_process_noise_m_s: float = 0.02       # sigma of x, y per sqrt(second)
    speed_process_noise_mps_s: float = 0.2         # sigma of v per sqrt(second)
    speed_missing_noise_mps_s: float = 1.0         # same, while no wheel speed arrives
    # -- measurement noise (provisional) -------------------------------------
    pose_xy_noise_m: float = 0.02
    pose_heading_noise_rad: float = 0.05
    wheel_speed_noise_mps: float = 0.03
    wheel_turn_noise_gain: float = 0.1     # extra wheel sigma (m/s) per rad/s of |gz| (skid)
    initial_speed_sigma_mps: float = 0.3   # unknown speed when the filter starts
    wheel_max_age_s: float = 1.0           # no wheel sample newer than this -> wheel missing
    # -- camera delay ----------------------------------------------------------
    pose_delay_ms: int = 150               # MEASURED: the camera pose is this much older than the
                                           # gz and wheel samples that arrive with it (best lag-scan
                                           # delay in 3 hand-driven runs); 0 turns compensation off
    # -- gate, recovery and "usable" (provisional) ---------------------------
    gate_chi2: float = 11.34               # ~99% for 3 degrees of freedom
    gate_reset_count: int = 5              # consecutive VALID poses rejected -> re-initialise
    pose_max_age_ms: int = 1000            # camera update older than this -> not usable


_POSITIVE_INTS = ("gate_reset_count", "pose_max_age_ms")
MAX_POSE_DELAY_MS = 1000


def ekf_environment_names() -> frozenset[str]:
    """Every PI_EKF_* variable the filter reads, so `main.env` may set them."""
    return frozenset(ENV_PREFIX + field.name.upper() for field in fields(EkfConfig))


def _parse(name: str, raw: str, kind: str) -> float | int:
    text = raw.strip()
    try:
        if kind == "int":
            if not text.isdigit() or int(text) <= 0:
                raise ValueError
            return int(text)
        if kind == "delay":
            if not text.isdigit() or int(text) > MAX_POSE_DELAY_MS:
                raise ValueError
            return int(text)
        value = float(text)
    except ValueError:
        value = math.nan
    if kind == "sign":
        if value not in (1.0, -1.0):
            raise ValueError(f"{ENV_PREFIX}{name.upper()} must be 1 or -1, got {raw!r}")
        return value
    if kind == "int":
        raise ValueError(f"{ENV_PREFIX}{name.upper()} must be a positive whole number, got {raw!r}")
    if kind == "delay":
        raise ValueError(f"{ENV_PREFIX}{name.upper()} must be a whole number of "
                         f"milliseconds from 0 to {MAX_POSE_DELAY_MS}, got {raw!r}")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{ENV_PREFIX}{name.upper()} must be a positive number, got {raw!r}")
    return value


def load_ekf_config(environ: Mapping[str, str] | None = None) -> EkfConfig:
    """Defaults, overridden by PI_EKF_* variables; a bad value raises ValueError."""
    environ = os.environ if environ is None else environ
    values: dict[str, float | int] = {}
    for field in fields(EkfConfig):
        raw = environ.get(ENV_PREFIX + field.name.upper())
        if raw is None:
            continue
        kind = ("sign" if field.name in ("gyro_sign", "wheel_sign")
                else "delay" if field.name == "pose_delay_ms"
                else "int" if field.name in _POSITIVE_INTS else "float")
        values[field.name] = _parse(field.name, raw, kind)
    return EkfConfig(**values)
