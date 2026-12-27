"""STM32 UART wire contract: opcodes, status IDs, CRC and frame parsing."""

from __future__ import annotations

import logging
import struct
from enum import IntEnum
from typing import Iterator, NamedTuple

log = logging.getLogger("uart")

HEADER, FOOTER, DATA_LEN = 0xAA, 0x55, 0x02
SEQ_NONE = 0
_PACKET = struct.Struct("<BBBHBBB")
_BODY = struct.Struct("<BBHB")
PACKET_SIZE = _PACKET.size
assert PACKET_SIZE == 8


class Command(IntEnum):
    IDLE = 0x00
    START = 0x01
    STOP = 0x02
    HEARTBEAT = 0x05
    SYNC = 0x06
    START_REAR_PAIR = 0x40
    START_REAR_LEFT = 0x41
    START_REAR_RIGHT = 0x42
    START_FRONT_LEFT = 0x43
    START_FRONT_RIGHT = 0x44
    START_LEFT_GROUP = 0x45
    START_RIGHT_GROUP = 0x46
    FORWARD = 0x50
    REVERSE = 0x51
    TURN_LEFT = 0x52
    TURN_RIGHT = 0x53
    ROTATE_LEFT = 0x54
    ROTATE_RIGHT = 0x55
    RAMP_STOP = 0x60
    COAST = 0x61
    BRAKE = 0x62
    SET_REAR_SPEED_PERCENT = 0x70
    ENABLE_REAR_SPEED = 0x71
    DISABLE_REAR_SPEED = 0x72
    SET_SPEED_KP = 0x73
    SET_WHEEL_DUTY = 0x74


MOTOR_COMMANDS = frozenset({
    Command.START_REAR_PAIR, Command.START_REAR_LEFT, Command.START_REAR_RIGHT,
    Command.START_FRONT_LEFT, Command.START_FRONT_RIGHT, Command.START_LEFT_GROUP,
    Command.START_RIGHT_GROUP, Command.FORWARD, Command.REVERSE, Command.TURN_LEFT,
    Command.TURN_RIGHT, Command.ROTATE_LEFT, Command.ROTATE_RIGHT,
    Command.RAMP_STOP, Command.COAST, Command.BRAKE,
})


class Status(IntEnum):
    ACK_UART = 0x10
    ERR_UART_BAD_HEADER = 0x11
    ERR_UART_BAD_FOOTER = 0x12
    ERR_UART_BAD_LENGTH = 0x13
    ERR_UART_BAD_CRC = 0x14
    ERR_UART_SEQ_GAP = 0x15
    ERR_UART_SEQ_DUP = 0x16
    ERR_UART_SEQ_BACK = 0x17
    ACK_SYNC = 0x18
    ERR_UART_SYNC_REQUIRED = 0x19
    ACK_LINK_RECOVERED = 0x1A
    ACK_MOTOR = 0x20
    ERR_MOTOR_OVERCURRENT = 0x21
    ERR_MOTOR_STALL = 0x22
    ERR_MOTOR_INVALID_CMD = 0x23
    ERR_MOTOR_CMD_QUEUE_FULL = 0x24
    ERR_MOTOR_SPEED_RANGE = 0x25
    ERR_MOTOR_STOP_FAILED = 0x26
    ERR_MOTOR_SPEED_NOT_READY = 0x27
    ACK_HEARTBEAT = 0x30
    EVT_LINK_ACTIVE = 0x31
    EVT_LINK_FAILSAFE = 0x32
    EVT_LINK_CMD_BLOCKED = 0x33
    ERR_LINK_CMD_BLOCKED = EVT_LINK_CMD_BLOCKED  # legacy import; canonical firmware name is EVT_*
    # Payload is int16 wheel tangential speed in mm/s (not RPM).
    TELEMETRY_REAR_LEFT_SPEED_MMPS = 0x40
    TELEMETRY_REAR_RIGHT_SPEED_MMPS = 0x41
    # Payload is int16 yaw rate gz in mrad/s (+ = left), own seq 1..255; sent only while ready.
    TELEMETRY_IMU_GZ_MRAD_S = 0x42
    # Payload is the IMU state: 0 absent, 1 calibrating, 2 ready.
    TELEMETRY_IMU_STATE = 0x43
    TELEMETRY_LEFT_PWM = 0x44
    TELEMETRY_RIGHT_PWM = 0x45


class StatusMsg(NamedTuple):
    id: int
    data: int
    seq: int


TELEMETRY_IDS = frozenset({
    Status.TELEMETRY_REAR_LEFT_SPEED_MMPS, Status.TELEMETRY_REAR_RIGHT_SPEED_MMPS,
    Status.TELEMETRY_LEFT_PWM, Status.TELEMETRY_RIGHT_PWM,
})
WHEELS = ("FL", "FR", "RL", "RR")   # wire numbers 1..4 of SET_WHEEL_DUTY

