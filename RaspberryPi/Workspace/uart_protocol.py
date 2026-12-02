# uart_protocol.py - Raspberry Pi side, CRC-8/AUTOSAR (Python 3.8+)
from __future__ import annotations

import logging
import queue
import struct
import threading
import time

from enum import IntEnum
from typing import Callable, Iterator, NamedTuple

import serial  # type: ignore # pip install pyserial

from heartbeat_state import HEARTBEAT_PERIOD_MS, HeartbeatState

log = logging.getLogger("uart")

BAUD = 115200
HEADER, FOOTER, DATA_LEN = 0xAA, 0x55, 0x02
QUEUE_LEN = 16
SEQ_NONE = 0  # status không trả lời lệnh nào

# ---- cấu hình Heartbeat (đơn vị ms, chỉnh ở đây) ----
LINK_CHECK_PERIOD_MS = 20    # chu kỳ thức dậy của linkTask
ALIVE_TIMEOUT_MS = 300       # alive() cũ hơn ngần này thì coi vòng chính đã treo

_HEARTBEAT_PERIOD = HEARTBEAT_PERIOD_MS / 1000   # đổi sang giây một lần
_LINK_CHECK_PERIOD = LINK_CHECK_PERIOD_MS / 1000
_ALIVE_TIMEOUT = ALIVE_TIMEOUT_MS / 1000

# khung 8 byte: AA | cmd | len | data(2, little-endian) | seq | crc8 | 55
_PACKET = struct.Struct("<BBBHBBB")  # header, command, data_length, data, seq, crc, footer
_BODY = struct.Struct("<BBHB")       # vùng tính CRC: command, data_length, data, seq
PACKET_SIZE = _PACKET.size           # 8
assert PACKET_SIZE == 8


class Command(IntEnum):
    IDLE                                = 0x00
    START                               = 0x01
    STOP                                = 0x02
    SET_SPEED                           = 0x03
    SET_DIRECTION                       = 0x04
    HEARTBEAT                           = 0x05


class Status(IntEnum):
    ACK_UART                            = 0x10
    ERR_UART_BAD_HEADER                 = 0x11
    ERR_UART_BAD_FOOTER                 = 0x12
    ERR_UART_BAD_LENGTH                 = 0x13
    ERR_UART_BAD_CRC                    = 0x14
    ERR_UART_SEQ_GAP                    = 0x15
    ERR_UART_SEQ_DUP                    = 0x16
    ERR_UART_SEQ_BACK                   = 0x17
    ACK_MOTOR                           = 0x20
    ERR_MOTOR_OVERCURRENT               = 0x21
    ERR_MOTOR_STALL                     = 0x22
    ERR_MOTOR_INVALID_CMD               = 0x23
    ERR_MOTOR_CMD_QUEUE_FULL            = 0x24
    ERR_MOTOR_SPEED_RANGE               = 0x25
    ACK_HEARTBEAT                       = 0x30


class StatusMsg(NamedTuple):
    id: int
    data: int
    seq: int


# Chỉ các lệnh này (khi alive() còn mới) mới tính là "Pi còn sống", thay được heartbeat
LIVENESS_COMMANDS = frozenset({Command.START, Command.SET_SPEED, Command.SET_DIRECTION})


def status_to_str(s: int) -> str:
    try:
        return Status(s).name
    except ValueError:
        return "UNKNOWN"


def _seq_str(seq: int) -> str:
    return "-" if seq == SEQ_NONE else str(seq)


# ---- CRC-8/AUTOSAR (poly 0x2F, init 0xFF, xorout 0xFF, MSB-first) dạng bảng tra ----
CRC8_POLY = 0x2F
CRC8_INIT = 0xFF
CRC8_XOROUT = 0xFF


def _crc8_entry(n: int) -> int:
    c = n
    for _ in range(8):
        c = ((c << 1) ^ CRC8_POLY) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


_CRC8_TABLE = tuple(map(_crc8_entry, range(256)))


def crc8(data: bytes) -> int:
    crc = CRC8_INIT
    for b in data:
        crc = _CRC8_TABLE[crc ^ b]
    return crc ^ CRC8_XOROUT


def encode(command: int, data: int, seq: int) -> bytes:
    crc = crc8(_BODY.pack(command, DATA_LEN, data, seq))
    return _PACKET.pack(HEADER, command, DATA_LEN, data, seq, crc, FOOTER)


