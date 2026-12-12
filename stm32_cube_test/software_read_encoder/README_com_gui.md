# STM32 Rear Wheel Encoder Monitor (`com_gui.py`)

Ứng dụng desktop đọc log UART qua USB-to-UART (ví dụ CH340) từ STM32, vẽ **tốc độ thời gian thực** của 2 encoder bánh sau
**RL (REAR_LEFT)** và **RR (REAR_RIGHT)**, và hiển thị mô phỏng chuyển động robot 4 bánh.
FL/FR không có encoder; chuyển động của chúng chỉ là ước lượng từ duty và lệnh đã được firmware xác nhận.
Duty vòng hở mặc định khi khởi động: FL, FR, RL, RR đều 84%, khớp firmware. FL/FR không có encoder để xác nhận RPM riêng. Vòng PI dùng 84% tại khoảng 83 RPM làm một điểm feedforward đo được khi chạy tiến; các tốc độ khác chưa hiệu chuẩn.

## 1. Cài đặt

Yêu cầu Python 3.10 trở lên.

```bash
pip install -r requirements.txt
```

Linux: nếu Qt báo lỗi `xcb` khi khởi động, cài thêm `sudo apt install libxcb-cursor0`.

## 2. Chạy

```bash
python3 com_gui.py                      # tự chọn CH340 nếu có, sau đó dùng COM13
python3 com_gui.py --demo               # stop → forward → turn left → turn right → rotate left → rotate right → reverse → stop
python3 com_gui.py --port COM13 --baud 921600  # chọn cổng và tốc độ thủ công
```

Tham số: `--demo`, `--port`, `--baud` (đều tùy chọn).

### Khởi động demo vòng vuông trên STM32

Sau khi build và nạp firmware có lệnh `route square`, đóng GUI để nhả COM13. Đặt BOOT0 = 0,
reset bo, rồi chạy trong `stm32_cube_test/`:

```powershell
python software_read_encoder/square_route_uart.py --port COM13 --turn-ms 1000
python software_read_encoder/square_route_uart.py --port COM13 --status
python software_read_encoder/square_route_uart.py --port COM13 --stop
```

Script gửi lệnh UART ở **921600, 8N1** và đóng cổng sau khi STM32 xác nhận. STM32 tự lặp
bốn cạnh, mỗi cạnh đi thẳng 10 giây; dừng 0,5 giây, quay phải tại chỗ theo `--turn-ms`,
rồi dừng 0,5 giây trước cạnh tiếp. Sau cạnh thứ tư có thêm cú quay phải để bắt đầu vòng mới.
Route chạy tiếp khi đóng script/GUI, cho tới khi tắt nguồn, gửi `--stop`/`stop`, hoặc có lỗi
motor. Có thể mở lại GUI sau khi script kết thúc; các lệnh đọc trạng thái không hủy route.
Để rút CH340 mà route tiếp tục, STM32 và driver phải còn nguồn riêng và GND chung với nhau.
Firmware mới kéo lên nội chân PA10/RX để tránh nhận byte lạ khi dây TX của CH340 bị rút;
`route status` sau khi dừng hiển thị `last=` để giúp xác định lý do. Thử với bánh nhấc khỏi
sàn trước khi chạy trên sàn.

Script kiểm tra `route status` trước khi gửi lệnh chạy. Nếu báo **No bytes received**, COM đã
mở nhưng không nhận log từ STM32: kiểm tra BOOT0 = 0, reset, firmware đang chạy, baud
921600/8N1, GND chung và dây **PA9/TX → RX của CH340**. Nếu có log nhưng hiện
`unknown command: route square ...`, cần nạp lại firmware mới. Không coi việc gửi `route stop`
là đã dừng an toàn khi không có xác nhận; nếu xe đang chuyển động và mất UART hai chiều,
hãy ngắt nguồn motor bằng công tắc tại chỗ.

Nếu nhận được log encoder nhưng `route status` lúc trả lời lúc không, chạy phép thử chỉ đọc:

```powershell
python software_read_encoder/square_route_uart.py --port COM13 --probe
```

