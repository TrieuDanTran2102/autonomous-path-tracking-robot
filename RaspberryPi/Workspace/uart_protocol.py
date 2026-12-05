# uart_protocol.py - Raspberry Pi side, CRC-8/AUTOSAR (Python 3.8+)
from __future__ import annotations

import logging
import os
import queue
import struct
import threading
import time
from dataclasses import dataclass
from uuid import uuid4
from secrets import randbelow

from enum import IntEnum
from typing import Callable, Iterator, NamedTuple

try:
    import serial  # type: ignore # pip install pyserial for hardware
except ImportError:
    serial = None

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
    # Historical values kept for protocol simulations. Current STM32 rejects them.
    SET_SPEED                           = 0x03
    SET_DIRECTION                       = 0x04
    HEARTBEAT                           = 0x05
    SYNC                                = 0x06
    START_FRONT_LEFT                    = 0x43


class Status(IntEnum):
    ACK_UART                            = 0x10
    ERR_UART_BAD_HEADER                 = 0x11
    ERR_UART_BAD_FOOTER                 = 0x12
    ERR_UART_BAD_LENGTH                 = 0x13
    ERR_UART_BAD_CRC                    = 0x14
    ERR_UART_SEQ_GAP                    = 0x15
    ERR_UART_SEQ_DUP                    = 0x16
    ERR_UART_SEQ_BACK                   = 0x17
    ACK_SYNC                            = 0x18
    ERR_UART_SYNC_REQUIRED              = 0x19
    ACK_LINK_RECOVERED                  = 0x1A
    ACK_MOTOR                           = 0x20
    ERR_MOTOR_OVERCURRENT               = 0x21
    ERR_MOTOR_STALL                     = 0x22
    ERR_MOTOR_INVALID_CMD               = 0x23
    ERR_MOTOR_CMD_QUEUE_FULL            = 0x24
    ERR_MOTOR_SPEED_RANGE               = 0x25
    ERR_MOTOR_STOP_FAILED               = 0x26
    ACK_HEARTBEAT                       = 0x30
    ERR_LINK_CMD_BLOCKED                = 0x33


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
_ACK_TEXT = {
    Status.ACK_UART: "Command Valid", Status.ACK_MOTOR: "Command Executed",
    Status.ACK_HEARTBEAT: "Heartbeat OK", Status.ACK_SYNC: "Sequence Synchronized",
    Status.ACK_LINK_RECOVERED: "Watchdog Recovered",
}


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


COMMAND_TIMEOUT_S = 0.75
COMMAND_ERRORS = frozenset({
    Status.ERR_UART_SEQ_GAP, Status.ERR_UART_SEQ_DUP, Status.ERR_UART_SEQ_BACK,
    Status.ERR_UART_SYNC_REQUIRED, Status.ERR_MOTOR_INVALID_CMD,
    Status.ERR_MOTOR_CMD_QUEUE_FULL, Status.ERR_MOTOR_STOP_FAILED,
    Status.ERR_LINK_CMD_BLOCKED,
})


@dataclass
class CommandResult:
    command_id: str
    seq: int
    deadline: float
    command: Command
    tag: int
    queued_at: float
    state: str = "queued"
    frame_ack: bool = False
    completion: str | None = None
    error: str | None = None


