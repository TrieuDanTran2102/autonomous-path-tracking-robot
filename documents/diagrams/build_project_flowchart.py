"""Build the A3 landscape project flowchart for the Raspberry Pi 4 architecture.

Run from the repository root: python documents/diagrams/build_project_flowchart.py
Requires PyMuPDF and a Unicode sans-serif font (Segoe UI on Windows).
"""

from __future__ import annotations

import math
from pathlib import Path

import pymupdf


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output/pdf/autonomous_project_raspberry_pi4_flowchart.pdf"
FONT_CHOICES = [
    (Path("C:/Windows/Fonts/segoeui.ttf"), Path("C:/Windows/Fonts/segoeuib.ttf")),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
     Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
]
FONT_REG, FONT_BOLD = next(
    ((regular, bold) for regular, bold in FONT_CHOICES if regular.exists() and bold.exists()),
    (None, None),
)
if FONT_REG is None:
    raise RuntimeError("A Unicode sans-serif font is required")
REG = pymupdf.Font(fontfile=str(FONT_REG))
BOLD = pymupdf.Font(fontfile=str(FONT_BOLD))
W, H = 1190.55, 841.89


def rgb(value: str) -> tuple[float, float, float]:
    return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5))


NAVY = rgb("#17182c")
INK = rgb("#18243a")
MUTED = rgb("#536578")
BLUE = rgb("#1962bc")
TEAL = rgb("#087c78")
PURPLE = rgb("#7026a1")
GREEN = rgb("#218b55")
RED = rgb("#c62828")
AMBER = rgb("#a76a00")
PALE = rgb("#e9f3f8")
YELLOW = rgb("#fff9dc")
LIGHT = rgb("#f5f8fb")
LINE = rgb("#9badbb")
WHITE = (1, 1, 1)


def wrap(value: str, width: float, size: float, bold: bool = False) -> list[str]:
    font = BOLD if bold else REG
    result: list[str] = []
    for paragraph in value.split("\n"):
        if not paragraph:
            result.append("")
            continue
        current = ""
        for word in paragraph.split():
            candidate = f"{current} {word}" if current else word
            if font.text_length(candidate, fontsize=size) <= width:
                current = candidate
            else:
                if current:
                    result.append(current)
                current = word
        if current:
            result.append(current)
    return result


def text(page, x, y, w, h, value, *, size=12, color=INK, bold=False,
         align="left", valign="top", pad=0, leading=1.23):
    lines = wrap(value, max(10, w - 2 * pad), size, bold)
    height = len(lines) * size * leading
    if height > h - 2 * pad + 1.5:
        raise ValueError(f"Text overflow on page {len(doc)}: {value[:90]}")
    top = y + pad if valign == "top" else y + (h - height) / 2
    font = BOLD if bold else REG
    for index, line in enumerate(lines):
        line_w = font.text_length(line, fontsize=size)
        left = x + pad
        if align == "center":
            left = x + (w - line_w) / 2
        elif align == "right":
            left = x + w - pad - line_w
        page.insert_text((left, top + size + index * size * leading), line,
                         fontname="FB" if bold else "FR", fontsize=size, color=color)


def rect(page, x, y, w, h, *, fill=WHITE, stroke=LINE, width=1, dashes=None):
    page.draw_rect(pymupdf.Rect(x, y, x + w, y + h), color=stroke, fill=fill,
                   width=width, dashes=dashes)


def box(page, x, y, w, h, label, *, fill=BLUE, color=WHITE, size=12,
        stroke=None, bold=False, dashed=False):
    rect(page, x, y, w, h, fill=fill, stroke=stroke or fill, width=1.4,
         dashes="[4 3] 0" if dashed else None)
    text(page, x + 7, y + 3, w - 14, h - 6, label, size=size, color=color,
         bold=bold, align="center", valign="middle")


def diamond(page, cx, cy, w, h, label, *, color=INK, size=12):
    points = [(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2),
              (cx - w / 2, cy)]
    shape = page.new_shape()
    shape.draw_polyline(points + [points[0]])
    shape.finish(color=color, fill=WHITE, width=1.3)
    shape.commit()
    text(page, cx - w * .32, cy - h * .28, w * .64, h * .56,
         label, size=size, bold=True, align="center", valign="middle")


def arrow(page, x1, y1, x2, y2, *, color=INK, width=1.4, label=None,
          lx=None, ly=None):
    page.draw_line((x1, y1), (x2, y2), color=color, width=width)
    angle = math.atan2(y2 - y1, x2 - x1)
    a = 7
    points = [(x2, y2),
              (x2 - a * math.cos(angle - .48), y2 - a * math.sin(angle - .48)),
              (x2 - a * math.cos(angle + .48), y2 - a * math.sin(angle + .48))]
    shape = page.new_shape()
    shape.draw_polyline(points + [points[0]])
    shape.finish(color=color, fill=color)
    shape.commit()
    if label:
        text(page, lx if lx is not None else (x1 + x2) / 2 + 5,
             ly if ly is not None else (y1 + y2) / 2 - 12,
             240, 20, label, size=10, bold=True, color=color)


def elbow(page, points, *, color=INK, label=None, lx=None, ly=None):
    for a, b in zip(points[:-2], points[1:-1]):
        page.draw_line(a, b, color=color, width=1.4)
    arrow(page, *points[-2], *points[-1], color=color, label=label, lx=lx, ly=ly)


def note(page, x, y, w, h, title, body, *, body_size=11.5):
    rect(page, x, y, w, h, fill=YELLOW, stroke=AMBER, width=1,
         dashes="[4 3] 0")
    text(page, x + 11, y + 9, w - 22, 22, title, size=12,
         bold=True, color=INK)
    text(page, x + 11, y + 35, w - 22, h - 43, body,
         size=body_size, color=INK)


def section(page, x, y, title):
    text(page, x, y, 1000, 23, title, size=13, bold=True, color=TEAL)