Script hỏi `route status` ba lần và gửi `help`, rồi in số phản hồi. Trong dòng `auto route:`
của `help` phải có `route square <turn_ms>`; nếu thiếu, bo vẫn chạy firmware cũ. Nếu thiếu
phản hồi dù log encoder vẫn tới, kiểm tra chiều **TX của CH340 → PA10/RX của STM32** và
GND chung trước khi thử cho xe chạy tự động.

`--turn-ms 1000` là **giá trị thử, chưa xác nhận 90°**. Route không đo vị trí/góc của xe,
nên không thể bảo đảm đi đúng hình vuông hoặc trở về chính xác điểm đầu. Thử trình tự với
bánh nhấc khỏi sàn và kiểm tra `--stop` trước; khi đặt xe xuống sàn, hiệu chuẩn thời gian
quay trong không gian đủ rộng và luôn giám sát xe.

## 3. Chọn COM port

1. Đặt BOOT0 = 0, nhấn RST và nối CH340 3,3 V TTL với UART1: TX của CH340 tới PA10/RX, RX của CH340 tới PA9/TX, GND chung. Không nối chân VCC của CH340 nếu bo đã có nguồn riêng.
2. Bấm **Refresh** để quét lại danh sách cổng. Rê chuột lên tên cổng để xem mô tả thiết bị.
3. Chọn cổng trong ô **Port**. Danh sách này chỉ chứa các cổng đang được hệ điều hành nhận;
   không nhập tên COM thủ công. **Baudrate** phải khớp firmware: mặc định **921600, 8N1**, không flow control.
4. Bấm **Connect**. Muốn dừng thì bấm **Disconnect**.

Cấu hình UART của firmware: 921600 baud, 8 data bits, parity None, 1 stop bit, không flow control.
Khi khởi động, GUI ưu tiên CH340 nếu có, sau đó dùng COM13, cuối cùng chọn
cổng đầu tiên. Khi người dùng đã chọn một cổng, Refresh giữ nguyên cổng đó nếu nó vẫn tồn tại.

Ô **Command** có hai chế độ:

- **Text** (mặc định): nhập lệnh bình thường như `start`, GUI tự thêm `CRLF`.
- **HEX**: nhập các byte dạng `73 74 61 72 74 0D 0A`, `73746172740D0A` hoặc
  `0x73 0x74 ...`. GUI gửi đúng byte đã nhập và không tự thêm ký tự kết thúc. Vì console
  STM32 chờ xuống dòng, thêm `0D 0A` ở cuối khi gửi một lệnh bằng HEX.

| Hệ điều hành | Tên cổng thường gặp |
|---|---|
| Windows | `COMx` do hệ điều hành cấp |
| Linux | `/dev/ttyUSB*` (cần quyền truy cập cổng) |
| macOS | `/dev/tty.usbserial*` |

Lỗi thường gặp: *Permission denied* hoặc *Access is denied* nghĩa là cổng đang được chương trình khác dùng (Putty, STM32CubeIDE...). Đóng chương trình đó rồi kết nối lại.

## 4. Log được phân tích

```text
[      8781] INFO: encoder rear: RL total=95, period=18, rpm_x100=504, rpm_ema_x100=420, rad_s_x1000=528, rad_s_ema_x1000=440, speed_mm_s=17, speed_ema_mm_s=14; RR total=1517, period=894, ...
```

- Số trong `[...]` là timestamp firmware (ms), dùng làm trục thời gian.
- `total`: tổng số count tích lũy. `period`: số count phát sinh trong chu kỳ log (có dấu, âm là quay ngược).
- `rpm_x100`/`rpm_ema_x100`: raw/EMA RPM nhân 100.
- `rad_s_x1000`/`rad_s_ema_x1000`: raw/EMA rad/s nhân 1000.
- `speed_mm_s`/`speed_ema_mm_s`: raw/EMA tốc độ vành bánh theo mm/s; GUI chia 1000 để hiển thị m/s.
- Firmware phát hai channel mỗi 100 ms ngay cả khi chưa gửi command hoặc đang `stop`. Quay RL/RR
  bằng tay sẽ cập nhật card counts/s, `total` và đồ thị mà không cần chạy motor.
- Firmware hiện gửi cùng định dạng hai channel khi chạy `start`, `start left`, `start right`
  hoặc một group. GUI vẫn đọc được log firmware cũ dạng `encoder left/right: total=..., delta=...`;
  với dạng cũ, mẫu đầu tiên dùng làm mốc và tốc độ bắt đầu cập nhật từ mẫu kế tiếp.
