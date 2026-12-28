#!/usr/bin/env python3
"""STM32 Rear Wheel Encoder Monitor.

Desktop app that reads the STM32 UART log and plots the real-time speed of the
two rear encoders (REAR_LEFT = RL, REAR_RIGHT = RR) in a Saleae-Logic-like
dark UI.

Run:
    python3 com_gui.py                 # real UART (default COM13 @ 921600 8N1)
    python3 com_gui.py --demo          # simulated data, no hardware needed
    python3 com_gui.py --port /dev/ttyUSB0 --baud 921600

Log line that is parsed (everything else is ignored):
    [ 8781] INFO: encoder rear: RL total=95, period=18, rpm_x100=504,
    rpm_ema_x100=420, rad_s_x1000=528, rad_s_ema_x1000=440,
    speed_mm_s=17, speed_ema_mm_s=14; RR total=1517, period=894, ...

Speed [counts/s] = period * 1000 / (timestamp_now - timestamp_prev)
(falls back to period * 10, i.e. a 100 ms log period, when no valid previous
timestamp exists).
Raw/EMA RPM, rad/s and m/s are read from the extended firmware fields. For
older logs they are derived with 2142 counts/wheel-revolution, a 0.065 m wheel
diameter and an EMA alpha of 0.20.

Pause behaviour: while paused the UART is still read and every sample is still
stored (so Export CSV contains everything), but the chart is frozen at the
moment Pause was pressed. The channel read-outs and counters keep updating.
Resume jumps the chart back to the live data.
"""

from __future__ import annotations

import argparse
import csv
import math
import random
import re
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, replace
from datetime import datetime

import numpy as np
import pyqtgraph as pg
import serial
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from serial.tools import list_ports

from motion_model import DEFAULT_P_GAIN, PI_PERIOD_RE, RobotState
from motion_widget import MotionPanel
from stop_timer import StopResult, StopTimer, summary as stop_summary

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
APP_TITLE = "STM32 Rear Wheel Encoder Monitor"

DEFAULT_PORT = "COM13"
DEFAULT_BAUD = 921600
BAUD_CHOICES = [1200, 2400, 4800, 9600, 14400, 19200, 38400, 57600,
                115200, 230400, 460800, 921600, 1000000, 1500000,
                2000000, 3000000]

NOMINAL_LOG_PERIOD_MS = 100.0     # firmware log period, used as fallback
MAX_VALID_DT_MS = 10_000.0        # larger gaps are treated as "unknown" -> fallback
RETENTION_S = 600.0               # keep at most 10 minutes of samples
MAX_SAMPLES = 300_000             # hard safety cap for very fast logs
TIME_WINDOWS_S = (5, 10, 20, 30, 60)
DEFAULT_WINDOW_S = 20
CONSOLE_MAX_LINES = 1000
PLOT_REFRESH_MS = 16              # ~60 fps
STATUS_REFRESH_MS = 250
CONSOLE_FLUSH_MS = 100
STALE_AFTER_S = 3.0               # no encoder line for this long -> "Waiting"
MAX_LINE_BYTES = 65_536
SERIAL_EMIT_INTERVAL_S = 0.02

STOP_TEST_HINT = ("Stop time: run the wheels, then press Stop, Ramp stop or Brake "
                  "to measure it (rear encoders)")

MISMATCH_OK_PCT = 5.0
MISMATCH_WARN_PCT = 10.0
DISPLAY_SMOOTHING_ALPHA = 0.30    # plot only; does not alter firmware EMA or CSV
FIRMWARE_EMA_ALPHA = 0.20
COUNTS_PER_WHEEL_REV = 2142.0
WHEEL_DIAMETER_M = 0.065

COLOR_BG = "#0b0d10"
COLOR_PANEL = "#12161c"
COLOR_BORDER = "#232a33"
COLOR_TEXT = "#d7dde5"
COLOR_MUTED = "#8b97a6"
COLOR_RL = "#22d3ee"      # cyan
COLOR_RR = "#ff9f1a"      # orange
COLOR_GREEN = "#2ecc71"
COLOR_YELLOW = "#f5c518"
COLOR_RED = "#e5484d"

LOG_RE = re.compile(
    r"\[\s*(?P<timestamp>\d+)\]\s+INFO:\s+encoder rear:\s+"
    r"RL total=(?P<rl_total>-?\d+), period=(?P<rl_period>-?\d+)"
    r"(?P<rl_metrics>(?:,\s*[A-Za-z0-9_]+=-?\d+)*);\s+"
    r"RR total=(?P<rr_total>-?\d+), period=(?P<rr_period>-?\d+)"
    r"(?P<rr_metrics>(?:,\s*[A-Za-z0-9_]+=-?\d+)*)"
)
METRIC_RE = re.compile(r"([A-Za-z0-9_]+)=(-?\d+)")


def parse_hex_payload(text: str) -> bytes:
    """Parse `AA BB`, `0xAA 0xBB`, or a continuous `AABB` hex string."""
    value = text.strip()
    if not value:
        raise ValueError("Enter at least one hexadecimal byte")
    tokens = [token for token in re.split(r"[\s,]+", value) if token]
    if len(tokens) == 1:
        token = tokens[0]
        if token.lower().startswith("0x"):
            token = token[2:]
        if not token or len(token) % 2 != 0 or re.fullmatch(r"[0-9a-fA-F]+", token) is None:
            raise ValueError("HEX data must contain complete byte pairs, for example 73 74 61 72 74 0D 0A")
        return bytes.fromhex(token)
    normalized: list[str] = []
    for token in tokens:
        if token.lower().startswith("0x"):
            token = token[2:]
        if len(token) != 2 or re.fullmatch(r"[0-9a-fA-F]{2}", token) is None:
            raise ValueError("Each HEX byte must contain exactly two digits")
        normalized.append(token)
    return bytes.fromhex("".join(normalized))

# Firmware builds before the unified rear-pair telemetry change used these
# lines while only one rear wheel or one side group was running.
SINGLE_ENCODER_LOG_RE = re.compile(
    r"\[\s*(?P<timestamp>\d+)\]\s+INFO:\s+encoder "
    r"(?P<side>left|right):\s+total=(?P<total>-?\d+),\s+delta=-?\d+"
)

DUTIES_RE = re.compile(
    r"duties:\s+FL=(?P<fl>\d+)%,\s+FR=(?P<fr>\d+)%,\s+"
    r"RL=(?P<rl>\d+)%,\s+RR=(?P<rr>\d+)%"
)

CSV_COLUMNS = [
    "timestamp_ms", "time_s", "capture_time_s",
    "mode", "pwm_limit_pct",
    "fl_duty_pct", "fr_duty_pct", "rl_duty_pct", "rr_duty_pct",
    "fl_target_pct", "fr_target_pct", "rl_target_pct", "rr_target_pct",
    "rl_total", "rl_period", "rl_speed_counts_s",
    "rl_rpm_raw", "rl_rpm_filtered", "rl_rad_s_raw", "rl_rad_s_filtered",
    "rl_speed_m_s_raw", "rl_speed_m_s_filtered",
    "rr_total", "rr_period", "rr_speed_counts_s",
    "rr_rpm_raw", "rr_rpm_filtered", "rr_rad_s_raw", "rr_rad_s_filtered",
    "rr_speed_m_s_raw", "rr_speed_m_s_filtered",
    "difference_counts_s", "mismatch_percent",
]

STYLESHEET = f"""
QWidget {{
    background-color: {COLOR_BG};
    color: {COLOR_TEXT};
    font-family: "Segoe UI", "Inter", "Helvetica Neue", "DejaVu Sans", Arial, sans-serif;
    font-size: 13px;
}}
QLabel {{ background: transparent; }}
QFrame#panel, QFrame#card {{
    background-color: {COLOR_PANEL};
    border: 1px solid {COLOR_BORDER};
    border-radius: 6px;
}}
QLabel#title {{ font-size: 17px; font-weight: 600; letter-spacing: 0.3px; }}
QLabel#sectionTitle {{ color: {COLOR_MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1.2px; }}
QLabel#muted {{ color: {COLOR_MUTED}; }}
QLabel#mono {{ font-family: "Consolas", "Menlo", "DejaVu Sans Mono", monospace; }}
QLabel#statusText {{ font-weight: 600; }}
QPushButton {{
    background-color: #1a2029; border: 1px solid #2b3440; border-radius: 4px;
    padding: 5px 14px; color: {COLOR_TEXT};
}}
QPushButton:hover {{ background-color: #222b36; border-color: #3a4757; }}
QPushButton:pressed {{ background-color: #10151b; }}
QPushButton:disabled {{ color: #566170; border-color: #1e252d; background-color: #11151a; }}
QPushButton[role="connect"] {{ background-color: #1565c0; border-color: #1e7be0; color: white; font-weight: 600; }}
QPushButton[role="connect"]:hover {{ background-color: #1976d2; }}
QPushButton[role="disconnect"] {{ background-color: #8e2424; border-color: #b33333; color: white; font-weight: 600; }}
QPushButton[role="disconnect"]:hover {{ background-color: #a82c2c; }}
QPushButton[role="pause"]:checked {{ background-color: #7a5b00; border-color: #b58900; color: white; }}
QComboBox {{
    background-color: #0f1318; border: 1px solid #2b3440; border-radius: 4px;
    padding: 4px 8px; min-height: 20px;
}}
QComboBox:disabled {{ color: #566170; border-color: #1e252d; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{
    background-color: {COLOR_PANEL}; border: 1px solid #2b3440;
    selection-background-color: #1f6feb; selection-color: white; outline: none;
}}
QDoubleSpinBox, QSpinBox {{
    background-color: #07090b; border: 1px solid #2b3440; border-radius: 4px;
    padding: 4px 6px; color: {COLOR_TEXT};
    font-family: "Consolas", "Menlo", "DejaVu Sans Mono", monospace;
}}
QDoubleSpinBox:focus, QSpinBox:focus {{ border-color: #1f6feb; }}
QDoubleSpinBox:disabled, QSpinBox:disabled {{ color: #566170; border-color: #1e252d; background-color: #11151a; }}
QLineEdit {{
    background-color: #07090b; border: 1px solid #2b3440; border-radius: 4px;
    padding: 5px 8px; color: {COLOR_TEXT};
    font-family: "Consolas", "Menlo", "DejaVu Sans Mono", monospace;
}}
QLineEdit:focus {{ border-color: #1f6feb; }}
QLineEdit:disabled {{ color: #566170; border-color: #1e252d; background-color: #11151a; }}
QCheckBox {{ spacing: 7px; background: transparent; }}
QCheckBox::indicator {{
    width: 14px; height: 14px; border: 1px solid #3a4757; border-radius: 3px; background-color: #0f1318;
}}
QCheckBox::indicator:checked {{ background-color: #1f6feb; border-color: #1f6feb; }}
QPlainTextEdit {{
    background-color: #07090b; border: 1px solid {COLOR_BORDER}; border-radius: 4px;
    color: #a9b4c1; font-family: "Consolas", "Menlo", "DejaVu Sans Mono", monospace; font-size: 12px;
    selection-background-color: #1f6feb;
}}
QSplitter::handle {{ background-color: #151a21; }}
QStatusBar {{ background-color: #090b0e; color: {COLOR_MUTED}; }}
QStatusBar::item {{ border: none; }}
QScrollBar:vertical {{ background: #0b0d10; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #2b3440; border-radius: 5px; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: #0b0d10; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #2b3440; border-radius: 5px; min-width: 24px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QToolTip {{ background-color: {COLOR_PANEL}; color: {COLOR_TEXT}; border: 1px solid #2b3440; }}
"""