ACK_TEXT = {
    Status.ACK_UART: "Command Valid",
    Status.ACK_MOTOR: "Command Executed",
    Status.ACK_HEARTBEAT: "Heartbeat OK",
    Status.ACK_SYNC: "Sequence Synchronized",
    Status.ACK_LINK_RECOVERED: "Watchdog Recovered",
}
STATUS_EVENTS = frozenset({Status.EVT_LINK_ACTIVE, Status.EVT_LINK_FAILSAFE})
STATUS_ERRORS = frozenset({
    Status.ERR_UART_BAD_HEADER, Status.ERR_UART_BAD_FOOTER,
    Status.ERR_UART_BAD_LENGTH, Status.ERR_UART_BAD_CRC,
    Status.ERR_UART_SEQ_GAP, Status.ERR_UART_SEQ_DUP,
    Status.ERR_UART_SEQ_BACK, Status.ERR_UART_SYNC_REQUIRED,
    Status.ERR_MOTOR_OVERCURRENT, Status.ERR_MOTOR_STALL,
    Status.ERR_MOTOR_INVALID_CMD, Status.ERR_MOTOR_CMD_QUEUE_FULL,
    Status.ERR_MOTOR_SPEED_RANGE, Status.ERR_MOTOR_STOP_FAILED,
    Status.ERR_MOTOR_SPEED_NOT_READY, Status.EVT_LINK_CMD_BLOCKED,
})
COMMAND_ERRORS = frozenset({
    Status.ERR_UART_SEQ_GAP, Status.ERR_UART_SEQ_DUP,
    Status.ERR_UART_SEQ_BACK, Status.ERR_UART_SYNC_REQUIRED,
    Status.ERR_MOTOR_INVALID_CMD, Status.ERR_MOTOR_CMD_QUEUE_FULL,
    Status.ERR_MOTOR_STOP_FAILED, Status.ERR_MOTOR_SPEED_RANGE,
    Status.ERR_MOTOR_SPEED_NOT_READY, Status.EVT_LINK_CMD_BLOCKED,
})


def status_to_str(status_id: int) -> str:
    try:
        return Status(status_id).name
    except ValueError:
        return "UNKNOWN"


def seq_str(seq: int) -> str:
    return "-" if seq == SEQ_NONE else str(seq)


CRC8_POLY, CRC8_INIT, CRC8_XOROUT = 0x2F, 0xFF, 0xFF


def _crc8_entry(value: int) -> int:
    for _ in range(8):
        value = ((value << 1) ^ CRC8_POLY) & 0xFF if value & 0x80 else (value << 1) & 0xFF
    return value


_CRC8_TABLE = tuple(map(_crc8_entry, range(256)))


def crc8(data: bytes) -> int:
    crc = CRC8_INIT
    for byte in data:
        crc = _CRC8_TABLE[crc ^ byte]
    return crc ^ CRC8_XOROUT


def encode(command: int, data: int, seq: int) -> bytes:
    crc = crc8(_BODY.pack(command, DATA_LEN, data, seq))
    return _PACKET.pack(HEADER, command, DATA_LEN, data, seq, crc, FOOTER)


def pack_rear_speed_percent(left: int, right: int) -> int:
    if type(left) is not int or type(right) is not int or not (-100 <= left <= 100) or not (-100 <= right <= 100):
        raise ValueError("rear speed percent must be integers from -100 to 100")
    return (left & 0xFF) | ((right & 0xFF) << 8)


# 0x73 carries Kp x 10000 for both sides (firmware SPEED_CONTROLLER_KP_UART_SCALE).
SPEED_KP_SCALE = 10000
MAX_SPEED_KP_X10000 = 500  # 0.0500, firmware SPEED_CONTROLLER_MAX_KP


def pack_speed_kp(kp_x10000: int) -> int:
    if type(kp_x10000) is not int or not 1 <= kp_x10000 <= MAX_SPEED_KP_X10000:
        raise ValueError("speed Kp x10000 must be an integer from 1 to 500")
    return kp_x10000


def pack_wheel_duty(wheel: str, percent: int) -> int:
    if wheel not in WHEELS:
        raise ValueError(f"unknown wheel: {wheel}")
    if type(percent) is not int or not 0 <= percent <= 100:
        raise ValueError("wheel duty must be an integer from 0 to 100")
    return percent | (WHEELS.index(wheel) + 1) << 8


def _decode_frame(buf: bytearray) -> StatusMsg | None:
    _, command, length, data, seq, crc, footer = _PACKET.unpack_from(buf)
    if footer != FOOTER:
        log.warning("Invalid footer rx=0x%02X", footer)
    elif length != DATA_LEN:
        log.warning("Invalid data length rx=%u", length)
    elif crc != (calculated := crc8(_BODY.pack(command, length, data, seq))):
        log.warning("Invalid crc rx=0x%02X cal=0x%02X", crc, calculated)
    else:
        return StatusMsg(command, data, seq)
    return None


class PacketParser:
    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> Iterator[StatusMsg]:
        buf = self._buf
        buf += chunk
        while (index := buf.find(HEADER)) >= 0:
            del buf[:index]
            if len(buf) < PACKET_SIZE:
                return
            if (msg := _decode_frame(buf)) is None:
                del buf[0]
            else:
                del buf[:PACKET_SIZE]
                yield msg
        buf.clear()