- Log `command accepted: ...`, `duty updated: fl=84%` và `duties: FL=84%, FR=84%, RL=84%, RR=84%`
  đồng bộ mô hình xe và các ô duty. Dòng bị cắt hoặc ký tự rác được bỏ qua.

## 5. Ý nghĩa các chỉ số

| Chỉ số | Công thức |
|---|---|
| Tốc độ (counts/s) | `period * 1000 / (timestamp_hiện_tại - timestamp_trước)` |
| RPM | `counts/s * 60 / 2142` |
| rad/s | `RPM * 2 * pi / 60` |
| Tốc độ bánh (m/s) | `RPM * pi * 0.065 / 60` |
| EMA firmware | `filtered = filtered + 0.20 * (raw - filtered)` |
| Tốc độ dự phòng | `period * 10` (tương đương chu kỳ 100 ms), dùng cho mẫu đầu tiên, khi timestamp trùng nhau hoặc khoảng cách quá lớn (> 10 s) |
| Difference | `RL_speed - RR_speed` (counts/s) |
| Speed mismatch % | `abs(RL - RR) / max(abs(RL), abs(RR), 1) * 100` |

Firmware hiện dùng `2142 count/vòng` và đường kính ngoài bánh `65 mm`. GUI ưu tiên raw/EMA RPM, rad/s và m/s có trong log UART mới; nếu mở log cũ, GUI tự suy ra và mô phỏng EMA bằng `alpha=0.20`. Tốc độ m/s là tốc độ tiếp tuyến của bánh, có thể khác tốc độ thật của thân xe khi bánh trượt hoặc lốp biến dạng dưới tải.

Trạng thái mismatch: **OK** (xanh) nếu ≤ 5%, **WARN** (vàng) nếu > 5% và ≤ 10%, **HIGH** (đỏ) nếu > 10%.

Nếu firmware reset (timestamp nhỏ hơn mẫu trước), trục thời gian vẫn liên tục và không bị nhảy ngược.

Chỉ báo trạng thái ở góc trên bên phải:

- Xanh lá: **Connected / LIVE**, đang nhận dữ liệu encoder.
- Vàng: **Waiting for encoder data** (đã mở cổng nhưng chưa có dòng encoder trong 3 s gần nhất) hoặc đang kết nối.
- Đỏ: **Disconnected**.

Bên cạnh có số mẫu đã nhận (**Samples**) và timestamp firmware gần nhất.

## 6. Đồ thị và điều khiển

- **▲ Thu gọn / ▼ Mở rộng**: ẩn hoặc hiện toàn bộ vùng chọn Port/Baudrate, Command,
  lệnh nhanh, duty, chu kỳ PI và tham số PI. Hàng tiêu đề, số mẫu và trạng thái kết nối vẫn
  luôn hiển thị; các giá trị đang nhập không bị mất khi thu gọn.
- Toàn bộ dashboard cuộn dọc bằng thanh cuộn ở mép phải hoặc con lăn chuột. Các card
  CHANNELS, đồ thị và ROBOT MOTION giữ đủ chiều cao để chữ không chồng lên nhau; kéo thanh
  chia ngang để phân bổ độ rộng các cột. Màn hình hẹp sẽ xuất hiện thêm thanh cuộn ngang.
