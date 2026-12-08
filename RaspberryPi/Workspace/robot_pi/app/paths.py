"""Writable Pi artifacts live outside the source tree."""

from pathlib import Path


STATE_DIR = Path.home() / ".local" / "state" / "robot-pi"
SHUTDOWN_LOG = STATE_DIR / "pi_uart_shutdown.log"
MOTOR_SEQUENCE_LOG_DIR = STATE_DIR / "motor_sequence"
CAMERA_PROBE_OUTPUT = STATE_DIR / "camera_probe.jpg"
