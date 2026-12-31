# Checklist thử xe trước báo cáo 29/12

**Mục tiêu** là dùng Pi và camera để xe bám được một đoạn thẳng, qua một góc chữ L và dừng được khi mất pose hoặc nhận STOP. Phương án dự phòng là lộ trình chạy theo thời gian trên STM32 (`route square` / `route zigzag`, chạy tiếp sau khi tháo cáp), xem mục 11 của [README_com_gui.md](../stm32_cube_test/software_read_encoder/README_com_gui.md).

**Cách tích**. Mở file `.md` bằng VS Code, sửa `- [ ]` thành `- [x]` ở mục vừa hoàn thành, rồi lưu bằng `Ctrl+S`. Markdown Preview sẽ hiển thị dấu tích. Ghi kết quả thực đo ở cuối file.

Thuật toán, thông số và cách đọc log: [PATH_FOLLOWER.md](../RaspberryPi/Workspace/docs/PATH_FOLLOWER.md).

## Việc của Triệu Dân

**Phạm vi:** điều khiển xe qua STM32 (tiến, lùi, xoay trái, xoay phải, dừng) và hoàn thành path-tracking. Pose lấy từ EKF (camera + gyro MPU6050 + tốc độ bánh); khi EKF có vấn đề thì chuyển về camera bằng `PI_FOLLOWER_POSE_SOURCE=camera`.

Làm theo đúng thứ tự, bước trước đạt mới sang bước sau. Cách làm chi tiết nằm ở mục ghi trong ngoặc.

**Bắt buộc**

- [ ] **Chuẩn bị (mục 1).** Pi pull nhánh `feature/path-follower-ekf` rồi khởi động lại chương trình; STM32 nạp firmware build từ cùng nhánh.
- [ ] **Điều khiển xe trên giá (mục 1).** Tiến, lùi, xoay trái, xoay phải và STOP từ `motor_web` đều đúng chiều.
- [ ] **Camera (mục 2).** Tọa độ và góc đúng chiều; che marker thì bánh dừng.
- [ ] **EKF (mục 2b).** Gyro sẵn sàng, `v` và góc đúng dấu, EKF bám theo camera.
- [ ] **Chọn Kp (mục 3).** Tìm Kp để xe xoay khỏe mà bánh không rung giật, rồi ghi số đó vào firmware.
- [ ] **Điều khiển xe trên sàn (mục 3).** Tìm % nhỏ nhất để xe đi thẳng và để xe xoay được cả hai chiều, rồi đặt vào `main.env`.
- [ ] **Path-tracking đoạn thẳng 0,5 m (mục 4).** Xe tới điểm và Pi báo `DONE`.
- [ ] **Path-tracking chữ L (mục 4).** Xe tự xoay ở góc và tới điểm cuối. Đạt bước này là path-tracking đã chạy được trên xe thật.
- [ ] **Lưu kết quả cho báo cáo (mục 5).** Quay video và lưu log ngay trong lúc thử mục 4.

**Làm nếu còn thời gian**

- [ ] Hình vuông kín (mục 4).
- [ ] Xe ảo trên PC, lấy hình cho phần kết quả mô phỏng (mục 0).

## 0. Thử trên PC bằng xe ảo (không cần xe)

- [ ] Chạy xe ảo, từ thư mục gốc của nhánh này:
  `stm32_cube_test\.venv\Scripts\python.exe RaspberryPi\Workspace\test\sim_path_follower.py --path square --size 1.0`
  Xác nhận in `Ket qua: done` và mở hình SVG bằng trình duyệt.
- [ ] Chạy thêm một lần có nhiễu camera và pin yếu (`--noise-cm 1 --noise-deg 2 --deadband-pct 18 --speed-scale 0.6`). Lưu hai hình SVG cho phần "kết quả mô phỏng" của báo cáo.

## 1. Chuẩn bị và kiểm tra motor trên giá

- [ ] Chuẩn bị Pi và firmware STM32 từ cùng nhánh `feature/path-follower-ekf`. Trên nhánh này `0x73` đặt Kp và `0x74` đặt duty từng bánh. Bản điều khiển tay cũ (chưa commit trên `final_26_12`) dùng `0x73` cho duty, nên không trộn Pi của nhánh này với firmware của bản đó.
- [ ] Giữ lại bản firmware và script của lộ trình STM32 đã chạy được để có thể chạy lại khi cần.
- [ ] **Đo pin** trước mỗi buổi thử: mỗi cục ≥ 3,7 V, hai cục lệch nhau ≤ 0,1 V (sạc đầy là 4,2 V/cục, khoảng 8,4 V tổng). Ghi điện áp vào nhật ký.
- [ ] Kê cả bốn bánh khỏi mặt sàn trước khi thử điều tốc từ Pi.
- [ ] Tắt `main.py`, rồi mở `motor_web` trên Pi, từ thư mục gốc của repo:
  `PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.motor_web --real-uart`
  Hai chương trình dùng chung một cổng UART nên không chạy cùng lúc được.
