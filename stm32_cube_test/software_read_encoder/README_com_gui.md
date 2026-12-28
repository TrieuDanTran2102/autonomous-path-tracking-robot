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
3. Chọn cổng trong ô **Port**. Danh sách này chỉ chứa các cổng đang được hệ điều hành nhận;
   không nhập tên COM thủ công. Chọn **Baudrate** từ danh sách tốc độ chuẩn (mặc định 921600).
4. Bấm **Connect**. Muốn dừng thì bấm **Disconnect**.

Cấu hình cố định: 8 data bits, parity None, 1 stop bit, không flow control.
Khi khởi động, GUI ưu tiên tự chọn thiết bị có mô tả `USB-SERIAL CH340/CH341` hoặc VID
`1A86` của WCH. Nếu không tìm thấy CH340, GUI dùng COM mặc định nếu có, sau đó mới chọn
cổng đầu tiên. Khi người dùng đã chọn một cổng, Refresh giữ nguyên cổng đó nếu nó vẫn tồn tại.

Ô **Command** có hai chế độ:

- **Text** (mặc định): nhập lệnh bình thường như `start`, GUI tự thêm `CRLF`.
- **HEX**: nhập các byte dạng `73 74 61 72 74 0D 0A`, `73746172740D0A` hoặc
  `0x73 0x74 ...`. GUI gửi đúng byte đã nhập và không tự thêm ký tự kết thúc. Vì console
  STM32 chờ xuống dòng, thêm `0D 0A` ở cuối khi gửi một lệnh bằng HEX.

| Hệ điều hành | Tên cổng thường gặp |
|---|---|
| Windows | `COM13` |
| Linux | `/dev/ttyUSB0`, `/dev/ttyACM0` (cần thêm user vào nhóm `dialout`: `sudo usermod -aG dialout $USER`, rồi đăng nhập lại) |
| macOS | `/dev/tty.usbserial-*`, `/dev/tty.usbmodem*` |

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
- Log `command accepted: ...`, `duty updated: fl=96%` và `duties: FL=96%, FR=100%, RL=96%, RR=100%`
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
  lệnh nhanh, duty, chu kỳ PI và tham số P. Hàng tiêu đề, số mẫu và trạng thái kết nối vẫn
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
  GUI tự gửi `pi period` để đồng bộ giá trị hiện có từ firmware. Chu kỳ quyết định nhịp tính P
  cho hai phía; nó chỉ tác động đến PWM sau khi **Enable P**.
- **P speed**: đặt target RPM và Kp riêng cho bên trái/phải. **Set P** chỉ gửi cấu hình, chưa
  chạy xe. **Enable P** gửi cấu hình rồi bật P; **Disable P** gửi `p off`, tắt driver ngay.
  Kp dùng đơn vị PWM chuẩn hóa/RPM, trong phạm vi 0--0.0500; giá trị mặc định 0.0200 (firmware
  và GUI; 0.0080 cũ không đủ lực xoay tại chỗ trên sàn). Pi cũng đổi được Kp qua lệnh UART
  `0x73` (ô Kp trên `motor_web`). Khi P đang bật, dòng telemetry cập nhật PWM P thực tế theo
  từng bên và các cột
  `*_target_pct` trong CSV phản ánh ngõ ra P sau khi đã xét `limit`.
- **Stop time** (dòng dưới hàng Maneuvers): cho bánh chạy rồi bấm **Stop**, **Ramp stop** hoặc
  **Brake** (hay gõ `coast`), GUI tự đo hai bánh sau dừng sau bao lâu và còn lăn thêm bao nhiêu độ,
  tính trung bình theo từng lệnh. Mốc đầu là giờ STM32 của dòng `command accepted`, nên không lẫn
  thời gian bấm chuột. Log encoder 100 ms một lần nên thời gian là một **khoảng**; góc lăn thêm
  chính xác hơn. Kết quả từng lần nằm trong Raw UART log (`Stop test #...`); **Clear** xóa kết quả.
  Bánh trước không có encoder nên không đo được. Mã: `stop_timer.py`.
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

- Rút cáp USB khi đang chạy: ứng dụng chuyển sang **Disconnected**, hiện thông báo ở thanh trạng thái và console. Cắm lại, bấm Refresh rồi Connect.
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

## 10. Demo đi thẳng, rẽ trái, rẽ phải bằng điều tốc (`demo_moves.py`)

Chạy từ PC qua cáp CH340 (cùng cổng với GUI, nên **đóng GUI trước**), không cần Pi. Mỗi động tác
dùng bộ P của firmware (`p target` + `p on`), khác `auto_route_uart.py` chạy vòng hở khoảng 100 %
duty, đoạn thẳng 4 giây, quá dài cho sân 0,90 × 0,64 m.