def table(page, x, y, widths, rows, *, row_h=50, font_size=10.8):
    total = sum(widths)
    for index, row in enumerate(rows):
        yy = y + index * row_h
        fill = NAVY if index == 0 else (WHITE if index % 2 else LIGHT)
        rect(page, x, yy, total, row_h, fill=fill, stroke=LINE, width=.6)
        xx = x
        for j, value in enumerate(row):
            if j:
                page.draw_line((xx, yy), (xx, yy + row_h), color=LINE, width=.6)
            text(page, xx + 8, yy + 4, widths[j] - 16, row_h - 8, value,
                 size=font_size, color=WHITE if index == 0 else INK,
                 bold=index == 0, valign="middle")
            xx += widths[j]


doc = pymupdf.open()
TOTAL = 12


def base(title: str, subtitle: str, number: int):
    page = doc.new_page(width=W, height=H)
    page.insert_font(fontname="FR", fontfile=str(FONT_REG))
    page.insert_font(fontname="FB", fontfile=str(FONT_BOLD))
    rect(page, 0, 0, W, 59, fill=NAVY, stroke=NAVY)
    text(page, 28, 7, 1100, 29, title, size=19, bold=True, color=WHITE)
    text(page, 28, 34, 1115, 18, subtitle, size=10.8, color=rgb("#c9d8eb"))
    rect(page, 0, 808, W, 34, fill=PALE, stroke=PALE)
    text(page, 27, 817, 820, 18,
         "AUTONOMOUS PATH TRACKING ROBOT | PC - PI 4 - STM32 | 07-11-2026",
         size=9, color=MUTED)
    text(page, 905, 817, 260, 18, f"Sơ đồ đồ án | {number}/{TOTAL}",
         size=9, color=MUTED, align="right")
    return page


# S1: Project purpose and I/O.
p = base("S1: Mục đích, phạm vi và hợp đồng đầu vào / đầu ra",
         "Kiến trúc đích theo RaspberryPi_FlowChart; màu xanh là mã đang có, tím là phần dự kiến", 1)
section(p, 47, 84, "DÒNG GIÁ TRỊ CỦA ĐỒ ÁN")
box(p, 55, 127, 200, 73, "Người vận hành\nVẽ/nạp đường trên PC", fill=BLUE)
box(p, 295, 127, 200, 73, "Camera trên cao\nFrame có ArUco", fill=BLUE)
box(p, 535, 127, 200, 73, "Pi 4\nĐịnh vị + cầu nối", fill=PURPLE)
box(p, 315, 310, 415, 88,
    "STM32: safety + lookahead + tốc độ bánh\nEncoder/ToF -> PWM/DIR -> 4 motor", fill=GREEN, size=13)
elbow(p, [(255, 164), (270, 164), (270, 223), (535, 223), (535, 200)],
      color=TEAL, label="Wi-Fi dự kiến", lx=318, ly=203)
arrow(p, 495, 164, 535, 164)
arrow(p, 635, 200, 635, 310, color=PURPLE, label="UART", lx=646, ly=247)
box(p, 56, 481, 330, 76, "INPUT\nWaypoint/Start/Stop, frame camera,\nencoder, ToF, E-stop, cấu hình", fill=BLUE, size=12)
box(p, 416, 481, 330, 76, "OUTPUT\nPose (x,y,heading,time,status),\nPWM motor, telemetry/fault, CSV", fill=TEAL, size=12)
arrow(p, 386, 519, 416, 519)
table(p, 54, 602, [120, 275, 335], [
    ("Khối", "Input chính", "Output / quyền quyết định"),
    ("PC", "Người dùng, waypoint CSV; sau này pose/telemetry từ Pi", "GUI, log, tuyến và lệnh cấp cao; không phát PWM"),
    ("Pi 4", "USB camera, Wi-Fi PC, UART STM32", "Pose/model tùy chọn, chuyển tiếp; không quyết định PWM"),
    ("STM32", "Pose/waypoint/lệnh, encoder, ToF, E-stop", "PWM/DIR, fault, dừng khẩn và timeout độc lập"),
], row_h=45, font_size=10.3)
note(p, 792, 96, 353, 150, "ĐÍCH CỦA HỆ THỐNG",
     "Xe bốn bánh tự đi theo waypoint sau Start, tự hiệu chỉnh theo pose và encoder, dừng khi đến đích hoặc gặp lỗi/vật cản. Không dùng ROS 2, SLAM hay LiDAR ở phạm vi cơ sở.")
note(p, 792, 263, 353, 154, "TRẠNG THÁI THỰC TẾ",
     "PC đã có GUI/camera local/ArUco/CSV. STM32 test có motor, encoder, P tốc độ và parser CRC16. Pi có codec UART thử nghiệm; camera->Pi, Wi-Fi, lệnh motor và Pure Pursuit chưa nối end-to-end.")
note(p, 792, 434, 353, 147, "MÔ HÌNH NHẬN DẠNG",
     "PDF Pi có flow xử lý ảnh và model nhưng repo chưa có weights/dataset. Nhánh model là tùy chọn, không thay ToF hoặc quyền dừng an toàn STM32.")
note(p, 792, 598, 353, 162, "MỤC TIÊU ĐỊNH LƯỢNG",
     "P0 pose >=10 valid Hz và >=95% frame hợp lệ; nghiệm thu còn có bám quỹ đạo, dừng khi mất link, vật cản và nhiều lần chạy. Các mục cần log/video trên phần cứng đích.")


# S2: Folder audit.
p = base("S2: Đọc toàn bộ cấu trúc repository",
         "Vai trò thư mục và mức hoàn thiện; mã HAL/FreeRTOS sinh tự động không được coi là chức năng đồ án", 2)
