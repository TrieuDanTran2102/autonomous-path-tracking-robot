#!/usr/bin/env python3
# test_heartbeat_sim.py - Kiểm tra cơ chế heartbeat phía Raspberry Pi (uart_protocol.py)
# bằng STM32 giả lập có watchdog (FakeStm32Watchdog). STM32 thật chưa có code heartbeat nên
# watchdog được giả lập hoàn toàn trong file này.
#
# Cách dùng: đặt cùng thư mục với uart_protocol.py và test_uart_sim.py, rồi chạy
#            python test_heartbeat_sim.py            (thêm --verbose để xem log từng frame)
# Nhãn log: [PI/uart_protocol] | [FAKE-STM32] | [TEST]; thời gian là giây tương đối từ lúc chạy.
# Mã thoát: 0 = tất cả PASS, 1 = có FAIL, 2 = uart_protocol.py không khớp mô tả (chưa có heartbeat).
from __future__ import annotations

import logging
import sys
import threading
import time
import traceback

import test_uart_sim as ts  # lưu ý: module này đọc --fast từ sys.argv lúc import

ts.SIM_BAUD = None  # không mô phỏng trễ truyền: STM32 giả lập trả lời tức thì, tránh sai lệch phép đo
from test_uart_sim import BytePipe, Capture, FakeSerial, TagFormatter, build_frame, hexs, stm_crc8  # noqa: E402

import uart_protocol as up  # noqa: E402

check = ts.check  # ghi vào ts.results, dùng chung để tổng kết
tlog = logging.getLogger("test")
T0 = time.monotonic()
T0_WALL = time.time()  # mốc giờ đồng hồ cho RelFormatter (record.created là time.time())
CAP = Capture()
EXC: list[str] = []  # exception không bắt được trong thread (threading.excepthook)

WATCHDOG_TIMEOUT_MS = 400
WD_CHECK_S = 0.02
C = up.Command if hasattr(up, "Command") else None


# --------------------------------------------------------------------------- #
# STM32 giả lập có watchdog: WAIT_LINK -> ACTIVE -> FAILSAFE
# --------------------------------------------------------------------------- #
class FakeStm32Watchdog(ts.FakeStm32):
    def __init__(self) -> None:
        super().__init__()
        self.state = "WAIT_LINK"
        self.transitions: list[tuple[float, str]] = []      # (t, trạng thái mới)
        self.frames: list[tuple[float, int, int, int]] = []  # (t, cmd, data, seq) của frame hợp lệ
        self._last_valid = 0.0
        self._lock = threading.Lock()
        self._wd = threading.Thread(target=self._watchdog, name="fakeWatchdog", daemon=True)

    def start(self) -> None:
        super().start()
        self._wd.start()

    def _set_state(self, new: str) -> None:  # gọi khi đang giữ _lock
        self.state = new
        self.transitions.append((time.monotonic(), new))
        self.log.warning("STATE -> %s", new)

    def _watchdog(self) -> None:
        while not self._stop_evt.wait(WD_CHECK_S):
            with self._lock:
                if self.state == "ACTIVE" and time.monotonic() - self._last_valid > WATCHDOG_TIMEOUT_MS / 1000:
                    self._set_state("FAILSAFE")

    def _on_frame(self, raw: bytes) -> None:
        header, cmd, length, dlo, dhi, seq, crc, footer = raw
        data = dlo | dhi << 8
        # kiểm tra khung độc lập với uart_protocol.py (CRC tính từng bit)
        if header != 0xAA:
            return self._reject(ts.ERR_UART_BAD_HEADER, header, f"bad header 0x{header:02X}")
        if footer != 0x55:
            return self._reject(ts.ERR_UART_BAD_FOOTER, footer, f"bad footer 0x{footer:02X}")
        if length != 2:
            return self._reject(ts.ERR_UART_BAD_LENGTH, length, f"bad length {length}")
        if crc != stm_crc8(bytes([cmd, length, dlo, dhi, seq])):
            return self._reject(ts.ERR_UART_BAD_CRC, crc, f"bad crc 0x{crc:02X}")
        now = time.monotonic()
        with self._lock:
            self.frames.append((now, cmd, data, seq))
            self.received.append((cmd, data, seq))
            self._last_valid = now  # mọi frame hợp lệ (kể cả IDLE/STOP/HEARTBEAT) reset watchdog
            if self.state == "WAIT_LINK":
                self._set_state("ACTIVE")
            elif self.state == "FAILSAFE" and cmd == 0x01:  # chỉ START tường minh mới thoát FAILSAFE
                self._set_state("ACTIVE")
        self.log.debug("OK  cmd=0x%02X data=%u seq=%u", cmd, data, seq)
        self.reply(ts.ACK_UART, 500, seq)  # chỉ ACK_UART, kể cả với HEARTBEAT


