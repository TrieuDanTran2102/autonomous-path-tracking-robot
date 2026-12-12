"""UART-derived robot state. No Qt dependency; safe to exercise with sample logs."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field


WHEELS = ("FL", "FR", "RL", "RR")
DEFAULT_DUTIES = {"FL": 84, "FR": 84, "RL": 84, "RR": 84}
MOTION_COMMANDS = (
    "start front left", "start front right", "start group left",
    "start group right", "start left", "start right", "start all",
    "rotate left", "rotate right", "turn left", "turn right",
    "ramp stop", "forward", "reverse", "coast", "brake", "start", "stop",
)
ACK_RE = re.compile(
    r"\bcommand accepted:\s*(" + "|".join(re.escape(command) for command in MOTION_COMMANDS)
    + r")(?=\s*(?:[,;(]|$))", re.I
)
DUTY_RE = re.compile(r"\bduty updated:\s*(fl|fr|rl|rr)=(\d{1,3})%", re.I)
DUTIES_RE = re.compile(
    r"\bduties:\s*FL=(\d{1,3})%,\s*FR=(\d{1,3})%,\s*"
    r"RL=(\d{1,3})%,\s*RR=(\d{1,3})%", re.I
)
TIMESTAMP_RE = re.compile(r"^\[\s*(\d+)\]")
LIMIT_RE = re.compile(r"\blimit(?: updated)?:\s*(\d{1,3})%", re.I)
PI_PERIOD_RE = re.compile(r"\bpi period(?: updated)?:\s*(\d{1,3})\s*ms", re.I)
P_TARGET_RE = re.compile(r"\bp target updated:\s*L_x10=(-?\d+),R_x10=(-?\d+)", re.I)
P_GAIN_RE = re.compile(r"\bp gain updated:\s*L_x10000=(\d+),R_x10000=(\d+)", re.I)
PI_GAIN_RE = re.compile(r"\bpi gain(?: updated)?:\s*L_x100000=(\d+),R_x100000=(\d+)", re.I)
P_STATUS_RE = re.compile(
    r"\bp status:\s*enabled=(?P<enabled>[01]);\s*"
    r"L target_x10=(?P<left_target>-?\d+),kp_x10000=(?P<left_kp>\d+),"
    r"rpm_x10=-?\d+,pwm_pct=(?P<left_pwm>-?\d+);\s*"
    r"R target_x10=(?P<right_target>-?\d+),kp_x10000=(?P<right_kp>\d+),"
    r"rpm_x10=-?\d+,pwm_pct=(?P<right_pwm>-?\d+)", re.I,
)
P_TELEMETRY_RE = re.compile(
    r"\bp_enabled=(?P<enabled>[01]),p_l_pwm_pct=(?P<left>-?\d+),"
    r"p_r_pwm_pct=(?P<right>-?\d+)", re.I,
)


def normalize_command(command: str) -> str | None:
    command = command.strip().lower()
    if command == "start all":
        return "forward"
    return command if command in MOTION_COMMANDS else None


def wheel_factors(mode: str) -> dict[str, float]:
    factors = dict.fromkeys(WHEELS, 0.0)
    groups = {
        "start": ("RL", "RR"), "start left": ("RL",),
        "start right": ("RR",), "start front left": ("FL",),
        "start front right": ("FR",), "start group left": ("FL", "RL"),
        "start group right": ("FR", "RR"),
    }
    if mode in groups:
        for wheel in groups[mode]:
            factors[wheel] = 1.0
    elif mode in ("forward", "reverse", "turn left", "turn right",
                  "rotate left", "rotate right"):
        factors = dict.fromkeys(WHEELS, 1.0)
        if mode == "reverse":
            factors = dict.fromkeys(WHEELS, -1.0)
        elif mode == "turn left":
            factors["FL"] = factors["RL"] = 0.8
        elif mode == "turn right":
            factors["FR"] = factors["RR"] = 0.8
        elif mode == "rotate left":
            factors["FL"] = factors["RL"] = -1.0
        elif mode == "rotate right":
            factors["FR"] = factors["RR"] = -1.0
    return factors


@dataclass
class RobotState:
    connected: bool = False
    mode: str = "stop"
    status: str = "DISCONNECTED"
    duties: dict[str, int] = field(default_factory=lambda: DEFAULT_DUTIES.copy())
    pwm_limit: int = 100
    pi_period_ms: int = 10
    p_enabled: bool = False
    p_targets_rpm: dict[str, float] = field(default_factory=lambda: {"L": 0.0, "R": 0.0})
    p_gains: dict[str, float] = field(default_factory=lambda: {"L": 0.008, "R": 0.008})
    ki_gains: dict[str, float] = field(default_factory=lambda: {"L": 0.0, "R": 0.0})
    p_outputs_pct: dict[str, float] = field(default_factory=lambda: {"L": 0.0, "R": 0.0})
    pending: str | None = None
    pending_since: float = 0.0
    last_encoder_at: float | None = None
    encoder_speeds: dict[str, float] = field(default_factory=dict)
    encoder_rpm: dict[str, float] = field(default_factory=dict)
    encoder_speed_mps: dict[str, float] = field(default_factory=dict)
    last_fw_timestamp: int | None = None
    ramp_start_effective: dict[str, float] = field(default_factory=dict)
    ramp_started_at: float = 0.0

    def connection(self, connected: bool) -> None:
        self.connected = connected
        self.mode = "stop"
        self.pending = None
        self.encoder_speeds.clear()
        self.encoder_rpm.clear()
        self.encoder_speed_mps.clear()
        self.last_encoder_at = None
        self.last_fw_timestamp = None
        self.pwm_limit = 100
        self.pi_period_ms = 10
        self.p_enabled = False
        self.p_targets_rpm = {"L": 0.0, "R": 0.0}
        self.p_gains = {"L": 0.008, "R": 0.008}
        self.p_outputs_pct = {"L": 0.0, "R": 0.0}
        self.ramp_start_effective.clear()
        self.status = "UNKNOWN / WAITING" if connected else "DISCONNECTED"

    def sent(self, command: str, now: float | None = None) -> None:
        mode = normalize_command(command)
        if mode is not None and self.connected:
            self.pending = mode
            self.pending_since = time.monotonic() if now is None else now
            self.status = "COMMAND PENDING"

    def ingest(self, line: str, now: float | None = None) -> bool:
        """Apply firmware confirmations; return True if a timestamp reset was seen."""
        now = time.monotonic() if now is None else now
        stamp = TIMESTAMP_RE.search(line)
        reboot = False
        if stamp:
            timestamp = int(stamp[1])
            if self.last_fw_timestamp is not None and timestamp < self.last_fw_timestamp:
                self.mode = "stop"
                self.pending = None
                self.encoder_speeds.clear()
                self.encoder_rpm.clear()
                self.encoder_speed_mps.clear()
                self.last_encoder_at = None
                self.pwm_limit = 100
                self.pi_period_ms = 10
                self.p_enabled = False
                self.p_targets_rpm = {"L": 0.0, "R": 0.0}
                self.p_gains = {"L": 0.008, "R": 0.008}
                self.ki_gains = {"L": 0.0, "R": 0.0}
                self.p_outputs_pct = {"L": 0.0, "R": 0.0}
                self.ramp_start_effective.clear()
                self.status = "UNKNOWN / WAITING"
                reboot = True
            self.last_fw_timestamp = timestamp

        duty = DUTY_RE.search(line)
        if duty and int(duty[2]) <= 100:
            self.duties[duty[1].upper()] = int(duty[2])
        duties = DUTIES_RE.search(line)
        if duties:
            values = [int(value) for value in duties.groups()]
            if all(value <= 100 for value in values):
                self.duties.update(zip(WHEELS, values))
        limit = LIMIT_RE.search(line)
        if limit and int(limit[1]) <= 100:
            self.pwm_limit = int(limit[1])
        pi_period = PI_PERIOD_RE.search(line)
        if pi_period and 10 <= int(pi_period[1]) <= 100:
            self.pi_period_ms = int(pi_period[1])
        p_target = P_TARGET_RE.search(line)
        if p_target:
            self.p_targets_rpm = {"L": int(p_target[1]) / 10.0,
                                  "R": int(p_target[2]) / 10.0}
        p_gain = P_GAIN_RE.search(line)
        if p_gain:
            self.p_gains = {"L": int(p_gain[1]) / 10000.0,
                            "R": int(p_gain[2]) / 10000.0}
        pi_gain = PI_GAIN_RE.search(line)
        if pi_gain:
            self.ki_gains = {"L": int(pi_gain[1]) / 100000.0,
                             "R": int(pi_gain[2]) / 100000.0}
        p_status = P_STATUS_RE.search(line)
        if p_status:
            self.p_enabled = p_status["enabled"] == "1"
            self.p_targets_rpm = {"L": int(p_status["left_target"]) / 10.0,
                                  "R": int(p_status["right_target"]) / 10.0}
            self.p_gains = {"L": int(p_status["left_kp"]) / 10000.0,
                            "R": int(p_status["right_kp"]) / 10000.0}
            self.p_outputs_pct = {"L": float(int(p_status["left_pwm"])),
                                  "R": float(int(p_status["right_pwm"]))}
            if self.p_enabled and self.connected:
                self.mode = "p control"
                self.status = "LIVE"
        p_telemetry = P_TELEMETRY_RE.search(line)
        if p_telemetry:
            self.p_enabled = p_telemetry["enabled"] == "1"
            self.p_outputs_pct = {"L": float(int(p_telemetry["left"])),
                                  "R": float(int(p_telemetry["right"]))}
            if self.p_enabled and self.connected:
                self.mode = "p control"
                self.status = "LIVE"
        if "p enabled;" in line.lower() and self.connected:
            self.p_enabled = True
            self.mode = "p control"
            self.pending = None
            self.status = "LIVE"
        if "p disabled;" in line.lower() and self.connected:
            self.p_enabled = False
            self.mode = "stop"
            self.pending = None
            self.status = "LIVE"

        if "ramp stop complete; coast" in line.lower() and self.connected:
            self.mode = "coast"
            self.ramp_start_effective.clear()
            self.status = "LIVE"
        if ("system error: MOTOR_COMMAND_TIMEOUT" in line or
                "motor disabled; command state reset" in line) and self.connected:
            self.mode = "stop"
            self.pending = None
            self.status = "SAFETY STOP"

        if self.connected:
            route_line = line.lower()
            if ("route square started:" in route_line or
                    "route square: forward side" in route_line or
                    "route status: square forward" in route_line):
                self.mode = "forward"
                self.status = "LIVE"
            elif ("route square: rotate right" in route_line or
                  "route status: square rotate right" in route_line):
                self.mode = "rotate right"
                self.status = "LIVE"
            elif ("route square: side" in route_line or
                  "route square: turn complete" in route_line or
                  "route status: square stop" in route_line or
                  "route stopped by command" in route_line or
                  "route square error;" in route_line):
                self.mode = "stop"
                self.status = "LIVE"

        ack = ACK_RE.search(line)
        if ack and self.connected:
            mode = normalize_command(ack[1])
            if mode is not None:
                if mode == "ramp stop":
                    self.ramp_start_effective = {
                        wheel: self.effective(wheel, now) for wheel in WHEELS}
                    self.ramp_started_at = now
                else:
                    self.ramp_start_effective.clear()
                self.mode = mode
                self.pending = None
                self.status = "RAMPING TO STOP" if mode == "ramp stop" else "LIVE"
        return reboot

    def encoder(self, rl_speed: float, rr_speed: float,
                now: float | None = None, *,
                rl_rpm: float = 0.0, rr_rpm: float = 0.0,
                rl_speed_mps: float = 0.0, rr_speed_mps: float = 0.0) -> None:
        self.encoder_speeds = {"RL": rl_speed, "RR": rr_speed}
        self.encoder_rpm = {"RL": rl_rpm, "RR": rr_rpm}
        self.encoder_speed_mps = {"RL": rl_speed_mps, "RR": rr_speed_mps}
        self.last_encoder_at = time.monotonic() if now is None else now

    def tick(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if self.connected and self.pending is not None and now - self.pending_since >= 1.0:
            self.pending = None
            self.status = "NO ACK"

    def encoder_status(self, now: float | None = None) -> str:
        now = time.monotonic() if now is None else now
        if self.last_encoder_at is None:
            return "NO SENSOR DATA"
        if now - self.last_encoder_at > 1.0:
            return "STALE / NO SENSOR DATA"
        return "MEASURED"

    def effective(self, wheel: str, now: float | None = None) -> float:
        if self.mode == "p control":
            side = "L" if wheel in ("FL", "RL") else "R"
            return max(-self.pwm_limit, min(self.pwm_limit, self.p_outputs_pct[side]))
        if self.mode == "ramp stop":
            now = time.monotonic() if now is None else now
            start = self.ramp_start_effective.get(wheel, 0.0)
            magnitude = max(0.0, abs(start) - (now - self.ramp_started_at) * 300.0)
            return magnitude if start >= 0 else -magnitude
        value = self.duties[wheel] * wheel_factors(self.mode)[wheel]
        return max(-self.pwm_limit, min(self.pwm_limit, value))
