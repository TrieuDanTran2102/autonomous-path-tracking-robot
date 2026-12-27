"""Assemble paired STM32 rear-wheel speed frames (int16 mm/s) into one immutable sample."""

from __future__ import annotations

import threading
import time

from robot_pi.uart.uart_frame import SEQ_NONE, WHEELS, Status, StatusMsg

TELEMETRY_PAIR_TIMEOUT_S = 0.15
TELEMETRY_MAX_AGE_S = 1.0


class TelemetryAssembler:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.partial_seq: int | None = None
        self.partial_at = 0.0
        self.partial: dict[int, float] = {}
        self.latest_pwm: dict[str, int] | None = None
        self.last_seq: int | None = None
        self.sample_id = 0
        self.latest: tuple[int, float, float, float] | None = None

    def accept(self, msg: StatusMsg) -> None:
        if msg.seq == SEQ_NONE:
            return
        now = time.monotonic()
        if msg.id in (Status.TELEMETRY_LEFT_PWM, Status.TELEMETRY_RIGHT_PWM):
            value = msg.data
        else:
            value = (msg.data - 65536 if msg.data >= 32768 else msg.data) / 1000.0
        with self.lock:
            if msg.seq == self.last_seq:
                return
            if msg.seq != self.partial_seq or now - self.partial_at > TELEMETRY_PAIR_TIMEOUT_S:
                self.partial_seq = msg.seq
                self.partial_at = now
                self.partial = {}
            self.partial[msg.id] = value
            left = self.partial.get(Status.TELEMETRY_REAR_LEFT_SPEED_MMPS)
            right = self.partial.get(Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS)
            if left is not None and right is not None:
                self.sample_id += 1
                self.latest = (self.sample_id, now, left, right)
                self.latest_pwm = self._pwm(self.partial)
                self.last_seq = msg.seq
                self.partial_seq = None
                self.partial = {}

    @staticmethod
    def _pwm(partial: dict) -> dict[str, int] | None:
        """Firmware sends PWM before speed; older firmware sends no PWM at all."""
        try:
            left = int(partial[Status.TELEMETRY_LEFT_PWM])
            right = int(partial[Status.TELEMETRY_RIGHT_PWM])
        except KeyError:
            return None
        signed = [byte - 256 if byte >= 128 else byte
                  for byte in (left & 0xFF, right & 0xFF, left >> 8, right >> 8)]
        return dict(zip(WHEELS, signed))

    def read(self) -> dict | None:
        with self.lock:
            sample = self.latest
        return self._payload(sample)

    def read_with_pwm(self) -> dict | None:
        with self.lock:
            sample, pwm = self.latest, self.latest_pwm
        payload = self._payload(sample)
        return None if payload is None else {**payload, "applied_pwm": pwm}

    @staticmethod
    def _payload(sample) -> dict | None:
        if sample is None:
            return None
        sample_id, sampled_at, left, right = sample
        age_ms = max(0, int((time.monotonic() - sampled_at) * 1000))
        if age_ms >= int(TELEMETRY_MAX_AGE_S * 1000):
            return None
        return {"sample_id": sample_id, "age_ms": age_ms,
                "wheel_speed_mps": {"FL": None, "FR": None, "RL": left, "RR": right}}

    def clear(self) -> None:
        with self.lock:
            self.latest = None
            self.latest_pwm = None
            self.partial_seq = None
            self.partial = {}
            self.last_seq = None