- [ ] Mở `com_gui.py` trên PC (cáp USB của STM32) để xem RPM đo được; `motor_web` không hiển thị số này.
- [ ] Gửi tốc độ dương cho hai bên trên `motor_web`. Xác nhận **cả bốn bánh** quay theo chiều tiến, encoder RL và RR đều báo RPM dương.
  - Nếu **bánh trước ngược bánh sau**: đảo hai dây động cơ của cặp bánh sai ở TB6612, hoặc sửa chiều động cơ trong `stm32_cube_test/App/Src/app_main.c` rồi nạp lại. `PI_FOLLOWER_LEFT_SIGN` / `RIGHT_SIGN` chỉ đảo **cả một bên** (trước và sau cùng lúc), không sửa được lỗi này.
  - Nếu bánh quay tiến nhưng **encoder báo âm**: sửa `encoder_set_inverted` trong `app_main.c`. Encoder sai dấu làm bộ P đẩy PWM lên 100 % và không dừng được.
- [ ] Thử xoay trái. Xác nhận bên trái lùi, bên phải tiến. Encoder RL âm và RR dương.
- [ ] Thử xoay phải. Xác nhận bên trái tiến, bên phải lùi. Encoder RL dương và RR âm.
- [ ] Gửi Kp 0,02 (mặc định) trên `motor_web`, chờ dòng "Kp đã được firmware xác nhận". Xem trên `com_gui.py`: RPM đo phải tăng về phía RPM đặt và cùng dấu. RPM đo thấp hơn RPM đặt một chút là bình thường vì STM32 chỉ dùng bộ P.
- [ ] Bấm **STOP** từ Pi. Xác nhận cả bốn bánh dừng.

**Qua bước này khi** chiều quay, dấu encoder và STOP đều đúng. Nếu có bánh sai chiều hoặc sai dấu, sửa và thử lại trên giá trước khi đưa xe xuống sàn.

## 2. Kiểm tra camera và luồng PC → Pi

- [ ] Cố định camera, gắn marker ArUco trên xe và đánh dấu gốc `(0,0)`, hướng `+x`, hướng `+y` trên sân.
- [ ] Đẩy xe bằng tay theo `+x`, rồi `+y`. Xác nhận tọa độ tương ứng trên Pi tăng và dùng đơn vị mét.
- [ ] Xoay trái bằng tay. Xác nhận góc tăng theo quy ước ngược chiều kim đồng hồ và pose trên Pi là `usable` khi thấy marker.
- [ ] Vẫn kê bánh, chạy thử mission rồi **che marker trong 4 giây đầu**. Xác nhận bánh dừng trong khoảng 1 giây và trạng thái báo `pose_unusable`. Khi bánh kê lên, pose không đổi nên sau 4 giây Pi tự dừng với `no_progress`; đó là đúng, không phải lỗi.

**Qua bước này khi** pose dùng cùng hệ tọa độ với các điểm đặt và xe dừng khi mất marker.

## 2b. Kiểm tra EKF

Motor tắt, `main.py` đang chạy, xe trong tầm camera. Mở terminal thứ hai trên Pi:
`PYTHONPATH=RaspberryPi/Workspace PI_API_TOKEN=<token> python3 -m robot_pi.diagnostics.watch_ekf`

- [ ] Để xe **đứng yên** khoảng 3 giây sau khi cấp nguồn STM32. Dòng `gz` phải báo `state=2` (gyro sẵn sàng).
- [ ] Đẩy xe tiến theo hướng đầu xe. `RL`, `RR` cùng **dương**, `v` của `estimate` **dương**, và tọa độ camera thay đổi theo đúng hướng marker.
  - `RL`, `RR` cùng âm: STM32 còn firmware cũ, nạp lại.
  - `RL`, `RR` dương nhưng camera đi ngược hướng marker: marker dán ngược 180°, dán lại.
- [ ] Xoay xe sang trái (ngược chiều kim đồng hồ nhìn từ trên). `gz` dương và góc camera tăng.
- [ ] Trên `motor_web` (tắt `main.py` trước), bấm **Xoay trái**: xe phải xoay ngược chiều kim đồng hồ nhìn từ trên. Nếu ngược thì hai bên bị đổi chỗ, đặt `PI_FOLLOWER_SWAP_SIDES=1`.
- [ ] Đẩy và xoay xe vài vòng. `estimate` bám theo `camera`, lệch khoảng dưới 5 cm khi xe đứng lại.