# --------------------------------------------------------------------------- #
# Công cụ dùng chung
# --------------------------------------------------------------------------- #
class Pump:
    """Thread giả vòng điều khiển chính: gọi pi.alive() đều đặn khi đang 'chạy'."""

    def __init__(self, pi, period: float = 0.03) -> None:
        self.pi, self.period = pi, period
        self.last = 0.0  # thời điểm gọi alive() gần nhất
        self._lock = threading.Lock()
        self._go = False
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._run, name="testPump", daemon=True)
        self._th.start()

    def _call(self) -> None:
        try:
            self.pi.alive()
        except Exception:
            pass
        self.last = time.monotonic()

    def _run(self) -> None:
        while not self._stop.wait(self.period):
            with self._lock:
                if self._go:
                    self._call()

    def start(self) -> float:
        with self._lock:
            self._go = True
            self._call()
            return self.last

    def pause(self) -> float:
        """Ngừng gọi alive(); trả về thời điểm alive() cuối cùng."""
        with self._lock:
            self._go = False
            return self.last

    def close(self) -> None:
        self._stop.set()
        self._th.join(1.0)


class Env:
    """Mỗi ca: reset WIRE, STM32 giả lập mới, UartProtocol mới (có thể patch hằng số của up)."""

    def __init__(self, serial_cls=FakeSerial, patch: dict | None = None) -> None:
        self.serial_cls, self.patch = serial_cls, patch or {}
        self._old: dict = {}
        self._pi_closed = False

    def __enter__(self) -> "Env":
        for k, v in self.patch.items():
            self._old[k] = getattr(up, k)
            setattr(up, k, v)
        ts.WIRE.to_stm, ts.WIRE.to_pi = BytePipe(), BytePipe()
        CAP.clear()
        EXC.clear()
        up.serial.Serial = self.serial_cls
        self.stm = FakeStm32Watchdog()
        self.stm.start()
        self.pi = up.UartProtocol("FAKE0")
        self.pi.__enter__()
        self.pump = Pump(self.pi)
        self.t0 = time.monotonic()
        return self

    def close_pi(self) -> None:
        if not self._pi_closed:
            self._pi_closed = True
            self.pi.__exit__(None, None, None)

    def __exit__(self, *exc) -> None:
        self.pump.close()
        self.close_pi()
        self.stm.stop()
        self.stm.join(1.0)
        for k, v in self._old.items():
            setattr(up, k, v)


def ms_gaps(times: list[float]) -> list[float]:
    return [(b - a) * 1000 for a, b in zip(times, times[1:])]


def gstr(g: list[float]) -> str:
    return "n=0" if not g else f"min={min(g):.0f} max={max(g):.0f} ms, {len(g)} khoảng"


def hb_times(fr) -> list[float]:
    return [f[0] for f in fr if f[1] == 0x05]


def chain_ok(seqs: list[int]) -> bool:
    return all(b == a % 255 + 1 for a, b in zip(seqs, seqs[1:]))


def send_loop(pi, cmds: list, period: float, duration: float) -> None:
    end, i = time.monotonic() + duration, 0
    while time.monotonic() < end:
        pi.send(cmds[i % len(cmds)], 0)
        i += 1
        time.sleep(period)


def rel(t: float) -> float:
    return t - T0


WARMUP = 0.15  # bỏ 150 ms đầu: alive() đầu tiên có thể kích hoạt 1 heartbeat trước khi lệnh đầu kịp ghi ra dây


# --------------------------------------------------------------------------- #
# Các ca kiểm tra
# --------------------------------------------------------------------------- #
def case01() -> None:
    tlog.info("=== CA 1: chưa gọi alive() -> không có frame nào lên dây ===")
    with Env() as e:
        time.sleep(0.5)
        check("1. 500 ms không gọi alive(): 0 frame trên dây, STM32 giả lập vẫn WAIT_LINK",
              not e.stm.frames and e.stm.state == "WAIT_LINK",
              f"{len(e.stm.frames)} frame, state={e.stm.state}")