section(p, 45, 84, "CÁC KHỐI NGUỒN VÀ TÀI LIỆU")
table(p, 45, 117, [255, 425, 430], [
    ("Thư mục / tài liệu", "Nội dung tìm thấy", "Cách dùng sau khi đổi sang Pi"),
    ("pc_software/", "Qt GUI; camera local ArUco, homography, pose/CSV, waypoint, test", "Giữ để thử thuật toán; cần client Pi/preview/telemetry"),
    ("RaspberryPi/, raspberry_pi_software/", "Setup + codec UART 8 byte/CRC16; README kiến trúc đích", "Bổ sung capture, pose, API PC và dispatch lệnh"),
    ("stm32_cube_test/", "HAL/FreeRTOS, motor, encoder, P tốc độ, console; UART3 parser thử", "Nối UART command, safety, Pure Pursuit, ToF"),
    ("stm32_firmware/", "API skeleton cho motor, PID, ToF, Pure Pursuit, safety", "Không nhầm skeleton với firmware đã chạy"),
    ("esp32_firmware/, esp32_test/", "ESP-IDF gateway và UART thử nghiệm cũ", "Lưu lịch sử; không port nguyên mã ESP-IDF sang Pi"),
    ("hardware/, config/", "BOM, nguồn, pin CSV; YAML camera/robot/control/network/safety", "Pi thay ESP trong BOM, nguồn và mạng; nhiều số còn TBD"),
    ("documents/, output/pdf/", "Kiến trúc, WBS, test plan, protocol; PDF M0 và Pi", "Tài liệu đích Pi và sơ đồ mới là tham chiếu hiện hành"),
    ("test_data/, scripts/", "Fixture/log và công cụ kiểm YAML/telemetry", "Ghi bằng chứng chạy thật; phân tích Hz/sai số"),
    ("Mili/, .vscode/, M0 .docx", "Ghi chú IDE/Obsidian và đặc tả M0 gốc", "Giữ làm môi trường làm việc và baseline lịch sử"),
], row_h=64, font_size=10.3)
text(p, 46, 774, 1097, 25,
    "Có file hoặc sơ đồ không đồng nghĩa đã chạy. UART Pi–STM32 đã có codec mẫu; toàn hệ thống vẫn cần tích hợp và thử trên phần cứng.",
     size=10.5, color=MUTED)


# S3: Hardware topology.
p = base("S3: Kết nối phần cứng PC - Pi 4 - STM32",
         "Camera USB thuộc Pi; UART nối chéo TX/RX; STM32 là tầng chấp hành và an toàn", 3)
section(p, 46, 85, "SƠ ĐỒ TÍN HIỆU ĐÍCH")
box(p, 63, 134, 194, 83, "CAMERA USB\nCố định trên cao\nArUco trên xe", fill=GREEN, size=12)
box(p, 63, 305, 194, 83, "PC / LAPTOP\nWaypoint + GUI\nLog và giám sát", fill=BLUE, size=12)
box(p, 343, 214, 284, 154,
    "RASPBERRY PI 4\nUSB capture + pose ArUco\nModel tùy chọn / bridge\nWi-Fi với PC, UART3 với STM32", fill=PURPLE, size=13)
box(p, 728, 214, 242, 154,
    "STM32F407\nPB11 = USART3 RX\nPB10 = USART3 TX\nMotor + encoder + safety", fill=TEAL, size=13)
arrow(p, 257, 175, 343, 254, color=GREEN, label="USB", lx=265, ly=194)
arrow(p, 257, 347, 343, 320, color=BLUE, label="Wi-Fi", lx=265, ly=320)
arrow(p, 627, 260, 728, 260, color=RED, label="Pi GPIO14 TX -> PB11 RX", lx=616, ly=235)
arrow(p, 728, 322, 627, 322, color=RED, label="PB10 TX -> Pi GPIO15 RX", lx=614, ly=337)
box(p, 1010, 243, 133, 95, "Driver x2\n4 motor\nPWM/DIR", fill=GREEN, size=11.5)
arrow(p, 970, 289, 1010, 289)
box(p, 728, 451, 242, 81, "Encoder RL/RR, ToF x3,\nE-stop -> STM32", fill=BLUE)
arrow(p, 849, 451, 849, 368)
box(p, 333, 461, 303, 69, "Nguồn Pi/camera và STM32\nGND chung; logic UART 3,3 V", fill=AMBER)
section(p, 48, 579, "KIỂM TRA TRƯỚC KHI ĐI DÂY")
table(p, 48, 613, [265, 360, 476], [
    ("Nhánh", "Giá trị trong tài liệu / mã", "Xác minh bắt buộc"),
    ("Pi -> STM32", "GPIO14 TX pin vật lý 8 -> PB11 RX", "Bật UART Pi, tắt serial console trên cổng chọn"),
    ("STM32 -> Pi", "PB10 TX -> GPIO15 RX pin vật lý 10", "USART3 115200 8N1; loopback trước khi nối tải"),
    ("Nguồn", "5 V Pi/camera; motor rail tách tải", "Đo dòng đỉnh/buck/cáp; E-stop cắt mô-men độc lập"),
], row_h=45, font_size=10.5)


# S4: Startup and deployment.
p = base("S4: Bring-up, boot và điều kiện cho phép chạy",
         "Flowchart triển khai đích; dừng an toàn là điều kiện trước khi gửi lệnh motor", 4)
