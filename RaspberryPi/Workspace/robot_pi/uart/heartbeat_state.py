"""Shared heartbeat ACK state for UART and the STM32 simulator."""

from __future__ import annotations

import threading
import time

HEARTBEAT_PERIOD_MS = 100


class HeartbeatState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_ack: float | None = None

    def record_ack(self) -> None:
        with self._lock:
            self._last_ack = time.monotonic()

    def heartbeat_ack_age_ms(self) -> int | None:
        with self._lock:
            if self._last_ack is None:
                return None
            return int((time.monotonic() - self._last_ack) * 1000)
