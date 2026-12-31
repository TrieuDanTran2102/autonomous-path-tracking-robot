"""Writable Pi artifacts live outside the source tree."""

import os
from pathlib import Path


STATE_DIR = Path.home() / ".local" / "state" / "robot-pi"
SHUTDOWN_LOG = STATE_DIR / "pi_uart_shutdown.log"
MOTOR_SEQUENCE_LOG_DIR = STATE_DIR / "motor_sequence"
DRIVE_LOG_DIR = STATE_DIR / "drive_runs"
DRIVE_CONFIG = Path.home() / ".config" / "robot-pi" / "drive.json"
MISSION_RUN_LOG_DIR = STATE_DIR / "mission_runs"
ARUCO_DATA_DIR = Path.home() / ".local" / "share" / "robot-pi" / "aruco"


def aruco_data_directory() -> Path:
    configured = os.environ.get("PI_ARUCO_DATA_DIR")
    path = Path(configured).expanduser() if configured else ARUCO_DATA_DIR
    if not path.is_absolute():
        raise ValueError("PI_ARUCO_DATA_DIR must be absolute")
    return path
