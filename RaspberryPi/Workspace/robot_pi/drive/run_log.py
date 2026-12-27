"""One CSV per run. PWM asked for, PWM reported by firmware and measured speed stay separate."""

from __future__ import annotations

import csv
from datetime import datetime
import logging
from pathlib import Path
import time
from uuid import uuid4

from robot_pi.uart.uart_frame import WHEELS

log = logging.getLogger("drive")
COLUMNS = (
    "time", "elapsed_s", "event", "command", "result", "error",
    *(f"target_pwm_{wheel.lower()}_pct" for wheel in WHEELS),
    *(f"applied_pwm_{wheel.lower()}_pct" for wheel in WHEELS),
    "measured_mps_rl", "measured_mps_rr", "telemetry_age_ms",
)


class RunLog:
    """Opening may raise OSError, so a run without a CSV never moves the robot.

    With `required=False` (STOP) the run goes on unrecorded. Later write faults
    never interrupt a run either; `fault` reports them.
    """

    def __init__(self, directory: Path, name: str, *, required: bool = True) -> None:
        self.targets = dict.fromkeys(WHEELS, 0)
        self.fault: str | None = None
        self.path: Path | None = None
        self._file = None
        self._last_sample: int | None = None
        self._started = time.monotonic()
        try:
            self._open(Path(directory), name)
        except OSError as exc:
            if required:
                raise
            self.fault = str(exc)
            log.error("Run is not recorded: %s", exc)

    def _open(self, directory: Path, name: str) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        directory.mkdir(parents=True, exist_ok=True)
        self.path = (directory / f"drive_{stamp}_{name}_{uuid4().hex[:6]}.csv").resolve()
        self._file = self.path.open("x", encoding="utf-8", newline="")
        self._writer = csv.DictWriter(self._file, COLUMNS)
        self._write(None)

    def _write(self, row: dict | None) -> None:
        if self.fault is not None:
            return
        try:
            if row is None:
                self._writer.writeheader()
            else:
                self._writer.writerow(row)
            self._file.flush()
        except (OSError, ValueError) as exc:
            self.fault = str(exc)
            log.error("CSV %s stopped recording: %s", self.path, exc)

    def event(self, event: str, command: str = "", result: str = "", error: str | None = None,
              **measured) -> None:
        self._write({
            "time": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "elapsed_s": f"{time.monotonic() - self._started:.3f}",
            "event": event, "command": command, "result": result, "error": error or "",
            **{f"target_pwm_{wheel.lower()}_pct": value for wheel, value in self.targets.items()},
            **measured,
        })

    def reply(self, reply: dict, label: str | None = None) -> None:
        self.event("command", label or reply["command"], reply["state"], reply["error"])

    def sample(self, uart, command: str = "") -> dict | None:
        """Record the newest telemetry once; return it only when it is new."""
        sample = uart.read_wheel_pwm()
        if sample is None or sample["sample_id"] == self._last_sample:
            return None
        self._last_sample = sample["sample_id"]
        applied = sample["applied_pwm"] or {}
        self.event("sample", command,
                   **{f"applied_pwm_{wheel.lower()}_pct": value for wheel, value in applied.items()},
                   measured_mps_rl=sample["wheel_speed_mps"]["RL"],
                   measured_mps_rr=sample["wheel_speed_mps"]["RR"],
                   telemetry_age_ms=sample["age_ms"])
        return sample

    def close(self) -> None:
        if self._file is None:
            return
        try:
            self._file.close()
        except OSError as exc:
            log.error("CSV %s did not close cleanly: %s", self.path, exc)
