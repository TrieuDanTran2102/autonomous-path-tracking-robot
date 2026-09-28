"""Shared wire-protocol constants and CRC."""

from enum import IntEnum


class MessageType(IntEnum):
    HEARTBEAT = 0x01
    POSE = 0x10
    PATH_CHUNK = 0x11
    COMMAND = 0x12
    TELEMETRY = 0x20
    FAULT = 0x21


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for value in data:
        crc ^= value
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc & 0xFFFF
