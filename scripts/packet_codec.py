"""
UART Packet Generator (Tkinter)

1) Tạo packet:
       HEADER | COMMAND | DATA LENGTH | DATA (2 byte, little-endian) | SEQ | CRC (1 byte) | FOOTER
   CRC: CRC-8/AUTOSAR (poly 0x2F, init 0xFF, xorout 0xFF, MSB-first,
        không đảo bit, check("123456789") = 0xDF)
       Phạm vi tính (5 byte): COMMAND, DATA LENGTH, DATA (byte thấp, byte cao), SEQ
       (không gồm HEADER, CRC và FOOTER)

2) ASCII TO HEX (đọc lại dữ liệu nhận từ Hercules):
       - ASCII -> HEX      : mỗi ký tự -> 1 byte theo encoding đã chọn
       - HEX STRING -> HEX : chuẩn hóa "AA 20 02 ..." thành "AA2002..."

3) Bảng mã COMMAND (chưa thêm)

Chạy:  python <name>.py
"""

import re
import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk


# =============================================================================
# PHẦN TÍNH TOÁN PACKET (không phụ thuộc giao diện)
# =============================================================================

DEFAULT_HEADER = "0xAA"
DEFAULT_DATA_LENGTH = "0x02"
DEFAULT_FOOTER = "0x55"
DEFAULT_SEQ = "0x01"   # seq = 0x00 dành cho status không trả lời lệnh nào

DATA_BYTE_COUNT = 2  # DATA là giá trị 16-bit -> luôn gồm 2 byte trong packet

_HEX_RE = re.compile(r"^[0-9A-Fa-f]+$")


class PacketError(ValueError):
    """Lỗi dữ liệu nhập; thông báo (str) được hiển thị trực tiếp cho người dùng."""


@dataclass
class Packet:
    header: int
    command: int
    data_length: int
    data: int
    seq: int
    crc: int
    footer: int
    hex_string: str


def parse_hex(text, field_name, max_value):
    """
    Chuyển chuỗi hex (có hoặc không có tiền tố 0x/0X) thành số nguyên.
    Kiểm tra: không rỗng, đúng ký tự hex, nằm trong [0, max_value].
    """
    raw = (text or "").strip()
    if not raw:
        raise PacketError(f"{field_name}: chưa nhập giá trị.")

    # Bỏ tiền tố 0x / 0X nếu có
    digits = raw[2:] if raw[:2].lower() == "0x" else raw
    if not digits:
        raise PacketError(f"{field_name}: thiếu giá trị sau tiền tố '0x'.")

    # Chặn các dạng int(..., 16) vẫn chấp nhận như "+1", "-1", "1_0", khoảng trắng
    if not _HEX_RE.match(digits):
        raise PacketError(
            f"{field_name}: '{raw}' không phải số hexadecimal hợp lệ "
            f"(chỉ dùng 0-9, A-F, ví dụ 0x1F hoặc 1F)."
        )

    value = int(digits, 16)
    if value > max_value:
        raise PacketError(
            f"{field_name}: giá trị 0x{value:X} vượt quá phạm vi cho phép "
            f"(0x00 - 0x{max_value:X})."
        )
    return value


# CRC-8/AUTOSAR: poly 0x2F, init 0xFF, xorout 0xFF, MSB-first (không đảo bit)
CRC8_POLY = 0x2F
CRC8_INIT = 0xFF
CRC8_XOROUT = 0xFF

# Bảng tra 16 phần tử (xử lý 4 bit mỗi lần). Giống hệt bảng trong firmware C.
CRC8_NIBBLE_TBL = (
    0x00, 0x2F, 0x5E, 0x71, 0xBC, 0x93, 0xE2, 0xCD,
    0x57, 0x78, 0x09, 0x26, 0xEB, 0xC4, 0xB5, 0x9A,
)


