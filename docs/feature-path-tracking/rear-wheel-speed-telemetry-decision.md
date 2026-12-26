# Quyết định: telemetry tốc độ bánh sau dùng mm/s trên UART

**Trạng thái:** Đã triển khai trong mã (STM32, Pi, PC, simulator, test) ngày 2026-12-26; đã nạp firmware và chạy được trên xe thật (Pi nhận và dashboard hiển thị m/s); **chưa ghi lại phép đối chiếu định lượng** dấu và độ lớn với quãng đường/thời gian đã biết. Xem mục "Điểm nối mã hiện tại" bên dưới để biết tên mới.

## Quyết định đã chốt

- Giữ nguyên hai mã bản tin UART hiện có: `0x40` cho bánh sau trái (`RL`) và `0x41` cho bánh sau phải (`RR`). Không thêm mã bản tin mới chỉ để đổi đơn vị.
- Đổi ý nghĩa payload của cả hai mã từ **RPM × 10** sang **vận tốc tiếp tuyến của bánh, số nguyên có dấu, đơn vị mm/s**. Hai bản tin của cùng mẫu tiếp tục dùng chung `seq` để Pi ghép cặp.
- STM32 lấy RPM **đã lọc** của từng encoder bánh sau, dùng đường kính bánh được hiệu chuẩn trên STM32 và tính `round(filtered_rpm × π × wheel_diameter_m / 60 × 1000)`. Giá trị gửi nằm trong miền `int16`; khi triển khai cần xử lý giới hạn miền số rõ ràng. Vòng điều khiển tốc độ và target RPM **bên trong STM32 vẫn dùng RPM**.
- Pi diễn giải payload `0x40/0x41` là `int16` mm/s và chia `1000` để có m/s. Hợp đồng HTTP đổi từ `wheel_rpm` sang `wheel_speed_mps`; `RL` và `RR` là số thực m/s, `FL` và `FR` vẫn là `null` vì chỉ hai bánh sau có encoder. Giữ metadata độ tươi và `sample_id` hiện có.
- Dashboard PC đọc `wheel_speed_mps`, đổi tiêu đề và nhãn giá trị sang **m/s**. Đây là **tốc độ bánh**, không được đặt tên hoặc hiển thị như vận tốc tâm xe.

## Vì sao chọn cách này

Đường kính bánh hiện được cấu hình trên STM32 (`0,065 m` trong mã hiện tại). Đổi đơn vị trước khi gửi giúp Pi và PC nhận m/s mà không phải giữ thêm một bản sao đường kính bánh chỉ để đổi RPM. Waypoint hiện dùng `target_speed_mps`, nên giao diện ngoài dùng m/s cũng dễ đối chiếu hơn.

## Tương thích và triển khai

Đây là thay đổi **phá tương thích có chủ ý** dù mã `0x40/0x41` không đổi. STM32 mới ghép với Pi cũ, hoặc ngược lại, có thể tạo số sai mà không báo lỗi vì định dạng frame vẫn hợp lệ. Phải cập nhật firmware STM32, bộ giải mã và hợp đồng HTTP trên Pi, dashboard PC, simulator và test liên quan trong cùng đợt; xác nhận bản firmware thực sự đã nạp trước khi tin dữ liệu. Khi nghiệm thu, đối chiếu dấu và độ lớn tốc độ hai bánh với một phép đo bánh có hướng và thời gian/quãng đường đã biết.

Các tên hiện tại như `TELEMETRY_REAR_LEFT_RPM`, `TELEMETRY_REAR_RIGHT_RPM`, `wheel_rpm` và nhãn `REAR ENCODER RPM` phải được đổi nhất quán với ý nghĩa mới. Không giữ tên RPM cho dữ liệu mm/s.

## Giới hạn của quyết định

- Chỉ có tốc độ **hai bánh sau**. Chưa có vận tốc thân xe `(v_mps, ω_rad_s)`: phép suy ra chuyển động thân xe còn cần hình học xe và kiểm chứng trượt bánh.
- Telemetry hiện phát khoảng mỗi `200 ms` và dùng tốc độ đã lọc. Đổi đơn vị không tăng nhịp lấy mẫu hay cung cấp timestamp gốc từ STM32. Hợp đồng odometry/EKF nhanh hơn sẽ được thiết kế riêng khi đến giai đoạn đó.
- Giai đoạn 1 ArUco kiểm tra pose khi motor không chạy; việc đổi telemetry không phải điều kiện để bắt đầu giai đoạn 1.

## Điểm nối mã hiện tại để phiên sau tìm nhanh

- STM32: `stm32_cube_test/App/Src/app_main.c`, `App/Src/status.c`, `App/Inc/status.h`, `App/Src/encoder.c`.
- Pi: `RaspberryPi/Workspace/robot_pi/uart/uart_frame.py`, `uart_telemetry.py`, `robot_pi/api/http_server.py`.
- PC: `pc_software/src/autonomous_robot_pc/communication/http_client.py`, `gui.py`.

## Tên mới sau khi triển khai

- STM32: `TELEMETRY_REAR_LEFT_SPEED_MMPS` / `TELEMETRY_REAR_RIGHT_SPEED_MMPS` (vẫn `0x40`/`0x41`), `status_post_rear_speed_mmps()`, `rpm_to_speed_mm_s()` trong `app_main.c` (dùng `encoder_rpm_to_speed_mps()`, bão hòa `int16`).
- Pi: cùng tên enum trong `uart_frame.py`; `UartProtocol._record_rear_speed`; HTTP `wheel_speed_mps`; simulator nhận lệnh `speed normal|zero|missing|random|off`.
- PC: `MotorTelemetryReading.speed_mps`, tiêu đề `REAR WHEEL SPEED (m/s)`, giá trị hiển thị dạng `0.124 m/s`.
- Chưa cập nhật: các sơ đồ Archify trong `documents/diagrams/source_map/` vẫn ghi nhãn "RPM" và số dòng cũ; cần tạo lại sơ đồ khi ghim commit mới.
