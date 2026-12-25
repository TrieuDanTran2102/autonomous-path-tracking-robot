# Work Breakdown Structure

## 1. Khởi tạo và quản lý dự án

- 1.1 Chốt phạm vi
  - Xác nhận không dùng ROS 2/SLAM/LiDAR trong phạm vi cơ sở.
  - Chốt kịch bản sân thử, kích thước sân, điểm A/B và loại vật cản.
  - Chốt tiêu chí đo và biểu mẫu log.
  - **Output:** baseline phạm vi và tiêu chí nghiệm thu được GVHD thống nhất.
- 1.2 Thiết lập repository
  - Tạo cấu trúc, quy tắc version, branch và changelog.
  - Chốt format cấu hình, log và waypoint.
  - **Output:** repo có thể build/kiểm tra độc lập từng thành phần.

## 2. Phần cứng và bring-up motor

- 2.1 Chốt BOM, nguồn và bố trí module
  - Đo điện áp, dòng không tải/dòng stall của motor.
  - Chọn driver, pin, buck, cầu chì, E-stop và connector.
  - Lập power budget; kiểm tra điện áp từng rail không tải.
  - Lắp module lên khung mua sẵn, cố định dây và marker.
  - **Output:** xe cấp nguồn an toàn, không sụt áp/reset khi motor khởi động.
- 2.2 Điều khiển hở bốn motor
  - [x] Gán pin PWM/direction/enable cho bốn motor trong firmware.
  - [ ] Chạy riêng từng motor ở PWM thấp, đo nhiệt và dòng trên xe thật.
  - [x] Chuẩn hóa chiều dương của bốn motor (đã tích trong checklist hiện tại; cần giữ kết quả thử xe để đối chiếu).
  - [x] Ghép hai motor bên trái thành một nhóm điều khiển (`start group left`).
  - [x] Ghép hai motor bên phải thành một nhóm điều khiển (`start group right`).
  - [x] Kiểm tra lệnh tiến (`forward`; đã tích trong checklist hiện tại, có kiểm tra bằng HAL giả).
  - [x] Kiểm tra lệnh lùi (`reverse`; đã tích trong checklist hiện tại, có kiểm tra bằng HAL giả).
  - [ ] Kiểm tra rẽ cong trái và phải trên xe thật (`turn left`, `turn right` đã có trong firmware).
  - [ ] Kiểm tra xoay tại chỗ trên xe thật (`rotate left`, `rotate right` đã có trong firmware).
  - [ ] Xác định PWM nhỏ nhất để từng motor bắt đầu quay bằng phép đo thực tế.
  - [x] Giới hạn PWM tối đa cho giai đoạn thử nghiệm (`limit 0..100`); HAL giả xác nhận PWM không vượt trần và giảm trần có hiệu lực ngay.
  - [x] Bổ sung ramp tăng/giảm PWM khi khởi động, đổi tốc độ và dừng thường; HAL giả xác nhận đảo chiều đi qua 0 và `stop` dừng ngay.
  - [x] Tách API và trạng thái chân cho `coast`, `brake`, `stop`/nSLEEP; đã kiểm tra bằng HAL giả.
  - [ ] Đo PWM đầu ra, dòng, nhiệt và quãng dừng trên cả bốn bánh; xác nhận coast/brake và STOP/E-stop trên xe thật.
  - **Quy ước:** các mục tích thêm theo mã và HAL giả là hoàn thành ở mức firmware; kết quả thử trên xe thật được ghi riêng ở các mục chưa tích. Hai mục tiến/lùi và chiều dương giữ trạng thái đã tích trong checklist người dùng cung cấp.
  - **Output:** điều khiển độc lập bốn motor đúng chiều; PWM thử nghiệm không vượt giới hạn, duty tăng/giảm theo ramp, coast/brake và dừng khẩn cấp hoạt động đúng sau khi xác nhận trên xe thật.

## 3. Encoder và PID tốc độ

- 3.1 Bring-up encoder
  - Xác định PPR/tỉ số truyền, kiểm tra A/B và chiều đếm.
  - Tính tốc độ theo cửa sổ thời gian; lọc nhiễu và rollover.
  - So sánh số vòng đo với số vòng thực tế.
  - **Output:** tốc độ bốn bánh ổn định và đúng dấu.
- 3.2 PID từng bánh
  - Viết PID có clamp, reset integrator và anti-windup.
  - Thu step response; tuning lần lượt P, PI rồi PID nếu cần.
  - Thử nhiều setpoint, tải và điện áp pin.
  - **Output:** bốn bánh bám tốc độ trong sai số mục tiêu đã chốt.

## 4. Giao tiếp STM32–Raspberry Pi 4–PC

- 4.1 Đặc tả protocol
  - Chốt frame, CRC, sequence, message type và timeout.
  - Tạo test vector chung cho C/Python.
  - **Output:** protocol versioned, parser hai đầu cho cùng kết quả.