**Qua bước này khi** cả ba dấu (tiến, xoay trái, chiều marker) đều đúng. Sai một dấu thì EKF kéo pose ngược với camera.

## 3. Lấy thông số trên sàn

- [ ] Đặt xe xuống sàn và chọn Kp trước: trong mục "Lái bằng điều tốc", đặt tốc độ 25 %, chạy 1–2 giây cho cả bốn hướng. Tăng Kp từng nấc 0,020 → 0,025 → 0,030… (tối đa 0,05); bánh bắt đầu rung giật thì lùi lại một nấc. Ghi Kp vào nhật ký. Sau này đổi Kp thì đo lại hai mức % nhỏ nhất bên dưới.
- [ ] Lưu Kp vào firmware: sửa `SPEED_CONTROLLER_DEFAULT_KP` trong `stm32_cube_test/App/Inc/speed_controller.h`, build và nạp lại. Kp gửi từ web mất khi STM32 khởi động lại.
- [ ] Trên `motor_web`, tăng dần tốc độ hai bên bằng nhau từ 10 %. Ghi **% nhỏ nhất để xe bắt đầu đi thẳng**.
- [ ] Tăng dần tốc độ xoay tại chỗ (trái âm, phải dương). Ghi **% nhỏ nhất để xe bắt đầu xoay**.
- [ ] Đặt `PI_FOLLOWER_MIN_PERCENT` bằng số lớn hơn trong hai số trên. Đặt `DRIVE_PERCENT` và `TURN_PERCENT` cao hơn khoảng 5 %. `MAX_PERCENT` phải ≥ cả hai. Ghi vào `~/.config/robot-pi/main.env` rồi tắt `motor_web` và khởi động lại `main.py`.

## 4. Thử bám đường trên sàn

- [ ] Gửi mission hai waypoint gồm vị trí xuất phát và điểm đích cách khoảng **0,5 m**. Đặt xe cách điểm xuất phát **dưới 8 cm**, vì thuật toán đi qua cả điểm đầu tiên.
- [ ] Chạy đoạn thẳng. Xác nhận xe đến điểm, Pi báo `DONE`, rồi ghi sai số điểm cuối.
- [ ] Thêm waypoint thứ ba để tạo đường chữ L. Bắt đầu với `turn_percent = 25` và ghi góc quay cùng kết quả qua góc.
- [ ] Nếu cần thử `turn_percent = 30`, đổi riêng giá trị này rồi so với lần chạy trước. Muốn thử trên 30 thì tăng `MAX_PERCENT` cùng lúc. `25` là **125 RPM tốc độ đặt**; mức % PWM của lộ trình STM32 là một thông số riêng.
- [ ] Chạy lại đường chữ L và xác nhận xe đến điểm cuối ổn định.
- [ ] Nếu chữ L đã ổn, thử hình vuông kín và ghi sai số khi xe về điểm xuất phát.

## 5. Chuẩn bị kết quả báo cáo

- [ ] Sau mỗi lượt, vẽ hình đường đặt và đường xe đi từ log trên Pi:
  `PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.plot_mission_run --latest`
  Log nằm ở `~/.local/state/robot-pi/mission_runs/` (CSV pose, chế độ, lệnh bánh, lý do dừng; hình `.svg` cạnh file CSV). Copy cả thư mục về PC sau buổi thử.
- [ ] Log mission có tốc độ bánh sau (`rl_mps`, `rr_mps`, m/s) và PWM từng bánh (`pwm_*_pct`), cập nhật 5 Hz. Muốn RPM thì đổi: RPM = m/s ÷ (π × 0,065) × 60. Khi xe không đi thẳng dù lệnh hai bên bằng nhau, so `rl_mps` với `rr_mps` và `pwm_rl_pct` với `pwm_rr_pct` trong chế độ DRIVE.
- [ ] Quay video đoạn thẳng và chữ L đã chạy được. Lưu thêm video lộ trình STM32 theo thời gian để dự phòng.
- [ ] Ghi rõ kết quả nào là bám đường trên xe thật, kết quả nào là mô phỏng (xe ảo), và kết quả nào là lộ trình chạy theo thời gian.

## Nhật ký thử nhanh

| Lần thử | Bài thử | Pin (V/cục) | Kp | Thông số đặt | Kết quả hoặc sai số | Lý do dừng | Video hoặc log |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | Xe ảo | — | — | | | | |
| 1 | Kiểm tra trên giá | | | | | | |
| 2 | Lấy % nhỏ nhất trên sàn | | | | | | |
| 3 | Đoạn thẳng | | | | | | |
| 4 | Chữ L | | | | | | |
| 5 | Hình vuông kín | | | | | | |