# --------------------------------------------------------------------------- #
# Raw UART log highlighting
# --------------------------------------------------------------------------- #
class ConsoleLogHighlighter(QtGui.QSyntaxHighlighter):
    """Color log categories and telemetry fields without changing raw text."""

    def __init__(self, document: QtGui.QTextDocument) -> None:
        super().__init__(document)
        self.timestamp_format = self._format("#64748b")
        self.key_format = self._format("#8b97a6")
        self.value_format = self._format("#e6edf3")
        self.info_format = self._format("#58a6ff", bold=True)
        self.warning_format = self._format(COLOR_YELLOW, bold=True)
        self.error_format = self._format("#ff6b6b", bold=True)
        self.debug_format = self._format("#a78bfa", bold=True)
        self.tx_format = self._format("#4ade80")
        self.tx_tag_format = self._format("#4ade80", bold=True)
        self.gui_format = self._format("#c084fc")
        self.gui_tag_format = self._format("#c084fc", bold=True)
        self.success_format = self._format("#34d399", bold=True)
        self.wheel_formats = {
            "FL": self._format("#a78bfa", bold=True),
            "FR": self._format("#8ee45b", bold=True),
            "RL": self._format(COLOR_RL, bold=True),
            "RR": self._format(COLOR_RR, bold=True),
        }

        self.timestamp_re = re.compile(r"^\[\s*\d+\]")
        self.key_re = re.compile(r"\b[A-Za-z][A-Za-z0-9_]*(?=\s*=)")
        self.value_re = re.compile(r"(?<==)-?\d+(?:\.\d+)?%?")
        self.severity_re = re.compile(
            r"\b(INFO|WARN(?:ING)?|ERROR|ERR|FAULT|FAILED|FAIL|DEBUG)\b", re.IGNORECASE
        )
        self.wheel_re = re.compile(r"\b(FL|FR|RL|RR|REAR_LEFT|REAR_RIGHT)\b")
        self.success_re = re.compile(
            r"\b(command accepted|duty updated|duties updated|connected|enabled)\b",
            re.IGNORECASE,
        )

    @staticmethod
    def _format(color: str, *, bold: bool = False) -> QtGui.QTextCharFormat:
        fmt = QtGui.QTextCharFormat()
        fmt.setForeground(QtGui.QColor(color))
        if bold:
            fmt.setFontWeight(QtGui.QFont.Weight.DemiBold)
        return fmt

    def _apply(self, pattern: re.Pattern[str], text: str,
               fmt: QtGui.QTextCharFormat) -> None:
        for match in pattern.finditer(text):
            self.setFormat(match.start(), match.end() - match.start(), fmt)

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        upper = text.upper()

        # Give locally generated messages a recognizable base color first.
        if text.startswith("[TX"):
            self.setFormat(0, len(text), self.tx_format)
        elif any(token in upper for token in (" ERROR", " ERR", "FAULT", "FAILED")):
            self.setFormat(0, len(text), self.error_format)
        elif " WARN" in upper:
            self.setFormat(0, len(text), self.warning_format)
        elif text.startswith("[GUI]"):
            self.setFormat(0, len(text), self.gui_format)

        # Telemetry structure: dim timestamps/keys and emphasize values.
        self._apply(self.timestamp_re, text, self.timestamp_format)
        self._apply(self.key_re, text, self.key_format)
        self._apply(self.value_re, text, self.value_format)
        self._apply(self.success_re, text, self.success_format)

        # Severity words stay vivid even when the rest of the line has a base color.
        for match in self.severity_re.finditer(text):
            severity = match.group(1).upper()
            if severity == "INFO":
                fmt = self.info_format
            elif severity.startswith("WARN"):
                fmt = self.warning_format
            elif severity == "DEBUG":
                fmt = self.debug_format
            else:
                fmt = self.error_format
            self.setFormat(match.start(), match.end() - match.start(), fmt)

        for match in self.wheel_re.finditer(text):
            wheel = match.group(1)
            if wheel == "REAR_LEFT":
                wheel = "RL"
            elif wheel == "REAR_RIGHT":
                wheel = "RR"
            self.setFormat(
                match.start(), match.end() - match.start(), self.wheel_formats[wheel]
            )

        if text.startswith("[TX"):
            end = text.find("]") + 1
            if end > 0:
                self.setFormat(0, end, self.tx_tag_format)
        elif text.startswith("[GUI]"):
            self.setFormat(0, 5, self.gui_tag_format)


# --------------------------------------------------------------------------- #
# Data model + parsing
# --------------------------------------------------------------------------- #
@dataclass(frozen=True, slots=True)
class EncoderSample:
    """One parsed encoder log line with derived speeds."""

    timestamp_ms: int          # raw firmware timestamp
    time_s: float              # continuous time axis (survives firmware reboot)
    dt_ms: float               # interval used for the speed computation
    rl_total: int
    rl_period: int
    rl_speed: float            # counts/s
    rl_rpm: float
    rl_rpm_filtered: float
    rl_rad_s: float
    rl_rad_s_filtered: float
    rl_speed_mps: float
    rl_speed_mps_filtered: float
    rr_total: int
    rr_period: int
    rr_speed: float            # counts/s
    rr_rpm: float
    rr_rpm_filtered: float
    rr_rad_s: float
    rr_rad_s_filtered: float
    rr_speed_mps: float
    rr_speed_mps_filtered: float
    difference: float          # RL - RR, counts/s
    mismatch_pct: float
    mode: str = "unknown"
    pwm_limit_pct: int = 100
    fl_duty_pct: int = 0
    fr_duty_pct: int = 0
    rl_duty_pct: int = 0
    rr_duty_pct: int = 0
    fl_target_pct: float = 0.0
    fr_target_pct: float = 0.0
    rl_target_pct: float = 0.0
    rr_target_pct: float = 0.0


def mismatch_percent(rl_speed: float, rr_speed: float) -> float:
    return abs(rl_speed - rr_speed) / max(abs(rl_speed), abs(rr_speed), 1.0) * 100.0


def sample_with_robot_state(sample: EncoderSample, robot: RobotState) -> EncoderSample:
    """Attach the confirmed motor settings that were active for this sample."""
    now = time.monotonic()
    return replace(
        sample,
        mode=robot.mode,
        pwm_limit_pct=robot.pwm_limit,
        fl_duty_pct=robot.duties["FL"],
        fr_duty_pct=robot.duties["FR"],
        rl_duty_pct=robot.duties["RL"],
        rr_duty_pct=robot.duties["RR"],
        fl_target_pct=robot.effective("FL", now),
        fr_target_pct=robot.effective("FR", now),
        rl_target_pct=robot.effective("RL", now),
        rr_target_pct=robot.effective("RR", now),
    )


def sample_csv_row(sample: EncoderSample, capture_start_s: float) -> list[object]:
    """Return one stable CSV row, including motor state and capture-relative time."""
    return [
        sample.timestamp_ms, f"{sample.time_s:.3f}",
        f"{sample.time_s - capture_start_s:.3f}",
        sample.mode, sample.pwm_limit_pct,
        sample.fl_duty_pct, sample.fr_duty_pct,
        sample.rl_duty_pct, sample.rr_duty_pct,
        f"{sample.fl_target_pct:.3f}", f"{sample.fr_target_pct:.3f}",
        f"{sample.rl_target_pct:.3f}", f"{sample.rr_target_pct:.3f}",
        sample.rl_total, sample.rl_period, f"{sample.rl_speed:.3f}",
        f"{sample.rl_rpm:.3f}", f"{sample.rl_rpm_filtered:.3f}",
        f"{sample.rl_rad_s:.6f}", f"{sample.rl_rad_s_filtered:.6f}",
        f"{sample.rl_speed_mps:.6f}", f"{sample.rl_speed_mps_filtered:.6f}",
        sample.rr_total, sample.rr_period, f"{sample.rr_speed:.3f}",
        f"{sample.rr_rpm:.3f}", f"{sample.rr_rpm_filtered:.3f}",
        f"{sample.rr_rad_s:.6f}", f"{sample.rr_rad_s_filtered:.6f}",
        f"{sample.rr_speed_mps:.6f}", f"{sample.rr_speed_mps_filtered:.6f}",
        f"{sample.difference:.3f}", f"{sample.mismatch_pct:.3f}",
    ]


def smooth_series(values: np.ndarray, alpha: float) -> np.ndarray:
    """Return an exponential moving average used only for drawing the curves."""
    if values.size < 2:
        return values
    output = values.copy()
    for index in range(1, output.size):
        output[index] = alpha * values[index] + (1.0 - alpha) * output[index - 1]
    return output