def crc8_autosar(data):
    """CRC-8/AUTOSAR trên một dãy byte. Test vector: b"123456789" -> 0xDF."""
    crc = CRC8_INIT
    for byte in data:
        crc ^= byte
        # Trong C, (uint8_t)(crc << 4) tự cắt 8 bit; Python phải mask & 0xFF
        crc = ((crc << 4) & 0xFF) ^ CRC8_NIBBLE_TBL[crc >> 4]
        crc = ((crc << 4) & 0xFF) ^ CRC8_NIBBLE_TBL[crc >> 4]
    return crc ^ CRC8_XOROUT


def calculate_crc(command, data_length, data, seq):
    """
    CRC-8 trên 5 byte: command, data_length, data (thấp), data (cao), seq.
    HEADER và FOOTER không nằm trong vùng CRC. Giống calculate_crc() trong firmware.
    """
    return crc8_autosar(bytes([
        command,
        data_length,
        data & 0xFF,
        (data >> 8) & 0xFF,
        seq,
    ]))


def generate_packet(header_text, command_text, length_text, data_text,
                    seq_text, footer_text):
    """
    Parse + kiểm tra dữ liệu nhập, tính CRC và dựng packet.
    Ném PacketError nếu có lỗi.
    """
    header = parse_hex(header_text, "HEADER", 0xFF)
    command = parse_hex(command_text, "COMMAND", 0xFF)
    data_length = parse_hex(length_text, "DATA LENGTH", 0xFF)
    data = parse_hex(data_text, "DATA", 0xFFFF)   # 16-bit
    seq = parse_hex(seq_text, "SEQ", 0xFF)
    footer = parse_hex(footer_text, "FOOTER", 0xFF)

    # DATA luôn được đưa vào packet dưới dạng 2 byte
    if data_length != DATA_BYTE_COUNT:
        raise PacketError(
            f"DATA LENGTH không khớp: đang nhập 0x{data_length:02X} "
            f"({data_length}) nhưng DATA được đưa vào packet là "
            f"{DATA_BYTE_COUNT} byte (0x{DATA_BYTE_COUNT:02X})."
        )

    crc = calculate_crc(command, data_length, data, seq)

    # DATA little-endian: byte thấp trước, byte cao sau
    packet_bytes = bytes([
        header,
        command,
        data_length,
        data & 0xFF,
        (data >> 8) & 0xFF,
        seq,
        crc,
        footer,
    ])
    return Packet(header, command, data_length, data, seq, crc, footer,
                  packet_bytes.hex().upper())


# =============================================================================
# PHẦN CHUYỂN ĐỔI ASCII / HEX STRING -> HEX (không phụ thuộc giao diện)
# =============================================================================

# Tên hiển thị -> tên codec của Python
ENCODINGS = {
    "Windows-1252": "cp1252",
    "Latin-1 (ISO-8859-1)": "latin-1",
    "CP437 (DOS)": "cp437",
    "ASCII (0x00-0x7F)": "ascii",
}
DEFAULT_ENCODING = "Windows-1252"

# \xNN: byte thô có giá trị NN (dùng để nhập các byte không hiển thị được)
_HEX_ESCAPE_RE = re.compile(r"\\x([0-9A-Fa-f]{2})")
# Các ký tự phân cách được phép giữa các byte trong chế độ HEX STRING
_HEX_SEPARATOR_RE = re.compile(r"[\s,;:\-]+")


class ConversionError(ValueError):
    """Lỗi chuyển đổi ASCII/HEX; thông báo (str) hiển thị trực tiếp cho người dùng."""


def _describe_char(ch):
    """Mô tả ký tự cho thông báo lỗi (ký tự điều khiển chỉ hiện mã Unicode)."""
    code = f"U+{ord(ch):04X}"
    return f"'{ch}' ({code})" if ch.isprintable() else code