box(p, 83, 99, 458, 59, "Bật nguồn; E-stop sẵn sàng; kiểm tra 5 V Pi/STM32", fill=NAVY)
arrow(p, 312, 158, 312, 181)
box(p, 83, 181, 458, 62, "STM32 boot: PWM=0, driver disable; UART3 + watchdog", fill=BLUE)
arrow(p, 312, 243, 312, 266)
box(p, 83, 266, 458, 68, "Pi boot: USB camera, Wi-Fi, UART, config/model (nếu có)", fill=PURPLE)
arrow(p, 312, 334, 312, 356)
diamond(p, 312, 397, 350, 83, "Nguồn ảnh, liên lạc và cấu hình hợp lệ?", size=11.5)
box(p, 563, 363, 220, 72, "SAFE_IDLE / FAULT\nPWM=0; ghi lỗi, không ARM", fill=RED)
arrow(p, 487, 397, 563, 397, color=RED, label="KHÔNG", lx=493, ly=374)
box(p, 83, 470, 458, 64, "PC chuẩn bị waypoint; kiểm tra pose/quality/heartbeat", fill=TEAL)
arrow(p, 312, 438, 312, 470, label="CÓ", lx=323, ly=445)
diamond(p, 312, 589, 350, 82, "Người vận hành ARM và START hợp lệ?", size=11.5)
arrow(p, 312, 534, 312, 548)
box(p, 83, 671, 458, 64, "RUNNING: STM32 điều khiển; mọi tick kiểm safety", fill=GREEN)
arrow(p, 312, 630, 312, 671, label="CÓ", lx=323, ly=642)
note(p, 831, 95, 314, 137, "MÃ HIỆN TẠI",
     "STM32 test boot có PWM=0, motor console và P tốc độ. Pi boot/app chưa có. GUI PC khóa ARM/START/STOP, nên flow ARM/RUNNING là mục tiêu.")
note(p, 831, 248, 314, 139, "THỨ TỰ AN TOÀN",
     "Trước khi đặt bánh xuống sàn: đo nguồn/đấu dây, xác minh E-stop, timeout và parser UART, thử lệnh khi nâng bánh. Không dùng test demo thay nghiệm thu phần cứng.")
note(p, 831, 403, 314, 137, "UART HIỆN CÓ",
     "STM32 USART3 parser nhận frame thử nhưng handler lệnh chưa nối. USART1 là console riêng. Chưa có heartbeat Pi-STM32 end-to-end.")
note(p, 831, 557, 314, 166, "TRẠNG THÁI ĐÍCH",
     "BOOT -> SAFE_IDLE -> ARMED -> RUNNING -> GOAL_REACHED. STOPPED và FAULT/E-STOP có thể xảy ra ở mọi nhánh chạy; sau FAULT phải xử lý nguyên nhân và ARM lại.")


# S5: Pose processing on Pi.
p = base("S5: Camera, ArUco và pose trên Raspberry Pi 4",
         "Flow đích cần port từ PC; mỗi frame cho pose hợp lệ hoặc trạng thái không hợp lệ", 5)
box(p, 81, 95, 448, 56, "USB capture trên Pi -> frame BGR + timestamp nhận ảnh", fill=NAVY)
arrow(p, 305, 151, 305, 174)
diamond(p, 305, 216, 352, 82, "Có marker đúng ID / dictionary?", size=11.5)
box(p, 573, 183, 222, 70, "MISSING -> LOST\nkhi quá 300 ms", fill=RED)
arrow(p, 481, 216, 573, 216, color=RED, label="KHÔNG", lx=489, ly=192)
box(p, 81, 286, 448, 72, "Tâm = trung bình 4 góc; hướng trước = cạnh trên\nQuality 0..1 từ hình học marker", fill=BLUE)
arrow(p, 305, 257, 305, 286, label="CÓ", lx=316, ly=261)
diamond(p, 305, 402, 352, 80, "Có homography hợp lệ?", size=11.7)
arrow(p, 305, 358, 305, 362)
box(p, 573, 365, 222, 70, "UNCALIBRATED\nKhông có tọa độ mét", fill=AMBER)
arrow(p, 481, 402, 573, 402, color=AMBER, label="KHÔNG", lx=489, ly=378)
box(p, 81, 473, 448, 75,
    "Pixel -> sân (m); heading = atan2(front - center)\nQuay offset forward/left -> tâm xe", fill=TEAL)
arrow(p, 305, 442, 305, 473, label="CÓ", lx=316, ly=448)
diamond(p, 305, 594, 367, 81, "Hữu hạn, không nhảy vị trí / góc?", size=11.5)
arrow(p, 305, 548, 305, 554)
box(p, 573, 558, 222, 73, "INVALID_GEOMETRY\nhoặc OUTLIER_REJECTED", fill=RED)
arrow(p, 488, 594, 573, 594, color=RED, label="KHÔNG", lx=492, ly=570)
box(p, 81, 665, 448, 68,
    "EMA tọa độ + góc qua ±180° -> VALID\n(x_m, y_m, heading_rad, timestamp_ms)", fill=GREEN)
arrow(p, 305, 635, 305, 665, label="CÓ", lx=316, ly=644)
note(p, 831, 94, 314, 143, "ĐÃ CÓ TRÊN PC",
     "CameraWorker thread, ArUco, homography, offset, lọc EMA, outlier, POSE_LOST và CSV đã được test trên PC. Port sang Pi vẫn phải thử lại với USB và CPU thật.")
note(p, 831, 254, 314, 148, "THÔNG SỐ MẪU",
     "camera.yaml đề nghị 1920 x 1080, FPS 30; marker ID 0, DICT_4X4_50. Offset hiện 0 m - cần đo. Homography là ma trận theo 4 góc sân.")
note(p, 831, 419, 314, 140, "TRẠNG THÁI",
     "VALID, MARKER_MISSING, POSE_LOST, UNCALIBRATED, INVALID_GEOMETRY, OUTLIER_REJECTED. Pose invalid phải có status, không tái sử dụng pose cũ để chạy xe.")
note(p, 831, 576, 314, 159, "MỐC ĐÁNH GIÁ",
     "P0 yêu cầu >=10 valid Hz và >=95% frame hợp lệ. Phải đo lại từ log khi camera gắn Pi, thêm đo frame capture bị ghi đè và độ trễ pose tới STM32.")


# S6: Optional model.
p = base("S6: Nhánh xử lý ảnh và model trên Pi 4 - tùy chọn",
         "Sơ đồ RaspberryPi_FlowChart minh họa 64 x 64 RGB; repo chưa có weights, dataset hay runtime", 6)
