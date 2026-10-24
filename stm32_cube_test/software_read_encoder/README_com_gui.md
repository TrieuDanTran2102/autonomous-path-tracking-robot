# STM32 Rear Wheel Encoder Monitor (`com_gui.py`)

Ứng dụng desktop đọc log UART từ STM32, vẽ **tốc độ thời gian thực** của 2 encoder bánh sau
**RL (REAR_LEFT)** và **RR (REAR_RIGHT)**, và hiển thị mô phỏng chuyển động robot 4 bánh.
FL/FR không có encoder; chuyển động của chúng chỉ là ước lượng từ duty và lệnh đã được firmware xác nhận.
Duty mặc định khi khởi động: FL 96%, FR 100%, RL 96%, RR 100%.

## 1. Cài đặt

Yêu cầu Python 3.10 trở lên.

```bash
pip install -r requirements.txt
```

Linux: nếu Qt báo lỗi `xcb` khi khởi động, cài thêm `sudo apt install libxcb-cursor0`.

## 2. Chạy

```bash
python3 com_gui.py                      # đọc UART thật (mặc định COM13, 921600, 8N1)
python3 com_gui.py --demo               # stop → forward → turn left → turn right → rotate left → rotate right → reverse → stop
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
- Log `command accepted: ...`, `duty updated: fl=96%` và `duties: FL=96%, FR=100%, RL=96%, RR=100%`
  đồng bộ mô hình xe và các ô duty. Dòng bị cắt hoặc ký tự rác được bỏ qua.

## 5. Ý nghĩa các chỉ số

| Chỉ số | Công thức |
|---|---|
| Tốc độ (counts/s) | `period * 1000 / (timestamp_hiện_tại - timestamp_trước)` |
| Tốc độ dự phòng | `period * 10` (tương đương chu kỳ 100 ms), dùng cho mẫu đầu tiên, khi timestamp trùng nhau hoặc khoảng cách quá lớn (> 10 s) |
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
- **ROBOT MOTION**: mô hình vẫn cập nhật live khi đồ thị Pause. Kéo thanh chia ngang để đổi kích thước mô hình và đồ thị. Mỗi bánh có tên, chiều quay, duty đặt và duty hiệu dụng; RL/RR có counts/s đo được, FL/FR gắn nhãn `ESTIMATED`.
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

## 9. Đồng bộ mô phỏng chuyển động

- Bấm lệnh chỉ tạo trạng thái `COMMAND PENDING`. Mô hình đổi chế độ sau khi firmware gửi `INFO: command accepted: ...`. Sau 1 giây không có ACK, panel báo `NO ACK` và giữ chế độ đã xác nhận trước đó.
- Khi mất COM, panel báo `DISCONNECTED` và dừng mô phỏng. Firmware reset (timestamp giảm) đưa mô hình về `UNKNOWN / WAITING`, chờ lệnh mới.
- RL/RR dùng tốc độ đo `counts/s` nếu mẫu encoder mới trong 1 giây. Quá hạn sẽ báo `STALE / NO SENSOR DATA` và hiệu ứng quay trở về ước lượng theo lệnh. FL/FR luôn là ước lượng. Nét bánh đứt biểu thị ước lượng; RL/RR có dữ liệu mới dùng nét liền.
- `turn left/right` áp hệ số 80% cho cặp bánh trong, `rotate left/right` cho hai phía quay ngược nhau. Giá trị hiển thị dạng có dấu trong `Commanded wheel state`: dương là tiến, âm là lùi.
- Có thể gõ `limit 30` để giới hạn PWM thử nghiệm ở 30%, `limit` để đọc và `limit 100` để trả về trần 100%. Firmware kẹp PWM thực tế ngay khi giảm trần. Panel hiển thị duty đích sau trần giới hạn; trong lúc ramp, PWM thực tế còn đang thay đổi và không được đo trực tiếp trên GUI.
- `ramp stop` giảm duty dần về 0 rồi coast; `coast` thả trôi ngay; `brake` phanh điện ngay; `stop` tắt driver ngay bằng `nSLEEP`. Panel nhận ACK và log `ramp stop complete; coast` để cập nhật chế độ.
- Độ nhanh của nan hoa là hiệu ứng minh họa, không phải RPM hay km/h. Chưa biết số count mỗi vòng bánh nên ứng dụng không suy ra các đơn vị đó. CSV và đồ thị vẫn giữ giá trị encoder thô.
- `--demo` tự chạy mỗi chế độ khoảng 3 giây theo thứ tự ở mục 2; không cần bo mạch.

Kiểm tra parser: `python -m unittest test_motion_model.py` trong thư mục `software_read_encoder`.
