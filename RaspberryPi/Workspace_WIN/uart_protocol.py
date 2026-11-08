# uart_protocol.py - bản Python của uart_protocol.c / status.c, dùng cho Raspberry Pi (CRC-16/MODBUS)
from __future__ import annotations

import logging
import queue
import struct
import threading
from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, Dict, List, Optional

import serial  # pip install pyserial

log = logging.getLogger("uart")

BAUD = 115200
PACKET_HEADER = 0xAA
PACKET_FOOTER = 0x55
PACKET_DATA_LEN = 0x02
TX_QUEUE_LEN = 16
STATUS_QUEUE_LEN = 16

# header, command, data_length, data, crc, footer (little-endian, packed)
_PACKET = struct.Struct("<BBBHHB")
_BODY = struct.Struct("<BBH")  # command, data_length, data -> vùng tính CRC
PACKET_SIZE = _PACKET.size  # 8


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
    ACK_MOTOR = 0x20
    ERR_MOTOR_OVERCURRENT = 0x21
    ERR_MOTOR_STALL = 0x22
    ERR_MOTOR_INVALID_CMD = 0x23
    ERR_MOTOR_CMD_QUEUE_FULL = 0x24
    ERR_MOTOR_SPEED_RANGE = 0x25


def status_to_str(s: int) -> str:
    try:
        return Status(s).name
    except ValueError:
        return "UNKNOWN"


def calculate_crc(command: int, length: int, data: int) -> int:
    """CRC-16/MODBUS (poly 0xA001 reflected, init 0xFFFF) trên command, length, data."""
    crc = 0xFFFF
    for b in _BODY.pack(command, length, data):
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def encode(command: int, data: int) -> bytes:
    return _PACKET.pack(PACKET_HEADER, command, PACKET_DATA_LEN, data,
                        calculate_crc(command, PACKET_DATA_LEN, data), PACKET_FOOTER)


@dataclass(frozen=True)
class StatusMsg:  # tương đương status_msg_t
    id: int
    data: int


def _validate(raw: bytes) -> Optional[StatusMsg]:
    header, command, length, data, crc, footer = _PACKET.unpack(raw)
    if header != PACKET_HEADER:
        log.warning("Invalid header rx=0x%02X", header)
        return None
    if footer != PACKET_FOOTER:
        log.warning("Invalid footer rx=0x%02X", footer)
        return None
    if length != PACKET_DATA_LEN:
        log.warning("Invalid data length rx=%u", length)
        return None
    expect = calculate_crc(command, length, data)
    if crc != expect:
        log.warning("Invalid crc rx=0x%04X cal=0x%04X", crc, expect)
        return None
    return StatusMsg(command, data)  # gói nhận về: command = status id


class PacketParser:
    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> List[StatusMsg]:
        self._buf += chunk
        out: List[StatusMsg] = []
        while True:
            idx = self._buf.find(PACKET_HEADER)
            if idx < 0:
                self._buf.clear()
                break
            if idx > 0:
                del self._buf[:idx]
            if len(self._buf) < PACKET_SIZE:
                break
            msg = _validate(bytes(self._buf[:PACKET_SIZE]))
            if msg is None:
                del self._buf[0]  # lệch khung: bỏ 1 byte rồi tìm header kế tiếp
                continue
            del self._buf[:PACKET_SIZE]
            out.append(msg)
        return out


StatusHandler = Callable[[StatusMsg], None]


class UartProtocol:
    def __init__(self, port: str = "/dev/serial0", baudrate: int = BAUD) -> None:
        self._ser = serial.Serial(port, baudrate, timeout=0.02)
        self._parser = PacketParser()
        self._tx_q: "queue.Queue[bytes]" = queue.Queue(maxsize=TX_QUEUE_LEN)
        self._status_q: "queue.Queue[StatusMsg]" = queue.Queue(maxsize=STATUS_QUEUE_LEN)
        self._handlers: Dict[int, StatusHandler] = {
            Status.ACK_UART: self._on_uart_ack,
            Status.ACK_MOTOR: self._on_motor_ack,
            Status.ERR_UART_BAD_HEADER: self._on_error,
            Status.ERR_UART_BAD_FOOTER: self._on_error,
            Status.ERR_UART_BAD_LENGTH: self._on_error,
            Status.ERR_UART_BAD_CRC: self._on_error,
        }
        self._stop = threading.Event()
        self._threads = [
            threading.Thread(target=self._tx_task, name="uartTxTask", daemon=True),
            threading.Thread(target=self._rx_task, name="uartRxTask", daemon=True),
            threading.Thread(target=self._status_task, name="statusTask", daemon=True),
        ]

    # ---- API ----
    def start(self) -> None:
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=1.0)
        self._ser.close()

    def send(self, command: int, data: int = 0) -> bool:  # uart_protocol_send
        if not 0 <= command < 0x05 or not 0 <= data <= 0xFFFF:
            return False
        try:
            self._tx_q.put_nowait(encode(command, data))
            return True
        except queue.Full:
            return False

    def register_status_handler(self, status_id: int, handler: StatusHandler) -> None:
        self._handlers[int(status_id)] = handler

    def status_post(self, msg: StatusMsg) -> bool:
        try:
            self._status_q.put_nowait(msg)
            return True
        except queue.Full:
            return False

    # ---- tasks ----
    def _tx_task(self) -> None:
        while not self._stop.is_set():
            try:
                pkt = self._tx_q.get(timeout=0.1)
            except queue.Empty:
                continue
            if self._ser.write(pkt):
                log.info("Send successfully!")

    def _rx_task(self) -> None:
        while not self._stop.is_set():
            chunk = self._ser.read(max(1, self._ser.in_waiting))
            for msg in self._parser.feed(chunk):
                if not self.status_post(msg):
                    log.warning("Status queue full. Status dropped")

    def _status_task(self) -> None:
        while not self._stop.is_set():
            try:
                msg = self._status_q.get(timeout=0.1)
            except queue.Empty:
                continue
            handler = self._handlers.get(msg.id)
            if handler is None:
                log.warning("Unknown status id=0x%02X data=%u", msg.id, msg.data)
                continue
            try:
                handler(msg)
            except Exception:
                log.exception("status handler 0x%02X failed", msg.id)

    # ---- handler mặc định ----
    @staticmethod
    def _on_uart_ack(msg: StatusMsg) -> None:
        log.info("%s Command Valid (%u us)", status_to_str(msg.id), msg.data)

    @staticmethod
    def _on_motor_ack(msg: StatusMsg) -> None:
        log.info("%s Command Executed (%u us)", status_to_str(msg.id), msg.data)

    @staticmethod
    def _on_error(msg: StatusMsg) -> None:
        log.error("%s rx=0x%02X", status_to_str(msg.id), msg.data)