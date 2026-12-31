"""Main-loop liveness, heartbeat scheduling and UART write health."""

from __future__ import annotations

import threading
import time
from typing import Callable

from robot_pi.uart.heartbeat_state import HeartbeatState
from robot_pi.uart.uart_frame import Command

LIVENESS_COMMANDS = frozenset({Command.START, Command.SET_REAR_SPEED_PERCENT})


class UartLink:
    def __init__(self, heartbeat: HeartbeatState, *,
                 alive_timeout: Callable[[], float],
                 heartbeat_period: Callable[[], float]) -> None:
        self.heartbeat = heartbeat
        self.alive_timeout = alive_timeout
        self.heartbeat_period = heartbeat_period
        self.lock = threading.Lock()
        self.last_alive = float("-inf")
        self.last_tx = float("-inf")
        self.last_heartbeat = float("-inf")
        self.tx_fault: str | None = None

    def alive(self) -> None:
        with self.lock:
            self.last_alive = time.monotonic()

    def alive_fresh(self) -> bool:
        with self.lock:
            return time.monotonic() - self.last_alive < self.alive_timeout()

    def heartbeat_due(self, now: float) -> bool:
        """Due after one quiet period, or two periods when liveness commands keep flowing.

        Only heartbeats renew the ACK age behind `motor_link`, so steady 0x70 commands
        may delay them but never replace them.
        """
        with self.lock:
            period = self.heartbeat_period()
            return (now - self.last_alive < self.alive_timeout() and
                    (now - max(self.last_tx, self.last_heartbeat) >= period or
                     now - self.last_heartbeat >= 2 * period))

    def heartbeat_queued(self, now: float) -> None:
        with self.lock:
            self.last_heartbeat = now

    def frame_written(self, command: int) -> None:
        if command not in LIVENESS_COMMANDS:
            return
        with self.lock:
            now = time.monotonic()
            if now - self.last_alive < self.alive_timeout():
                self.last_tx = now

    def write_failed(self) -> None:
        with self.lock:
            self.tx_fault = "uart_write_failed"

    def failure(self) -> str | None:
        with self.lock:
            return self.tx_fault

    def record_ack(self) -> None:
        self.heartbeat.record_ack()

    def ack_age_ms(self) -> int | None:
        return self.heartbeat.heartbeat_ack_age_ms()
