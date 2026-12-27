"""Collect STM32 IMU frames: gz (int16 mrad/s) into a bounded sample buffer, plus IMU state.

The STM32 sends no timestamp. Each sample is stamped with its receive time on the Pi,
so it is late by the UART delay (about 1 ms) and its jitter. The EKF gets the raw
samples through samples_since(); HTTP gets only the latest through read().
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import NamedTuple

from robot_pi.uart.uart_frame import SEQ_NONE, StatusMsg

IMU_BUFFER_SIZE = 256        # 5 s at 50 Hz
IMU_MAX_AGE_S = 0.2          # an older sample is not served as "latest"
IMU_ABSENT, IMU_CALIBRATING, IMU_READY = 0, 1, 2
_SEQ_PERIOD = 255            # seq runs 1..255, 0 is reserved


class ImuSample(NamedTuple):
    sample_id: int           # grows by one per accepted sample and is never reused
    received_at: float       # time.monotonic() when the frame was parsed
    yaw_rate_rad_s: float    # + = turning left


class ImuTelemetry:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.samples: deque[ImuSample] = deque(maxlen=IMU_BUFFER_SIZE)
        self.sample_id = 0
        self.last_seq: int | None = None
        self.state = IMU_ABSENT
        self.lost = 0        # frames the sequence numbers say never arrived

    def accept_state(self, msg: StatusMsg) -> None:
        if msg.data not in (IMU_ABSENT, IMU_CALIBRATING, IMU_READY):
            return
        with self.lock:
            self.state = msg.data
            if msg.data != IMU_READY:
                # Recalibrating or lost: old samples no longer match the new bias.
                self.samples.clear()
                self.last_seq = None

    def accept_gz(self, msg: StatusMsg) -> None:
        if msg.seq == SEQ_NONE:
            return
        now = time.monotonic()
        rate = (msg.data - 65536 if msg.data >= 32768 else msg.data) / 1000.0
        with self.lock:
            if msg.seq == self.last_seq:
                return
            if self.last_seq is not None:
                self.lost += (msg.seq - self.last_seq - 1) % _SEQ_PERIOD
            self.last_seq = msg.seq
            self.state = IMU_READY   # the STM32 sends gz only while it is ready
            self.sample_id += 1
            self.samples.append(ImuSample(self.sample_id, now, rate))

    def read(self) -> dict | None:
        with self.lock:
            sample = self.samples[-1] if self.samples else None
            state = self.state
        if sample is None:
            return None
        age_ms = max(0, int((time.monotonic() - sample.received_at) * 1000))
        if age_ms >= int(IMU_MAX_AGE_S * 1000):
            return None
        return {"sample_id": sample.sample_id, "age_ms": age_ms, "state": state,
                "yaw_rate_rad_s": sample.yaw_rate_rad_s}

    def samples_since(self, sample_id: int) -> list[ImuSample]:
        """Samples newer than sample_id, oldest first. The EKF keeps its own last id."""
        with self.lock:
            return [sample for sample in self.samples if sample.sample_id > sample_id]

    def clear(self) -> None:
        with self.lock:
            self.samples.clear()
            self.last_seq = None
            self.state = IMU_ABSENT