def ascii_to_bytes(text, encoding="cp1252", allow_escapes=False):
    """
    Chuyển từng ký tự của `text` thành byte theo `encoding`.

    - KHÔNG strip / chuẩn hóa chuỗi: dấu cách, xuống dòng, ký tự điều khiển
      đều được giữ nguyên và chuyển thành byte tương ứng.
    - allow_escapes=True: `\\xNN` được hiểu là 1 byte thô NN (để nhập các byte
      như 0x00, 0x02 vốn không gõ/dán được), `\\\\` là 1 dấu '\\' (0x5C).
      Escape sai (vd `\\xZ1`, `\\q`) sẽ báo lỗi, không tự sửa.
    - Không tự thêm hoặc bớt byte.
    """
    if text == "":
        raise ConversionError("ASCII Input: chưa nhập dữ liệu.")

    try:
        "".encode(encoding)  # kiểm tra tên encoding hợp lệ
    except LookupError:
        raise ConversionError(f"Encoding '{encoding}' không được hỗ trợ.")

    out = bytearray()
    i, n = 0, len(text)
    while i < n:
        ch = text[i]

        if allow_escapes and ch == "\\":
            if text[i + 1:i + 2] == "\\":          # \\  -> '\'
                out.append(0x5C)
                i += 2
                continue
            match = _HEX_ESCAPE_RE.match(text, i)   # \xNN -> byte NN
            if match:
                out.append(int(match.group(1), 16))
                i = match.end()
                continue
            snippet = text[i:i + 4]
            raise ConversionError(
                f"ASCII Input: escape không hợp lệ tại vị trí {i + 1} "
                f"('{snippet}'). Chỉ hỗ trợ \\xNN (N là chữ số hex) và \\\\."
            )

        try:
            out += ch.encode(encoding)
        except UnicodeEncodeError:
            raise ConversionError(
                f"ASCII Input: ký tự {_describe_char(ch)} tại vị trí {i + 1} "
                f"không thể chuyển thành byte theo encoding {encoding}."
            )
        i += 1

    return bytes(out)


def ascii_to_hex(text, encoding="cp1252", allow_escapes=False):
    """ASCII (chuỗi ký tự nhận từ Hercules) -> HEX liền nhau, viết hoa."""
    return ascii_to_bytes(text, encoding, allow_escapes).hex().upper()


def hex_string_to_hex(text):
    """
    Chuẩn hóa chuỗi HEX nhập vào thành HEX liền nhau, viết hoa.

    Chấp nhận: "AA 20 02 00 00 CC 00 55", "AA20020000CC0055",
               "0xAA 0x20", "AA,20,02" ...
    Không tự sửa dữ liệu: mỗi nhóm ký tự phải có số chữ số hex chẵn
    (không tự thêm số 0), ký tự lạ sẽ báo lỗi.
    """
    tokens = [t for t in _HEX_SEPARATOR_RE.split(text or "") if t]
    if not tokens:
        raise ConversionError("HEX String Input: chưa nhập dữ liệu.")

    parts = []
    for token in tokens:
        digits = token[2:] if token[:2].lower() == "0x" else token
        if not digits:
            raise ConversionError(
                "HEX String Input: thiếu giá trị sau tiền tố '0x'.")
        if not _HEX_RE.match(digits):
            raise ConversionError(
                f"HEX String Input: '{token}' không phải chuỗi hexadecimal "
                f"hợp lệ (chỉ dùng 0-9, A-F).")
        if len(digits) % 2 != 0:
            raise ConversionError(
                f"HEX String Input: '{token}' có số chữ số hex lẻ "
                f"({len(digits)}). Mỗi byte cần đúng 2 chữ số, ví dụ 0A "
                f"thay vì A.")
        parts.append(digits.upper())
    return "".join(parts)


# =============================================================================
# PHẦN GIAO DIỆN
# =============================================================================

FIELDS = ["HEADER", "COMMAND", "DATA LENGTH", "DATA", "SEQ", "CRC", "FOOTER"]
EDITABLE = {"HEADER", "COMMAND", "DATA LENGTH", "DATA", "SEQ", "FOOTER"}
DEFAULTS = {
    "HEADER": DEFAULT_HEADER,
    "COMMAND": "",
    "DATA LENGTH": DEFAULT_DATA_LENGTH,
    "DATA": "",
    "SEQ": DEFAULT_SEQ,
    "CRC": "",
    "FOOTER": DEFAULT_FOOTER,
}

MODE_ASCII = "ascii"
MODE_HEXSTR = "hexstr"

