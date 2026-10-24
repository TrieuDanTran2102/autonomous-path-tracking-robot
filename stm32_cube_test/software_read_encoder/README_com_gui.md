# STM32 Rear Wheel Encoder Monitor (`com_gui.py`)

Ứng dụng desktop đọc log UART từ STM32 và vẽ **tốc độ thời gian thực** của 2 encoder bánh sau:
**RL (REAR_LEFT)** và **RR (REAR_RIGHT)**. Giao diện dark theme kiểu Saleae Logic. Không cần sửa firmware.

## 1. Cài đặt

Yêu cầu Python 3.10 trở lên.

```bash
pip install -r requirements.txt
```

Linux: nếu Qt báo lỗi `xcb` khi khởi động, cài thêm `sudo apt install libxcb-cursor0`.

## 2. Chạy

```bash
python3 com_gui.py                      # đọc UART thật (mặc định COM13, 921600, 8N1)
python3 com_gui.py --demo               # dữ liệu mô phỏng, không cần board
python3 com_gui.py --port /dev/ttyUSB0 --baud 921600
```

Tham số: `--demo`, `--port`, `--baud` (đều tùy chọn).

## 3. Chọn COM port

1. Cắm board STM32 (hoặc USB-UART) vào máy.
2. Bấm **Refresh** để quét lại danh sách cổng. Rê chuột lên tên cổng để xem mô tả thiết bị.
3. Chọn cổng trong ô **Port** (cũng có thể gõ tay, ví dụ `COM13`) và chọn **Baudrate** (mặc định 921600).
4. Bấm **Connect**. Muốn dừng thì bấm **Disconnect**.

Cấu hình cố định: 8 data bits, parity None, 1 stop bit, không flow control.

| Hệ điều hành | Tên cổng thường gặp |
|---|---|
| Windows | `COM13` |
| Linux | `/dev/ttyUSB0`, `/dev/ttyACM0` (cần thêm user vào nhóm `dialout`: `sudo usermod -aG dialout $USER`, rồi đăng nhập lại) |
| macOS | `/dev/tty.usbserial-*`, `/dev/tty.usbmodem*` |

Lỗi thường gặp: *Permission denied* hoặc *Access is denied* nghĩa là cổng đang được chương trình khác dùng (Putty, STM32CubeIDE...). Đóng chương trình đó rồi kết nối lại.

## 4. Log được phân tích

```text
[      8781] INFO: encoder rear: RL total=95, period=18; RR total=1517, period=894
```

- Số trong `[...]` là timestamp firmware (ms), dùng làm trục thời gian.
- `total`: tổng số count tích lũy. `period`: số count phát sinh trong chu kỳ log (có dấu, âm là quay ngược).
- Mọi dòng khác (ví dụ `command accepted: ...`), dòng bị cắt hoặc ký tự rác đều bị bỏ qua, chương trình không crash.

## 5. Ý nghĩa các chỉ số

| Chỉ số | Công thức |
|---|---|
| Tốc độ (counts/s) | `period * 1000 / (timestamp_hiện_tại - timestamp_trước)` |
| Tốc độ dự phòng | `period * 2` (tương đương chu kỳ 500 ms), dùng cho mẫu đầu tiên, khi timestamp trùng nhau hoặc khoảng cách quá lớn (> 10 s) |
| Difference | `RL_speed - RR_speed` (counts/s) |
| Speed mismatch % | `abs(RL - RR) / max(abs(RL), abs(RR), 1) * 100` |

Trạng thái mismatch: **OK** (xanh) nếu ≤ 5%, **WARN** (vàng) nếu > 5% và ≤ 10%, **HIGH** (đỏ) nếu > 10%.

Nếu firmware reset (timestamp nhỏ hơn mẫu trước), trục thời gian vẫn liên tục và không bị nhảy ngược.

Chỉ báo trạng thái ở góc trên bên phải:

- Xanh lá: **Connected / LIVE**, đang nhận dữ liệu encoder.
- Vàng: **Waiting for encoder data** (đã mở cổng nhưng chưa có dòng encoder trong 3 s gần nhất) hoặc đang kết nối.
- Đỏ: **Disconnected**.

Bên cạnh có số mẫu đã nhận (**Samples**) và timestamp firmware gần nhất.

## 6. Đồ thị và điều khiển

- **Time window**: 5, 10, 20, 30 hoặc 60 giây gần nhất (mặc định 20 s).
- **Autoscale Y**: tự co giãn trục Y. Khi tắt, có thể kéo chuột để dịch chỉnh trục Y.
- Checkbox **RL** và **RR** ở khung bên trái bật hoặc tắt từng đường.
- **Crosshair**: rê chuột lên đồ thị để xem timestamp, tốc độ RL, RR và chênh lệch tại mẫu gần nhất.
- **Pause / Resume**: khi Pause, UART vẫn được đọc và dữ liệu vẫn được lưu (CSV vẫn đầy đủ), chỉ có **đồ thị bị đóng băng** tại thời điểm bấm. Các ô số liệu bên trái vẫn cập nhật. Bấm Resume để quay lại dữ liệu trực tiếp.
- **Clear**: xóa dữ liệu đồ thị và đặt lại thống kê.
- **Raw UART log**: bật hoặc tắt khung console dưới cùng (200 dòng gần nhất, tự cuộn).

Bộ nhớ được giới hạn: chỉ giữ tối đa **10 phút** dữ liệu gần nhất.

## 7. Export CSV

Bấm **Export CSV**, chọn nơi lưu. File chứa toàn bộ dữ liệu đang giữ trong bộ nhớ (tối đa 10 phút gần nhất) với các cột:

```text
timestamp_ms, time_s, rl_total, rl_period, rl_speed_counts_s,
rr_total, rr_period, rr_speed_counts_s, difference_counts_s, mismatch_percent
```

## 8. Xử lý sự cố

- Rút cáp USB khi đang chạy: ứng dụng chuyển sang **Disconnected**, hiện thông báo ở thanh trạng thái và console. Cắm lại, bấm Refresh rồi Connect.
- Cổng không tồn tại hoặc không có quyền: hiện hộp thoại báo lỗi, ứng dụng vẫn chạy bình thường.
- Không thấy dữ liệu dù LIVE xanh ở console: kiểm tra baudrate và xem dòng log có đúng định dạng ở mục 4 không.