- **Time window**: 5, 10, 20, 30 hoặc 60 giây gần nhất (mặc định 20 s).
- **Autoscale Y**: tự co giãn trục Y. Khi tắt, có thể kéo chuột để dịch chỉnh trục Y.
- Checkbox **RL** và **RR** ở khung bên trái bật hoặc tắt từng đường.
- **Crosshair**: rê chuột lên đồ thị để xem timestamp, tốc độ RL, RR và chênh lệch tại mẫu gần nhất.
- **Pause / Resume**: khi Pause, UART vẫn được đọc và dữ liệu vẫn được lưu (CSV vẫn đầy đủ), chỉ có **đồ thị bị đóng băng** tại thời điểm bấm. Các ô số liệu bên trái vẫn cập nhật. Bấm Resume để quay lại dữ liệu trực tiếp.
- **CHANNELS**: mỗi card RL/RR hiển thị counts/s và ba cặp `raw / EMA`: RPM, rad/s, m/s; ngoài ra còn có period và total.
- **ROBOT MOTION**: mô hình vẫn cập nhật live khi đồ thị Pause và dùng giá trị EMA để số hiển thị ổn định. Kéo thanh chia ngang để đổi kích thước mô hình và đồ thị. FL/FR vẫn gắn nhãn `ESTIMATED`.
- **Clear** (hoặc gõ `clear` trong ô Command): bắt đầu một phiên đo mới bằng cách xóa dữ liệu
  đồ thị, các dòng đang chờ xuất CSV, thống kê và Raw UART log. Lệnh này chỉ tác động trong
  GUI, không gửi xuống STM32 và không xóa file CSV đã lưu trên ổ đĩa.
- **PI period**: chọn và gửi chu kỳ cố định của bộ lập lịch điều khiển tốc độ qua lệnh UART
  `pi period <ms>`; phạm vi 10--100 ms, mặc định/khuyến nghị là **10 ms**. Khi vừa kết nối,
  GUI tự gửi `pi period` để đồng bộ giá trị hiện có từ firmware. Chu kỳ quyết định nhịp tính PI
  cho hai phía; nó chỉ tác động đến PWM sau khi **Enable PI**.
- **PI speed**: đặt target RPM, Kp và Ki riêng cho bên trái/phải. **Set PI** chỉ gửi cấu hình,
  chưa chạy xe. **Enable PI** gửi cấu hình rồi bật vòng tốc độ; **Disable PI** gửi `p off`,
  tắt driver ngay. **Read PI** đọc trạng thái `p` và `pi gain`. Kp trong phạm vi 0--0.0500
  PWM/RPM, mặc định 0.0080 chưa hiệu chuẩn; Ki trong phạm vi 0--0.01000 PWM/(RPM·s), mặc định
  0 nên ban đầu chỉ có feedforward và P. Khi PI bật, telemetry cập nhật PWM yêu cầu theo từng
  bên và các cột `*_target_pct` trong CSV phản ánh ngõ ra sau khi xét `limit`. I được giới hạn
  ở ±20% PWM và ngừng tăng theo hướng bão hòa khi đạt trần PWM.
- **Raw UART log**: bật hoặc tắt khung console dưới cùng; khung giữ **1000 dòng gần nhất**
  và tự cuộn xuống dữ liệu mới.
- Màu log: **INFO** xanh dương, **WARN** vàng, **ERROR/FAULT** đỏ, lệnh gửi **TX** xanh
  lá và thông báo nội bộ **GUI** tím. Các nhãn bánh giữ cùng màu với dashboard: FL tím,
  FR xanh lá, RL cyan và RR cam; timestamp/tên trường được làm dịu, giá trị được làm sáng.
  Đây chỉ là màu hiển thị, không thay đổi chuỗi UART, parser hoặc dữ liệu CSV.
- **⏸ Tạm dừng log / ▶ Tiếp tục log**: đóng băng hoặc tiếp tục phần chữ đang hiển thị.
  Trong lúc tạm dừng, UART vẫn được đọc, encoder/CSV vẫn cập nhật và bộ đệm vẫn giữ 1000
  dòng mới nhất. Khi tiếp tục, khung hiện ngay dữ liệu mới nhất.
- **⛶ Phóng to / ↙ Thu nhỏ**: tạm ẩn phần điều khiển và dashboard để RAW UART LOG chiếm
  gần toàn bộ cửa sổ; bấm lần nữa để khôi phục bố cục trước đó.

Bộ nhớ được giới hạn: chỉ giữ tối đa **10 phút** dữ liệu gần nhất.

## 7. Export CSV

Bấm **Export CSV**, chọn nơi lưu. File chứa toàn bộ dữ liệu đang giữ trong bộ nhớ (tối đa 10 phút gần nhất) với các cột:

