"""In-memory STM32 for desk checks: ACKs, per-wheel duty, ramp and rear telemetry.

It follows the firmware contract but is not firmware evidence; speed is a made-up
multiple of the applied PWM.
"""

from __future__ import annotations

import queue
import threading
import time

from robot_pi.drive.drive_config import signed_targets
from robot_pi.uart.uart_frame import (
    MAX_SPEED_KP_X10000, MOTOR_COMMANDS, WHEELS, Command, PacketParser, Status, encode,
)

CONSOLE_DUTY = 84
RAMP_UP_PER_S = 200.0
TELEMETRY_PERIOD_S = 0.2
MM_S_PER_PERCENT = 5.0


class SimulatedStm32Serial:
    in_waiting = 0

    def __init__(self, _port="sim", _baud=115200, *, timeout=0.02, write_timeout=0.1,
                 limit=100, supports_duty=True):
        self.is_open = True
        self.limit = limit
        self.supports_duty = supports_duty
        self.ack_heartbeat = True
        self.received: list[tuple[Command, int]] = []
        self._timeout = timeout
        self._parser = PacketParser()
        self._replies: queue.Queue[bytes] = queue.Queue()
        self._lock = threading.Lock()
        self._duty = dict.fromkeys(WHEELS, CONSOLE_DUTY)
        self._command: Command | None = None
        self._speed_target = 0
        self.applied = dict.fromkeys(WHEELS, 0.0)
        self._updated = self._sent = time.monotonic()
        self._sample_seq = 0

    def cut_motors(self) -> None:
        """Local firmware cut, as the link watchdog or a driver fault would do."""
        with self._lock:
            self._command = None
            self.applied = dict.fromkeys(WHEELS, 0.0)

    def write(self, frame):
        for message in self._parser.feed(frame):
            for status in self._replies_to(message):
                self._replies.put(encode(status, message.data, message.seq))
        return len(frame)

    def _replies_to(self, message):
        command = Command(message.id)
        if command == Command.HEARTBEAT:
            return [Status.ACK_HEARTBEAT] if self.ack_heartbeat else []
        self.received.append((command, message.data))
        if command == Command.SYNC:
            return [Status.ACK_UART, Status.ACK_SYNC]
        if command == Command.START:
            return [Status.ACK_UART, Status.ACK_LINK_RECOVERED]
        with self._lock:
            if command == Command.STOP:
                self._command = None
                self._speed_target = 0
                self._duty = dict.fromkeys(WHEELS, CONSOLE_DUTY)
                self.applied = dict.fromkeys(WHEELS, 0.0)
            elif command == Command.SET_WHEEL_DUTY:
                wheel, percent = message.data >> 8, message.data & 0xFF
                if not self.supports_duty:
                    return [Status.ACK_UART, Status.ERR_MOTOR_INVALID_CMD]
                if not 1 <= wheel <= 4 or percent > 100:
                    return [Status.ACK_UART, Status.ERR_MOTOR_SPEED_RANGE]
                self._duty[WHEELS[wheel - 1]] = percent
            elif command == Command.SET_REAR_SPEED_PERCENT:
                self._speed_target = message.data   # ACK only; P control is not modelled
            elif command == Command.ENABLE_REAR_SPEED:
                if self._speed_target == 0:
                    return [Status.ACK_UART, Status.ERR_MOTOR_SPEED_NOT_READY]
            elif command == Command.SET_SPEED_KP:
                if not 1 <= message.data <= MAX_SPEED_KP_X10000:
                    return [Status.ACK_UART, Status.ERR_MOTOR_SPEED_RANGE]
            elif command == Command.DISABLE_REAR_SPEED:
                self._speed_target = 0
            elif command in MOTOR_COMMANDS:
                self._command = command
            else:
                return [Status.ACK_UART, Status.ERR_MOTOR_INVALID_CMD]
        return [Status.ACK_UART, Status.ACK_MOTOR]

    def _advance(self) -> None:
        now = time.monotonic()
        with self._lock:
            step = (now - self._updated) * RAMP_UP_PER_S
            self._updated = now
            if self._command is not None:
                for wheel, target in signed_targets(self._command, self._duty).items():
                    target = max(-self.limit, min(self.limit, target))
                    delta = target - self.applied[wheel]
                    self.applied[wheel] += max(-step, min(step, delta))
            if now - self._sent < TELEMETRY_PERIOD_S:
                return
            self._sent = now
            self._sample_seq = self._sample_seq % 255 + 1
            pwm = {wheel: round(value) & 0xFF for wheel, value in self.applied.items()}
            speed = {wheel: round(self.applied[wheel] * MM_S_PER_PERCENT) & 0xFFFF
                     for wheel in ("RL", "RR")}
        for status, data in (
            (Status.TELEMETRY_LEFT_PWM, pwm["FL"] | pwm["RL"] << 8),
            (Status.TELEMETRY_RIGHT_PWM, pwm["FR"] | pwm["RR"] << 8),
            (Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, speed["RL"]),
            (Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS, speed["RR"]),
        ):
            self._replies.put(encode(status, data, self._sample_seq))

    def read(self, _size):
        self._advance()
        try:
            return self._replies.get(timeout=self._timeout)
        except queue.Empty:
            return b""

    def close(self):
        self.is_open = False