def _decode_frame(buf: bytearray) -> StatusMsg | None:
    """buf[0] đã là HEADER (PacketParser căn chỉnh sẵn). Không copy dữ liệu."""
    _, command, length, data, seq, crc, footer = _PACKET.unpack_from(buf)
    if footer != FOOTER:
        log.warning("Invalid footer rx=0x%02X", footer)
    elif length != DATA_LEN:
        log.warning("Invalid data length rx=%u", length)
    elif crc != (cal := crc8(_BODY.pack(command, length, data, seq))):
        log.warning("Invalid crc rx=0x%02X cal=0x%02X", crc, cal)
    else:
        return StatusMsg(command, data, seq)  # gói nhận về: command = status id
    return None


class PacketParser:
    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> Iterator[StatusMsg]:
        buf = self._buf
        buf += chunk
        while (i := buf.find(HEADER)) >= 0:
            del buf[:i]                      # bỏ rác trước header
            if len(buf) < PACKET_SIZE:
                return                       # chờ thêm byte
            if (msg := _decode_frame(buf)) is None:
                del buf[0]                   # lệch khung: bỏ 1 byte, tìm header kế tiếp
            else:
                del buf[:PACKET_SIZE]
                yield msg
        buf.clear()                          # không còn header nào


# ---- handler mặc định ----
StatusHandler = Callable[[StatusMsg], None]
_ACK_TEXT = {Status.ACK_UART: "Command Valid", Status.ACK_MOTOR: "Command Executed", Status.ACK_HEARTBEAT: "Heartbeat OK"}


# def _on_ack(msg: StatusMsg) -> None:
#     # seq = SEQ_NONE: ACK của heartbeat (10 Hz) chỉ log DEBUG
#     lvl = logging.DEBUG if msg.seq == SEQ_NONE else logging.INFO
#     log.log(lvl, "%s %s (%u us) seq=%s", status_to_str(msg.id), _ACK_TEXT[msg.id], msg.data,
#             _seq_str(msg.seq))


def _on_error(msg: StatusMsg) -> None:
    log.error("%s rx=0x%02X seq=%s", status_to_str(msg.id), msg.data, _seq_str(msg.seq))


def _put(q: queue.Queue, item) -> bool:
    try:
        q.put_nowait(item)
    except queue.Full:
        return False
    return True