```text
timestamp_ms, time_s, capture_time_s, mode, pwm_limit_pct,
fl_duty_pct, fr_duty_pct, rl_duty_pct, rr_duty_pct,
fl_target_pct, fr_target_pct, rl_target_pct, rr_target_pct,
rl_total, rl_period, rl_speed_counts_s,
rl_rpm_raw, rl_rpm_filtered, rl_rad_s_raw, rl_rad_s_filtered,
rl_speed_m_s_raw, rl_speed_m_s_filtered,
rr_total, rr_period, rr_speed_counts_s,
rr_rpm_raw, rr_rpm_filtered, rr_rad_s_raw, rr_rad_s_filtered,
rr_speed_m_s_raw, rr_speed_m_s_filtered,
difference_counts_s, mismatch_percent
```

- `capture_time_s` bắt đầu từ `0` sau mỗi lần Clear.
- `*_duty_pct` là duty đã được STM32 xác nhận và lưu cho bánh đó.
- `*_target_pct` là lệnh hiệu dụng có dấu sau khi xét chế độ chạy, hệ số rẽ và `pwm_limit`;
  giá trị dương là tiến, âm là lùi, `0` là bánh không được điều khiển trong chế độ đó.
- Mỗi dòng encoder giữ một ảnh chụp cấu hình đang có tại timestamp tương ứng. Khi thay duty,
  các mẫu sau dòng ACK `duty updated` sẽ mang giá trị mới.
- Các cột `*_raw` và `*_filtered` cùng timestamp cho phép đo độ nhiễu và độ trễ do EMA.

## 8. Xử lý sự cố

- Rút CH340 khi đang chạy: ứng dụng chuyển sang **Disconnected**, hiện thông báo ở thanh trạng thái và console. Cắm lại, bấm Refresh rồi Connect.
- Cổng không tồn tại hoặc không có quyền: hiện hộp thoại báo lỗi, ứng dụng vẫn chạy bình thường.
- Không thấy dữ liệu dù LIVE xanh ở console: kiểm tra baudrate và xem dòng log có đúng định dạng ở mục 4 không.

## 9. Đồng bộ mô phỏng chuyển động

- Bấm lệnh chỉ tạo trạng thái `COMMAND PENDING`. Mô hình đổi chế độ sau khi firmware gửi `INFO: command accepted: ...`. Sau 1 giây không có ACK, panel báo `NO ACK` và giữ chế độ đã xác nhận trước đó.
- Khi mất COM, panel báo `DISCONNECTED` và dừng mô phỏng. Firmware reset (timestamp giảm) đưa mô hình về `UNKNOWN / WAITING`, chờ lệnh mới.
- RL/RR dùng RPM và m/s đo được nếu mẫu encoder mới trong 1 giây. Quá hạn sẽ báo `STALE / NO SENSOR DATA` và hiệu ứng quay trở về ước lượng theo lệnh. FL/FR luôn là ước lượng. Nét bánh đứt biểu thị ước lượng; RL/RR có dữ liệu mới dùng nét liền.
- `turn left/right` áp hệ số 80% cho cặp bánh trong, `rotate left/right` cho hai phía quay ngược nhau. Giá trị hiển thị dạng có dấu trong `Commanded wheel state`: dương là tiến, âm là lùi.
- Có thể gõ `limit 30` để giới hạn PWM thử nghiệm ở 30%, `limit` để đọc và `limit 100` để trả về trần 100%. Firmware kẹp PWM thực tế ngay khi giảm trần. Panel hiển thị duty đích sau trần giới hạn; trong lúc ramp, PWM thực tế còn đang thay đổi và không được đo trực tiếp trên GUI.
- `ramp stop` giảm duty dần về 0 rồi coast; `coast` thả trôi ngay; `brake` phanh điện ngay; `stop` tắt driver ngay bằng `nSLEEP`. Panel nhận ACK và log `ramp stop complete; coast` để cập nhật chế độ.
- Độ nhanh của nan hoa là hiệu ứng minh họa; số RPM và m/s dạng chữ dùng giá trị EMA từ encoder. Đồ thị vẫn dùng counts/s và checkbox **Smooth** vẫn chỉ làm mượt hình vẽ, không thay đổi EMA firmware hoặc dữ liệu CSV.
- `--demo` tự chạy mỗi chế độ khoảng 3 giây theo thứ tự ở mục 2; không cần bo mạch.

Kiểm tra parser: `python -m unittest test_motion_model.py` trong thư mục `software_read_encoder`.