class UartProtocol:
    def __init__(self, port: str = "/dev/serial0", baudrate: int = BAUD, *,
                 initial_sequence: int = 1, serial_factory=None) -> None:
        if serial_factory is None:
            if serial is None:
                raise OSError("pyserial is required for real UART")
            serial_factory = serial.Serial
        self._ser = serial_factory(port, baudrate, timeout=0.02, write_timeout=0.1)
        if os.name == "posix" and hasattr(self._ser, "fileno"):
            import fcntl

            try:
                fcntl.flock(self._ser.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                self._ser.close()
                raise OSError(f"Cannot own UART {port}: {exc}") from exc
        self._parser = PacketParser()
        self._tx_q: queue.Queue = queue.Queue(QUEUE_LEN)
        self._status_q: queue.Queue = queue.Queue(QUEUE_LEN)
        self._next_seq = initial_sequence
        self._seq_lock = threading.Lock()
        self._tx_ready = threading.Event()
        self._motion_inhibited = False
        self._next_tag = randbelow(65535) + 1
        self._confirmed_stop_tag = 0
        self._bench_ready = False
        self._results: dict[str, CommandResult] = {}
        self._pending: CommandResult | None = None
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
        self._tx_ready.set()
        for t in self._threads:
            t.join(timeout=1.0)
        self._ser.close()

    def heartbeat_ack_age_ms(self) -> int | None:
        return self._heartbeat_state.heartbeat_ack_age_ms()

    def bench_motion_ready(self) -> bool:
        with self._seq_lock:
            return self._bench_ready

    def _on_ack(self, msg: StatusMsg) -> None:
        with self._seq_lock:
            tagged = any(result.seq == msg.seq and result.tag == msg.data
                         for result in self._results.values())
        if tagged:
            log.info("%s %s (tag=%u) seq=%s", status_to_str(msg.id), _ACK_TEXT[msg.id],
                     msg.data, _seq_str(msg.seq))
            return
        log.info("%s %s (%u us) seq=%s", status_to_str(msg.id), _ACK_TEXT[msg.id],
                 msg.data, _seq_str(msg.seq))

    def send(self, command: int, data: int = 0) -> int:
        """Đưa lệnh vào hàng đợi TX.

        Trả về seq (1..255) nếu thành công, SEQ_NONE (0) nếu thất bại (lệnh không hợp lệ,
        data ngoài 0..65535, hàng đợi đầy). Thất bại không tiêu thụ seq.
        """
        with self._seq_lock:
            if self._motion_inhibited and command not in (Command.STOP, Command.IDLE):
                return SEQ_NONE
            seq = self._next_seq
            try:
                frame = encode(Command(command), data, seq)  # Command() tự kiểm tra lệnh hợp lệ
            except (ValueError, struct.error):               # lệnh lạ hoặc data ngoài 0..65535
                return SEQ_NONE
            if not _put(self._tx_q, frame):
                return SEQ_NONE
            self._next_seq = seq % 255 + 1
            self._tx_ready.set()
            return seq

    def _queue_command(self, command: Command, tag: int | None = None) -> str:
        if self._stopping.is_set() or not getattr(self._ser, "is_open", True):
            raise RuntimeError("uart_unavailable")
        if tag is None:
            tag = self._next_tag
            self._next_tag = tag % 65535 + 1
        seq = self._next_seq
        self._next_seq = seq % 255 + 1
        queued_at = time.monotonic()
        result = CommandResult(uuid4().hex, seq, queued_at + COMMAND_TIMEOUT_S,
                               command, tag, queued_at)
        if len(self._results) >= 256:
            del self._results[next(iter(self._results))]
        self._results[result.command_id] = result
        self._pending = result
        log.info("UART queued command=%s opcode=0x%02X seq=%d tag=%d command_id=%s",
                 command.name, command, seq, tag, result.command_id)
        self._tx_ready.set()
        return result.command_id

    def request_stop(self) -> str:
        with self._seq_lock:
            self._motion_inhibited = True
            self._bench_ready = False
            self._confirmed_stop_tag = 0
            while True:
                try:
                    self._tx_q.get_nowait()
                except queue.Empty:
                    break
            self._expire_command()
            if self._pending is not None:
                if self._pending.command == Command.STOP:
                    return self._pending.command_id
                self._finish(self._pending, "unconfirmed", "superseded_by_stop")
            return self._queue_command(Command.STOP)

    def request_bench_command(self, command: Command) -> str:
        with self._seq_lock:
            self._expire_command()
            if self._pending is not None:
                raise RuntimeError("command_pending")
            if command == Command.SYNC and self._confirmed_stop_tag:
                return self._queue_command(command, self._confirmed_stop_tag)
            if command in (Command.START, Command.START_FRONT_LEFT) and self._bench_ready:
                return self._queue_command(command)
            raise RuntimeError("confirmed_stop_and_sync_required")

    def command_result(self, command_id: str) -> dict | None:
        with self._seq_lock:
            self._expire_command()
            result = self._results.get(command_id)
            if result is None:
                return None
            return {
                "command_id": command_id, "command": result.command.name, "seq": result.seq,
                "state": "queued" if result.state == "sending" else result.state,
                "frame_ack": result.frame_ack, "error": result.error,
            }

    def stop_result(self, command_id: str) -> dict | None:
        result = self.command_result(command_id)
        return result if result and result["command"] == "STOP" else None

    def _finish(self, result: CommandResult, state: str, error: str | None = None) -> None:
        log.info("UART result command=%s seq=%d command_id=%s state=%s error=%s elapsed_ms=%.1f",
                 result.command.name, result.seq, result.command_id, state, error,
                 (time.monotonic() - result.queued_at) * 1000)
        result.state, result.error = state, error
        self._pending = None
        if state != "executed":
            self._bench_ready = False
            self._confirmed_stop_tag = 0
        elif result.command == Command.STOP:
            self._confirmed_stop_tag = result.tag
        elif result.command == Command.SYNC:
            self._confirmed_stop_tag = 0
            self._bench_ready = True

    def _expire_command(self) -> None:
        result = self._pending
        if result is not None and time.monotonic() >= result.deadline:
            if result.state == "queued":
                self._finish(result, "failed", "uart_queue_timeout")
            else:
                self._finish(result, "unconfirmed", "ack_timeout")

    def _command_status(self, msg: StatusMsg) -> None:
        with self._seq_lock:
            self._expire_command()
            result = self._pending
            reason = None
            if result is None:
                reason = "no_pending_command (late or unsolicited)"
            elif result.seq != msg.seq:
                reason = f"wrong_sequence (expected {result.seq})"
            elif result.tag != msg.data:
                reason = "wrong_tag"
            elif result.state == "queued":
                reason = "command_not_sent"
            if reason is not None:
                if self._results and (msg.id in _ACK_TEXT or msg.id in COMMAND_ERRORS):
                    log.info("UART ignored %s code=0x%02X seq=%d data=%d: %s",
                             status_to_str(msg.id), msg.id, msg.seq, msg.data, reason)
                return
            log.info("UART matched %s code=0x%02X seq=%d tag=%d command_id=%s elapsed_ms=%.1f",
                     status_to_str(msg.id), msg.id, msg.seq, msg.data, result.command_id,
                     (time.monotonic() - result.queued_at) * 1000)
            if msg.id == Status.ACK_UART:
                result.frame_ack = True
                if result.state == "sent":
                    result.state = "frame_received"
                return
            expected = {
                Command.SYNC: Status.ACK_SYNC,
                Command.START: Status.ACK_LINK_RECOVERED,
            }.get(result.command, Status.ACK_MOTOR)
            if msg.id == expected:
                result.completion = "executed"
            elif msg.id in COMMAND_ERRORS and (
                result.command != Command.STOP or msg.id == Status.ERR_MOTOR_STOP_FAILED
            ):
                result.completion = status_to_str(msg.id)
            else:
                log.info("UART ignored %s seq=%d for %s: expected %s",
                         status_to_str(msg.id), msg.seq, result.command.name, expected.name)
                return
            if result.state != "sending":
                self._complete_reply(result)

    def _complete_reply(self, result: CommandResult) -> None:
        if result.completion == "executed":
            self._finish(result, "executed")
        else:
            self._finish(result, "failed", result.completion)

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
        """Heartbeat luôn dùng seq=0 và không tiêu thụ sequence lệnh."""
        with self._seq_lock:
            queued = _put(self._tx_q, encode(Command.HEARTBEAT, 0, SEQ_NONE))
            if queued:
                self._tx_ready.set()
            return queued

    # ---- tasks ----
    def _tx_task(self) -> None:
        while not self._stopping.is_set():
            self._tx_ready.wait(0.05)
            self._tx_ready.clear()
            with self._seq_lock:
                self._expire_command()
                result = self._pending
                if result is not None and result.state == "queued":
                    result.state = "sending"
                    frame = encode(result.command, result.tag, result.seq)
                else:
                    result = None
                    try:
                        frame = self._tx_q.get_nowait()
                    except queue.Empty:
                        continue
                # Keep draining without a polling delay while there is work.
                if not self._tx_q.empty():
                    self._tx_ready.set()
            if self._stopping.is_set():
                return
            try:
                written = self._ser.write(frame)
            except OSError as exc:
                log.warning("UART write failed: %s", exc)
                written = 0
            if result is not None:
                if written == len(frame):
                    log.info("UART written command=%s opcode=0x%02X seq=%d command_id=%s",
                             result.command.name, result.command, result.seq, result.command_id)
                with self._seq_lock:
                    self._expire_command()
                    if self._pending is result:
                        if written != len(frame):
                            self._finish(result, "failed", "uart_write_failed")
                        elif result.completion:
                            self._complete_reply(result)
                        else:
                            result.state = "frame_received" if result.frame_ack else "sent"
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
            except OSError as exc:
                log.error("UART read failed: %s", exc)
                return
            for msg in self._parser.feed(chunk):
                if msg.id == Status.ACK_HEARTBEAT and msg.seq == SEQ_NONE:
                    self._heartbeat_state.record_ack()
                elif msg.seq != SEQ_NONE:
                    self._command_status(msg)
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