class SampleBuilder:
    """Turns raw parsed numbers into EncoderSample, tracking the previous timestamp."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._prev_ts: int | None = None
        self._prev_time_ms: float | None = None
        self._offset_ms: float = 0.0
        self._last_totals: dict[str, int | None] = {"left": None, "right": None}
        self._last_total_ts: dict[str, int | None] = {"left": None, "right": None}
        self._ema_rpm: dict[str, float | None] = {"left": None, "right": None}

    def build(self, ts: int, rl_total: int, rl_period: int,
              rr_total: int, rr_period: int,
              rl_metrics: dict[str, float] | None = None,
              rr_metrics: dict[str, float] | None = None) -> EncoderSample:
        sample = self._build_sample(
            ts, rl_total, rl_period, rr_total, rr_period,
            rl_metrics, rr_metrics,
        )
        self._last_totals.update(left=rl_total, right=rr_total)
        self._last_total_ts.update(left=ts, right=ts)
        return sample

    def build_single(self, ts: int, side: str, total: int) -> EncoderSample:
        """Build a sample from a legacy single-wheel log line.

        The firmware's legacy ``delta`` value covered its 10 ms control tick,
        not the 100 ms UART reporting interval.  Derive the period from two
        reported totals so the displayed counts/s stays correctly scaled.
        """
        previous_total = self._last_totals[side]
        previous_ts = self._last_total_ts[side]
        period = 0
        if (previous_total is not None and previous_ts is not None
                and 0 < ts - previous_ts <= MAX_VALID_DT_MS):
            period = total - previous_total

        rl_total = total if side == "left" else (self._last_totals["left"] or 0)
        rr_total = total if side == "right" else (self._last_totals["right"] or 0)
        sample = self._build_sample(
            ts,
            rl_total, period if side == "left" else 0,
            rr_total, period if side == "right" else 0,
        )
        self._last_totals[side] = total
        self._last_total_ts[side] = ts
        return sample

    def _build_sample(self, ts: int, rl_total: int, rl_period: int,
                      rr_total: int, rr_period: int,
                      rl_metrics: dict[str, float] | None = None,
                      rr_metrics: dict[str, float] | None = None
                      ) -> EncoderSample:
        dt_ms = NOMINAL_LOG_PERIOD_MS
        if self._prev_ts is not None and self._prev_time_ms is not None:
            delta = ts - self._prev_ts
            if delta < 0:
                # Firmware rebooted: keep the time axis continuous.
                self._offset_ms = self._prev_time_ms + NOMINAL_LOG_PERIOD_MS - ts
            elif 0 < delta <= MAX_VALID_DT_MS:
                dt_ms = float(delta)
            # delta == 0 or huge gap -> keep nominal period as fallback

        time_ms = ts + self._offset_ms
        self._prev_ts = ts
        self._prev_time_ms = time_ms

        rl_speed = rl_period * 1000.0 / dt_ms
        rr_speed = rr_period * 1000.0 / dt_ms
        rl_values = self._derive_wheel_metrics("left", rl_speed, rl_metrics)
        rr_values = self._derive_wheel_metrics("right", rr_speed, rr_metrics)
        return EncoderSample(
            timestamp_ms=ts,
            time_s=time_ms / 1000.0,
            dt_ms=dt_ms,
            rl_total=rl_total, rl_period=rl_period, rl_speed=rl_speed,
            rl_rpm=rl_values[0], rl_rpm_filtered=rl_values[1],
            rl_rad_s=rl_values[2], rl_rad_s_filtered=rl_values[3],
            rl_speed_mps=rl_values[4], rl_speed_mps_filtered=rl_values[5],
            rr_total=rr_total, rr_period=rr_period, rr_speed=rr_speed,
            rr_rpm=rr_values[0], rr_rpm_filtered=rr_values[1],
            rr_rad_s=rr_values[2], rr_rad_s_filtered=rr_values[3],
            rr_speed_mps=rr_values[4], rr_speed_mps_filtered=rr_values[5],
            difference=rl_speed - rr_speed,
            mismatch_pct=mismatch_percent(rl_speed, rr_speed),
        )

    def _derive_wheel_metrics(self, side: str, speed_counts_s: float,
                              supplied: dict[str, float] | None
                              ) -> tuple[float, float, float, float, float, float]:
        supplied = supplied or {}
        rpm = supplied.get("rpm", speed_counts_s * 60.0 / COUNTS_PER_WHEEL_REV)
        rpm_filtered = supplied.get("rpm_filtered")
        if rpm_filtered is None:
            previous = self._ema_rpm[side]
            rpm_filtered = (rpm if previous is None else
                            previous + FIRMWARE_EMA_ALPHA * (rpm - previous))
        self._ema_rpm[side] = rpm_filtered
        rad_s = supplied.get("rad_s", rpm * 2.0 * math.pi / 60.0)
        rad_s_filtered = supplied.get(
            "rad_s_filtered", rpm_filtered * 2.0 * math.pi / 60.0)
        speed_mps = supplied.get(
            "speed_mps", rpm * math.pi * WHEEL_DIAMETER_M / 60.0)
        speed_mps_filtered = supplied.get(
            "speed_mps_filtered",
            rpm_filtered * math.pi * WHEEL_DIAMETER_M / 60.0)
        return (rpm, rpm_filtered, rad_s, rad_s_filtered,
                speed_mps, speed_mps_filtered)


def _parse_firmware_metrics(text: str) -> dict[str, float]:
    """Decode scaled integer UART fields while tolerating older firmware."""
    raw = {key: int(value) for key, value in METRIC_RE.findall(text)}
    result: dict[str, float] = {}
    mappings = {
        "rpm_x100": ("rpm", 100.0),
        "rpm_ema_x100": ("rpm_filtered", 100.0),
        "rad_s_x1000": ("rad_s", 1000.0),
        "rad_s_ema_x1000": ("rad_s_filtered", 1000.0),
        "speed_mm_s": ("speed_mps", 1000.0),
        "speed_ema_mm_s": ("speed_mps_filtered", 1000.0),
    }
    for source, (target, scale) in mappings.items():
        if source in raw:
            result[target] = raw[source] / scale
    return result


def parse_encoder_line(line: str, builder: SampleBuilder) -> EncoderSample | None:
    """Return a sample for a valid encoder line, None for anything else."""
    match = LOG_RE.search(line)
    try:
        if match is not None:
            return builder.build(
                int(match["timestamp"]),
                int(match["rl_total"]), int(match["rl_period"]),
                int(match["rr_total"]), int(match["rr_period"]),
                _parse_firmware_metrics(match["rl_metrics"]),
                _parse_firmware_metrics(match["rr_metrics"]),
            )

        match = SINGLE_ENCODER_LOG_RE.search(line)
        if match is not None:
            return builder.build_single(
                int(match["timestamp"]), match["side"], int(match["total"])
            )
    except (ValueError, OverflowError):
        return None
    return None


# --------------------------------------------------------------------------- #
# Line sources (run in worker threads, never touch the UI directly)
# --------------------------------------------------------------------------- #
class LineSource(QThread):
    """Base class: emits batches of text lines from some source."""

    lines_received = Signal(list)       # list[str]
    opened = Signal(str)                # source name (port or "DEMO")
    error = Signal(str, bool)           # message, was_open_before_error

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._stop_event = threading.Event()

    def request_stop(self) -> None:
        self._stop_event.set()

    def stop_requested(self) -> bool:
        return self._stop_event.is_set()

    def send_command(self, command: str) -> str | None:
        """Send a console command; return an error message on failure."""
        return "This input source does not support sending commands"

    def send_bytes(self, payload: bytes) -> str | None:
        """Send raw bytes; return an error message on failure."""
        return "This input source does not support sending raw bytes"


class SerialReader(LineSource):
    """Reads a serial port (8N1, no flow control) and splits it into lines."""

    def __init__(self, port: str, baudrate: int,
                 parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._port = port
        self._baudrate = baudrate
        self._serial: serial.Serial | None = None
        self._serial_lock = threading.Lock()

    def send_command(self, command: str) -> str | None:
        """Write one CRLF-terminated command without racing the reader."""
        try:
            payload = (command + "\r\n").encode("ascii", errors="strict")
        except UnicodeEncodeError as exc:
            return f"Could not send command: {exc}"
        return self.send_bytes(payload)

    def send_bytes(self, payload: bytes) -> str | None:
        """Write an exact byte sequence without adding a terminator."""
        try:
            with self._serial_lock:
                if self._serial is None or not self._serial.is_open:
                    return "Serial port is not connected"
                self._serial.write(payload)
                self._serial.flush()
        except (serial.SerialException, OSError, ValueError) as exc:
            return f"Could not send data: {exc}"
        return None

    def run(self) -> None:
        try:
            ser = serial.Serial(
                port=self._port,
                baudrate=self._baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                xonxoff=False, rtscts=False, dsrdtr=False,
                timeout=0.05,
            )
        except (serial.SerialException, OSError, ValueError) as exc:
            self.error.emit(f"Cannot open {self._port}: {exc}", False)
            return

        with self._serial_lock:
            self._serial = ser
        self.opened.emit(self._port)
        buf = bytearray()
        pending: list[str] = []
        last_emit = time.monotonic()
        try:
            try:
                ser.reset_input_buffer()
            except (serial.SerialException, OSError):
                pass
            while not self.stop_requested():
                data = ser.read(ser.in_waiting or 1)
                if data:
                    buf.extend(data)
                    while True:
                        nl = buf.find(b"\n")
                        if nl < 0:
                            break
                        raw = bytes(buf[:nl])
                        del buf[:nl + 1]
                        text = raw.decode("utf-8", errors="replace").strip()
                        if text:
                            pending.append(text)
                    if len(buf) > MAX_LINE_BYTES:   # garbage without newline
                        buf.clear()
                now = time.monotonic()
                if pending and now - last_emit >= SERIAL_EMIT_INTERVAL_S:
                    self.lines_received.emit(pending)
                    pending = []
                    last_emit = now
            if pending:
                self.lines_received.emit(pending)
        except (serial.SerialException, OSError, ValueError) as exc:
            if not self.stop_requested():
                self.error.emit(f"Serial connection lost: {exc}", True)
        finally:
            with self._serial_lock:
                self._serial = None
                try:
                    ser.close()
                except Exception:  # noqa: BLE001 - closing must never raise
                    pass


class DemoSource(LineSource):
    """Runs a repeatable tour of the motion modes with matching encoder signs."""

    INTERVAL_S = 0.2
    STEP_S = 3.0

    def run(self) -> None:
        self.opened.emit("DEMO")
        rng = random.Random()
        start = time.monotonic()
        ts0 = 5000
        prev_ts = ts0
        rl_total = 0
        rr_total = 0
        rl_rpm_ema = 0.0
        rr_rpm_ema = 0.0
        iteration = 0
        modes = ("stop", "forward", "turn left", "turn right",
                 "rotate left", "rotate right", "reverse", "stop")
        previous_mode = None
        while not self._stop_event.wait(self.INTERVAL_S):
            iteration += 1
            elapsed = time.monotonic() - start
            ts = int(ts0 + elapsed * 1000)
            dt = (ts - prev_ts) / 1000.0
            prev_ts = ts
            mode = modes[min(int(elapsed // self.STEP_S), len(modes) - 1)]
            lines = []
            if mode != previous_mode:
                lines.append(f"[{ts:>10}] INFO: command accepted: {mode}")
                previous_mode = mode
            scale = {"stop": (0, 0), "forward": (1, 1),
                     "turn left": (0.8, 1), "turn right": (1, 0.8),
                     "rotate left": (-1, 1), "rotate right": (1, -1),
                     "reverse": (-1, -1)}[mode]
            rl_speed = (900 * scale[0] + rng.gauss(0, 9)) if scale[0] else 0
            rr_speed = (900 * scale[1] + rng.gauss(0, 9)) if scale[1] else 0
            rl_period = int(round(rl_speed * dt))
            rr_period = int(round(rr_speed * dt))
            rl_total += rl_period
            rr_total += rr_period
            rl_rpm = rl_speed * 60.0 / COUNTS_PER_WHEEL_REV
            rr_rpm = rr_speed * 60.0 / COUNTS_PER_WHEEL_REV
            rl_rpm_ema += FIRMWARE_EMA_ALPHA * (rl_rpm - rl_rpm_ema)
            rr_rpm_ema += FIRMWARE_EMA_ALPHA * (rr_rpm - rr_rpm_ema)

            def metrics(rpm: float, rpm_ema: float) -> str:
                rad_s = rpm * 2.0 * math.pi / 60.0
                rad_s_ema = rpm_ema * 2.0 * math.pi / 60.0
                speed = rpm * math.pi * WHEEL_DIAMETER_M / 60.0
                speed_ema = rpm_ema * math.pi * WHEEL_DIAMETER_M / 60.0
                return (f"rpm_x100={round(rpm * 100)}, "
                        f"rpm_ema_x100={round(rpm_ema * 100)}, "
                        f"rad_s_x1000={round(rad_s * 1000)}, "
                        f"rad_s_ema_x1000={round(rad_s_ema * 1000)}, "
                        f"speed_mm_s={round(speed * 1000)}, "
                        f"speed_ema_mm_s={round(speed_ema * 1000)}")

            lines.append(
                f"[{ts:>10}] INFO: encoder rear: RL total={rl_total}, period={rl_period}, "
                f"{metrics(rl_rpm, rl_rpm_ema)}; "
                f"RR total={rr_total}, period={rr_period}, "
                f"{metrics(rr_rpm, rr_rpm_ema)}")
            if iteration % 17 == 0:
                lines.append(f"[{ts:>10}] INFO: heartbeat ok")
            if iteration % 41 == 0:
                lines.append(f"[{ts:>10}] INFO: encoder rear: RL total=")   # truncated line
            self.lines_received.emit(lines)


# --------------------------------------------------------------------------- #
# Small widgets
# --------------------------------------------------------------------------- #
class StatusDot(QtWidgets.QWidget):
    """Round status indicator with a soft glow."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QtGui.QColor(COLOR_RED)
        self.setFixedSize(20, 20)

    def set_color(self, color: str) -> None:
        self._color = QtGui.QColor(color)
        self.update()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:  # noqa: N802
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        center = QtCore.QPointF(self.width() / 2, self.height() / 2)
        glow = QtGui.QRadialGradient(center, 10)
        inner = QtGui.QColor(self._color)
        inner.setAlpha(120)
        outer = QtGui.QColor(self._color)
        outer.setAlpha(0)
        glow.setColorAt(0.0, inner)
        glow.setColorAt(0.5, inner)
        glow.setColorAt(1.0, outer)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(center, 10, 10)
        painter.setBrush(self._color)
        painter.drawEllipse(center, 5.5, 5.5)
        painter.end()


class ChannelCard(QtWidgets.QFrame):
    """Saleae-like channel entry: colour bar, enable checkbox, live values."""

    visibility_changed = Signal(bool)

    def __init__(self, code: str, name: str, color: str,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setStyleSheet(f"QFrame#card {{ border-left: 4px solid {color}; }}")

        self.checkbox = QtWidgets.QCheckBox(f"{code} \u2014 {name}")
        self.checkbox.setChecked(True)
        self.checkbox.setStyleSheet(
            f"QCheckBox {{ font-weight: 700; color: {color}; }}"
            f"QCheckBox::indicator:checked {{ background-color: {color}; border-color: {color}; }}"
        )
        self.checkbox.toggled.connect(self.visibility_changed)

        self.speed_label = QtWidgets.QLabel("\u2014")
        self.speed_label.setObjectName("mono")
        self.speed_label.setStyleSheet(f"font-size: 26px; font-weight: 700; color: {color};")
        unit = QtWidgets.QLabel("counts/s")
        unit.setObjectName("muted")

        self.period_label = QtWidgets.QLabel("\u2014")
        self.period_label.setObjectName("mono")
        self.total_label = QtWidgets.QLabel("\u2014")
        self.total_label.setObjectName("mono")
        self.rpm_label = QtWidgets.QLabel("\u2014")
        self.rpm_label.setObjectName("mono")
        self.rad_s_label = QtWidgets.QLabel("\u2014")
        self.rad_s_label.setObjectName("mono")
        self.mps_label = QtWidgets.QLabel("\u2014")
        self.mps_label.setObjectName("mono")

        speed_row = QtWidgets.QHBoxLayout()
        speed_row.addWidget(self.speed_label)
        speed_row.addWidget(unit, 0, Qt.AlignmentFlag.AlignBottom)
        speed_row.addStretch(1)

        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(2)
        for row, (caption, value) in enumerate((("RPM raw / EMA", self.rpm_label),
                                                ("rad/s raw / EMA", self.rad_s_label),
                                                ("m/s raw / EMA", self.mps_label),
                                                ("Period", self.period_label),
                                                ("Total", self.total_label))):
            cap = QtWidgets.QLabel(caption)
            cap.setObjectName("muted")
            grid.addWidget(cap, row, 0)
            grid.addWidget(value, row, 1, Qt.AlignmentFlag.AlignRight)
        grid.setColumnStretch(1, 1)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)
        layout.addWidget(self.checkbox)
        layout.addLayout(speed_row)
        layout.addLayout(grid)
        self.setMinimumHeight(180)

    def is_enabled(self) -> bool:
        return self.checkbox.isChecked()

    def set_values(self, speed: float, rpm: float, rpm_filtered: float,
                   rad_s: float, rad_s_filtered: float,
                   speed_mps: float, speed_mps_filtered: float,
                   period: int, total: int) -> None:
        self.speed_label.setText(f"{speed:,.1f}")
        self.rpm_label.setText(f"{rpm:+,.2f} / {rpm_filtered:+,.2f}")
        self.rad_s_label.setText(f"{rad_s:+,.3f} / {rad_s_filtered:+,.3f}")
        self.mps_label.setText(f"{speed_mps:+,.3f} / {speed_mps_filtered:+,.3f}")
        self.period_label.setText(f"{period:,d}")
        self.total_label.setText(f"{total:,d}")

    def clear_values(self) -> None:
        for label in (self.speed_label, self.rpm_label, self.rad_s_label, self.mps_label,
                      self.period_label, self.total_label):
            label.setText("\u2014")


