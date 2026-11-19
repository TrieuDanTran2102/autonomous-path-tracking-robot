"""STM32 test-frame decoder and read-only serial monitor.

Frame: AA | id | 02 | uint16 LE | seq | CRC8/AUTOSAR | 55.
This matches stm32_cube_test's parser, not the earlier A5/CRC16 proposal.
"""

from __future__ import annotations

import logging
import struct
import threading
import time
from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, Iterator

import serial

LOG = logging.getLogger(__name__)
HEADER = 0xAA
FOOTER = 0x55
DATA_LENGTH = 2
FRAME = struct.Struct("<BBBHBBB")
CRC_BODY = struct.Struct("<BBHB")


class Command(IntEnum):
    IDLE = 0x00
    START = 0x01
    STOP = 0x02
    SET_SPEED = 0x03
    SET_DIRECTION = 0x04


class Status(IntEnum):
    ACK_UART = 0x10
    ERR_UART_BAD_HEADER = 0x11
    ERR_UART_BAD_FOOTER = 0x12
    ERR_UART_BAD_LENGTH = 0x13
    ERR_UART_BAD_CRC = 0x14
    ERR_UART_SEQ_GAP = 0x15
    ERR_UART_SEQ_DUP = 0x16
    ERR_UART_SEQ_BACK = 0x17
    ACK_MOTOR = 0x20
    ERR_MOTOR_OVERCURRENT = 0x21
    ERR_MOTOR_STALL = 0x22
    ERR_MOTOR_INVALID_CMD = 0x23
    ERR_MOTOR_CMD_QUEUE_FULL = 0x24
    ERR_MOTOR_SPEED_RANGE = 0x25


@dataclass(frozen=True)
class Packet:
    message_id: int
    data: int
    seq: int

    def to_dict(self) -> dict:
        try:
            name = Status(self.message_id).name
        except ValueError:
            name = "UNKNOWN"
        return {"id": self.message_id, "name": name, "data": self.data, "seq": self.seq}


def crc8_autosar(data: bytes) -> int:
    value = 0xFF
    for octet in data:
        value ^= octet
        for _ in range(8):
            value = ((value << 1) ^ 0x2F) & 0xFF if value & 0x80 else (value << 1) & 0xFF
    return value ^ 0xFF


def encode(message_id: int, data: int, seq: int) -> bytes:
    if not all(isinstance(value, int) and not isinstance(value, bool) for value in (message_id, data, seq)):
        raise ValueError("Frame fields must be integers")
    if not 0 <= message_id <= 255 or not 0 <= data <= 65535 or not 0 <= seq <= 255:
        raise ValueError("Frame field out of range")
    crc = crc8_autosar(CRC_BODY.pack(message_id, DATA_LENGTH, data, seq))
    return FRAME.pack(HEADER, message_id, DATA_LENGTH, data, seq, crc, FOOTER)


class PacketParser:
    def __init__(self) -> None:
        self.buffer = bytearray()
        self.invalid_frames = 0

    def feed(self, chunk: bytes) -> Iterator[Packet]:
        self.buffer.extend(chunk)
        while True:
            start = self.buffer.find(HEADER)
            if start < 0:
                self.buffer.clear()
                return
            if start:
                del self.buffer[:start]
            if len(self.buffer) < FRAME.size:
                return
            _, message_id, length, data, seq, crc, footer = FRAME.unpack_from(self.buffer)
            if (length == DATA_LENGTH and footer == FOOTER and
                crc == crc8_autosar(CRC_BODY.pack(message_id, length, data, seq))):
                del self.buffer[:FRAME.size]
                yield Packet(message_id, data, seq)
            else:
                self.invalid_frames += 1
                del self.buffer[0]


class SerialMonitor:
    """Open and decode incoming serial data. It never transmits motor commands."""

    def __init__(self, device: str, baud_rate: int, timeout_s: float,
                 on_status: Callable[[Packet, int], None],
                 on_state: Callable[[str, str | None], None]) -> None:
        self.device, self.baud_rate, self.timeout_s = device, baud_rate, timeout_s
        self.on_status, self.on_state = on_status, on_state
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="uart-rx", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=self.timeout_s + 2)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                with serial.Serial(self.device, self.baud_rate, timeout=self.timeout_s) as port:
                    parser = PacketParser()
                    self.on_state("CONNECTED", None)
                    while not self._stop.is_set():
                        chunk = port.read(port.in_waiting or 1)
                        for packet in parser.feed(chunk):
                            self.on_status(packet, time.time_ns() // 1_000_000)
            except (serial.SerialException, OSError) as exc:
                LOG.warning("UART unavailable: %s", exc)
                self.on_state("OFFLINE", str(exc))
                self._stop.wait(2)
        self.on_state("STOPPED", None)