def case02() -> None:
    tlog.info("=== CA 2: alive() đều, không gửi lệnh -> heartbeat đều đặn ===")
    with Env() as e:
        if hasattr(e.pi, "_next_seq"):
            e.pi._next_seq = 250  # ép seq xoay vòng 255 -> 1 ngay trong ca này
        e.pump.start()
        time.sleep(1.0)
        fr, state, trans = list(e.stm.frames), e.stm.state, list(e.stm.transitions)
        e.pump.pause()
        g = ms_gaps(hb_times(fr))
        seqs = [f[3] for f in fr]
        check("2a. khoảng cách hai heartbeat liên tiếp trong [90, 160] ms (dung sai jitter thread)",
              bool(g) and all(90 <= x <= 160 for x in g), gstr(g))
        check("2b. mọi frame là HEARTBEAT (cmd=0x05), data=0, CRC đúng (STM32 không từ chối frame nào)",
              bool(fr) and all(f[1] == 0x05 and f[2] == 0 for f in fr) and e.stm.rejected == 0,
              f"{len(fr)} frame, rejected={e.stm.rejected}")
        check("2c. seq tăng liên tục +1, xoay 255 -> 1", len(seqs) > 1 and chain_ok(seqs) and 1 in seqs and 255 in seqs,
              str(seqs))
        check("2d. trong 1 s có 8-11 heartbeat", 8 <= len(fr) <= 11, f"{len(fr)} heartbeat")
        check("2e. STM32 giả lập ACTIVE, không vào FAILSAFE",
              state == "ACTIVE" and all(s != "FAILSAFE" for _, s in trans), f"state={state}, trans={[s for _, s in trans]}")


def case03() -> None:
    tlog.info("=== CA 3: START mỗi 50 ms + alive() đều -> lệnh thay heartbeat ===")
    with Env() as e:
        t0 = time.monotonic()
        e.pi.alive()  # alive còn mới trước khi gửi lệnh đầu
        e.pump.start()
        send_loop(e.pi, [C.START], 0.05, 1.0)
        t_end = time.monotonic()  # sau mốc này hết lệnh nên heartbeat quay lại là đúng, không đưa vào cửa sổ đo
        time.sleep(0.1)
        win = [f for f in e.stm.frames if t0 + WARMUP <= f[0] <= t_end]
        g = ms_gaps([f[0] for f in win])
        hbs = [f for f in win if f[1] == 0x05]
        check("3a. không có heartbeat nào trong cửa sổ đo (bỏ 150 ms đầu, dừng khi ngừng gửi START)", len(win) >= 10 and not hbs,
              f"{len(win)} frame, {len(hbs)} heartbeat")
        check("3b. khoảng cách giữa hai frame bất kỳ < 200 ms", bool(g) and max(g) < 200, gstr(g))


def case04() -> None:
    tlog.info("=== CA 4: chỉ IDLE/STOP luân phiên mỗi 50 ms -> heartbeat vẫn được chèn ===")
    with Env() as e:
        e.pump.start()
        send_loop(e.pi, [C.IDLE, C.STOP], 0.05, 1.0)
        time.sleep(0.1)
        fr = list(e.stm.frames)
        hb = hb_times(fr)
        g = ms_gaps(hb)
        check("4a. IDLE/STOP không thay heartbeat: có >= 8 heartbeat trong ~1 s", len(hb) >= 8, f"{len(hb)} heartbeat")
        check("4b. khoảng cách giữa hai heartbeat <= ~160 ms (dung sai: 90..170 ms)",
              bool(g) and all(90 <= x <= 170 for x in g), gstr(g))
        check("4c. IDLE và STOP đều lên dây", {0x00, 0x02} <= {f[1] for f in fr},
              str(sorted({f[1] for f in fr})))


