#!/usr/bin/env python3
# test_uart_sim.py - Giả lập STM32 để kiểm tra uart_protocol.py (phía Pi) theo cả hai chiều.
# Không cần cổng COM: thay serial.Serial bằng cổng giả trong bộ nhớ.
#
# Khung gói (8 byte):  AA | cmd | len | data(2, LE) | seq | crc8 | 55
# CRC-8/AUTOSAR (poly 0x2F, init 0xFF, xorout 0xFF) tính trên: cmd, len, data, seq
# seq của lệnh gửi đi: 1..255 xoay vòng; seq = 0 ở status nghĩa là "không trả lời lệnh nào".
#
# Từ gốc repo: PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.test_uart_sim
# Thêm --fast để bỏ trễ truyền UART (STM32 giả lập trả lời tức thì).
# Log được gắn nhãn để không nhầm nguồn:
#   [PI/uart_protocol]  log do uart_protocol.py in ra (logger "uart")
#   [FAKE-STM32]        log của STM32 giả lập
#   [TEST]              kết quả kiểm tra (PASS/FAIL)
from __future__ import annotations

import logging
import sys
import threading
import time

try:
    import serial  # pyserial
except ImportError:  # laptop chưa cài pyserial: tạo module giả để import được
    import types
    serial = types.ModuleType("serial")
    sys.modules["serial"] = serial

import robot_pi.uart.uart_protocol as up

# --------------------------------------------------------------------------- #
# Log: mỗi nguồn một nhãn riêng
# --------------------------------------------------------------------------- #
TAGS = {"uart": "PI/uart_protocol", "fake": "FAKE-STM32", "test": "TEST"}
STREAM_HANDLER: logging.Handler | None = None


class TagFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        tag = TAGS.get(record.name, record.name)
        ts = time.strftime("%H:%M:%S", time.localtime(record.created)) + f".{int(record.msecs):03d}"
        msg = record.getMessage()
        if record.exc_info:
            msg += "\n" + self.formatException(record.exc_info)
        return f"{ts} [{tag:<16}] {record.levelname:<7} {msg}"


