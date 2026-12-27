# Checklist thử xe trước báo cáo 29/12

**Mục tiêu** là dùng Pi và camera để xe bám được một đoạn thẳng, qua một góc chữ L và dừng được khi mất pose hoặc nhận STOP. Phương án dự phòng là lộ trình chạy theo thời gian trên STM32 (`route square` / `route zigzag`, chạy tiếp sau khi tháo cáp), xem mục 11 của [README_com_gui.md](../stm32_cube_test/software_read_encoder/README_com_gui.md).

**Cách tích**. Mở file `.md` bằng VS Code, sửa `- [ ]` thành `- [x]` ở mục vừa hoàn thành, rồi lưu bằng `Ctrl+S`. Markdown Preview sẽ hiển thị dấu tích. Ghi kết quả thực đo ở cuối file.

Thuật toán, thông số và cách đọc log: [PATH_FOLLOWER.md](../RaspberryPi/Workspace/docs/PATH_FOLLOWER.md).

## 0. Thử trên PC bằng xe ảo (không cần xe)

- [ ] Chạy xe ảo, từ thư mục gốc của nhánh này:
  `.venv\Scripts\python.exe RaspberryPi\Workspace\test\sim_path_follower.py --path square --size 1.0`
  Xác nhận in `Ket qua: done` và mở hình SVG bằng trình duyệt.
- [ ] Chạy thêm một lần có nhiễu camera và pin yếu (`--noise-cm 1 --noise-deg 2 --deadband-pct 18 --speed-scale 0.6`). Lưu hai hình SVG cho phần "kết quả mô phỏng" của báo cáo.

## 1. Chuẩn bị và kiểm tra motor trên giá

- [ ] Chuẩn bị Pi và firmware STM32 từ cùng nhánh `feature/path-follower-drive`. Trên nhánh này `0x73` đặt Kp và `0x74` đặt duty từng bánh. Bản điều khiển tay cũ (chưa commit trên `final_26_12`) dùng `0x73` cho duty, nên không trộn Pi của nhánh này với firmware của bản đó.
- [ ] Giữ lại bản firmware và script của lộ trình STM32 đã chạy được để có thể chạy lại khi cần.
- [ ] **Đo pin** trước mỗi buổi thử: mỗi cục ≥ 3,7 V, hai cục lệch nhau ≤ 0,1 V (sạc đầy là 4,2 V/cục, khoảng 8,4 V tổng). Ghi điện áp vào nhật ký.
- [ ] Kê cả bốn bánh khỏi mặt sàn trước khi thử điều tốc từ Pi.
- [ ] Gửi tốc độ dương cho hai bên trên `motor_web`. Xác nhận **cả bốn bánh** quay theo chiều tiến, encoder RL và RR đều báo RPM dương.
  - Nếu **bánh trước ngược bánh sau**: đảo hai dây động cơ của cặp bánh sai ở TB6612, hoặc sửa chiều động cơ trong `stm32_cube_test/App/Src/app_main.c` rồi nạp lại. `PI_FOLLOWER_LEFT_SIGN` / `RIGHT_SIGN` chỉ đảo **cả một bên** (trước và sau cùng lúc), không sửa được lỗi này.
  - Nếu bánh quay tiến nhưng **encoder báo âm**: sửa `encoder_set_inverted` trong `app_main.c`. Encoder sai dấu làm bộ P đẩy PWM lên 100 % và không dừng được.
- [ ] Thử xoay trái. Xác nhận bên trái lùi, bên phải tiến. Encoder RL âm và RR dương.
- [ ] Thử xoay phải. Xác nhận bên trái tiến, bên phải lùi. Encoder RL dương và RR âm.
- [ ] Đặt Kp trên `motor_web` (mặc định 0,02) và xác nhận RPM đo bám theo RPM đặt. Ghi Kp vào nhật ký.
- [ ] Bấm **STOP** từ Pi. Xác nhận cả bốn bánh dừng.

**Qua bước này khi** chiều quay, dấu encoder và STOP đều đúng. Nếu có bánh sai chiều hoặc sai dấu, sửa và thử lại trên giá trước khi đưa xe xuống sàn.

## 2. Kiểm tra camera và luồng PC → Pi

- [ ] Cố định camera, gắn marker ArUco trên xe và đánh dấu gốc `(0,0)`, hướng `+x`, hướng `+y` trên sân.
- [ ] Đẩy xe bằng tay theo `+x`, rồi `+y`. Xác nhận tọa độ tương ứng trên Pi tăng và dùng đơn vị mét.
- [ ] Xoay trái bằng tay. Xác nhận góc tăng theo quy ước ngược chiều kim đồng hồ và pose trên Pi là `usable` khi thấy marker.
- [ ] Vẫn kê bánh, chạy thử mission rồi **che marker trong 4 giây đầu**. Xác nhận bánh dừng và trạng thái báo `pose_unusable`. Khi bánh kê lên, pose không đổi nên sau 4 giây Pi tự dừng với `no_progress`; đó là đúng, không phải lỗi.

**Qua bước này khi** pose dùng cùng hệ tọa độ với các điểm đặt và xe dừng khi mất marker.

## 3. Lấy thông số trên sàn

- [ ] Đặt xe xuống sàn. Trên `motor_web`, tăng dần tốc độ hai bên bằng nhau từ 10 %. Ghi **% nhỏ nhất để xe bắt đầu đi thẳng**.
- [ ] Tăng dần tốc độ xoay tại chỗ (trái âm, phải dương). Ghi **% nhỏ nhất để xe bắt đầu xoay**.
- [ ] Đặt `PI_FOLLOWER_MIN_PERCENT` bằng số lớn hơn trong hai số trên. Đặt `DRIVE_PERCENT` và `TURN_PERCENT` cao hơn khoảng 5 %. `MAX_PERCENT` phải ≥ cả hai. Ghi vào `~/.config/robot-pi/main.env` rồi khởi động lại `main.py`.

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
- [ ] Log mission **không có RPM RL/RR**. Nếu cần RPM cho báo cáo, đọc riêng `GET /v1/telemetry/motors` hoặc ghi từ `motor_web` trong lúc thử.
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