box(p, 84, 98, 468, 58, "Camera Pi -> crop ROI nếu cần -> resize -> RGB", fill=BLUE)
arrow(p, 318, 156, 318, 180)
box(p, 84, 180, 468, 72, "Normalize [0,1], float32, thêm batch dimension\nVí dụ tensor 1 x 64 x 64 x 3 trong PDF", fill=TEAL)
arrow(p, 318, 252, 318, 277)
diamond(p, 318, 319, 360, 84, "Có model/weights đã kiểm thử?", size=11.5)
box(p, 588, 283, 199, 73, "Bỏ nhánh model\nArUco + ToF vẫn hoạt động", fill=AMBER)
arrow(p, 498, 319, 588, 319, color=AMBER, label="CHƯA", lx=503, ly=295)
box(p, 84, 389, 468, 72, "TFLite / ONNX Runtime / OpenCV DNN (chọn sau)\nInference -> phân lớp / detection", fill=PURPLE)
arrow(p, 318, 361, 318, 389, label="CÓ", lx=328, ly=365)
box(p, 84, 500, 468, 79,
    "Post-process: chọn xác suất cao nhất hoặc lọc box\nTạo nhãn + confidence + sự kiện/giới hạn cấp cao", fill=BLUE)
arrow(p, 318, 461, 318, 500)
diamond(p, 318, 633, 375, 82, "Kết quả hợp lệ và an toàn?", size=11.5)
arrow(p, 318, 579, 318, 592)
box(p, 84, 705, 468, 57, "Gửi sự kiện tới policy; STM32 vẫn có quyền STOP", fill=GREEN)
arrow(p, 318, 674, 318, 705, label="CÓ", lx=329, ly=683)
box(p, 588, 597, 199, 72, "Bỏ kết quả model\nGhi lỗi, giữ safety", fill=RED)
arrow(p, 506, 633, 588, 633, color=RED, label="KHÔNG", lx=513, ly=608)
note(p, 831, 96, 314, 138, "PHẠM VI PDF NGUỒN",
     "Ví dụ output là classification 'Speed Limit 60' hoặc detection boxes. Đó là flow mô tả, không có model cụ thể trong repository.")
note(p, 831, 251, 314, 151, "ĐIỀU KIỆN ĐỂ TRIỂN KHAI",
     "Phải định nghĩa bài toán, nhãn, tập huấn luyện/kiểm thử, confidence threshold, độ trễ và cách đưa kết quả vào policy. Không được tự suy ra lệnh PWM từ nhãn.")
note(p, 831, 419, 314, 145, "KHÔNG THAY TOF",
     "ToF trái/giữa/phải trên STM32 là nhánh an toàn vật cản gần. Model ảnh có thể hỗ trợ thông tin cấp cao nhưng mất model/ảnh không được vô hiệu hóa STOP.")
note(p, 831, 581, 314, 159, "CHƯA PASS",
     "Model trong sơ đồ Pi không được tính là chức năng đã pass. Mốc hiện tại chỉ có camera ArUco trên PC và kế hoạch port sang Pi; mọi chỉ số model phải đo sau khi có dữ liệu và weights.")


# S7: PC GUI, waypoint and monitoring.
p = base("S7: Phần mềm PC - giao diện, waypoint và log",
         "Mã hiện tại chạy camera local; sau này PC cần nhận preview/pose/telemetry từ Pi", 7)
section(p, 45, 84, "BẢN ĐỒ GIAO DIỆN HIỆN CÓ")
rect(p, 45, 119, 340, 338, fill=LIGHT, stroke=LINE)
rect(p, 402, 119, 490, 338, fill=LIGHT, stroke=LINE)
rect(p, 909, 119, 236, 338, fill=LIGHT, stroke=LINE)
box(p, 45, 119, 340, 42, "TRÁI: SETUP", fill=BLUE, bold=True)
box(p, 402, 119, 490, 42, "GIỮA: CAMERA / POSE", fill=TEAL, bold=True)
box(p, 909, 119, 236, 42, "PHẢI: MOTOR", fill=PURPLE, bold=True)
box(p, 62, 178, 306, 72, "Open camera | Close | Start demo\nHide marker | Inject jump", fill=WHITE, color=INK, stroke=LINE)
box(p, 62, 268, 306, 82, "Width/Height | 4 góc sân\nGrid Check X/Y | Export errors CSV", fill=WHITE, color=INK, stroke=LINE)
box(p, 62, 368, 306, 72, "Waypoint speed | Load/Save CSV\nDelete | Clear", fill=WHITE, color=INK, stroke=LINE)
box(p, 420, 178, 454, 145,
    "Ảnh local camera / demo\nViền ArUco + hướng, dấu tâm xe\nWaypoint và điểm đo hiệu chuẩn", fill=PALE, color=INK, stroke=LINE, size=13)
box(p, 420, 341, 454, 99,
    "POSE | POSE STREAM 5 giây\nLAST POSE EVENT | POSE LOG / RUN SUMMARY", fill=WHITE, color=INK, stroke=LINE, size=12)
box(p, 925, 178, 204, 118, "4 bánh FL/FR/RL/RR\nNo telemetry", fill=PALE, color=INK, stroke=LINE)
box(p, 925, 314, 204, 126,
    "ARM / START / STOP\nĐang khóa\nMotor link unavailable", fill=WHITE, color=INK, stroke=LINE)
