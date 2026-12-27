"""Load private settings for the operational Pi entry point."""

from __future__ import annotations

import os
from pathlib import Path

from robot_pi.ekf.ekf_config import ekf_environment_names


CONFIG_PATH = Path.home() / ".config" / "robot-pi" / "main.env"
from robot_pi.follower.follower_config import known_variables as _follower_variables

CONFIG_KEYS = frozenset(("PI_API_TOKEN", "PI_ARUCO_DATA_DIR",
                         "PI_POSE_TIMEOUT_MS", "PI_POSE_SESSION_EXPIRY_MS")
                        ) | _follower_variables() | ekf_environment_names()
# The camera is on the PC now. A `main.env` written for the old Pi camera must still load,
# so these keys are read and ignored instead of stopping the Pi at start-up.
IGNORED_CAMERA_KEYS = frozenset(("PI_CAMERA_DEVICE", "PI_CAMERA_ENABLED"))


def load_main_environment(path: Path | None = None) -> None:
    """Fill unset environment variables from a plain KEY=VALUE file.

    The shell environment wins, so one-off overrides need no file edit. The
    file is never executed as shell code and its values are never logged.
    """
    if path is None:
        path = CONFIG_PATH
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return  # Existing environment-only installations still work.
    except OSError as exc:
        raise ValueError(f"Cannot read configuration file {path}: {exc.strerror}") from exc
    except UnicodeError as exc:
        raise ValueError(f"Configuration file {path} must be UTF-8") from exc

    values: dict[str, str] = {}
    for number, line in enumerate(lines, 1):
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        key, separator, value = entry.partition("=")
        key = key.strip()
        value = value.strip()
        if not separator or key not in CONFIG_KEYS | IGNORED_CAMERA_KEYS:
            raise ValueError(f"Invalid configuration key or syntax at {path}:{number}")
        if key in values:
            raise ValueError(f"Duplicate configuration key {key} at {path}:{number}")
        if not value:
            raise ValueError(f"Empty configuration value for {key} at {path}:{number}")
        values[key] = value

    for key, value in values.items():
        if key not in IGNORED_CAMERA_KEYS:
            os.environ.setdefault(key, value)