```powershell
python demo_moves.py --port COM39 --route left --dry-run   # chỉ in lệnh, không chạy
python demo_moves.py --port COM39 --route demo             # thẳng, trái, thẳng, phải, thẳng
```

- `--route`: `forward`, `reverse`, `left`, `right`, `demo`, `square` (4 cạnh, rẽ trái),
  `tour` (thẳng, trái 90°, thẳng, phải 90°, thẳng, quay 180°; `--rotate180-s` mặc định 2 × `--turn-s`).
- `--repeat N`: chạy lộ trình N vòng (mặc định 1); `--repeat 0` lặp mãi tới khi bấm Ctrl+C.
- `--speed-rpm` / `--forward-s`: tốc độ (mặc định 150 RPM = 30 %) và thời gian mỗi đoạn thẳng.
- `--turn-rpm` / `--turn-s`: tốc độ bánh ngoài (mặc định 200 RPM = 40 %) và thời gian rẽ; chỉnh
  `--turn-s` tới khi xe quay được khoảng 90°.
- `--turn-mode spin|arc`: xoay tại chỗ (L = −R) hoặc quay vòng cung (bánh trong =
  `--arc-inner` × `--turn-rpm`, mặc định 0,2).
- `--kp`: Kp gửi trước khi chạy (mặc định 0,02).

Script luôn kết thúc bằng `p off` và `stop`, kể cả khi bấm Ctrl+C. Nếu rút cáp giữa chừng, firmware
giữ mục tiêu cuối cùng: luôn để công tắc pin trong tầm tay.

## 11. Lộ trình chạy trong STM32, rút cáp vẫn chạy (`route tour`)

`demo_moves.py` cần cáp suốt quá trình. `route tour` thì do firmware tự chạy bằng bộ P: thẳng, trái
90°, thẳng, phải 90°, thẳng, quay 180°, mỗi động tác cách nhau một khoảng nghỉ tốc độ 0.

```powershell
python start_onboard_route.py --port COM39 --tour --forward-ms 5000 --turn-ms 800 --back-ms 1600  # lặp tới khi dừng
python start_onboard_route.py --port COM39 --tour --once      # chỉ 1 vòng
python start_onboard_route.py --port COM39 --square --forward-ms 10000 --pause-ms 1000  # thẳng 10 s, dừng, trái, dừng, lặp
python start_onboard_route.py --port COM39 --stop             # cắm lại cáp rồi dừng
```

Lệnh console tương ứng: `route set speed|turn <rpm>`, `route set fwd|turnms|back|pause <ms>`,
`route show`, `route tour`, `route square`, `route tour loop`, `route status`, `route stop`. Mặc định: 150 RPM,
rẽ 200 RPM, thẳng 5000 ms, rẽ 800 ms, quay 180° 1600 ms, nghỉ 400 ms; giữ tới khi reset.

Rẽ mặc định là **vòng cung**: bánh trong chạy 20 % tốc độ rẽ (`route set inner 20`,
`--inner-pct 20`), giống kiểu cua của `route demo`. Xe 4 bánh không xoay tại chỗ nổi trên sàn;
`--inner-pct -100` mới là xoay tại chỗ, `0` là xoay quanh bánh trong. Quay 180° theo vòng cung
cần chỗ rộng hơn.

Khi tour đang chạy, firmware **bỏ qua mọi dòng lệnh khác** (nhiễu RX lúc rút cáp, lệnh đồng bộ của
GUI); chỉ `route stop`, `stop` hoặc STOP từ Pi mới dừng. Rẽ tính theo thời gian, nên chỉnh
`--turn-ms`/`--back-ms` trên sàn cho đúng 90°/180°.

`route square` rẽ trái theo vòng cung. Demo hình vuông xoay phải tại chỗ của
[square_route_uart.py](README_square_route.md) là lệnh khác, tên `route box <turn_ms>`.

### Vòng hở (mặc định) và `zigzag`

Từ 27/12 các route chạy **vòng hở** theo mặc định (`route set mode open`): duty cố định như
`route demo`, không dùng encoder, nên bước nghỉ là dừng thật. `--closed-loop` (`route set mode p`)
dùng bộ P và chỉ đúng khi encoder RL/RR đều đọc **dương** lúc xe tiến.

```powershell
python flash_and_run.py --port COM13 --zigzag --duty 100 --turn-duty 100 --forward-ms 10000 --pause-ms 1000 --turn-ms 800
```

`zigzag`: thẳng, dừng, trái 90°, dừng, thẳng, dừng, phải 90°, dừng, lặp. `--duty` là duty đi
thẳng, `--turn-duty` là duty bánh ngoài khi rẽ, bánh trong = `--inner-pct` × duty đó.