class Capture(logging.Handler):
    """Ghi lại log của uart_protocol.py để kiểm tra tự động."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[tuple[int, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append((record.levelno, record.getMessage()))

    def count(self, text: str, exact: bool = False) -> int:
        """Đếm dòng log chứa `text` (hoặc đúng bằng `text` nếu exact)."""
        return sum((msg == text) if exact else (text in msg) for _, msg in list(self.records))

    def clear(self) -> None:
        self.records.clear()


tlog = logging.getLogger("test")


class quiet:
    """Tạm tắt log INFO ra terminal (dùng cho phần gửi hàng trăm gói)."""

    def __enter__(self) -> None:
        if STREAM_HANDLER:
            STREAM_HANDLER.setLevel(logging.WARNING)

    def __exit__(self, *exc) -> None:
        if STREAM_HANDLER:
            STREAM_HANDLER.setLevel(logging.NOTSET)


# --------------------------------------------------------------------------- #
# Cổng giả: hai ống byte (Pi -> STM32 và STM32 -> Pi)
# --------------------------------------------------------------------------- #
class BytePipe:
    def __init__(self) -> None:
        self._buf = bytearray()
        self._cv = threading.Condition()

    def write(self, data: bytes) -> None:
        with self._cv:
            self._buf += data
            self._cv.notify_all()

    def available(self) -> int:
        with self._cv:
            return len(self._buf)

    def read(self, n: int, timeout: float) -> bytes:
        with self._cv:
            if not self._buf:
                self._cv.wait(timeout)
            out = bytes(self._buf[:n])
            del self._buf[:n]
            return out

    def read_exact(self, n: int, stop: threading.Event) -> bytes | None:
        """Đọc đúng n byte (giống DMA 8 byte phía STM32). None nếu bị yêu cầu dừng."""
        with self._cv:
            while len(self._buf) < n:
                if stop.is_set():
                    return None
                self._cv.wait(0.05)
            out = bytes(self._buf[:n])
            del self._buf[:n]
            return out


class Wire:
    def __init__(self) -> None:
        self.to_stm = BytePipe()  # Pi ghi, STM32 đọc
        self.to_pi = BytePipe()   # STM32 ghi, Pi đọc


WIRE = Wire()


class FakeSerial:
    """Thay thế serial.Serial với đủ API mà uart_protocol.py dùng."""

    def __init__(self, port: str, baudrate: int = 115200, timeout: float | None = None, **_) -> None:
        self.port, self.baudrate = port, baudrate
        self.timeout = 0.02 if timeout is None else timeout

    @property
    def in_waiting(self) -> int:
        return WIRE.to_pi.available()

    def read(self, n: int = 1) -> bytes:
        return WIRE.to_pi.read(n, self.timeout)

    def write(self, data: bytes) -> int:
        WIRE.to_stm.write(bytes(data))
        return len(data)

    def close(self) -> None:
        pass


# --------------------------------------------------------------------------- #
# STM32 giả lập. CRC và khung gói được viết ĐỘC LẬP với uart_protocol.py
# (CRC tính từng bit, không dùng bảng tra) để lỗi chung không bị bù trừ lẫn nhau.
# --------------------------------------------------------------------------- #
CRC8_POLY, CRC8_INIT, CRC8_XOROUT = 0x2F, 0xFF, 0xFF  # CRC-8/AUTOSAR


def stm_crc8(data: bytes) -> int:
    crc = CRC8_INIT
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ CRC8_POLY) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc ^ CRC8_XOROUT


def build_frame(cmd: int, data: int, seq: int, *, length: int = 2, header: int = 0xAA,
                footer: int = 0x55, crc: int | None = None) -> bytes:
    if crc is None:
        crc = stm_crc8(bytes([cmd, length, data & 0xFF, data >> 8, seq]))
    return bytes([header, cmd, length, data & 0xFF, data >> 8, seq, crc, footer])


# status_id_t trong status.h
ACK_UART, ERR_UART_BAD_HEADER, ERR_UART_BAD_FOOTER = 0x10, 0x11, 0x12
ERR_UART_BAD_LENGTH, ERR_UART_BAD_CRC = 0x13, 0x14
ACK_MOTOR, ERR_MOTOR_SPEED_RANGE = 0x20, 0x25
STM_STATUS = [
    (0x10, "ACK_UART"), (0x11, "ERR_UART_BAD_HEADER"), (0x12, "ERR_UART_BAD_FOOTER"),
    (0x13, "ERR_UART_BAD_LENGTH"), (0x14, "ERR_UART_BAD_CRC"), (0x20, "ACK_MOTOR"),
    (0x21, "ERR_MOTOR_OVERCURRENT"), (0x22, "ERR_MOTOR_STALL"), (0x23, "ERR_MOTOR_INVALID_CMD"),
    (0x24, "ERR_MOTOR_CMD_QUEUE_FULL"), (0x25, "ERR_MOTOR_SPEED_RANGE"),
]
STM_NAMES = dict(STM_STATUS)
# Status không thuộc lệnh nào (seq = 0): gói hỏng (không tin được seq trong đó) và lỗi motor tự phát
UNSOLICITED = {0x11, 0x12, 0x13, 0x14, 0x21, 0x22}
CMD_NAMES = {0: "IDLE", 1: "START", 2: "STOP", 0x43: "START_FRONT_LEFT", 0x70: "SET_REAR_SPEED_PERCENT"}
MAX_SPEED = 100  # quy tắc giả lập: SET_REAR_SPEED_PERCENT vượt ngưỡng -> ERR_MOTOR_SPEED_RANGE


def speed_out_of_range(cmd: int, data: int) -> bool:
    if cmd != 0x70:
        return False
    left = data & 0xFF
    right = data >> 8
    left = left - 256 if left >= 128 else left
    right = right - 256 if right >= 128 else right
    return abs(left) > MAX_SPEED or abs(right) > MAX_SPEED
# Mô phỏng thời gian truyền thật của UART (10 bit/byte, ~0.7 ms/gói 8 byte).
# Chạy với --fast để bỏ trễ này (STM32 giả lập trả lời tức thì, dễ làm tràn hàng đợi status của Pi).
SIM_BAUD = None if "--fast" in sys.argv else 115200


def hexs(b: bytes) -> str:
    return b.hex(" ").upper()


def seq_s(seq: int) -> str:
    return "-" if seq == 0 else str(seq)


def status_text(code: int, data: int, seq: int) -> str:
    """Dòng log mà handler mặc định của Pi phải in cho một status hợp lệ."""
    name = STM_NAMES[code]
    if code == ACK_UART:
        return f"{name} Command Valid ({data} us) seq={seq_s(seq)}"
    if code == ACK_MOTOR:
        return f"{name} Command Executed ({data} us) seq={seq_s(seq)}"
    return f"{name} rx=0x{data:02X} seq={seq_s(seq)}"


class FakeStm32(threading.Thread):
    def __init__(self) -> None:
        super().__init__(name="fakeStm32", daemon=True)
        self.log = logging.getLogger("fake")
        self._stop_evt = threading.Event()
        self.received: list[tuple[int, int, int]] = []  # (command, data, seq) của các gói hợp lệ
        self.rejected = 0

    def stop(self) -> None:
        self._stop_evt.set()

    # ---- chiều Pi -> STM32 ----
    def run(self) -> None:
        while (raw := WIRE.to_stm.read_exact(8, self._stop_evt)) is not None:
            self._on_frame(raw)

    def _on_frame(self, raw: bytes) -> None:
        header, cmd, length, dlo, dhi, seq, crc, footer = raw
        data = dlo | dhi << 8
        self.log.info("RX  %s", hexs(raw))
        if header != 0xAA:
            return self._reject(ERR_UART_BAD_HEADER, header, f"bad header rx=0x{header:02X}")
        if footer != 0x55:
            return self._reject(ERR_UART_BAD_FOOTER, footer, f"bad footer rx=0x{footer:02X}")
        if length != 2:
            return self._reject(ERR_UART_BAD_LENGTH, length, f"bad length rx=0x{length:02X}")
        cal = stm_crc8(bytes([cmd, length, dlo, dhi, seq]))
        if crc != cal:
            return self._reject(ERR_UART_BAD_CRC, crc, f"bad crc rx=0x{crc:02X} exp=0x{cal:02X}")

        self.received.append((cmd, data, seq))
        self.log.info("OK  %s data=%u seq=%u", CMD_NAMES.get(cmd, f"0x{cmd:02X}"), data, seq)
        self.reply(ACK_UART, 500, seq)  # data cố định 500 như handle_ack trong status.c; echo seq của lệnh
        if speed_out_of_range(cmd, data):
            self.reply(ERR_MOTOR_SPEED_RANGE, data, seq)
        else:
            self.reply(ACK_MOTOR, 200, seq)

    def _reject(self, code: int, arg0: int, why: str) -> None:
        self.rejected += 1
        self.log.error("REJECT %s", why)
        self.reply(code, arg0, 0)  # gói hỏng: không tin được seq -> seq = 0

    # ---- chiều STM32 -> Pi ----
    def reply(self, code: int, data: int, seq: int = 0) -> None:
        frame = build_frame(code, data, seq)
        self.log.info("TX  status %s data=%u seq=%u  %s", STM_NAMES.get(code, f"0x{code:02X}"),
                      data, seq, hexs(frame))
        if SIM_BAUD:
            time.sleep(len(frame) * 10 / SIM_BAUD)
        WIRE.to_pi.write(frame)

    def inject(self, note: str, *chunks: bytes, gap: float = 0.05) -> None:
        """Gửi dữ liệu thô (có thể sai/chia mảnh) về Pi để thử bộ parse."""
        self.log.warning("INJECT %s", note)
        for i, chunk in enumerate(chunks):
            if i:
                time.sleep(gap)
            self.log.info("TX  raw %s", hexs(chunk))
            WIRE.to_pi.write(chunk)


# --------------------------------------------------------------------------- #
# Kiểm tra
# --------------------------------------------------------------------------- #
results: list[bool] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append(ok)
    tlog.log(logging.INFO if ok else logging.ERROR, "%s  %s%s",
             "PASS" if ok else "FAIL", name, f"  ({detail})" if detail else "")


def wait_for(cond, timeout: float = 2.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return bool(cond())


def not_exactly_once(cap: Capture, texts: list[str]) -> list[str]:
    """Các dòng log (khớp tuyệt đối) mà Pi không in đúng 1 lần."""
    return [t for t in texts if cap.count(t, exact=True) != 1]


def selftest() -> None:
    tlog.info("=== PHASE 0: kiểm tra CRC-8, khung gói, parser ===")
    check("CRC-8/AUTOSAR('123456789') == 0xDF (STM32 giả lập)", stm_crc8(b"123456789") == 0xDF)
    check("CRC-8/AUTOSAR('123456789') == 0xDF (uart_protocol.py)", up.crc8(b"123456789") == 0xDF)
    start = up.encode(up.Command.START, 0x0123, 1)
    check("encode(START, 0x0123, seq=1) == AA 01 02 23 01 01 9E 55",
          start == bytes.fromhex("AA01022301019E55"), hexs(start))
    check("PACKET_SIZE == 8 và SEQ_NONE == 0", up.PACKET_SIZE == 8 and getattr(up, "SEQ_NONE", None) == 0)
    sample = [(c, d, s) for c in (0, 1, 2, 0x43, 0x70) for d in (0, 1, 0xAA, 0xAA55, 0xFFFF) for s in (0, 1, 127, 255)]
    check("encode() của Pi == build_frame() của STM32 giả lập (mọi lệnh x data x seq)",
          all(up.encode(c, d, s) == build_frame(c, d, s) for c, d, s in sample))
    parsed = list(up.PacketParser().feed(build_frame(0x10, 500, 7)))
    check("PacketParser giải mã ra StatusMsg(id=0x10, data=500, seq=7)",
          parsed == [up.StatusMsg(0x10, 500, 7)], str(parsed))


def phase_pi_to_stm(pi: up.UartProtocol, stm: FakeStm32, cap: Capture) -> int:
    tlog.info("=== PHASE 1: Pi -> STM32 (Pi gửi nhiều packet, STM32 giả lập nhận, log và echo seq) ===")
    C = up.Command
    packets = [(C.IDLE, 0), (C.START, 0x0123), (C.SET_REAR_SPEED_PERCENT, 50), (C.START_FRONT_LEFT, 1),
               (C.START_FRONT_LEFT, 0xAA55), (C.SET_REAR_SPEED_PERCENT, 101), (C.STOP, 0)]
    packets += [(C.SET_REAR_SPEED_PERCENT, 5 * i) for i in range(1, 21)]
    n = len(packets)

    check("send() từ chối lệnh không hợp lệ (trả 0)", pi.send(0x7F, 0) == 0)
    check("send() từ chối data ngoài 0..65535 (trả 0)", pi.send(C.START, 70000) == 0 and pi.send(C.START, -1) == 0)

    cap.clear()
    seqs: list[int] = []
    for c, d in packets:
        deadline = time.monotonic() + 2.0
        while not (seq := pi.send(c, d)):  # hàng đợi TX (16) đầy thì chờ rồi gửi lại
            if time.monotonic() > deadline:
                break
            time.sleep(0.005)
        seqs.append(seq)

    expected = [(int(c), d, s) for (c, d), s in zip(packets, seqs)]
    n_range = sum(1 for c, d, _ in expected if speed_out_of_range(c, d))
    wait_for(lambda: len(stm.received) >= n)
    wait_for(lambda: cap.count("ACK_UART Command Valid (500 us)") >= n)
    time.sleep(0.2)  # chờ nốt các status còn lại

    check(f"send() trả seq liên tiếp 1..{n}; các lần send() thất bại trước đó không tiêu thụ seq",
          seqs == list(range(1, n + 1)), f"{seqs[:5]}...")
    check(f"STM32 nhận đủ {n} gói hợp lệ, đúng thứ tự, nội dung và seq", stm.received == expected,
          f"nhận {len(stm.received)}/{n}")
    check("STM32 không phải từ chối gói nào (header/footer/length/CRC đều đúng)", stm.rejected == 0)

    sent = [f"Send successfully! seq={s} {hexs(build_frame(c, d, s))}" for c, d, s in expected]
    miss = not_exactly_once(cap, sent)
    check(f"Pi log {n} dòng 'Send successfully! seq=N <hex>' đúng nội dung frame", not miss, miss[0] if miss else "")
    miss = not_exactly_once(cap, [status_text(ACK_UART, 500, s) for _, _, s in expected])
    check(f"Pi log {n} ACK_UART, mỗi cái mang đúng seq của lệnh", not miss, miss[0] if miss else "")
    miss = not_exactly_once(cap, [status_text(ACK_MOTOR, 200, s) for c, d, s in expected
                                  if not speed_out_of_range(c, d)])
    check(f"Pi log {n - n_range} ACK_MOTOR, mỗi cái mang đúng seq của lệnh", not miss, miss[0] if miss else "")
    miss = not_exactly_once(cap, [status_text(ERR_MOTOR_SPEED_RANGE, d, s) for c, d, s in expected
                                  if speed_out_of_range(c, d)])
    check(f"Pi log {n_range} ERR_MOTOR_SPEED_RANGE (data=101) đúng seq", not miss, miss[0] if miss else "")
    return seqs[-1]


def phase_seq_wrap(pi: up.UartProtocol, stm: FakeStm32, last_seq: int) -> None:
    tlog.info("=== PHASE 1b: seq xoay vòng 1..255 (gửi 300 lệnh, tạm tắt log INFO) ===")
    n = 300
    base = len(stm.received)
    seqs: list[int] = []
    with quiet():
        for i in range(n):
            deadline = time.monotonic() + 2.0
            while not (seq := pi.send(up.Command.SET_REAR_SPEED_PERCENT, i % 100)):
                if time.monotonic() > deadline:
                    break
                time.sleep(0.002)
            seqs.append(seq)
        wait_for(lambda: len(stm.received) >= base + n, timeout=8.0)
        time.sleep(0.3)

    expected, s = [], last_seq
    for _ in range(n):
        s = s % 255 + 1
        expected.append(s)
    check("seq tiếp tục liền sau PHASE 1 và xoay vòng 255 -> 1", seqs == expected)
    check("seq của lệnh gửi đi không bao giờ bằng 0", 0 not in seqs)
    i = seqs.index(255) if 255 in seqs else -1
    check("sau seq 255 là seq 1", i >= 0 and i + 1 < n and seqs[i + 1] == 1)
    check("STM32 nhận đủ 300 lệnh với đúng dãy seq (không mất, không lệch)",
          [s for _, _, s in stm.received[base:]] == seqs, f"nhận {len(stm.received) - base}/{n}")


def phase_stm_to_pi(stm: FakeStm32, cap: Capture) -> None:
    tlog.info("=== PHASE 2: STM32 -> Pi (STM32 giả lập gửi status, Pi parse và log) ===")
    cap.clear()

    # A. Mọi status_id_t hợp lệ: status trả lời lệnh mang seq của lệnh, status tự phát mang seq = 0
    expect: list[str] = []
    stm.log.warning("INJECT các status hợp lệ")
    for i, (code, _) in enumerate(STM_STATUS):
        data, seq = 100 + code, (0 if code in UNSOLICITED else i + 1)
        stm.reply(code, data, seq)
        expect.append(status_text(code, data, seq))
        time.sleep(0.01)
    wait_for(lambda: all(cap.count(e, exact=True) >= 1 for e in expect))
    for e in expect:
        check(f"Pi log đúng status: {e}", cap.count(e, exact=True) == 1)

    # B. Status không có trong enum
    stm.inject("status id lạ 0x99 (CRC đúng, seq=9)", build_frame(0x99, 7, 9))
    check("Pi log 'Unknown status id=0x99 data=7 seq=9'",
          wait_for(lambda: cap.count("Unknown status id=0x99 data=7 seq=9", exact=True) == 1))

    # C, D, E. Gói lỗi: Pi phải cảnh báo và không crash
    good = stm_crc8(bytes([ACK_UART, 2, 7000 & 0xFF, 7000 >> 8, 1]))
    bad = good ^ 0xFF
    stm.inject("CRC sai", build_frame(ACK_UART, 7000, 1, crc=bad))
    check(f"Pi cảnh báo 'Invalid crc rx=0x{bad:02X} cal=0x{good:02X}' (cal khớp CRC độc lập)",
          wait_for(lambda: cap.count(f"Invalid crc rx=0x{bad:02X} cal=0x{good:02X}", exact=True) >= 1))
    stm.inject("footer sai (0x00)", build_frame(ACK_UART, 7000, 1, footer=0x00))
    check("Pi cảnh báo 'Invalid footer'", wait_for(lambda: cap.count("Invalid footer rx=0x00") >= 1))
    stm.inject("data_length sai (3, CRC khớp)", build_frame(ACK_UART, 7000, 1, length=3))
    check("Pi cảnh báo 'Invalid data length rx=3'", wait_for(lambda: cap.count("Invalid data length rx=3") >= 1))
    check("Gói lỗi không bị coi là status hợp lệ", cap.count("(7000 us)") == 0)

    # C2. Đảo 1 bit ở từng trường nằm trong vùng CRC (giữ nguyên byte CRC): CRC phải bắt được
    base_frame = build_frame(ACK_UART, 7005, 5)
    for idx, field in ((1, "cmd"), (3, "data thấp"), (4, "data cao"), (5, "seq")):
        corrupt = bytearray(base_frame)
        corrupt[idx] ^= 0x01
        before = cap.count("Invalid crc")
        stm.inject(f"đảo 1 bit ở trường {field} (giữ nguyên CRC)", bytes(corrupt))
        check(f"CRC bắt được lỗi 1 bit ở trường {field}",
              wait_for(lambda: cap.count("Invalid crc") > before))
    time.sleep(0.1)
    check("Không gói bị đảo bit nào bị coi là hợp lệ", cap.count("(7005 us)") == 0
          and cap.count("ACK_UART Command Valid (7004 us)") == 0)

    # F, G. Rác trước gói / header giả: parser phải đồng bộ lại
    stm.inject("rác 3 byte trước gói hợp lệ", b"\x01\x02\xFF" + build_frame(ACK_UART, 7001, 2))
    check("Pi bỏ rác và nhận gói sau đó (7001, seq=2)",
          wait_for(lambda: cap.count(status_text(ACK_UART, 7001, 2), exact=True) == 1))
    stm.inject("header giả AA 01 02 trước gói hợp lệ", b"\xAA\x01\x02" + build_frame(ACK_MOTOR, 7002, 3))
    check("Pi đồng bộ lại sau header giả và nhận gói (7002, seq=3)",
          wait_for(lambda: cap.count(status_text(ACK_MOTOR, 7002, 3), exact=True) == 1))

    # H. Gói bị chia làm hai mảnh (status tự phát, seq = 0 -> log "seq=-")
    frame = build_frame(0x22, 0x0BEE, 0)
    stm.inject("gói chia 3 + 5 byte, cách nhau 50 ms", frame[:3], frame[3:])
    check("Pi ghép đủ gói bị chia mảnh (ERR_MOTOR_STALL 0x0BEE, seq=-)",
          wait_for(lambda: cap.count(status_text(0x22, 0x0BEE, 0), exact=True) == 1))

    # I. Hai gói dính liền trong một lần ghi
    stm.inject("hai gói dính liền (cùng seq=4)", build_frame(ACK_UART, 7003, 4) + build_frame(ACK_MOTOR, 7004, 4))
    check("Pi tách được cả hai gói dính liền",
          wait_for(lambda: cap.count(status_text(ACK_UART, 7003, 4), exact=True) == 1
                   and cap.count(status_text(ACK_MOTOR, 7004, 4), exact=True) == 1))

    check("Không có 'Status queue full' và không có handler lỗi",
          cap.count("Status queue full") == 0 and cap.count("failed") == 0)


def main() -> int:
    global STREAM_HANDLER
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(TagFormatter())
    STREAM_HANDLER = handler
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    cap = Capture()
    logging.getLogger("uart").addHandler(cap)

    if not hasattr(up, "crc8") or getattr(up, "SEQ_NONE", None) != 0:
        tlog.error("robot_pi.uart.uart_protocol.py chưa phải phiên bản mới (CRC-8 + seq): thiếu crc8() hoặc SEQ_NONE")
        return 2

    up.serial.Serial = FakeSerial  # từ giờ UartProtocol dùng cổng giả

    selftest()
    stm = FakeStm32()
    stm.start()
    try:
        with up.UartProtocol("FAKE0") as pi:
            last_seq = phase_pi_to_stm(pi, stm, cap)
            phase_seq_wrap(pi, stm, last_seq)
            phase_stm_to_pi(stm, cap)
    finally:
        stm.stop()

    passed = sum(results)
    tlog.info("=== TỔNG KẾT: %d/%d PASS ===", passed, len(results))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