class UartProtocol:
    def __init__(self, port: str = "/dev/serial0", baudrate: int = BAUD) -> None:
        self._ser = serial.Serial(port, baudrate, timeout=0.02, write_timeout=0.1)
        self._parser = PacketParser()
        self._tx_q: queue.Queue = queue.Queue(QUEUE_LEN)
        self._status_q: queue.Queue = queue.Queue(QUEUE_LEN)
        self._next_seq = 1                   # seq lệnh gửi đi: 1..255, không dùng 0
        self._seq_lock = threading.Lock()
        self._last_alive = float("-inf")     # mốc alive() cuối; -inf = chưa gọi lần nào
        self._last_tx = float("-inf")        # mốc frame bằng chứng sống cuối đã ghi ra serial
        self._stopping = threading.Event()
        self._heartbeat_state = HeartbeatState()
        self._handlers: dict[int, StatusHandler] = {
            **dict.fromkeys(_ACK_TEXT, self._on_ack),
            **dict.fromkeys((s for s in Status if s.name.startswith("ERR_")), _on_error),
        }
        self._handlers[Status.ACK_HEARTBEAT] = lambda m: log.debug(
            "ACK_HEARTBEAT seq=%s (%u us)", _seq_str(m.seq), m.data)
        self._threads = [
            threading.Thread(target=fn, name=name, daemon=True)
            for name, fn in (("uartTxTask", self._tx_task),
                             ("uartRxTask", self._rx_task),
                             ("statusTask", self._status_task),
                             ("linkTask", self._link_task))
        ]

    # ---- API ----
    def __enter__(self) -> UartProtocol:
        for t in self._threads:
            t.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stopping.set()
        for t in self._threads:
            t.join(timeout=1.0)
        self._ser.close()

    def heartbeat_ack_age_ms(self) -> int | None:
        return self._heartbeat_state.heartbeat_ack_age_ms()

    def _on_ack(self, msg: StatusMsg) -> None:
        log.info("%s %s (%u us) seq=%s", status_to_str(msg.id), _ACK_TEXT[msg.id],
                 msg.data, _seq_str(msg.seq))

    def send(self, command: int, data: int = 0) -> int:
        """Đưa lệnh vào hàng đợi TX.

        Trả về seq (1..255) nếu thành công, SEQ_NONE (0) nếu thất bại (lệnh không hợp lệ,
        data ngoài 0..65535, hàng đợi đầy). Thất bại không tiêu thụ seq.
        """
        with self._seq_lock:
            seq = self._next_seq
            try:
                frame = encode(Command(command), data, seq)  # Command() tự kiểm tra lệnh hợp lệ
            except (ValueError, struct.error):               # lệnh lạ hoặc data ngoài 0..65535
                return SEQ_NONE
            if not _put(self._tx_q, frame):
                return SEQ_NONE
            self._next_seq = seq % 255 + 1
            return seq

    def on_status(self, status_id: int) -> Callable[[StatusHandler], StatusHandler]:
        def register(fn: StatusHandler) -> StatusHandler:
            self._handlers[int(status_id)] = fn
            return fn
        return register

    def status_post(self, msg: StatusMsg) -> bool:
        return _put(self._status_q, msg)

    def alive(self) -> None:
        """Vòng điều khiển chính gọi sau mỗi vòng xử lý thật. Ngừng gọi > ALIVE_TIMEOUT_MS
        thì heartbeat dừng và lệnh không còn được tính là bằng chứng sống."""
        self._last_alive = time.monotonic()
    
    def _alive_fresh(self) -> bool:
        return time.monotonic() - self._last_alive < _ALIVE_TIMEOUT

    def _send_heartbeat(self) -> bool:
        """Heartbeat luôn seq=SEQ_NONE: không tiêu thụ seq, không qua _seq_lock."""
        return _put(self._tx_q, encode(Command.HEARTBEAT, 0, SEQ_NONE))

    # ---- tasks ----
    def _tx_task(self) -> None:
        while not self._stopping.is_set():
            try:
                frame = self._tx_q.get(timeout=0.05)
            except queue.Empty:
                continue
            if self._stopping.is_set():
                return
            try:
                written = self._ser.write(frame)
            except serial.SerialException as exc:
                log.warning("UART write failed: %s", exc)
                continue
            if written != len(frame):
                continue
            cmd = frame[1]
            if cmd in LIVENESS_COMMANDS and self._alive_fresh():
                self._last_tx = time.monotonic()   # mốc lấy lúc ghi serial, không phải lúc send()
            lvl = logging.DEBUG if cmd == Command.HEARTBEAT else logging.INFO
            log.log(lvl, "Send successfully! seq=%u %s", frame[5], frame.hex(" ").upper())

    def _rx_task(self) -> None:
        while not self._stopping.is_set():
            try:
                chunk = self._ser.read(self._ser.in_waiting or 1)
            except serial.SerialException as exc:
                log.error("UART read failed: %s", exc)
                return
            for msg in self._parser.feed(chunk):
                if msg.id == Status.ACK_HEARTBEAT and msg.seq == SEQ_NONE:
                    self._heartbeat_state.record_ack()
                if not self.status_post(msg):
                    log.warning("Status queue full. Status dropped")

    def _status_task(self) -> None:
        while not self._stopping.is_set():
            try:
                msg = self._status_q.get(timeout=0.05)
            except queue.Empty:
                continue
            if (handler := self._handlers.get(msg.id)) is None:
                log.warning("Unknown status id=0x%02X data=%u seq=%s",
                            msg.id, msg.data, _seq_str(msg.seq))
                continue
            try:
                handler(msg)
            except Exception:
                log.exception("status handler 0x%02X failed", msg.id)

    def _link_task(self) -> None:
        last_hb = float("-inf")                    # mốc heartbeat vừa đưa vào hàng đợi
        while not self._stopping.wait(_LINK_CHECK_PERIOD):
            if not self._alive_fresh():
                continue                           # vòng chính treo: không gửi gì
            now = time.monotonic()
            if now - max(self._last_tx, last_hb) < _HEARTBEAT_PERIOD:
                continue                           # lệnh khác đang thay heartbeat
            if self._send_heartbeat():
                last_hb = now
            else:
                log.debug("Heartbeat not queued")  # hàng đợi đầy: thử lại sau 20 ms