section(p, 45, 485, "FLOWCHART WAYPOINT VÀ ĐẦU RA")
box(p, 50, 527, 239, 80, "Click ảnh đã hiệu chuẩn\nPixel -> (X,Y) mét\n+ target speed", fill=BLUE, size=11.4)
box(p, 320, 527, 239, 80, "Danh sách waypoint\nindex liên tục từ 0\nDelete/Clear", fill=TEAL, size=11.4)
box(p, 590, 527, 239, 80, "Save/Load CSV\nindex,x_m,y_m,\ntarget_speed_mps", fill=GREEN, size=11.4)
box(p, 860, 527, 279, 80, "GỬI SANG PI / STM32\nCHƯA TRIỂN KHAI\nCần API, ACK và safety", fill=PURPLE, size=11.4)
arrow(p, 289, 567, 320, 567)
arrow(p, 559, 567, 590, 567)
arrow(p, 829, 567, 860, 567, color=PURPLE)
note(p, 45, 635, 534, 145, "KIỂM TRA TUYẾN",
     "Lưu/nạp cần ít nhất 2 điểm, index 0..n-1, tọa độ hữu hạn và target_speed_mps > 0. PC chưa nội suy đường hay kiểm toàn bộ biên sân như kế hoạch WBS.")
note(p, 601, 635, 538, 145, "LOG POSE TRÊN PC",
     "Mỗi frame đã xử lý ghi CSV kể cả MISSING/LOST/OUTLIER. RUN SUMMARY đọc lại file khi Close; valid Hz và tỷ lệ chỉ tính frame có has_frame=1. Đây là số PC local, chưa phải số Pi đích.")


# S8: Network and UART protocol.
p = base("S8: Giao tiếp PC - Pi 4 - STM32",
        "Cần chốt API PC–Pi và kiểm thử UART 8 byte trên phần cứng trước khi cho phép ARM/START", 8)
section(p, 47, 84, "ĐƯỜNG ĐI THÔNG ĐIỆP ĐÍCH")
box(p, 52, 129, 258, 105, "PC\nWaypoint / ARM / START / STOP\nNhận pose / telemetry / fault", fill=BLUE)
box(p, 459, 129, 258, 105, "PI 4\nKiểm API, sequence, timeout\nĐóng gói / giải gói UART", fill=PURPLE)
box(p, 866, 129, 258, 105, "STM32\nKiểm gói và safety\nChỉ nó cấp PWM", fill=TEAL)
arrow(p, 310, 168, 459, 168, color=BLUE, label="Wi-Fi / HTTP đề xuất", lx=326, ly=143)
arrow(p, 459, 203, 310, 203, color=BLUE, label="telemetry", lx=348, ly=213)
arrow(p, 717, 168, 866, 168, color=RED, label="UART3 115200 8N1", lx=730, ly=143)
arrow(p, 866, 203, 717, 203, color=RED, label="status/fault", lx=747, ly=213)
section(p, 47, 277, "PROTOTYPE UART HIỆN CÓ VÀ TÀI LIỆU CŨ")
table(p, 47, 313, [246, 406, 442], [
    ("Nguồn", "Frame/checksum", "Tình trạng"),
    ("Tài liệu cũ", "SOF A5, sequence, length, CRC16/MODBUS", "Đề xuất lịch sử, khác prototype Pi/STM32"),
    ("PDF Raspberry Pi", "AA ... 55, ID_CMD, Data_len, Data, Checksum", "Sơ đồ ví dụ, checksum chưa chốt byte-level"),
    ("Mã Pi + STM32", "8 byte AA | cmd | 02 | uint16 LE | CRC16 LE | 55", "Codec/parser có; STM32 chưa dispatch lệnh motor"),
], row_h=58, font_size=10.6)
box(p, 75, 581, 452, 98,
    "CHỐT CONTRACT CHUNG\nHeader/version/length/endian, type + payload,\nCRC/checksum, sequence, ACK và timeout", fill=PURPLE, size=12)
box(p, 625, 581, 452, 98,
    "TEST TRƯỚC TÍCH HỢP\nTest vector Pi/STM32, loopback, sai byte/CRC,\nmất gói, mất link, bánh nâng khỏi sàn", fill=GREEN, size=12)
arrow(p, 527, 630, 625, 630)
note(p, 75, 706, 1002, 83, "CẦN NHỚ",
     "Pi và STM32 có codec/parser UART CRC16 thử nghiệm; `pc_software` vẫn chỉ có TCP client stub. `network.yaml` còn null host/port/device/frame. Nút lệnh khóa; chưa truyền pose/waypoint hoặc điều khiển motor qua Pi.", body_size=11.3)


# S9: STM32 motion control.
p = base("S9: Vòng motor/encoder STM32 và lớp tự hành dự kiến",
         "Phân biệt motor bench test đang có với Pure Pursuit/ToF còn là kế hoạch", 9)
section(p, 46, 85, "VÒNG ĐANG CÓ TRONG STM32_CUBE_TEST")
box(p, 75, 126, 460, 59, "taskMotor -> app_step() lặp bằng FreeRTOS", fill=NAVY)
arrow(p, 305, 185, 305, 208)
box(p, 75, 208, 460, 69, "motor_control_update(): timeout lệnh 250 ms,\nramp duty và giới hạn PWM", fill=BLUE)
arrow(p, 305, 277, 305, 299)
box(p, 75, 299, 460, 74, "TIM2 RL / TIM4 RR encoder -> RPM thô\nEMA tốc độ mỗi >=10 ms", fill=TEAL)
arrow(p, 305, 373, 305, 395)
diamond(p, 305, 436, 350, 82, "P speed đang bật và đến chu kỳ?", size=11.4)
box(p, 75, 507, 460, 69,
    "P trái/phải: e = RPM đặt - RPM đo\nPWM lệnh = clamp(Kp*e, -1, +1)", fill=GREEN)