def case05() -> None:
    tlog.info("=== CA 5: ngừng alive() giữa chừng -> Pi ngừng phát, STM32 vào FAILSAFE ===")
    tol = 0.15
    with Env() as e:
        e.pump.start()
        time.sleep(0.6)
        t_stop = e.pump.pause()
        time.sleep(1.2)
        fr = list(e.stm.frames)
        last_t = fr[-1][0] if fr else 0.0
        late = [f for f in fr if f[0] > t_stop + up._ALIVE_TIMEOUT + tol]
        check(f"5a. sau alive() cuối, Pi ngừng phát trong <= ALIVE_TIMEOUT({up._ALIVE_TIMEOUT * 1000:.0f} ms) + {tol * 1000:.0f} ms",
              bool(fr) and not late, f"frame cuối cách alive cuối {(last_t - t_stop) * 1000:.0f} ms, {len(late)} frame muộn")
        fs = [t for t, s in e.stm.transitions if s == "FAILSAFE"]
        dt = (fs[0] - last_t) * 1000 if fs and fr else -1
        check("5b. STM32 giả lập vào FAILSAFE sau ~400 ms kể từ frame cuối (dung sai 390..550 ms)",
              bool(fs) and 390 <= dt <= 550, f"dt={dt:.0f} ms, state={e.stm.state}")
        t_res = e.pump.start()
        time.sleep(0.6)
        n_hb = sum(1 for f in e.stm.frames if f[1] == 0x05 and f[0] > t_res)
        check("5c. gọi lại alive(): heartbeat tiếp tục (>= 3 trong 0.6 s)", n_hb >= 3, f"{n_hb} heartbeat")
        # Lưu ý: thoát FAILSAFE thật cần START tường minh; heartbeat không đủ. Ca này chỉ kiểm tra Pi phát lại.
        tlog.info("ghi chú: STM32 giả lập vẫn %s (thoát FAILSAFE cần START); ca 5 chỉ kiểm tra Pi tiếp tục phát",
                  e.stm.state)


def case06() -> None:
    tlog.info("=== CA 6: alive() đã cũ rồi gửi START/SET_SPEED -> không phải bằng chứng sống ===")
    with Env() as e:
        e.pi.alive()
        e.pi.send(C.START, 0)  # alive còn mới -> tính là bằng chứng sống, _last_tx có giá trị thật (không còn -inf)
        time.sleep(up._ALIVE_TIMEOUT + 0.2)  # alive cũ; các heartbeat cuối đã ra hết
        n0 = len(e.stm.frames)
        lt0 = getattr(e.pi, "_last_tx", None)
        s1, s2 = e.pi.send(C.START, 0), e.pi.send(C.SET_SPEED, 100)
        time.sleep(0.6)
        new = e.stm.frames[n0:]
        cmds = [f[1] for f in new]
        check("6a. send() không chặn: START và SET_SPEED vẫn ghi ra dây, không có heartbeat",
              s1 != 0 and s2 != 0 and cmds == [0x01, 0x03], f"seq=({s1},{s2}) cmds={cmds}")
        lt1 = getattr(e.pi, "_last_tx", None)
        check("6b. _last_tx không đổi (lệnh gửi lúc alive cũ không tính là bằng chứng sống)",
              lt0 is not None and lt0 != float("-inf") and lt1 == lt0, f"trước={lt0} sau={lt1}")


def case07() -> None:
    tlog.info("=== CA 7: seq dùng chung giữa heartbeat và lệnh thường ===")
    with Env() as e:
        if hasattr(e.pi, "_next_seq"):
            e.pi._next_seq = 250
        e.pump.start()
        sent: list[int] = []
        for i in range(5):
            sent.append(e.pi.send(C.SET_SPEED, 10 * (i + 1)))
            time.sleep(0.3)
        time.sleep(0.2)
        fr = list(e.stm.frames)
        seqs = [f[3] for f in fr]
        cmd_seqs = [f[3] for f in fr if f[1] == 0x03]
        check("7a. seq trên dây liên tục (+1, xoay 255 -> 1), không trùng, không nhảy",
              chain_ok(seqs) and len(set(seqs)) == len(seqs) and 255 in seqs and 1 in seqs, str(seqs))
        check("7b. send() trả đúng seq của frame SET_SPEED tương ứng", cmd_seqs == sent and 0 not in sent,
              f"trả về={sent} trên dây={cmd_seqs}")
        check("7c. heartbeat thực sự xen kẽ giữa các lệnh thưa", len(hb_times(fr)) >= 8, f"{len(hb_times(fr))} heartbeat")


class BlockingSerial(FakeSerial):
    gate = threading.Event()  # được thay mới ở mỗi ca; write chặn tới khi gate.set()

    def write(self, data: bytes) -> int:
        self.gate.wait(10)
        return super().write(data)