- 4.2 UART STM32–Pi 4
  - Đối chiếu Pi GPIO14/15 với STM32 PB11/PB10, 115200 baud 8N1; kiểm mức 3,3 V và GND chung.
  - Dùng prototype `AA…55`/CRC16 hai đầu làm điểm xuất phát; chốt payload đích, RX parser, command handler, ACK/sequence và timeout.
  - Test loopback, CRC sai, mất byte và tải liên tục.
  - **Output:** telemetry/lệnh đi hai chiều không treo vòng điều khiển.
- 4.3 Wi-Fi Pi 4–PC
  - Chốt API/transport; PDF Pi gợi ý HTTP nhưng chưa có endpoint/payload.
  - Thiết lập reconnect và heartbeat, xác định chiều pose/waypoint/telemetry.
  - Đo latency, packet loss và hành vi khi tắt Wi-Fi.
  - **Output:** mất link được phát hiện và xe dừng trong thời gian quy định.

## 5. Camera định vị

- 5.1 Lắp camera và hiệu chuẩn
  - Chuyển camera USB sang Raspberry Pi 4; `pc_software` chỉ là bản thử local cho đến khi port.
  - Cố định camera; khóa focus/exposure nếu hỗ trợ.
  - Hiệu chuẩn intrinsic và homography pixel–mét.
  - Đo sai số trên lưới điểm phủ sân thử.
  - **Output:** tọa độ thế giới có sai số nằm trong giới hạn nghiệm thu.
- 5.2 ArUco pose
  - Port/reuse pipeline ArUco/pose đã kiểm thử trên PC sang Pi và đo hiệu năng trên Pi.
  - Thiết kế/in marker, đo kích thước và offset với tâm xe.
  - Detect ID, tâm, heading; lọc nhiễu và reject outlier.
  - Xử lý marker mất/che khuất, gắn timestamp và quality.
  - **Output:** stream `(x, y, heading)` ổn định ở FPS mục tiêu.
- 5.3 Model nhận dạng trên Pi (tùy chọn)
  - Chốt nhiệm vụ, dữ liệu huấn luyện, runtime và contract input/output trước khi triển khai. Tensor `64 x 64 x 3` trong PDF chỉ là ví dụ.
  - Không dùng kết quả model để vượt quyền dừng an toàn của STM32.
  - **Output:** kết quả nhận dạng được kiểm thử định lượng hoặc ghi rõ không thuộc bản nghiệm thu cơ sở.

## 6. Vẽ, nạp và bám quỹ đạo

- 6.1 Công cụ waypoint
  - Click/drag/xóa điểm trên ảnh sân; chuyển pixel sang mét.
  - Nội suy khoảng cách điểm, đặt tốc độ và kiểm tra biên sân.
  - Lưu/đọc CSV; sau khi chốt API PC-Pi và UART mới gửi theo chunk có ACK.
  - **Output:** nạp lại cùng file tạo đúng cùng quỹ đạo.
- 6.2 Pure Pursuit
  - Chọn lookahead point, curvature và điều kiện kết thúc.
  - Chuyển lệnh thân xe thành tốc độ bánh trái/phải.
  - Giới hạn gia tốc/tốc độ; tuning lookahead theo tốc độ.
  - **Output:** xe hoàn thành quỹ đạo mẫu và ghi sai số vị trí cuối.
- 6.3 Đánh giá bám đường
  - Log cross-track error, heading error, thời gian và quãng đường.
  - Chạy lặp đường thẳng, cong, chữ S và đường nghiệm thu.
  - **Output:** báo cáo mean/max/RMSE và độ lặp lại.

## 7. Phát hiện và tránh vật cản

- 7.1 ToF và dừng an toàn
  - Gán địa chỉ ba cảm biến, lọc mẫu, xác định ngưỡng/hysteresis.
  - Test vật cản lệch trái/giữa/phải, bề mặt và khoảng cách khác nhau.
  - **Output:** xe dừng trước vùng nguy hiểm trong mọi ca cơ sở.
- 7.2 Tránh cục bộ
  - Chọn hướng trống từ ba ToF, tạo manoeuvre giới hạn.
  - Quay lại waypoint gần nhất hợp lệ sau khi vượt vật cản.
  - Timeout và dừng nếu không tìm được lối an toàn.
  - **Output:** tránh vật cản tĩnh rồi tiếp tục đến đích.

## 8. Fail-safe, tích hợp và nghiệm thu

- 8.1 Fail-safe
  - Test mất PC, mất Pi 4, camera/pose cũ, sensor lỗi, pin yếu và watchdog.
  - Kiểm tra STOP/E-stop luôn ưu tiên.
  - **Output:** mọi lỗi đưa xe về trạng thái xác định, motor không chạy ngoài ý muốn.
- 8.2 Kiểm thử hệ thống
  - Freeze version/config; đánh số 10 lần chạy.
  - Ghi video, CSV, lỗi, thời gian, quãng đường và sai số cuối.
  - **Output:** bộ bằng chứng tái lập được cho tiêu chí nghiệm thu.
- 8.3 Bàn giao
  - Hoàn thiện báo cáo, sơ đồ, hướng dẫn build/nạp/chạy.
  - Tag release `v1.0.0`, lưu firmware, config và dataset nghiệm thu.
  - **Output:** người khác có thể lắp, nạp và chạy lại theo tài liệu.