arrow(p, 305, 477, 305, 507, label="CÓ", lx=316, ly=485)
box(p, 75, 611, 460, 69, "Console UART1 -> 4 motor qua driver\nTelemetry encoder khoảng 100 ms", fill=BLUE)
arrow(p, 305, 576, 305, 611)
box(p, 566, 410, 218, 81, "P mặc định TẮT\nPWM=0 khi boot\nSTOP/timeout an toàn", fill=RED, size=11)
arrow(p, 480, 436, 566, 451, color=RED, label="KHÔNG", lx=490, ly=412)
note(p, 832, 94, 314, 140, "CHƯA PHẢI PID ĐẦY ĐỦ",
     "`stm32_cube_test` hiện dùng P tốc độ hai phía với encoder bánh sau, không phải PID độc lập bốn bánh. Cần đo trên xe thật.")
note(p, 832, 252, 314, 152, "TẦNG TỰ HÀNH CHƯA NỐI",
     "`stm32_firmware` còn là skeleton; Pure Pursuit, waypoint manager, ToF và state machine tự hành chưa thành luồng lệnh end-to-end với Pi.")
note(p, 832, 422, 314, 143, "LUỒNG ĐÍCH",
     "Pose + waypoint -> chọn lookahead -> curvature -> v trái/phải -> PID/tốc độ -> PWM. Encoder và ToF cập nhật; safety có quyền ghi đè bằng STOP.")
note(p, 832, 583, 314, 154, "UART3 KHÔNG PHẢI CONSOLE",
     "USART3 PB10/PB11 115200 8N1 là nhánh frame thử. USART1 là console/debug 921600. UART3 đã kiểm frame nhưng chưa dispatch lệnh motor.")
text(p, 74, 709, 724, 67,
     "Sơ đồ chi tiết motor đang chạy xem stm32_cube_test/output/pdf/stm32_speed_control_flowchart.pdf; các con số ở đây thuộc mã thử, chưa chứng minh nghiệm thu trên xe.",
     size=11.3, color=MUTED)


# S10: Safety and obstacles.
p = base("S10: Safety, ToF và điều kiện dừng",
         "Mọi nhánh lỗi phải ưu tiên đưa PWM về 0; phần ToF/autonomous hiện là thiết kế", 10)
box(p, 77, 101, 463, 61, "STM32 nhận tick điều khiển / frame Pi / encoder / ToF", fill=NAVY)
arrow(p, 308, 162, 308, 185)
diamond(p, 308, 227, 354, 83, "E-stop, fault, CRC sai, timeout?", size=11.4)
box(p, 570, 193, 220, 69, "STOP + FAULT\nPWM=0 / driver disable", fill=RED)
arrow(p, 485, 227, 570, 227, color=RED, label="CÓ", lx=497, ly=203)
box(p, 77, 299, 463, 70,
    "Kiểm freshness pose (<=300 ms) và heartbeat (<=1000 ms)\nGiới hạn vận tốc/PWM theo config đề xuất", fill=BLUE, size=11.4)
arrow(p, 308, 268, 308, 299, label="KHÔNG", lx=319, ly=275)
diamond(p, 308, 414, 354, 82, "Vật cản dưới ngưỡng dừng 300 mm?", size=11.3)
arrow(p, 308, 369, 308, 373)
box(p, 570, 380, 220, 69, "STOP + báo obstacle\nKhông tự né khi chưa an toàn", fill=RED)
arrow(p, 485, 414, 570, 414, color=RED, label="CÓ", lx=497, ly=390)
box(p, 77, 485, 463, 73,
    "Cho phép lệnh chạy có giới hạn; encoder đóng vòng\nWarning 500 mm, clear 600 mm / hold 500 ms", fill=GREEN, size=11.4)
arrow(p, 308, 455, 308, 485, label="KHÔNG", lx=319, ly=461)
diamond(p, 308, 611, 354, 82, "Đến đích hoặc người dùng STOP?", size=11.3)
arrow(p, 308, 558, 308, 570)
box(p, 77, 684, 463, 68, "GOAL_REACHED / STOPPED -> PWM=0; ghi log", fill=TEAL)
arrow(p, 308, 652, 308, 684, label="CÓ", lx=319, ly=660)
note(p, 831, 94, 314, 143, "SỐ TRONG CẤU HÌNH",
     "pose_timeout_ms=300; communication_timeout_ms=1000; ToF warning=500, stop=300, clear=600 mm. Đây là ngưỡng đề xuất, chưa xác nhận bằng thử xe.")
note(p, 831, 254, 314, 149, "ĐÃ CÓ / CHƯA CÓ",
     "Motor console có STOP và timeout lệnh 250 ms. `stm32_firmware` safety_manager/ToF/Pure Pursuit là skeleton; không kết luận đường dừng pose/link/ToF đã tích hợp.")
note(p, 831, 420, 314, 139, "THỨ TỰ ƯU TIÊN",
     "E-stop/FAULT/STOP cao hơn waypoint và lệnh chạy. Sau FAULT phải tìm nguyên nhân, xóa lỗi và ARM lại; mất Pi không thể làm motor tiếp tục vô hạn.")
note(p, 831, 576, 314, 164, "TRÁNH VẬT CẢN GIAI ĐOẠN B",
     "Sau khi dừng an toàn đạt, mới chọn hướng trống trái/phải, tạo đoạn tránh cục bộ và quay lại đường. Nếu không có lối an toàn hoặc pose/link yếu: dừng chờ người dùng.")


# S11: Validation and metrics.
p = base("S11: Kiểm thử và bằng chứng định lượng",
         "Nghiệm thu dựa trên camera gắn Pi và xe thật; demo PC chỉ kiểm pipeline", 11)
section(p, 48, 84, "THỨ TỰ KIỂM CHỨNG")
box(p, 66, 130, 275, 81, "1. UNIT / MOCK\nGeometry, CRC, waypoint, filter, motor HAL giả", fill=BLUE, size=11.5)
box(p, 453, 130, 275, 81, "2. BENCH\nNguồn, UART loopback, camera Pi, encoder, ToF", fill=TEAL, size=11.5)
box(p, 840, 130, 275, 81, "3. INTEGRATION\nBánh nâng, mất link, E-stop, telemetry", fill=PURPLE, size=11.5)
arrow(p, 341, 170, 453, 170)
arrow(p, 728, 170, 840, 170)
box(p, 284, 274, 623, 72,
    "4. SÂN THỬ TỐC ĐỘ THẤP -> 5. NGHIỆM THU LẶP LẠI\nLưu video, metadata phiên bản/config, pose CSV, telemetry, events", fill=GREEN, size=12.5)