def case08() -> None:
    tlog.info("=== CA 8: hàng đợi TX đầy -> heartbeat bị bỏ, không tiêu thụ seq, không crash ===")
    BlockingSerial.gate = threading.Event()
    with Env(BlockingSerial) as e:
        try:
            e.pump.start()
            ok = []
            for i in range(40):  # 1 frame kẹt trong write + 16 trong hàng đợi, phần còn lại bị từ chối
                s = e.pi.send(C.SET_SPEED, i)
                if s:
                    ok.append(s)
            full = e.pi._tx_q.full() if hasattr(e.pi, "_tx_q") else None
            time.sleep(0.5)  # linkTask thử gửi heartbeat nhiều lần khi hàng đợi đầy
            link_alive = any(t.name == "linkTask" and t.is_alive() for t in threading.enumerate())
        finally:
            BlockingSerial.gate.set()
        n_expect = len(ok)
        ts.wait_for(lambda: len(e.stm.frames) >= n_expect + 1, timeout=3.0)
        time.sleep(0.5)  # heartbeat phải phát lại sau khi hết nghẽn
        fr = list(e.stm.frames)
        seqs = [f[3] for f in fr]
        errs = [m for lv, m in CAP.records if lv >= logging.ERROR]
        check("8a. hàng đợi đầy thật (send() bị từ chối) và linkTask vẫn sống", full is True and len(ok) < 40 and link_alive,
              f"nhận {len(ok)}/40, full={full}, linkTask sống={link_alive}")
        check("8b. không có exception trong thread / log ERROR", not EXC and not errs, f"{EXC[:1]} {errs[:1]}")
        check("8c. seq trên dây liên tục sau khi hết nghẽn (heartbeat bị bỏ không tiêu thụ seq)",
              len(seqs) > len(ok) and chain_ok(seqs) and set(ok) <= set(seqs), f"{len(seqs)} frame, seq={seqs[:8]}...{seqs[-3:]}")
        check("8d. heartbeat phát lại sau khi hết nghẽn", any(f[1] == 0x05 for f in fr[len(ok):]), "")


def case09() -> None:
    tlog.info("=== CA 9: ACK_UART cho heartbeat được Pi parse bình thường ===")
    with Env() as e:
        e.pump.start()
        time.sleep(1.0)
        e.pump.pause()
        time.sleep(0.3)  # chờ ACK cuối về
        n = len(e.stm.frames)
        acks = CAP.count("ACK_UART Command Valid (500 us)")
        check("9a. không có 'Unknown status' và không có 'Status queue full'",
              CAP.count("Unknown status") == 0 and CAP.count("Status queue full") == 0, "")
        check("9b. Pi log đủ ACK_UART cho các heartbeat đã gửi", n >= 8 and acks == n, f"{acks} ACK / {n} frame")


def case10() -> None:
    tlog.info("=== CA 10: thoát `with` -> mọi thread dừng, không còn frame mới ===")
    with Env() as e:
        e.pump.start()
        time.sleep(0.4)
        names = [t.name for t in e.pi._threads] if hasattr(e.pi, "_threads") else []
        t0 = time.monotonic()
        e.close_pi()
        dt = time.monotonic() - t0
        time.sleep(0.05)
        n1 = len(e.stm.frames)
        time.sleep(0.5)  # pump vẫn gọi alive() trên Pi đã đóng
        n2 = len(e.stm.frames)
        alive = [t.name for t in e.pi._threads if t.is_alive()] if names else ["?"]
        link = any(t.name == "linkTask" and t.is_alive() for t in threading.enumerate())
        check("10a. có thread linkTask và thoát `with` < 1 s", "linkTask" in names and dt < 1.0,
              f"threads={names}, thoát mất {dt * 1000:.0f} ms")
        check("10b. không thread nào còn sống (kể cả linkTask)", not alive and not link, f"còn sống: {alive}, linkTask={link}")
        check("10c. sau close không còn frame mới lên dây", n2 == n1, f"{n1} -> {n2} frame")


def case11() -> None:
    tlog.info("=== CA 11: mức log: heartbeat DEBUG, START INFO ===")
    with Env() as e:
        e.pi.alive()
        e.pump.start()
        e.pi.send(C.START, 0)
        time.sleep(0.6)
        recs = list(CAP.records)
        hb = [lv for lv, m in recs if "AA 05 02 00 00 " in m]
        st = [lv for lv, m in recs if "AA 01 02 00 00 " in m]
        check("11a. heartbeat chỉ log ở DEBUG (không dòng nào >= INFO)",
              bool(hb) and all(lv == logging.DEBUG for lv in hb), f"{len(hb)} dòng, levels={sorted(set(hb))}")
        check("11b. lệnh START log ở INFO", bool(st) and all(lv == logging.INFO for lv in st),
              f"{len(st)} dòng, levels={sorted(set(st))}")


