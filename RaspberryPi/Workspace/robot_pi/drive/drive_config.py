"""Saved open-loop PWM per movement and wheel, reused by the CLI, service and web bench."""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from robot_pi.app.paths import DRIVE_CONFIG
from robot_pi.uart.uart_frame import WHEELS, Command

ACTIONS = {
    "forward": Command.FORWARD,
    "reverse": Command.REVERSE,
    "rotate-left": Command.ROTATE_LEFT,
    "rotate-right": Command.ROTATE_RIGHT,
}
DEFAULT_PWM = {"forward": 90, "reverse": 90, "rotate-left": 90, "rotate-right": 90}
# Must match MOTOR_CONSOLE_TURN_INNER_SCALE in the firmware.
TURN_INNER_SCALE = 0.80
_LEFT, _RIGHT = ("FL", "RL"), ("FR", "RR")
_SCALE = {
    Command.FORWARD: dict.fromkeys(WHEELS, 1),
    Command.REVERSE: dict.fromkeys(WHEELS, -1),
    Command.ROTATE_LEFT: {**dict.fromkeys(_LEFT, -1), **dict.fromkeys(_RIGHT, 1)},
    Command.ROTATE_RIGHT: {**dict.fromkeys(_LEFT, 1), **dict.fromkeys(_RIGHT, -1)},
    Command.TURN_LEFT: {**dict.fromkeys(_LEFT, TURN_INNER_SCALE), **dict.fromkeys(_RIGHT, 1)},
    Command.TURN_RIGHT: {**dict.fromkeys(_LEFT, 1), **dict.fromkeys(_RIGHT, TURN_INNER_SCALE)},
    Command.START_REAR_PAIR: dict.fromkeys(("RL", "RR"), 1),
    Command.START_REAR_LEFT: {"RL": 1},
    Command.START_REAR_RIGHT: {"RR": 1},
    Command.START_FRONT_LEFT: {"FL": 1},
    Command.START_FRONT_RIGHT: {"FR": 1},
    Command.START_LEFT_GROUP: dict.fromkeys(_LEFT, 1),
    Command.START_RIGHT_GROUP: dict.fromkeys(_RIGHT, 1),
}


def action_for(command: Command) -> str:
    """Saved PWM set a motor command uses; turns and single wheels use `forward`."""
    return next((name for name, value in ACTIONS.items() if value == command), "forward")


def signed_targets(command: Command, duty: dict[str, int]) -> dict[str, int]:
    """Signed PWM each wheel should reach, positive meaning forward."""
    scale = _SCALE.get(command, {})
    return {wheel: round(duty[wheel] * scale.get(wheel, 0)) for wheel in WHEELS}


def default_pwm() -> dict[str, dict[str, int]]:
    return {action: dict.fromkeys(WHEELS, percent) for action, percent in DEFAULT_PWM.items()}


def _check_wheels(action: str, duty) -> dict[str, int]:
    if action not in ACTIONS:
        raise ValueError(f"unknown movement: {action}")
    if not isinstance(duty, dict) or not duty or not duty.keys() <= set(WHEELS):
        raise ValueError(f"{action}: wheels must be some of {', '.join(WHEELS)}")
    for wheel, percent in duty.items():
        if type(percent) is not int or not 0 <= percent <= 100:
            raise ValueError(f"{action} {wheel}: PWM must be an integer from 0 to 100")
    return duty


class DriveConfig:
    """JSON file read before every run, so an edit applies to the next run."""

    def __init__(self, path: Path = DRIVE_CONFIG) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, dict[str, int]]:
        pwm = default_pwm()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return pwm
        except (OSError, ValueError) as exc:
            raise ValueError(f"cannot read drive config {self.path}: {exc}") from exc
        saved = data.get("pwm_percent") if isinstance(data, dict) else None
        if not isinstance(saved, dict):
            raise ValueError(f"drive config {self.path} has no pwm_percent object")
        for action, duty in saved.items():
            values = _check_wheels(action, duty)
            pwm[action].update(values)
        return pwm

    def update(self, action: str, duty: dict[str, int]) -> dict[str, dict[str, int]]:
        values = _check_wheels(action, duty)
        pwm = self.load()
        pwm[action].update(values)
        self._save(pwm)
        return pwm

    def ensure_saved(self) -> None:
        if not self.path.exists():
            self._save(default_pwm())

    def _save(self, pwm: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent,
                                prefix=self.path.name, suffix=".tmp", delete=False) as handle:
            json.dump({"pwm_percent": pwm}, handle, indent=2)
            handle.write("\n")
        os.replace(handle.name, self.path)