elbow(p, [(977, 211), (977, 245), (595, 245), (595, 274)])
section(p, 48, 383, "NGƯỠNG ĐỀ XUẤT VÀ BẰNG CHỨNG")
table(p, 48, 418, [117, 466, 512], [
    ("ID", "Tiêu chí", "Bằng chứng / giới hạn"),
    ("AC-01", "Đường thử >=3 vật cản: >=9/10 lượt không va chạm", "Video và log 10 lần; baseline đề xuất, cần GVHD chốt"),
    ("AC-02/03", "Sai số cuối <=0,15 m; RMS bám đường <=0,15 m", "Pose mục tiêu/thực, telemetry, script analyze_run.py"),
    ("AC-04/05", "Mất heartbeat dừng <=1,0 s; không vượt stop 0,30 m", "Fault + PWM + ToF log, video; thử mất Pi/Wi-Fi"),
    ("AC-06", "P0 pose >=10 valid Hz, >=95% frame hợp lệ; stretch 20 Hz", "CSV camera Pi, timestamp/status; đo frame capture bị bỏ"),
    ("AC-07/08", "10 lượt có báo cáo; 100% ca lỗi định nghĩa PWM=0", "Run metadata, CSV, video, test record"),
], row_h=47, font_size=10.2)
rect(p, 48, 758, 1095, 39, fill=YELLOW, stroke=AMBER, dashes="[4 3] 0")
text(p, 60, 764, 1068, 27,
     "CHƯA PASS: chưa có log camera Pi hoặc xe thật; demo PC/unit test không thay bằng chứng nghiệm thu.",
     size=11.2, color=INK, bold=True, valign="middle")


# S12: Migration sequence and remaining gaps.
p = base("S12: Lộ trình chuyển ESP sang Pi và việc còn thiếu",
         "Mốc công việc cụ thể để biến sơ đồ đích thành hệ thống chạy được", 12)
section(p, 47, 84, "LỘ TRÌNH CÓ ĐIỀU KIỆN QUA MỐC")
box(p, 49, 128, 490, 67, "M1 - Nguồn và dây Pi 4\nBOM, buck, USB camera, UART 3,3 V/GND/E-stop", fill=BLUE)
arrow(p, 294, 195, 294, 217)
box(p, 49, 217, 490, 68, "M2 - Pose trên Pi\nPort ArUco/homography/filter; log Hz, quality, LOST", fill=TEAL)
arrow(p, 294, 285, 294, 307)
box(p, 49, 307, 490, 69, "M3 - Contract PC-Pi-UART\nChốt API, format gói, ACK, heartbeat, test vector", fill=PURPLE)
arrow(p, 294, 376, 294, 398)
box(p, 49, 398, 490, 72, "M4 - STM32 tự hành\nParser dispatch, waypoint, Pure Pursuit, ToF, fail-safe", fill=GREEN)
arrow(p, 294, 470, 294, 492)
box(p, 49, 492, 490, 70, "M5 - PC giám sát qua Pi\nPreview/pose/telemetry, ARM/START/STOP có khóa an toàn", fill=BLUE)
arrow(p, 294, 562, 294, 584)
box(p, 49, 584, 490, 70, "M6 - Bench -> sân thật -> nghiệm thu\nVideo, CSV, sai số, vật cản, 10 lượt chạy", fill=NAVY)
section(p, 592, 84, "CÁC KHOẢNG TRỐNG PHẢI ĐÓNG")
note(p, 592, 127, 552, 124, "1. PHẦN MỀM PI",
     "Đã có setup và module UART 8 byte/CRC16; main.py còn trống. Chưa có capture service, ArUco port, model runtime, HTTP API, log hoặc deployment trên Pi.", body_size=11.4)
note(p, 592, 269, 552, 128, "2. GIAO THỨC",
     "Mã Pi/STM32 cùng dùng prototype AA...55/CRC16; tài liệu A5 là phương án cũ. Prototype chưa chứa pose/waypoint, sequence, heartbeat hoặc command dispatch motor.", body_size=11.4)
note(p, 592, 415, 552, 130, "3. AN TOÀN / ĐIỀU KHIỂN",
     "STM32 test mới có motor/encoder/P; Pure Pursuit, ToF, safety pose/link và UART command path chưa hoạt động end-to-end. GUI PC đang khóa lệnh.", body_size=11.4)
note(p, 592, 563, 552, 141, "4. BẰNG CHỨNG THẬT",
     "Cần đo nguồn Pi/camera, valid Hz/ratio, sai số sân, độ trễ Wi-Fi/UART, quãng dừng và độ lặp lại. Tham số null/TBD phải được đo/chốt trước chạy.", body_size=11.4)
text(p, 49, 688, 490, 91,
     "Nguồn tham chiếu: RaspberryPi_FlowChart.pdf (kiến trúc Pi); pc_software_architecture_flowchart.pdf (mã PC local trước chuyển đổi); stm32_speed_control_flowchart.pdf (motor test). Đặc tả M0 .docx và ESP-IDF giữ làm lịch sử.",
     size=10.7, color=MUTED)


OUTPUT.parent.mkdir(parents=True, exist_ok=True)
doc.set_metadata({
    "title": "Sơ đồ tổng thể đồ án - PC, Raspberry Pi 4 và STM32",
    "subject": "Kiến trúc đích, trạng thái triển khai, flowchart và tiêu chí nghiệm thu",
    "author": "Autonomous Path Tracking Robot",
})
doc.save(OUTPUT, garbage=4, deflate=True)
print(OUTPUT)