def case12() -> None:
    tlog.info("=== CA 12: monkeypatch hằng số -> hành vi đổi theo ===")
    # a) chu kỳ heartbeat 250 ms
    with Env(patch={"_HEARTBEAT_PERIOD": 0.25}) as e:
        e.pump.start()
        time.sleep(1.6)
        g = ms_gaps(hb_times(list(e.stm.frames)))
        check("12a. _HEARTBEAT_PERIOD=0.25 s: khoảng cách heartbeat trong [230, 350] ms",
              len(g) >= 3 and all(230 <= x <= 350 for x in g), gstr(g))
    # b) ALIVE_TIMEOUT 120 ms: ngừng phát sớm hơn mặc định (300 ms)
    with Env(patch={"_ALIVE_TIMEOUT": 0.12}) as e:
        e.pump.start()
        time.sleep(0.5)
        t_stop = e.pump.pause()
        time.sleep(0.8)
        fr = list(e.stm.frames)
        lag = (fr[-1][0] - t_stop) * 1000 if fr else -1
        check("12b. _ALIVE_TIMEOUT=0.12 s: frame cuối cách alive() cuối < 220 ms (mặc định sẽ ~280 ms)",
              bool(fr) and lag < 220, f"lag={lag:.0f} ms")


# --------------------------------------------------------------------------- #
def preflight() -> list[str]:
    miss: list[str] = []
    if not hasattr(up, "Command") or not hasattr(up.Command, "HEARTBEAT"):
        miss.append("thiếu Command.HEARTBEAT (0x05)")
    elif up.Command.HEARTBEAT != 0x05:
        miss.append(f"Command.HEARTBEAT = 0x{int(up.Command.HEARTBEAT):02X}, cần 0x05")
    for name in ("HEARTBEAT_PERIOD_MS", "LINK_CHECK_PERIOD_MS", "ALIVE_TIMEOUT_MS",
                 "_HEARTBEAT_PERIOD", "_LINK_CHECK_PERIOD", "_ALIVE_TIMEOUT", "LIVENESS_COMMANDS"):
        if not hasattr(up, name):
            miss.append(f"thiếu hằng số/biến mức module: {name}")
    if hasattr(up, "LIVENESS_COMMANDS") and hasattr(up, "Command") and hasattr(up.Command, "HEARTBEAT"):
        want = {up.Command.START, up.Command.SET_SPEED, up.Command.SET_DIRECTION}
        if set(up.LIVENESS_COMMANDS) != want:
            miss.append(f"LIVENESS_COMMANDS = {set(up.LIVENESS_COMMANDS)}, cần START/SET_SPEED/SET_DIRECTION")
    if not hasattr(up.UartProtocol, "alive"):
        miss.append("thiếu UartProtocol.alive()")
    return miss


def main() -> int:
    handler = logging.StreamHandler(sys.stdout)

    class RelFormatter(TagFormatter):  # thời gian tương đối thay vì giờ đồng hồ
        def format(self, record: logging.LogRecord) -> str:
            s = super().format(record)
            return f"+{record.created - T0_WALL:7.3f}s" + s[s.index(" "):]

    verbose = "--verbose" in sys.argv
    handler.setFormatter(RelFormatter())
    handler.setLevel(logging.DEBUG if verbose else logging.INFO)  # heartbeat DEBUG chỉ hiện khi --verbose
    ts.STREAM_HANDLER = handler
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    logging.getLogger("uart").addHandler(CAP)
    logging.getLogger("fake").setLevel(logging.DEBUG if verbose else logging.WARNING)
    threading.excepthook = lambda a: EXC.append(f"{a.thread.name if a.thread else '?'}: {a.exc_type.__name__}: {a.exc_value}")

    miss = preflight()
    if miss:
        tlog.error("uart_protocol.py KHÔNG khớp mô tả heartbeat mức 1 (không tự sửa file này):")
        for m in miss:
            tlog.error("  - %s", m)
        tlog.error("Không chạy các ca kiểm tra. Hãy cập nhật uart_protocol.py rồi chạy lại.")
        return 2

    for fn in (case01, case02, case03, case04, case05, case06, case07, case08, case09, case10, case11, case12):
        try:
            fn()
        except Exception:
            check(f"{fn.__name__} chạy không ném exception", False, traceback.format_exc(limit=3))

    passed = sum(ts.results)
    tlog.info("=== TỔNG KẾT: %d/%d PASS ===", passed, len(ts.results))
    return 0 if passed == len(ts.results) else 1


if __name__ == "__main__":
    sys.exit(main())