class DifferenceCard(QtWidgets.QFrame):
    """RL - RR difference and speed mismatch with traffic-light status."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")

        title = QtWidgets.QLabel("DIFFERENCE")
        title.setObjectName("sectionTitle")

        self.diff_label = QtWidgets.QLabel("\u2014")
        self.diff_label.setObjectName("mono")
        self.diff_label.setStyleSheet("font-size: 20px; font-weight: 700;")
        diff_unit = QtWidgets.QLabel("counts/s  (RL \u2212 RR)")
        diff_unit.setObjectName("muted")

        self.mismatch_label = QtWidgets.QLabel("\u2014")
        self.mismatch_label.setObjectName("mono")
        self.mismatch_label.setStyleSheet("font-size: 20px; font-weight: 700;")
        mismatch_caption = QtWidgets.QLabel("Speed mismatch")
        mismatch_caption.setObjectName("muted")

        self.status_label = QtWidgets.QLabel("NO DATA")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint = QtWidgets.QLabel(
            f"OK \u2264 {MISMATCH_OK_PCT:g}%   \u2022   WARN \u2264 {MISMATCH_WARN_PCT:g}%   \u2022   HIGH > {MISMATCH_WARN_PCT:g}%"
        )
        hint.setObjectName("muted")
        hint.setStyleSheet("font-size: 11px;")
        hint.setWordWrap(True)
        self._set_status("NO DATA", COLOR_MUTED)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(3)
        layout.addWidget(title)
        layout.addWidget(self.diff_label)
        layout.addWidget(diff_unit)
        layout.addSpacing(6)
        layout.addWidget(mismatch_caption)
        layout.addWidget(self.mismatch_label)
        layout.addSpacing(4)
        layout.addWidget(self.status_label)
        layout.addWidget(hint)
        self.setMinimumHeight(170)

    def _set_status(self, text: str, color: str) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(
            f"background-color: {color}; color: #0b0d10; font-weight: 700; "
            f"border-radius: 4px; padding: 4px;"
        )
        self.mismatch_label.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {color if color != COLOR_MUTED else COLOR_TEXT};"
        )

    def set_values(self, difference: float, mismatch_pct: float) -> None:
        self.diff_label.setText(f"{difference:+,.1f}")
        self.mismatch_label.setText(f"{mismatch_pct:.1f} %")
        if mismatch_pct <= MISMATCH_OK_PCT:
            self._set_status("OK", COLOR_GREEN)
        elif mismatch_pct <= MISMATCH_WARN_PCT:
            self._set_status("WARN", COLOR_YELLOW)
        else:
            self._set_status("HIGH", COLOR_RED)

    def clear_values(self) -> None:
        self.diff_label.setText("\u2014")
        self.mismatch_label.setText("\u2014")
        self._set_status("NO DATA", COLOR_MUTED)


class DashedGridAxis(pg.AxisItem):
    """Axis whose long grid lines are drawn dashed (short tick marks stay solid)."""

    def drawPicture(self, p, axisSpec, tickSpecs, textSpecs) -> None:  # noqa: N802
        try:
            patched = []
            for pen, p1, p2 in tickSpecs:
                length = abs(p2.x() - p1.x()) + abs(p2.y() - p1.y())
                if length > 30:   # grid line, not a tick mark
                    pen = QtGui.QPen(pen)
                    pen.setStyle(Qt.PenStyle.DashLine)
                patched.append((pen, p1, p2))
            tickSpecs = patched
        except Exception:  # noqa: BLE001 - fall back to default drawing
            pass
        super().drawPicture(p, axisSpec, tickSpecs, textSpecs)


class PlotArea(pg.PlotWidget):
    """PlotWidget with two overlay labels (empty-state and crosshair read-out)."""

    mouse_left = Signal()

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(
            parent,
            axisItems={"bottom": DashedGridAxis("bottom"), "left": DashedGridAxis("left")},
        )
        self.empty_label = QtWidgets.QLabel(self)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.empty_label.setStyleSheet("background: transparent;")

        self.hover_label = QtWidgets.QLabel(self)
        self.hover_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hover_label.setStyleSheet(
            "background-color: rgba(11, 13, 16, 215); border: 1px solid #2b3440;"
            "border-radius: 4px; padding: 6px 8px;"
        )
        self.hover_label.hide()
        self.viewport().installEventFilter(self)

    def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent) -> bool:  # noqa: N802
        if obj is self.viewport() and event.type() == QtCore.QEvent.Type.Leave:
            self.mouse_left.emit()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        # pyqtgraph calls resizeEvent(None) inside its own __init__, before our labels exist.
        if "empty_label" in self.__dict__ and "hover_label" in self.__dict__:
            self.empty_label.setGeometry(self.rect())
            self.hover_label.move(72, 12)


# --------------------------------------------------------------------------- #
# Main window
# --------------------------------------------------------------------------- #
def _natural_key(text: str) -> list[object]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]


def _is_ch340_port(port: object) -> bool:
    """Recognize common WCH CH340/CH341 USB-UART descriptors."""
    fields = (getattr(port, "description", ""), getattr(port, "manufacturer", ""),
              getattr(port, "product", ""), getattr(port, "hwid", ""))
    identity = " ".join(str(field) for field in fields if field).upper()
    vid = getattr(port, "vid", None)
    return ("CH340" in identity or "CH341" in identity or
            "USB-SERIAL CH34" in identity or vid == 0x1A86)


class CommandHistoryLineEdit(QtWidgets.QLineEdit):
    """Single-line command editor with terminal-style Up/Down history."""

    MAX_HISTORY = 100

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._history_mode = "text"
        self._histories: dict[str, list[str]] = {"text": [], "hex": []}
        self._history_indices: dict[str, int] = {"text": 0, "hex": 0}
        self._drafts: dict[str, str] = {"text": "", "hex": ""}

    def set_history_mode(self, mode: str) -> None:
        """Switch between independent Text and HEX histories."""
        mode = mode if mode in self._histories else "text"
        if mode == self._history_mode:
            return

        old_mode = self._history_mode
        if self._history_indices[old_mode] == len(self._histories[old_mode]):
            self._drafts[old_mode] = self.text()

        self._history_mode = mode
        self._history_indices[mode] = len(self._histories[mode])
        self.setText(self._drafts[mode])
        self.setCursorPosition(len(self.text()))

    def add_to_history(self, value: str) -> None:
        """Remember one successfully transmitted value."""
        value = value.strip()
        if not value:
            return

        history = self._histories[self._history_mode]
        if not history or history[-1] != value:
            history.append(value)
            del history[:-self.MAX_HISTORY]
        self._history_indices[self._history_mode] = len(history)
        self._drafts[self._history_mode] = ""

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Up:
            self._show_older_command()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Down:
            self._show_newer_command()
            event.accept()
            return
        super().keyPressEvent(event)

    def _show_older_command(self) -> None:
        history = self._histories[self._history_mode]
        if not history:
            return

        index = self._history_indices[self._history_mode]
        if index == len(history):
            self._drafts[self._history_mode] = self.text()
        if index > 0:
            index -= 1
            self._history_indices[self._history_mode] = index
            self.setText(history[index])
            self.setCursorPosition(len(self.text()))

    def _show_newer_command(self) -> None:
        history = self._histories[self._history_mode]
        index = self._history_indices[self._history_mode]
        if index >= len(history):
            return

        index += 1
        self._history_indices[self._history_mode] = index
        if index < len(history):
            self.setText(history[index])
        else:
            self.setText(self._drafts[self._history_mode])
        self.setCursorPosition(len(self.text()))


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, demo: bool, port: str, baud: int) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE + ("  [DEMO]" if demo else ""))
        self._demo = demo
        self._initial_port = port
        self._initial_baud = baud

        # data state
        self._builder = SampleBuilder()
        self._stop_timer = StopTimer(COUNTS_PER_WHEEL_REV)
        self._stop_results: list[StopResult] = []
        self.robot = RobotState()
        self._samples: deque[EncoderSample] = deque()
        self._latest: EncoderSample | None = None
        self._total_count = 0
        self._last_data_mono: float | None = None
        self._dirty = False
        self._paused = False
        self._pause_t_end: float | None = None
        self._vis_samples: list[EncoderSample] = []
        self._vis_times = np.empty(0)
        self._follow_target_end: float | None = None
        self._view_end: float | None = None
        self._auto_y_range: tuple[float, float] | None = None
        self._motion_panel_width = 420

        # connection state
        self._worker: LineSource | None = None
        self._conn_state = "disconnected"      # disconnected | connecting | connected
        self._ports_initialized = False

        # console state
        self._console_buffer: deque[str] = deque(maxlen=CONSOLE_MAX_LINES)
        self._console_pending: list[str] = []
        self._console_paused = False
        self._console_maximized = False

        self._build_ui()
        self._refresh_ports()
        self._apply_connection_ui()
        self._update_status()

        self._plot_timer = QTimer(self)
        self._plot_timer.timeout.connect(self._on_plot_tick)
        self._plot_timer.start(PLOT_REFRESH_MS)
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._update_status)
        self._status_timer.start(STATUS_REFRESH_MS)
        self._console_timer = QTimer(self)
        self._console_timer.timeout.connect(self._flush_console)
        self._console_timer.start(CONSOLE_FLUSH_MS)

        self._refresh_plot()

    # ------------------------------------------------------------------ UI --
    def _build_ui(self) -> None:
        central = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(central)
        root.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)
        self.dashboard_layout = root
        self.header_frame = self._build_header()
        root.addWidget(self.header_frame)

        self.dashboard_body = QtWidgets.QSplitter(Qt.Orientation.Horizontal)
        self.dashboard_body.setChildrenCollapsible(False)
        self.dashboard_body.setMinimumHeight(610)
        self.dashboard_body.addWidget(self._build_left_panel())
        self.dashboard_body.addWidget(self._build_plot_panel())
        self.motion_panel = MotionPanel(self.robot)
        self.dashboard_body.addWidget(self.motion_panel)
        self.dashboard_body.setStretchFactor(0, 0)
        self.dashboard_body.setStretchFactor(1, 1)
        self.dashboard_body.setStretchFactor(2, 0)
        self.dashboard_body.setSizes([380, 920, 420])

        self.console_frame = self._build_console()
        root.addWidget(self.dashboard_body, 1)
        root.addWidget(self.console_frame)

        self.dashboard_scroll = QtWidgets.QScrollArea()
        self.dashboard_scroll.setWidgetResizable(True)
        self.dashboard_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.dashboard_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.dashboard_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.dashboard_scroll.setWidget(central)
        self.setCentralWidget(self.dashboard_scroll)
        self.setStatusBar(QtWidgets.QStatusBar())

    def _build_header(self) -> QtWidgets.QFrame:
        frame = QtWidgets.QFrame()
        frame.setObjectName("panel")
        outer = QtWidgets.QVBoxLayout(frame)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(8)

        # row 1: title + status
        row1 = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel(APP_TITLE)
        title.setObjectName("title")
        self.status_dot = StatusDot()
        self.status_text = QtWidgets.QLabel("Disconnected")
        self.status_text.setObjectName("statusText")
        self.count_label = QtWidgets.QLabel("Samples: 0")
        self.count_label.setObjectName("mono")
        self.ts_label = QtWidgets.QLabel("FW timestamp: \u2014")
        self.ts_label.setObjectName("mono")
        self.header_toggle_button = QtWidgets.QPushButton("▲ Thu gọn")
        self.header_toggle_button.setFixedWidth(100)
        self.header_toggle_button.setToolTip("Ẩn phần lựa chọn và điều chỉnh")
        self.header_toggle_button.clicked.connect(self._toggle_header_controls)
        row1.addWidget(title)
        row1.addWidget(self.header_toggle_button)
        row1.addStretch(1)
        row1.addWidget(self.count_label)
        row1.addSpacing(16)
        row1.addWidget(self.ts_label)
        row1.addSpacing(20)
        row1.addWidget(self.status_dot)
        row1.addWidget(self.status_text)
        outer.addLayout(row1)

        # Keep the title, live counters, connection state and collapse button
        # visible while all user-adjustable controls are hidden together.
        self.header_controls = QtWidgets.QWidget()
        controls_layout = QtWidgets.QVBoxLayout(self.header_controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(8)
        outer.addWidget(self.header_controls)

        # row 2: serial controls
        row2 = QtWidgets.QHBoxLayout()
        row2.setSpacing(8)
        self.port_combo = QtWidgets.QComboBox()
        self.port_combo.setEditable(False)
        self.port_combo.setMinimumWidth(170)
        self.port_combo.setToolTip("Serial ports currently detected on this computer")
        self.baud_combo = QtWidgets.QComboBox()
        self.baud_combo.setEditable(False)
        for value in BAUD_CHOICES:
            self.baud_combo.addItem(str(value), value)
        self.baud_combo.setCurrentText(str(self._initial_baud))
        self.baud_combo.setMinimumWidth(110)
        self.refresh_button = QtWidgets.QPushButton("Refresh")
        self.refresh_button.clicked.connect(self._refresh_ports)
        self.connect_button = QtWidgets.QPushButton("Connect")
        self.connect_button.setMinimumWidth(110)
        self.connect_button.clicked.connect(self._toggle_connection)

        port_caption = QtWidgets.QLabel("Port")
        port_caption.setObjectName("muted")
        baud_caption = QtWidgets.QLabel("Baudrate")
        baud_caption.setObjectName("muted")
        fmt = QtWidgets.QLabel("8N1 \u2022 no flow control")
        fmt.setObjectName("muted")
        for widget in (port_caption, self.port_combo, baud_caption, self.baud_combo,
                       self.refresh_button, self.connect_button, fmt):
            row2.addWidget(widget)
        row2.addStretch(1)
        controls_layout.addLayout(row2)

        # row 3: STM32 motor-console command transmitter
        row3 = QtWidgets.QHBoxLayout()
        row3.setSpacing(8)
        command_caption = QtWidgets.QLabel("Command")
        command_caption.setObjectName("muted")
        self.command_mode_combo = QtWidgets.QComboBox()
        self.command_mode_combo.addItem("Text", "text")
        self.command_mode_combo.addItem("HEX", "hex")
        self.command_mode_combo.setFixedWidth(82)
        self.command_mode_combo.setToolTip("Text adds CRLF; HEX sends the entered bytes exactly")
        self.command_mode_combo.currentIndexChanged.connect(self._on_command_mode_changed)
        self.command_input = CommandHistoryLineEdit()
        self.command_input.setPlaceholderText(
            "Type a command, e.g. start, stop, clear, pi period 10"
        )
        self.command_input.setToolTip(
            "Press Up/Down to browse commands sent successfully in this session"
        )
        self.command_input.setMaxLength(31)  # firmware console line buffer is 32 bytes
        self.command_input.returnPressed.connect(self._send_typed_command)
        self.send_button = QtWidgets.QPushButton("Send")
        self.send_button.clicked.connect(self._send_typed_command)

        row3.addWidget(command_caption)
        row3.addWidget(self.command_mode_combo)
        row3.addWidget(self.command_input, 1)
        row3.addWidget(self.send_button)
        controls_layout.addLayout(row3)

        quick_row = QtWidgets.QHBoxLayout()
        quick_row.setSpacing(6)
        self.command_buttons: list[QtWidgets.QPushButton] = []
        for label, command in (
            ("Start rear", "start"),
            ("Rear right", "start right"),
            ("Front left", "start front left"),
            ("Left group", "start group left"),
            ("Right group", "start group right"),
            ("Stop", "stop"),
            ("Forward", "forward"),
            ("Start all", "start all"),
            ("Reverse", "reverse"),
        ):
            button = QtWidgets.QPushButton(label)
            button.setToolTip(f"Send: {command}")
            button.clicked.connect(
                lambda _checked=False, value=command: self._send_command(value)
            )
            self.command_buttons.append(button)
            quick_row.addWidget(button)
        quick_row.addStretch(1)
        controls_layout.addLayout(quick_row)

        maneuver_row = QtWidgets.QHBoxLayout()
        maneuver_caption = QtWidgets.QLabel("Maneuvers")
        maneuver_caption.setObjectName("muted")
        maneuver_row.addWidget(maneuver_caption)
        for label, command in (
            ("Turn left", "turn left"),
            ("Turn right", "turn right"),
            ("Rotate left", "rotate left"),
            ("Rotate right", "rotate right"),
            ("Ramp stop", "ramp stop"),
            ("Brake", "brake"),
        ):
            button = QtWidgets.QPushButton(label)
            button.setToolTip(f"Send: {command}")
            button.clicked.connect(
                lambda _checked=False, value=command: self._send_command(value)
            )
            self.command_buttons.append(button)
            maneuver_row.addWidget(button)
        maneuver_row.addStretch(1)

        # Runtime PWM duty tuning
        row4 = QtWidgets.QHBoxLayout()
        row4.setSpacing(7)
        duty_caption = QtWidgets.QLabel("Wheel duty")
        duty_caption.setObjectName("muted")
        duty_hint = QtWidgets.QLabel("0.00 – 1.00")
        duty_hint.setObjectName("muted")
        row4.addWidget(duty_caption)
        row4.addWidget(duty_hint)

        self.duty_spins: dict[str, QtWidgets.QDoubleSpinBox] = {}
        self.duty_controls: list[QtWidgets.QWidget] = []
        for code, full_name, default in (
            ("fl", "FRONT_LEFT", 0.96),
            ("fr", "FRONT_RIGHT", 1.00),
            ("rl", "REAR_LEFT", 0.96),
            ("rr", "REAR_RIGHT", 1.00),
        ):
            label = QtWidgets.QLabel(code.upper())
            label.setObjectName("mono")
            label.setToolTip(full_name)
            spin = QtWidgets.QDoubleSpinBox()
            spin.setRange(0.0, 1.0)
            spin.setDecimals(2)
            spin.setSingleStep(0.01)
            spin.setValue(default)
            spin.setKeyboardTracking(False)
            spin.setFixedWidth(76)
            spin.setToolTip(f"{full_name} normalized PWM duty")
            send = QtWidgets.QPushButton("Set")
            send.setFixedWidth(48)
            send.setToolTip(f"Apply duty to {full_name} immediately")
            send.clicked.connect(
                lambda _checked=False, wheel=code: self._send_wheel_duty(wheel)
            )
            self.duty_spins[code] = spin
            self.duty_controls.extend((spin, send))
            row4.addWidget(label)
            row4.addWidget(spin)
            row4.addWidget(send)
            row4.addSpacing(5)

        self.send_all_duties_button = QtWidgets.QPushButton("Set all duties")
        self.send_all_duties_button.clicked.connect(self._send_all_duties)
        self.read_duties_button = QtWidgets.QPushButton("Read duties")
        self.read_duties_button.clicked.connect(lambda: self._send_command("duty"))
        self.duty_controls.extend((self.send_all_duties_button, self.read_duties_button))
        maneuver_row.addWidget(self.send_all_duties_button)
        maneuver_row.addWidget(self.read_duties_button)
        controls_layout.addLayout(maneuver_row)

        self.stop_label = QtWidgets.QLabel(STOP_TEST_HINT)
        self.stop_label.setObjectName("muted")
        self.stop_label.setWordWrap(True)
        self.stop_label.setToolTip(
            "Rear wheels only, mean of RL and RR, measured on the STM32 clock.\n"
            "The encoder log comes every 100 ms, so the time is a range; "
            "compare the rolled angle.")
        controls_layout.addWidget(self.stop_label)
        row4.addStretch(1)
        controls_layout.addLayout(row4)

        # Fixed PI-loop timing.  It is configurable now, although the actual
        # PI-to-PWM stage is deliberately added in a later task.
        pi_row = QtWidgets.QHBoxLayout()
        pi_row.setSpacing(7)
        pi_caption = QtWidgets.QLabel("PI period")
        pi_caption.setObjectName("muted")
        self.pi_period_spin = QtWidgets.QSpinBox()
        self.pi_period_spin.setRange(10, 100)
        self.pi_period_spin.setSingleStep(5)
        self.pi_period_spin.setValue(10)
        self.pi_period_spin.setSuffix(" ms")
        self.pi_period_spin.setKeyboardTracking(False)
        self.pi_period_spin.setFixedWidth(90)
        self.pi_period_spin.setToolTip(
            "Fixed update period of the left/right PI scheduler; 10 ms is the recommended default"
        )
        self.set_pi_period_button = QtWidgets.QPushButton("Set")
        self.set_pi_period_button.setFixedWidth(48)
        self.set_pi_period_button.setToolTip("Send the selected PI period to the STM32")
        self.set_pi_period_button.clicked.connect(self._send_pi_period)
        pi_hint = QtWidgets.QLabel("10–100 ms · recommended: 10 ms")
        pi_hint.setObjectName("muted")
        self.pi_period_controls: list[QtWidgets.QWidget] = [
            self.pi_period_spin, self.set_pi_period_button,
        ]
        pi_row.addWidget(pi_caption)
        pi_row.addWidget(self.pi_period_spin)
        pi_row.addWidget(self.set_pi_period_button)
        pi_row.addWidget(pi_hint)
        pi_row.addStretch(1)
        controls_layout.addLayout(pi_row)

        # P is deliberately explicit: setting target/gain does not move the
        # robot until Enable P is pressed, and Disable P issues a hard stop.
        p_row = QtWidgets.QHBoxLayout()
        p_row.setSpacing(6)
        p_caption = QtWidgets.QLabel("P speed")
        p_caption.setObjectName("muted")
        p_row.addWidget(p_caption)
        self.p_target_spins: dict[str, QtWidgets.QDoubleSpinBox] = {}
        self.p_gain_spins: dict[str, QtWidgets.QDoubleSpinBox] = {}
        for side, label in (("L", "L RPM"), ("R", "R RPM")):
            caption = QtWidgets.QLabel(label)
            caption.setObjectName("mono")
            target = QtWidgets.QDoubleSpinBox()
            target.setRange(-500.0, 500.0)
            target.setDecimals(1)
            target.setSingleStep(10.0)
            target.setSuffix(" rpm")
            target.setKeyboardTracking(False)
            target.setFixedWidth(100)
            target.setToolTip(f"Signed target RPM for the {side.lower()} side")
            self.p_target_spins[side] = target
            p_row.addWidget(caption)
            p_row.addWidget(target)
        for side in ("L", "R"):
            caption = QtWidgets.QLabel(f"Kp {side}")
            caption.setObjectName("mono")
            gain = QtWidgets.QDoubleSpinBox()
            gain.setRange(0.0, 0.05)
            gain.setDecimals(4)
            gain.setSingleStep(0.001)
            gain.setValue(DEFAULT_P_GAIN)
            gain.setKeyboardTracking(False)
            gain.setFixedWidth(78)
            gain.setToolTip("Normalized PWM per RPM; firmware default 0.0200")
            self.p_gain_spins[side] = gain
            p_row.addWidget(caption)
            p_row.addWidget(gain)
        self.set_p_button = QtWidgets.QPushButton("Set P")
        self.set_p_button.setToolTip("Send both P targets and gains; remains disarmed")
        self.set_p_button.clicked.connect(self._send_p_settings)
        self.enable_p_button = QtWidgets.QPushButton("Enable P")
        self.enable_p_button.setToolTip("Enable closed-loop P control")
        self.enable_p_button.clicked.connect(self._enable_p)
        self.disable_p_button = QtWidgets.QPushButton("Disable P")
        self.disable_p_button.setToolTip("Disable P control and stop all motors immediately")
        self.disable_p_button.clicked.connect(self._disable_p)
        self.read_p_button = QtWidgets.QPushButton("Read P")
        self.read_p_button.clicked.connect(lambda: self._send_command("p"))
        self.p_controls: list[QtWidgets.QWidget] = [
            *self.p_target_spins.values(), *self.p_gain_spins.values(),
            self.set_p_button, self.enable_p_button, self.disable_p_button, self.read_p_button,
        ]
        for widget in (self.set_p_button, self.enable_p_button,
                       self.disable_p_button, self.read_p_button):
            p_row.addWidget(widget)
        p_row.addStretch(1)
        controls_layout.addLayout(p_row)
        return frame

    def _toggle_header_controls(self) -> None:
        """Collapse/expand the top configuration area without losing its state."""
        collapse = not self.header_controls.isHidden()
        self.header_controls.setVisible(not collapse)
        if collapse:
            self.header_toggle_button.setText("▼ Mở rộng")
            self.header_toggle_button.setToolTip("Hiện phần lựa chọn và điều chỉnh")
        else:
            self.header_toggle_button.setText("▲ Thu gọn")
            self.header_toggle_button.setToolTip("Ẩn phần lựa chọn và điều chỉnh")

        # Recalculate the scrollable dashboard immediately so the graph moves
        # up when controls are collapsed and returns to place when expanded.
        if hasattr(self, "dashboard_scroll"):
            dashboard = self.dashboard_scroll.widget()
            if dashboard is not None:
                dashboard.adjustSize()

    def _build_left_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        panel.setMinimumWidth(360)
        panel.setMaximumWidth(410)
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(8)

        caption = QtWidgets.QLabel("CHANNELS")
        caption.setObjectName("sectionTitle")
        layout.addWidget(caption)

        self.card_rl = ChannelCard("RL", "REAR_LEFT", COLOR_RL)
        self.card_rr = ChannelCard("RR", "REAR_RIGHT", COLOR_RR)
        self.card_rl.visibility_changed.connect(lambda _checked: self._refresh_plot())
        self.card_rr.visibility_changed.connect(lambda _checked: self._refresh_plot())
        layout.addWidget(self.card_rl)
        layout.addWidget(self.card_rr)
        self.diff_card = DifferenceCard()
        layout.addWidget(self.diff_card)
        layout.addStretch(1)
        return panel

    def _build_plot_panel(self) -> QtWidgets.QWidget:
        container = QtWidgets.QWidget()
        container.setMinimumWidth(475)
        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(4, 0, 0, 0)
        layout.setSpacing(6)

        # toolbar
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(8)
        window_caption = QtWidgets.QLabel("Time window")
        window_caption.setObjectName("muted")
        self.window_combo = QtWidgets.QComboBox()
        for seconds in TIME_WINDOWS_S:
            self.window_combo.addItem(f"{seconds} s", seconds)
        self.window_combo.setCurrentIndex(TIME_WINDOWS_S.index(DEFAULT_WINDOW_S))
        self.window_combo.currentIndexChanged.connect(self._on_window_changed)

        self.autoscale_check = QtWidgets.QCheckBox("Autoscale Y")
        self.autoscale_check.setChecked(True)
        self.autoscale_check.toggled.connect(self._on_autoscale_toggled)

        self.follow_check = QtWidgets.QCheckBox("Follow live")
        self.follow_check.setChecked(True)
        self.follow_check.setToolTip("Keep the newest samples at the right side of the chart")
        self.follow_check.toggled.connect(self._on_follow_toggled)

        self.smooth_check = QtWidgets.QCheckBox("Smooth")
        self.smooth_check.setChecked(True)
        self.smooth_check.setToolTip(
            "Apply display-only exponential smoothing; raw values and CSV remain unchanged"
        )
        self.smooth_check.toggled.connect(lambda _checked: self._refresh_plot())

        self.zoom_in_button = QtWidgets.QPushButton("Zoom +")
        self.zoom_in_button.setToolTip(
            "Zoom in. The mouse wheel also zooms; drag the graph to pan."
        )
        self.zoom_in_button.clicked.connect(lambda: self._zoom_plot(0.70))
        self.zoom_out_button = QtWidgets.QPushButton("Zoom −")
        self.zoom_out_button.setToolTip(
            "Zoom out. Disable Autoscale Y to zoom the vertical axis too."
        )
        self.zoom_out_button.clicked.connect(lambda: self._zoom_plot(1.40))
        self.reset_view_button = QtWidgets.QPushButton("Reset view")
        self.reset_view_button.clicked.connect(self._reset_view)

        self.pause_button = QtWidgets.QPushButton("Pause")
        self.pause_button.setCheckable(True)
        self.pause_button.setProperty("role", "pause")
        self.pause_button.setToolTip(
            "Freeze the chart. UART keeps being read and recorded; Resume returns to live."
        )
        self.pause_button.toggled.connect(self._on_pause_toggled)
        self.clear_button = QtWidgets.QPushButton("Clear")
        self.clear_button.setToolTip(
            "Clear chart data, pending CSV rows, statistics, and the visible UART log"
        )
        self.clear_button.clicked.connect(self._clear_session)
        self.export_button = QtWidgets.QPushButton("Export CSV")
        self.export_button.clicked.connect(self._export_csv)
        self.raw_check = QtWidgets.QCheckBox("Raw UART log")
        self.raw_check.setChecked(True)
        self.raw_check.toggled.connect(self._on_raw_toggled)

        self.motion_check = QtWidgets.QCheckBox("Robot motion")
        self.motion_check.setChecked(True)
        self.motion_check.setToolTip(
            "Show or hide the robot motion panel and resize the chart automatically"
        )
        self.motion_check.toggled.connect(self._on_motion_toggled)

        bar.addWidget(window_caption)
        bar.addWidget(self.window_combo)
        bar.addSpacing(8)
        bar.addWidget(self.autoscale_check)
        bar.addWidget(self.follow_check)
        bar.addStretch(1)
        layout.addLayout(bar)

        actions = QtWidgets.QHBoxLayout()
        actions.setSpacing(6)
        for widget in (self.zoom_in_button, self.zoom_out_button,
                       self.reset_view_button, self.pause_button,
                       self.clear_button):
            actions.addWidget(widget)
        actions.addStretch(1)
        layout.addLayout(actions)

        output_bar = QtWidgets.QHBoxLayout()
        output_bar.addWidget(self.export_button)
        output_bar.addWidget(self.raw_check)
        output_bar.addWidget(self.smooth_check)
        output_bar.addWidget(self.motion_check)
        output_bar.addStretch(1)
        layout.addLayout(output_bar)

        # plot
        self.plot = PlotArea()
        self.plot.setBackground("#090b0e")
        self.plot.setMinimumHeight(220)
        item = self.plot.getPlotItem()
        item.setMenuEnabled(False)
        item.hideButtons()
        item.vb.disableAutoRange()
        item.vb.setMouseEnabled(x=True, y=False)
        item.vb.sigRangeChangedManually.connect(self._on_manual_range_changed)
        item.showGrid(x=True, y=True, alpha=0.22)
        item.setLabel("bottom", "Time (s)", color=COLOR_MUTED)
        item.setLabel("left", "Speed (counts/s)", color=COLOR_MUTED)
        for name in ("bottom", "left"):
            axis = item.getAxis(name)
            axis.setPen(pg.mkPen("#5b6674"))
            axis.setTextPen(pg.mkPen(COLOR_MUTED))
        item.addLegend(offset=(-12, 10), brush=pg.mkBrush(11, 13, 16, 200),
                       pen=pg.mkPen("#2b3440"), labelTextColor=COLOR_TEXT)
        self.curve_rl = item.plot(pen=pg.mkPen(COLOR_RL, width=2), name="RL \u2014 REAR_LEFT")
        self.curve_rr = item.plot(pen=pg.mkPen(COLOR_RR, width=2), name="RR \u2014 REAR_RIGHT")
        item.addItem(pg.InfiniteLine(pos=0, angle=0, movable=False,
                                     pen=pg.mkPen("#7b8797", width=1,
                                                  style=Qt.PenStyle.DashLine)),
                     ignoreBounds=True)

        # crosshair
        cross_pen = pg.mkPen(QtGui.QColor(201, 209, 219, 130), width=1)
        self.cross_v = pg.InfiniteLine(angle=90, movable=False, pen=cross_pen)
        self.cross_h = pg.InfiniteLine(angle=0, movable=False, pen=cross_pen)
        self.marker_rl = pg.ScatterPlotItem(size=9, pen=pg.mkPen("#0b0d10", width=1.5),
                                            brush=pg.mkBrush(COLOR_RL))
        self.marker_rr = pg.ScatterPlotItem(size=9, pen=pg.mkPen("#0b0d10", width=1.5),
                                            brush=pg.mkBrush(COLOR_RR))
        for obj in (self.cross_v, self.cross_h, self.marker_rl, self.marker_rr):
            item.addItem(obj, ignoreBounds=True)
            obj.hide()
        self._mouse_proxy = pg.SignalProxy(self.plot.scene().sigMouseMoved,
                                           rateLimit=60, slot=self._on_mouse_moved)
        self.plot.mouse_left.connect(self._hide_hover)

        layout.addWidget(self.plot, 1)
        return container

    def _build_console(self) -> QtWidgets.QFrame:
        frame = QtWidgets.QFrame()
        frame.setObjectName("panel")
        layout = QtWidgets.QVBoxLayout(frame)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(4)

        title_row = QtWidgets.QHBoxLayout()
        title_row.setSpacing(6)
        self.console_caption = QtWidgets.QLabel(
            f"RAW UART LOG  (last {CONSOLE_MAX_LINES} lines)"
        )
        self.console_caption.setObjectName("sectionTitle")
        color_legend = QtWidgets.QLabel(
            '<span style="color:#58a6ff"><b>INFO</b></span> · '
            f'<span style="color:{COLOR_YELLOW}"><b>WARN</b></span> · '
            '<span style="color:#ff6b6b"><b>ERROR</b></span> · '
            '<span style="color:#4ade80"><b>TX</b></span> · '
            '<span style="color:#c084fc"><b>GUI</b></span>'
        )
        color_legend.setToolTip(
            "RL: cyan · RR: cam · FL: tím · FR: xanh lá · giá trị: trắng"
        )
        self.console_pause_button = QtWidgets.QPushButton("⏸ Stop log")
        self.console_pause_button.setToolTip(
            "Đóng băng phần hiển thị; UART và bộ đệm vẫn tiếp tục nhận dữ liệu"
        )
        self.console_pause_button.clicked.connect(self._toggle_console_pause)
        self.console_maximize_button = QtWidgets.QPushButton("⛶ Zoom in")
        self.console_maximize_button.setToolTip(
            "Phóng khung RAW UART LOG lên gần toàn bộ cửa sổ"
        )
        self.console_maximize_button.clicked.connect(self._toggle_console_maximized)
        title_row.addWidget(self.console_caption)
        title_row.addSpacing(10)
        title_row.addWidget(color_legend)
        title_row.addStretch(1)
        title_row.addWidget(self.console_pause_button)
        title_row.addWidget(self.console_maximize_button)

        self.console = QtWidgets.QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(CONSOLE_MAX_LINES)
        self.console.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.console_highlighter = ConsoleLogHighlighter(self.console.document())
        layout.addLayout(title_row)
        layout.addWidget(self.console, 1)
        frame.setMinimumHeight(180)
        return frame

    # ------------------------------------------------------- serial ports ---
    def _refresh_ports(self) -> None:
        current = self.port_combo.currentData()
        try:
            ports = sorted(list_ports.comports(), key=lambda p: _natural_key(p.device))
        except Exception as exc:  # noqa: BLE001
            ports = []
            self._log_system(f"Port scan failed: {exc}")
        devices = [p.device for p in ports]
        ch340_index = next((i for i, port in enumerate(ports)
                            if _is_ch340_port(port)), None)
        self.port_combo.clear()
        for i, p in enumerate(ports):
            self.port_combo.addItem(p.device, p.device)
            self.port_combo.setItemData(i, p.description or p.device,
                                        Qt.ItemDataRole.ToolTipRole)
        if self._ports_initialized and current in devices:
            self.port_combo.setCurrentIndex(devices.index(current))
        elif ch340_index is not None:
            self.port_combo.setCurrentIndex(ch340_index)
        elif self._initial_port in devices:
            self.port_combo.setCurrentIndex(devices.index(self._initial_port))
        elif devices:
            self.port_combo.setCurrentIndex(0)
        else:
            self.port_combo.addItem("No serial ports found", None)
            self.port_combo.setCurrentIndex(0)
        self._ports_initialized = True
        self._apply_connection_ui()
        selected = self.port_combo.currentData()
        selected_port = next((p for p in ports if p.device == selected), None)
        suffix = " · CH340 selected automatically" if (
            selected_port is not None and _is_ch340_port(selected_port)) else ""
        self.statusBar().showMessage(
            f"Found {len(devices)} serial port(s){suffix}", 4000)

    # ---------------------------------------------------------- connection --
    def start_connection(self) -> None:
        if self._worker is None:
            self._connect()

    def _toggle_connection(self) -> None:
        if self._worker is None:
            self._connect()
        else:
            self._disconnect()

    def _connect(self) -> None:
        source: LineSource
        if self._demo:
            source = DemoSource(self)
        else:
            port = self.port_combo.currentData()
            if not port:
                QtWidgets.QMessageBox.warning(
                    self, APP_TITLE, "No serial port is available. Connect the device and press Refresh."
                )
                return
            baud = int(self.baud_combo.currentData())
            source = SerialReader(port, baud, self)
            self._log_system(f"Connecting to {port} @ {baud} 8N1 ...")

        source.lines_received.connect(self._on_lines)
        source.opened.connect(self._on_opened)
        source.error.connect(self._on_error)
        source.finished.connect(self._on_worker_finished)
        self._worker = source
        self._conn_state = "connecting"
        self.robot.connection(False)
        self.motion_panel.refresh()
        self._apply_connection_ui()
        self._update_status()
        source.start()

    def _disconnect(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            for signal, slot in ((worker.lines_received, self._on_lines),
                                 (worker.opened, self._on_opened),
                                 (worker.error, self._on_error),
                                 (worker.finished, self._on_worker_finished)):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
            worker.request_stop()
            if not worker.wait(3000):
                worker.terminate()
                worker.wait(1000)
            worker.deleteLater()
            self._log_system("Disconnected")
        self._conn_state = "disconnected"
        self.robot.connection(False)
        self.motion_panel.refresh()
        self._apply_connection_ui()
        self._update_status()

    def _on_opened(self, name: str) -> None:
        self._conn_state = "connected"
        self.robot.connection(True)
        self.motion_panel.refresh()
        self._log_system(f"Connected to {name}")
        self._apply_connection_ui()
        self._update_status()
        if isinstance(self._worker, SerialReader):
            self._send_command("duty")
            self._send_command("limit")
            self._send_command("pi period")
            self._send_command("p")

    def _on_error(self, message: str, was_open: bool) -> None:
        self._log_system(message)
        self.statusBar().showMessage(message, 10000)
        if not was_open:
            QtWidgets.QMessageBox.warning(self, "Serial error", message)

    def _on_worker_finished(self) -> None:
        worker = self.sender()
        if worker is None or worker is not self._worker:
            return
        self._worker = None
        self._conn_state = "disconnected"
        self.robot.connection(False)
        self.motion_panel.refresh()
        worker.deleteLater()
        self._apply_connection_ui()
        self._update_status()

    def _apply_connection_ui(self) -> None:
        active = self._worker is not None
        self.connect_button.setText("Disconnect" if active else "Connect")
        self.connect_button.setProperty("role", "disconnect" if active else "connect")
        self.connect_button.style().unpolish(self.connect_button)
        self.connect_button.style().polish(self.connect_button)
        has_port = self._demo or self.port_combo.currentData() is not None
        self.connect_button.setEnabled(active or has_port)
        for widget in (self.port_combo, self.baud_combo, self.refresh_button):
            widget.setEnabled(not active)
        command_enabled = (self._conn_state == "connected"
                           and isinstance(self._worker, SerialReader))
        self.command_input.setEnabled(command_enabled)
        self.command_mode_combo.setEnabled(command_enabled)
        self.send_button.setEnabled(command_enabled)
        for button in self.command_buttons:
            button.setEnabled(command_enabled)
        for widget in self.duty_controls:
            widget.setEnabled(command_enabled)
        for widget in self.pi_period_controls:
            widget.setEnabled(command_enabled)
        for widget in self.p_controls:
            widget.setEnabled(command_enabled)

    def _send_wheel_duty(self, wheel: str) -> bool:
        percent = int(round(self.duty_spins[wheel].value() * 100.0))
        return self._send_command(f"duty {wheel} {percent}")

    def _send_all_duties(self) -> None:
        for wheel in ("fl", "fr", "rl", "rr"):
            if not self._send_wheel_duty(wheel):
                return
        self.statusBar().showMessage("All four wheel duties were sent", 4000)

    def _send_pi_period(self) -> bool:
        return self._send_command(f"pi period {self.pi_period_spin.value()}")

    def _send_p_settings(self) -> bool:
        left_target = self.p_target_spins["L"].value()
        right_target = self.p_target_spins["R"].value()
        left_gain = self.p_gain_spins["L"].value()
        right_gain = self.p_gain_spins["R"].value()
        if not self._send_command(f"p target {left_target:.1f} {right_target:.1f}"):
            return False
        return self._send_command(f"p gain {left_gain:.4f} {right_gain:.4f}")

    def _enable_p(self) -> None:
        if self._send_p_settings():
            self._send_command("p on")

    def _disable_p(self) -> None:
        self._send_command("p off")

    def _send_typed_command(self) -> None:
        value = self.command_input.text().strip()
        mode = self.command_mode_combo.currentData()
        sent = self._send_hex_payload(value) if mode == "hex" else self._send_command(value)
        if sent:
            self.command_input.add_to_history(value)
            self.command_input.clear()

    def _on_command_mode_changed(self) -> None:
        mode = self.command_mode_combo.currentData()
        self.command_input.set_history_mode(mode)
        if mode == "hex":
            self.command_input.setMaxLength(512)
            self.command_input.setPlaceholderText(
                "HEX bytes, e.g. 73 74 61 72 74 0D 0A"
            )
        else:
            self.command_input.setMaxLength(31)
            self.command_input.setPlaceholderText(
                "Type a command, e.g. start, stop, clear, pi period 10"
            )

    def _send_hex_payload(self, value: str) -> bool:
        try:
            payload = parse_hex_payload(value)
        except ValueError as exc:
            message = str(exc)
            self._log_system(message)
            self.statusBar().showMessage(message, 5000)
            return False
        worker = self._worker
        if self._conn_state != "connected" or not isinstance(worker, SerialReader):
            message = "Connect to the STM32 serial port before sending HEX data"
            self._log_system(message)
            self.statusBar().showMessage(message, 5000)
            return False
        error = worker.send_bytes(payload)
        if error is not None:
            self._log_system(error)
            self.statusBar().showMessage(error, 7000)
            return False
        rendered = " ".join(f"{byte:02X}" for byte in payload)
        self._enqueue_console(f"[TX HEX] {rendered}")
        self.statusBar().showMessage(f"Sent {len(payload)} HEX byte(s)", 3000)
        return True

    def _send_command(self, command: str) -> bool:
        """Send one command to the STM32 console over the active UART."""
        command = command.strip().lower()
        if not command:
            self.statusBar().showMessage("Enter a command before sending", 3000)
            return False
        if command == "clear":
            self._clear_session()
            return True
        if any(ord(char) < 0x20 or ord(char) > 0x7e for char in command):
            message = "Commands must contain printable ASCII characters only"
            self._log_system(message)
            self.statusBar().showMessage(message, 5000)
            return False
        worker = self._worker
        if self._conn_state != "connected" or not isinstance(worker, SerialReader):
            message = "Connect to the STM32 serial port before sending commands"
            self._log_system(message)
            self.statusBar().showMessage(message, 5000)
            return False

        error = worker.send_command(command)
        if error is not None:
            self._log_system(error)
            self.statusBar().showMessage(error, 7000)
            return False

        self._enqueue_console(f"[TX] {command}")
        self.robot.sent(command)
        self.motion_panel.refresh()
        self.statusBar().showMessage(f"Sent: {command}", 3000)
        return True

    def _update_status(self) -> None:
        self.motion_panel.refresh()
        if self._conn_state == "disconnected":
            color, text = COLOR_RED, "Disconnected"
        elif self._conn_state == "connecting":
            color, text = COLOR_YELLOW, "Connecting..."
        else:
            fresh = (self._last_data_mono is not None
                     and time.monotonic() - self._last_data_mono <= STALE_AFTER_S)
            if fresh:
                color = COLOR_GREEN
                text = "Connected / LIVE" + (" (DEMO)" if self._demo else "")
                if self._paused:
                    text += " \u2022 chart paused"
            else:
                color, text = COLOR_YELLOW, "Waiting for encoder data"
        self.status_dot.set_color(color)
        self.status_text.setText(text)
        self.status_text.setStyleSheet(f"color: {color};")

    # ------------------------------------------------------------- data -----
    def _on_lines(self, lines: list[str]) -> None:
        got_sample = False
        for line in lines:
            self._enqueue_console(line)
            dropped = self._stop_timer.line(line)
            if dropped is not None:
                self._log_system(dropped)
            reboot = self.robot.ingest(line)
            if reboot:
                self._log_system("Firmware timestamp reset; motion state UNKNOWN")
            duty_match = DUTIES_RE.search(line)
            if duty_match is not None:
                for wheel in ("fl", "fr", "rl", "rr"):
                    percent = min(100, int(duty_match[wheel]))
                    self.duty_spins[wheel].setValue(percent / 100.0)
            if "duty updated:" in line.lower():
                for wheel, percent in self.robot.duties.items():
                    self.duty_spins[wheel.lower()].setValue(percent / 100.0)
            if PI_PERIOD_RE.search(line) is not None:
                self.pi_period_spin.setValue(self.robot.pi_period_ms)
            if ("p status:" in line.lower() or "p target updated:" in line.lower()
                    or "p gain updated:" in line.lower()):
                for side in ("L", "R"):
                    self.p_target_spins[side].setValue(self.robot.p_targets_rpm[side])
                    self.p_gain_spins[side].setValue(self.robot.p_gains[side])
            try:
                sample = parse_encoder_line(line, self._builder)
            except Exception as exc:  # noqa: BLE001 - never crash on bad data
                self._log_system(f"Parse error ignored: {exc}")
                continue
            if sample is None:
                continue
            if LOG_RE.search(line) is not None:    # one line with both rear wheels
                self._on_stop_test(self._stop_timer.sample(
                    sample.timestamp_ms, sample.rl_total, sample.rr_total))
            sample = sample_with_robot_state(sample, self.robot)
            self._append_sample(sample)
            self.robot.encoder(
                sample.rl_speed, sample.rr_speed,
                rl_rpm=sample.rl_rpm_filtered, rr_rpm=sample.rr_rpm_filtered,
                rl_speed_mps=sample.rl_speed_mps_filtered,
                rr_speed_mps=sample.rr_speed_mps_filtered,
            )
            got_sample = True

        self.motion_panel.refresh()

        if got_sample and self._latest is not None:
            sample = self._latest
            self._last_data_mono = time.monotonic()
            self.card_rl.set_values(
                sample.rl_speed, sample.rl_rpm, sample.rl_rpm_filtered,
                sample.rl_rad_s, sample.rl_rad_s_filtered,
                sample.rl_speed_mps, sample.rl_speed_mps_filtered,
                sample.rl_period, sample.rl_total,
            )
            self.card_rr.set_values(
                sample.rr_speed, sample.rr_rpm, sample.rr_rpm_filtered,
                sample.rr_rad_s, sample.rr_rad_s_filtered,
                sample.rr_speed_mps, sample.rr_speed_mps_filtered,
                sample.rr_period, sample.rr_total,
            )
            self.diff_card.set_values(sample.difference, sample.mismatch_pct)
            self.count_label.setText(f"Samples: {self._total_count:,}")
            self.ts_label.setText(f"FW timestamp: {sample.timestamp_ms:,} ms")
            self._dirty = True

    def _on_stop_test(self, outcome: StopResult | str | None) -> None:
        if outcome is None:
            return
        if isinstance(outcome, str):
            self._log_system(outcome)
            return
        self._stop_results.append(outcome)
        self._log_system(f"Stop test #{len(self._stop_results)} {outcome.text()}")
        self.stop_label.setText("Stop time   " + stop_summary(self._stop_results))

    def _append_sample(self, sample: EncoderSample) -> None:
        self._samples.append(sample)
        self._latest = sample
        self._total_count += 1
        oldest_allowed = sample.time_s - RETENTION_S
        while self._samples and (len(self._samples) > MAX_SAMPLES
                                 or self._samples[0].time_s < oldest_allowed):
            self._samples.popleft()

    def _clear_session(self) -> None:
        self._samples.clear()
        self._latest = None
        self._total_count = 0
        self._last_data_mono = None
        self._dirty = False
        self._pause_t_end = None
        self._builder.reset()
        self._stop_timer.reset()
        self._stop_results.clear()
        self.stop_label.setText(STOP_TEST_HINT)
        self._vis_samples = []
        self._vis_times = np.empty(0)
        self._follow_target_end = None
        self._view_end = None
        self._auto_y_range = None
        self.card_rl.clear_values()
        self.card_rr.clear_values()
        self.diff_card.clear_values()
        self.count_label.setText("Samples: 0")
        self.ts_label.setText("FW timestamp: \u2014")
        self.robot.encoder_speeds.clear()
        self.robot.encoder_rpm.clear()
        self.robot.encoder_speed_mps.clear()
        self.robot.last_encoder_at = None
        self._console_buffer.clear()
        self._console_pending = []
        self.console.clear()
        self._hide_hover()
        self._refresh_plot()
        self.motion_panel.refresh()
        self._update_status()
        self.statusBar().showMessage(
            "Capture cleared; the next CSV export will contain only new samples", 6000
        )

    def _export_csv(self) -> None:
        if not self._samples:
            QtWidgets.QMessageBox.information(self, APP_TITLE, "There is no data to export yet.")
            return
        default = f"encoder_{datetime.now():%Y%m%d_%H%M%S}.csv"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export CSV", default, "CSV files (*.csv);;All files (*)")
        if not path:
            return
        snapshot = list(self._samples)
        capture_start_s = snapshot[0].time_s
        try:
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(CSV_COLUMNS)
                for s in snapshot:
                    writer.writerow(sample_csv_row(s, capture_start_s))
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "Export failed", f"Could not write file:\n{exc}")
            return
        self.statusBar().showMessage(f"Exported {len(snapshot):,} rows to {path}", 8000)

    # -------------------------------------------------------------- plot ----
    def _on_plot_tick(self) -> None:
        if self._dirty and not self._paused:
            self._dirty = False
            self._refresh_plot()
        self._update_follow_view()

    def _on_pause_toggled(self, paused: bool) -> None:
        self._paused = paused
        self.pause_button.setText("Resume" if paused else "Pause")
        if paused:
            self._pause_t_end = self._samples[-1].time_s if self._samples else None
        else:
            self._pause_t_end = None
            self._refresh_plot()
        self._update_status()

    def _on_autoscale_toggled(self, enabled: bool) -> None:
        self.plot.getPlotItem().vb.setMouseEnabled(x=True, y=not enabled)
        if enabled:
            self._auto_y_range = None
        self._refresh_plot()

    def _on_window_changed(self, _index: int) -> None:
        self._view_end = None
        self.follow_check.setChecked(True)
        self._refresh_plot()

    def _on_follow_toggled(self, enabled: bool) -> None:
        if enabled:
            self._view_end = None
            self._refresh_plot()

    def _on_manual_range_changed(self, *_args: object) -> None:
        # A mouse-wheel zoom or drag means the user wants to inspect history.
        if self.follow_check.isChecked():
            self.follow_check.setChecked(False)

    def _zoom_plot(self, factor: float) -> None:
        self.follow_check.setChecked(False)
        view_box = self.plot.getPlotItem().vb
        if self.autoscale_check.isChecked():
            view_box.scaleBy(x=factor)
        else:
            view_box.scaleBy(x=factor, y=factor)

    def _reset_view(self) -> None:
        self._view_end = None
        self._auto_y_range = None
        self.autoscale_check.setChecked(True)
        self.follow_check.setChecked(True)
        self._refresh_plot()

    def _update_follow_view(self) -> None:
        if (self._paused or not self.follow_check.isChecked()
                or self._follow_target_end is None):
            return
        if self._view_end is None:
            self._view_end = self._follow_target_end
        else:
            # Ease the X range towards the latest sample instead of jumping.
            distance = self._follow_target_end - self._view_end
            self._view_end += distance * 0.22
            if abs(distance) < 0.001:
                self._view_end = self._follow_target_end
        window_s = float(self.window_combo.currentData() or DEFAULT_WINDOW_S)
        self.plot.getPlotItem().vb.setXRange(
            self._view_end - window_s, self._view_end, padding=0
        )

    def _refresh_plot(self) -> None:
        window_s = float(self.window_combo.currentData() or DEFAULT_WINDOW_S)
        show_rl = self.card_rl.is_enabled()
        show_rr = self.card_rr.is_enabled()
        self.curve_rl.setVisible(show_rl)
        self.curve_rr.setVisible(show_rr)

        if not self._samples:
            self._vis_samples = []
            self._vis_times = np.empty(0)
            self.curve_rl.setData([], [])
            self.curve_rr.setData([], [])
            self._hide_hover()
            self.plot.empty_label.setText(
                "<div style='font-size:20px; color:#8b97a6;'>Waiting for encoder log data...</div>"
                "<div style='font-size:12px; color:#566170; margin-top:6px;'>"
                "Connect to the STM32 UART or run with <b>--demo</b></div>"
            )
            self.plot.empty_label.show()
            self.plot.getPlotItem().vb.setXRange(0, window_s, padding=0)
            self._follow_target_end = None
            self._view_end = None
            if self.autoscale_check.isChecked():
                self.plot.getPlotItem().vb.setYRange(-1, 1, padding=0)
            return

        self.plot.empty_label.hide()
        t_end = self._samples[-1].time_s
        if self._paused and self._pause_t_end is not None:
            t_end = min(t_end, self._pause_t_end)
        t_start = t_end - window_s

        visible: list[EncoderSample] = []
        for sample in reversed(self._samples):
            if sample.time_s > t_end:
                continue
            if sample.time_s < t_start:
                break
            visible.append(sample)
        visible.reverse()
        self._vis_samples = visible

        n = len(visible)
        times = np.fromiter((s.time_s for s in visible), dtype=float, count=n)
        rl = np.fromiter((s.rl_speed for s in visible), dtype=float, count=n)
        rr = np.fromiter((s.rr_speed for s in visible), dtype=float, count=n)
        self._vis_times = times
        if self.smooth_check.isChecked():
            display_rl = smooth_series(rl, DISPLAY_SMOOTHING_ALPHA)
            display_rr = smooth_series(rr, DISPLAY_SMOOTHING_ALPHA)
        else:
            display_rl = rl
            display_rr = rr
        self.curve_rl.setData(times, display_rl)
        self.curve_rr.setData(times, display_rr)

        vb = self.plot.getPlotItem().vb
        # Until the window is full keep the left edge at t = 0 (no negative time axis).
        view_end = max(t_end, window_s)
        self._follow_target_end = view_end
        if self.follow_check.isChecked() and self._view_end is None:
            self._view_end = view_end
            self._update_follow_view()
        if self.autoscale_check.isChecked() and n > 0:
            chunks = []
            if show_rl:
                chunks.append(display_rl)
            if show_rr:
                chunks.append(display_rr)
            if chunks:
                data = np.concatenate(chunks)
                lo, hi = float(np.min(data)), float(np.max(data))
                if hi - lo < 10.0:
                    mid = (hi + lo) / 2.0
                    lo, hi = mid - 5.0, mid + 5.0
                span = hi - lo
                # extra head-room at the top so the legend never hides the traces
                target_lo = lo - span * 0.12
                target_hi = hi + span * 0.32
                if self._auto_y_range is None:
                    self._auto_y_range = (target_lo, target_hi)
                else:
                    old_lo, old_hi = self._auto_y_range
                    self._auto_y_range = (
                        old_lo + (target_lo - old_lo) * 0.30,
                        old_hi + (target_hi - old_hi) * 0.30,
                    )
                vb.setYRange(*self._auto_y_range, padding=0)

    # ---------------------------------------------------------- crosshair --
    def _nearest_index(self, x: float) -> int:
        times = self._vis_times
        i = int(np.searchsorted(times, x))
        if i <= 0:
            return 0
        if i >= len(times):
            return len(times) - 1
        return i if (times[i] - x) < (x - times[i - 1]) else i - 1

    def _on_mouse_moved(self, event: tuple) -> None:
        if not self._vis_samples:
            self._hide_hover()
            return
        pos = event[0]
        vb = self.plot.getPlotItem().vb
        if not vb.sceneBoundingRect().contains(pos):
            self._hide_hover()
            return
        point = vb.mapSceneToView(pos)
        s = self._vis_samples[self._nearest_index(point.x())]

        self.cross_v.setPos(s.time_s)
        self.cross_h.setPos(point.y())
        self.cross_v.show()
        self.cross_h.show()
        self.marker_rl.setData([s.time_s], [s.rl_speed])
        self.marker_rr.setData([s.time_s], [s.rr_speed])
        self.marker_rl.setVisible(self.card_rl.is_enabled())
        self.marker_rr.setVisible(self.card_rr.is_enabled())

        html = (
            "<div style='font-family:Consolas,\"DejaVu Sans Mono\",monospace; font-size:12px;'>"
            f"<span style='color:{COLOR_MUTED}'>t = {s.time_s:.3f} s &nbsp;|&nbsp; FW {s.timestamp_ms:,} ms</span><br>"
            f"<span style='color:{COLOR_RL}'><b>RL</b></span> {s.rl_speed:+,.1f} counts/s<br>"
            f"<span style='color:{COLOR_RL}'>RL raw</span> {s.rl_rpm:+,.2f} RPM &nbsp; {s.rl_rad_s:+,.3f} rad/s &nbsp; {s.rl_speed_mps:+,.3f} m/s<br>"
            f"<span style='color:{COLOR_RL}'>RL EMA</span> {s.rl_rpm_filtered:+,.2f} RPM &nbsp; {s.rl_rad_s_filtered:+,.3f} rad/s &nbsp; {s.rl_speed_mps_filtered:+,.3f} m/s<br>"
            f"<span style='color:{COLOR_RR}'><b>RR</b></span> {s.rr_speed:+,.1f} counts/s<br>"
            f"<span style='color:{COLOR_RR}'>RR raw</span> {s.rr_rpm:+,.2f} RPM &nbsp; {s.rr_rad_s:+,.3f} rad/s &nbsp; {s.rr_speed_mps:+,.3f} m/s<br>"
            f"<span style='color:{COLOR_RR}'>RR EMA</span> {s.rr_rpm_filtered:+,.2f} RPM &nbsp; {s.rr_rad_s_filtered:+,.3f} rad/s &nbsp; {s.rr_speed_mps_filtered:+,.3f} m/s<br>"
            f"<span style='color:{COLOR_TEXT}'><b>\u0394 RL\u2212RR</b></span> {s.difference:+,.1f} counts/s"
            "</div>"
        )
        self.plot.hover_label.setText(html)
        self.plot.hover_label.adjustSize()
        self.plot.hover_label.show()

    def _hide_hover(self) -> None:
        for obj in (self.cross_v, self.cross_h, self.marker_rl, self.marker_rr):
            obj.hide()
        self.plot.hover_label.hide()

    # ------------------------------------------------------------ console --
    def _log_system(self, message: str) -> None:
        self._enqueue_console(f"[GUI] {message}")

    def _enqueue_console(self, line: str) -> None:
        self._console_buffer.append(line)
        if self.console_frame.isVisible() and not self._console_paused:
            self._console_pending.append(line)

    def _flush_console(self) -> None:
        if self._console_paused or not self._console_pending:
            return
        lines = self._console_pending[-CONSOLE_MAX_LINES:]
        self._console_pending = []
        self.console.appendPlainText("\n".join(lines))
        bar = self.console.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _reload_console_view(self) -> None:
        """Render the newest buffered UART lines and move to the bottom."""
        self._console_pending = []
        self.console.setPlainText("\n".join(self._console_buffer))
        bar = self.console.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _toggle_console_pause(self) -> None:
        """Freeze only the console view while UART collection keeps running."""
        self._console_paused = not self._console_paused
        if self._console_paused:
            self._console_pending = []
            self.console_pause_button.setText("▶ Resume log")
            self.console_pause_button.setToolTip(
                "Cập nhật khung bằng dữ liệu UART mới nhất và tiếp tục hiển thị"
            )
            self.console_caption.setText(
                f"RAW UART LOG  (đang tạm dừng · vẫn lưu {CONSOLE_MAX_LINES} dòng)"
            )
        else:
            self.console_pause_button.setText("⏸ Stop log")
            self.console_pause_button.setToolTip(
                "Đóng băng phần hiển thị; UART và bộ đệm vẫn tiếp tục nhận dữ liệu"
            )
            self.console_caption.setText(
                f"RAW UART LOG  (last {CONSOLE_MAX_LINES} lines)"
            )
            self._reload_console_view()

    def _toggle_console_maximized(self) -> None:
        """Give the raw UART console nearly all available dashboard space."""
        self._console_maximized = not self._console_maximized
        maximized = self._console_maximized
        self.header_frame.setVisible(not maximized)
        self.dashboard_body.setVisible(not maximized)

        if maximized:
            available_height = self.dashboard_scroll.viewport().height()
            self.console_frame.setMinimumHeight(max(480, available_height - 28))
            self.dashboard_layout.setStretch(1, 0)
            self.dashboard_layout.setStretch(2, 1)
            self.console_maximize_button.setText("↙ Zoom out")
            self.console_maximize_button.setToolTip("Khôi phục dashboard và kích thước log")
        else:
            self.console_frame.setMinimumHeight(180)
            self.dashboard_layout.setStretch(1, 1)
            self.dashboard_layout.setStretch(2, 0)
            self.console_maximize_button.setText("⛶ Zoom in")
            self.console_maximize_button.setToolTip(
                "Phóng khung RAW UART LOG lên gần toàn bộ cửa sổ"
            )

        dashboard = self.dashboard_scroll.widget()
        if dashboard is not None:
            dashboard.adjustSize()
        self.dashboard_scroll.verticalScrollBar().setValue(0)

    def _on_raw_toggled(self, enabled: bool) -> None:
        self.console_frame.setVisible(enabled)
        self.dashboard_scroll.widget().adjustSize()
        if enabled and not self._console_paused:
            self._reload_console_view()

    def _on_motion_toggled(self, enabled: bool) -> None:
        """Show/hide the motion panel and give its space back to the chart."""
        sizes = self.dashboard_body.sizes()

        if not enabled:
            if len(sizes) >= 3 and sizes[2] > 0:
                self._motion_panel_width = sizes[2]
            self.motion_panel.hide()
            return

        self.motion_panel.show()
        QtCore.QTimer.singleShot(0, self._restore_motion_panel_width)

    def _restore_motion_panel_width(self) -> None:
        """Restore the last motion-panel width after Qt lays it out again."""
        sizes = self.dashboard_body.sizes()
        if len(sizes) < 3:
            return

        total_width = sum(sizes)
        left_width = sizes[0]
        if total_width <= left_width:
            return

        minimum_plot_width = 475
        maximum_motion_width = total_width - left_width - minimum_plot_width
        if maximum_motion_width <= 0:
            return

        minimum_motion_width = min(280, maximum_motion_width)
        motion_width = max(
            minimum_motion_width,
            min(self._motion_panel_width, maximum_motion_width),
        )
        plot_width = max(minimum_plot_width, total_width - left_width - motion_width)
        self.dashboard_body.setSizes([left_width, plot_width, motion_width])

    # -------------------------------------------------------------- close --
    def closeEvent(self, event: QtGui.QCloseEvent) -> None:  # noqa: N802
        self._plot_timer.stop()
        self._status_timer.stop()
        self._console_timer.stop()
        self._disconnect()
        event.accept()


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def parse_args(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(description=APP_TITLE)
    parser.add_argument("--demo", action="store_true",
                        help="use simulated encoder data instead of a serial port")
    parser.add_argument("--port", default=DEFAULT_PORT, help=f"default serial port (default: {DEFAULT_PORT})")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD,
                        help=f"default baudrate (default: {DEFAULT_BAUD})")
    return parser.parse_known_args(argv)


def main() -> int:
    args, qt_args = parse_args(sys.argv[1:])
    pg.setConfigOptions(antialias=True, background="#090b0e", foreground=COLOR_MUTED)
    app = QtWidgets.QApplication([sys.argv[0], *qt_args])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)

    window = MainWindow(demo=args.demo, port=args.port, baud=args.baud)
    available = app.primaryScreen().availableGeometry()
    window.resize(min(1680, available.width()), min(960, available.height()))
    window.show()
    if args.demo:
        QTimer.singleShot(0, window.start_connection)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