CONVERT_NOTE = (
    "Lưu ý: gói UART là dữ liệu nhị phân. Các byte như 0x00, 0x02... không "
    "hiển thị được trên Hercules và thường bị mất khi sao chép phần ký tự "
    "nhìn thấy, nên chương trình chỉ chuyển đúng những ký tự có trong ô nhập "
    "(không tự thêm byte). Riêng byte 0x00 không thể dán trực tiếp vào ô "
    "nhập (chuỗi bị cắt tại byte này). Để nhập chính xác, hãy bật tùy chọn "
    "escape và gõ byte ẩn dạng \\x00, \\x02 (ví dụ: ª \\x02\\x00\\x00Ì\\x00U), "
    "hoặc dùng chế độ HEX STRING → HEX."
)


class PacketApp:
    def __init__(self, root):
        self.root = root
        self.root.title("UART Packet Generator")
        self.root.resizable(False, False)

        # --- Biến của phần tạo packet
        self.vars = {name: tk.StringVar() for name in FIELDS}
        self.output_var = tk.StringVar()
        self.status_var = tk.StringVar()
        self.entries = {}

        # --- Biến của phần ASCII TO HEX
        self.mode_var = tk.StringVar(value=MODE_ASCII)
        self.encoding_var = tk.StringVar(value=DEFAULT_ENCODING)
        self.escape_var = tk.BooleanVar(value=False)
        self.input_label_var = tk.StringVar()
        self.hex_out_var = tk.StringVar()
        self.conv_status_var = tk.StringVar()

        container = tk.Frame(self.root, padx=15, pady=15)
        container.pack()
        self._build_ui(tk.Frame(container))
        self.packet_frame.pack()
        self._build_converter(container)

        self.on_clear()
        self.on_mode_change()

    # ------------------------------------------------- UI: tạo packet -------
    def _build_ui(self, frame):
        self.packet_frame = frame

        # Bảng 7 cột: hàng 0 = tiêu đề, hàng 1 = ô giá trị
        for col, name in enumerate(FIELDS):
            tk.Label(
                frame, text=name, width=12, relief="solid", borderwidth=1,
                bg="#d9e2f3", font=("Segoe UI", 10, "bold"), pady=4,
            ).grid(row=0, column=col, sticky="nsew")

            editable = name in EDITABLE
            entry = tk.Entry(
                frame, textvariable=self.vars[name], width=12,
                justify="center", font=("Consolas", 12),
                relief="solid", borderwidth=1,
                state="normal" if editable else "readonly",
                readonlybackground="#f0f0f0",
            )
            entry.grid(row=1, column=col, sticky="nsew", ipady=6)
            self.entries[name] = entry
            if editable:
                entry.bind("<Return>", lambda _e: self.on_generate())

        # Khu vực OUTPUT
        tk.Label(frame, text="OUTPUT:", font=("Segoe UI", 10, "bold"),
                 anchor="w").grid(row=2, column=0, sticky="w", pady=(15, 3))
        out = tk.Entry(
            frame, textvariable=self.output_var, state="readonly",
            readonlybackground="white", font=("Consolas", 14, "bold"),
            relief="solid", borderwidth=1, justify="center",
        )
        out.grid(row=3, column=0, columnspan=7, sticky="nsew", ipady=8)
        self.output_entry = out

        # Dòng thông báo lỗi / trạng thái
        self.status_label = tk.Label(
            frame, textvariable=self.status_var, anchor="w", justify="left",
            wraplength=640, fg="red", font=("Segoe UI", 10),
        )
        self.status_label.grid(row=4, column=0, columnspan=7, sticky="w",
                               pady=(8, 0))

        # Nút
        btns = tk.Frame(frame)
        btns.grid(row=5, column=0, columnspan=7, pady=(12, 0))
        for text, cmd in (("Generate", self.on_generate),
                          ("Copy", self.on_copy),
                          ("Clear", self.on_clear)):
            tk.Button(btns, text=text, width=12, command=cmd).pack(
                side="left", padx=6)

        self.entries["COMMAND"].focus_set()

    # ------------------------------------------------- UI: ASCII TO HEX -----
    def _build_converter(self, parent):
        box = tk.LabelFrame(
            parent, text="ASCII TO HEX", font=("Segoe UI", 10, "bold"),
            padx=10, pady=10, relief="solid", borderwidth=1,
        )
        box.pack(fill="x", pady=(18, 0))

        label_font = ("Segoe UI", 10, "bold")

        # Chọn chế độ
        mode_row = tk.Frame(box)
        mode_row.pack(fill="x")
        tk.Label(mode_row, text="Mode:", font=label_font).pack(side="left")
        for text, value in (("ASCII → HEX", MODE_ASCII),
                            ("HEX STRING → HEX", MODE_HEXSTR)):
            tk.Radiobutton(
                mode_row, text=text, value=value, variable=self.mode_var,
                command=self.on_mode_change,
            ).pack(side="left", padx=(10, 0))

        # Encoding + escape (chỉ dùng ở chế độ ASCII)
        opt_row = tk.Frame(box)
        opt_row.pack(fill="x", pady=(8, 0))
        tk.Label(opt_row, text="Encoding:", font=label_font).pack(side="left")
        self.encoding_combo = ttk.Combobox(
            opt_row, textvariable=self.encoding_var, state="readonly",
            values=list(ENCODINGS.keys()), width=22,
        )
        self.encoding_combo.pack(side="left", padx=(8, 18))
        self.escape_check = tk.Checkbutton(
            opt_row, variable=self.escape_var,
            text="Cho phép escape:  \\xNN = byte NN,  \\\\ = dấu \\",
        )
        self.escape_check.pack(side="left")

        # Ô nhập (Text để giữ nguyên xuống dòng, dấu cách, ký tự điều khiển)
        tk.Label(box, textvariable=self.input_label_var, font=label_font,
                 anchor="w").pack(fill="x", pady=(10, 3))
        self.input_text = tk.Text(
            box, height=4, width=60, wrap="char", font=("Consolas", 12),
            relief="solid", borderwidth=1, undo=False,
        )
        self.input_text.pack(fill="x")
        self.input_text.bind("<Control-Return>", self._on_ctrl_enter)

        # Ô kết quả
        tk.Label(box, text="HEX Output:", font=label_font, anchor="w").pack(
            fill="x", pady=(10, 3))
        self.hex_out_entry = tk.Entry(
            box, textvariable=self.hex_out_var, state="readonly",
            readonlybackground="white", font=("Consolas", 14, "bold"),
            relief="solid", borderwidth=1, justify="center",
        )
        self.hex_out_entry.pack(fill="x", ipady=8)

        # Thông báo
        self.conv_status_label = tk.Label(
            box, textvariable=self.conv_status_var, anchor="w", justify="left",
            wraplength=620, fg="red", font=("Segoe UI", 10),
        )
        self.conv_status_label.pack(fill="x", pady=(8, 0))

        # Nút
        btns = tk.Frame(box)
        btns.pack(pady=(10, 0))
        for text, cmd in (("Convert", self.on_convert),
                          ("Copy", self.on_convert_copy),
                          ("Clear", self.on_convert_clear)):
            tk.Button(btns, text=text, width=12, command=cmd).pack(
                side="left", padx=6)

        # Ghi chú về giới hạn của dữ liệu nhị phân
        tk.Label(
            box, text=CONVERT_NOTE, anchor="w", justify="left",
            wraplength=620, fg="#555555", font=("Segoe UI", 9),
        ).pack(fill="x", pady=(12, 0))

    # ----------------------------------------- Xử lý sự kiện: tạo packet ----
    def _set_status(self, message, error=False):
        self.status_label.config(fg="red" if error else "#1a7f37")
        self.status_var.set(message)

    def on_generate(self):
        """Đọc ô nhập -> tạo packet -> hiển thị CRC và OUTPUT."""
        try:
            pkt = generate_packet(
                self.vars["HEADER"].get(),
                self.vars["COMMAND"].get(),
                self.vars["DATA LENGTH"].get(),
                self.vars["DATA"].get(),
                self.vars["SEQ"].get(),
                self.vars["FOOTER"].get(),
            )
        except PacketError as exc:
            self.vars["CRC"].set("")
            self.output_var.set("")
            self._set_status(f"Lỗi: {exc}", error=True)
            return
        except Exception as exc:  # phòng ngừa lỗi ngoài dự kiến, không để crash
            self.vars["CRC"].set("")
            self.output_var.set("")
            self._set_status(f"Lỗi không xác định: {exc}", error=True)
            return

        self.vars["CRC"].set(f"0x{pkt.crc:02X}")
        self.output_var.set(pkt.hex_string)
        self._set_status("Tạo packet thành công.")

    def on_copy(self):
        """Sao chép chuỗi OUTPUT vào clipboard."""
        text = self.output_var.get()
        if not text:
            self._set_status("Chưa có packet để sao chép. Hãy bấm Generate trước.",
                             error=True)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()  # giữ nội dung clipboard sau khi đóng ứng dụng
        self._set_status("Đã sao chép packet vào clipboard.")

    def on_clear(self):
        """Đưa các trường về mặc định, xóa CRC và output."""
        for name in FIELDS:
            self.vars[name].set(DEFAULTS[name])
        self.output_var.set("")
        self._set_status("")
        self.entries["COMMAND"].focus_set()

    # ---------------------------------------- Xử lý sự kiện: ASCII TO HEX ---
    def _set_conv_status(self, message, error=False):
        self.conv_status_label.config(fg="red" if error else "#1a7f37")
        self.conv_status_var.set(message)

    def on_mode_change(self):
        """Đổi nhãn ô nhập và bật/tắt tùy chọn chỉ dùng cho chế độ ASCII."""
        if self.mode_var.get() == MODE_ASCII:
            self.input_label_var.set("ASCII Input:")
            self.encoding_combo.config(state="readonly")
            self.escape_check.config(state="normal")
        else:
            self.input_label_var.set("HEX String Input:  (vd: AA 01 02 23 01 01 9E 55)")
            self.encoding_combo.config(state="disabled")
            self.escape_check.config(state="disabled")
        self._set_conv_status("")

    def _on_ctrl_enter(self, _event):
        self.on_convert()
        return "break"  # không chèn thêm ký tự xuống dòng vào ô nhập

    def on_convert(self):
        """Chuyển dữ liệu ở ô nhập thành HEX theo chế độ đang chọn."""
        # "end-1c": bỏ ký tự xuống dòng mà Text tự thêm; KHÔNG strip dữ liệu
        text = self.input_text.get("1.0", "end-1c")
        try:
            if self.mode_var.get() == MODE_ASCII:
                codec = ENCODINGS.get(self.encoding_var.get(), "cp1252")
                result = ascii_to_hex(text, codec, self.escape_var.get())
            else:
                result = hex_string_to_hex(text)
        except ConversionError as exc:
            self.hex_out_var.set("")
            self._set_conv_status(f"Lỗi: {exc}", error=True)
            return
        except Exception as exc:  # không để chương trình crash
            self.hex_out_var.set("")
            self._set_conv_status(f"Lỗi không xác định: {exc}", error=True)
            return

        self.hex_out_var.set(result)
        self._set_conv_status(f"Đã chuyển đổi: {len(result) // 2} byte.")

    def on_convert_copy(self):
        """Sao chép kết quả HEX vào clipboard."""
        text = self.hex_out_var.get()
        if not text:
            self._set_conv_status(
                "Chưa có kết quả để sao chép. Hãy bấm Convert trước.", error=True)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        self._set_conv_status("Đã sao chép kết quả HEX vào clipboard.")

    def on_convert_clear(self):
        """Xóa ô nhập, kết quả và thông báo (giữ nguyên mode/encoding đã chọn)."""
        self.input_text.delete("1.0", "end")
        self.hex_out_var.set("")
        self._set_conv_status("")
        self.input_text.focus_set()


def main():
    root = tk.Tk()
    PacketApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()