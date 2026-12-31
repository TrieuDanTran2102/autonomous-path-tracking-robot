# Source map

Mục lục này giúp agent chọn một lát cắt mã nguồn trước khi đọc file. Các sơ đồ tổng quan, PC, Pi, STM32 và giao tiếp ghim tại commit `e6cf553bd42b9366ea56a0424459c90507c5b438`, nơi mỗi dẫn chứng trong chúng đã được kiểm với mã. Từ commit này các sơ đồ có thêm đường gyro MPU6050 (STM32 → UART3 → bộ đệm IMU trên Pi) và tốc độ bánh sau tính bằng mm/s (STM32) và m/s (Pi). Sơ đồ thu ảnh ArUco là **lịch sử, đã hoãn**: nó mô tả mã đã bị xóa và ghim tại `3a4856a1f2494a67265bf6cc953e1a9c2a1e87d9`. Nếu `HEAD` hoặc working tree đã thay đổi, kiểm tra lại những file liên quan tới task trước khi tin vào một mũi tên hay kết luận trong sơ đồ.

## Bắt đầu từ đâu

1. Xác định task thuộc PC, Pi, STM32 hay giao tiếp giữa các bên.
2. Mở sơ đồ của vùng đó và đọc các file ở hàng tương ứng bên dưới. Chỉ mở rộng sang caller, callee, cấu hình hoặc test khi câu hỏi hiện tại cần đến chúng.
3. Đối chiếu mã hiện tại trước khi sửa. Sơ đồ mô tả mã tại commit ghim, không chứng minh một luồng đã chạy trên phần cứng thật.

| Vùng | Sơ đồ tương tác | JSON để cập nhật |
| --- | --- | --- |
| Toàn hệ thống | [Tổng quan](documents/diagrams/source_map/overview.architecture.html) | `documents/diagrams/source_map/overview.architecture.json` |
| PC | [PC](documents/diagrams/source_map/pc.architecture.html) | `documents/diagrams/source_map/pc.architecture.json` |
| Pi | [Pi Workspace](documents/diagrams/source_map/pi.architecture.html) | `documents/diagrams/source_map/pi.architecture.json` |
| STM32 | [STM32 Cube Test](documents/diagrams/source_map/stm32.architecture.html) | `documents/diagrams/source_map/stm32.architecture.json` |
| Giao tiếp | [PC–Pi–STM32](documents/diagrams/source_map/interfaces.architecture.html) | `documents/diagrams/source_map/interfaces.architecture.json` |
| Thu ảnh ArUco (**hoãn**, mã đã xóa) | [Dashboard chụp ảnh PC–Pi](documents/diagrams/source_map/capture.architecture.html) | `documents/diagrams/source_map/capture.architecture.json` |

## Chọn file theo task

| Task | Đọc trước | Mở tiếp khi cần |
| --- | --- | --- |
| Khởi động, GUI, trạng thái PC | `pc_software/src/autonomous_robot_pc/main.py`, `gui.py` | `communication/connection_service.py`, `communication/http_client.py`, `monitoring/dashboard.py` trong cùng package |
| Camera USB cục bộ và pose gửi Pi trên PC | `pc_software/src/autonomous_robot_pc/camera/local_camera.py`, `camera/pose_processor.py`, `communication/pose_uplink.py` | `camera/pose_stream.py`, `communication/pose_sender.py`, `communication/http_client.py`, `gui.py` |
| Bộ giả lập pose và danh sách endpoint | `pc_software/src/autonomous_robot_pc/pose_simulator.py`, `pc_software/pose_scenarios/` | `pc_software/docs/POSE_SIMULATOR.md`, `pc_software/docs/PI_CLIENT_ENDPOINTS.md`, `RaspberryPi/Workspace/docs/ENDPOINTS.md`, `RaspberryPi/Workspace/docs/POSE_INTAKE.md` |
| Waypoint và pose demo PC | `pc_software/src/autonomous_robot_pc/gui.py`, `path/csv_io.py`, `path/path_validation.py` | `camera/aruco_localizer.py`, `camera/pose_filter.py`, `camera/pose_stream.py`, `monitoring/logger.py`; pose PC thuộc luồng demo |
| Khởi động và sức khỏe Pi | `RaspberryPi/Workspace/main.py`, `robot_pi/app/pi_service.py` | `robot_pi/app/main_config.py`, `robot_pi/app/shutdown.py` |
| HTTP và nhận pose trên Pi | `RaspberryPi/Workspace/robot_pi/api/http_server.py`, `robot_pi/pose/pose_intake.py` | `robot_pi/pose/pose_store.py`, `robot_pi/pose/pose_config.py`, `robot_pi/app/pi_service.py`, `RaspberryPi/Workspace/test/test_pose_http.py` |
| Hiệu chuẩn nội tại ngoại tuyến (tham chiếu, không còn nguồn ảnh) | `RaspberryPi/Workspace/robot_pi/diagnostics/calibrate_camera.py`, `robot_pi/vision/camera_intrinsics.py` | `robot_pi/app/paths.py`, `RaspberryPi/Workspace/test/test_camera_intrinsics.py` |
| Pose camera ArUco từ mốc khảo sát (ngoại tuyến, tham chiếu) | `RaspberryPi/Workspace/robot_pi/diagnostics/replay_aruco_pose.py`, `robot_pi/vision/camera_pose.py`, `robot_pi/vision/marker_map.py` | `robot_pi/vision/pose_inputs.py`, `robot_pi/vision/aruco_scan.py`, `RaspberryPi/Workspace/test/test_aruco_camera_pose.py` |
| Bộ lọc vị trí (EKF) trên Pi | `RaspberryPi/Workspace/robot_pi/ekf/ekf_core.py`, `ekf_runner.py` | `ekf_config.py`, `ekf_log.py`, `robot_pi/diagnostics/replay_ekf.py`, `robot_pi/pose/pose_intake.py` (`samples_since`), `robot_pi/app/pi_service.py` (`EkfComponent`), `docs/feature-ekf/ekf-codebase-design.md` |
| Mission và lệnh Pi | `RaspberryPi/Workspace/robot_pi/api/http_server.py`, `robot_pi/mission/mission_store.py`, `robot_pi/app/pi_service.py` | `robot_pi/uart/uart_protocol.py`, `robot_pi/uart/uart_commands.py` |
| Báo cáo cuối mission (CSV, hình, JSON) và tải về PC | `RaspberryPi/Workspace/robot_pi/follower/run_report.py`, `follower/mission_runner.py` (`_publish_report`), `api/http_server.py` (`/v1/mission/runs`), `pc_software/src/autonomous_robot_pc/mission_reports.py` | `follower/run_recorder.py`, `diagnostics/plot_mission_run.py`, `communication/http_client.py` (`list_mission_runs`, `read_mission_run`, `download_mission_file`), `gui.py` (`_poll_mission_reports`), `pc_software/src/autonomous_robot_pc/mission_history_panel.py` và `monitoring/mission_history.py` (bảng lịch sử), `docs/feature-mission-report/deferred-work.md` |
| Chạy xe có thời hạn từ Pi, PWM đã lưu, CSV | `RaspberryPi/Workspace/drive.py`, `robot_pi/drive/runner.py` | `robot_pi/drive/drive_config.py`, `run_log.py`, `sim_serial.py`, `RaspberryPi/Workspace/docs/DRIVE.md`, `RaspberryPi/Workspace/test/test_drive.py` |
| UART, heartbeat, telemetry Pi | `RaspberryPi/Workspace/robot_pi/uart/uart_protocol.py`, `uart_frame.py` | `uart_link.py`, `heartbeat_state.py`, `uart_commands.py`, `uart_telemetry.py` (tốc độ bánh), `uart_imu.py` (gyro) trong cùng thư mục |
| Boot và lệnh STM32 | `stm32_cube_test/Core/Src/main.c`, `App/Src/uart_protocol.c`, `App/Src/motor_cmd.c` | `App/Src/link_watchdog.c`, `App/Src/status.c`, các header tương ứng trong `App/Inc/` |
| Motor, encoder, vòng tốc độ STM32 | `stm32_cube_test/App/Src/app_main.c`, `encoder.c`, `speed_controller.c`, `motor_control.c` | `motor_console.c`, `pid_controller.c`, các header tương ứng trong `App/Inc/` |
| Gyro MPU6050 (gz) từ STM32 lên Pi | `stm32_cube_test/App/Src/mpu6050.c`, `imu_telemetry.c`, `status.c`, `RaspberryPi/Workspace/robot_pi/uart/uart_imu.py` | `stm32_cube_test/App/Src/app_main.c`, `motor_console.c` (lệnh `imu`), `RaspberryPi/Workspace/robot_pi/uart/uart_protocol.py`, `robot_pi/api/http_server.py` (`GET /v1/telemetry/imu`), `docs/feature-imu-gyro/imu-gyro-codebase-design.md`, `docs/adr/0005-imu-on-stm32-gz-over-uart3-ekf-on-pi.md` |
| Giao tiếp PC–Pi–STM32 | `pc_software/src/autonomous_robot_pc/communication/http_client.py`, `RaspberryPi/Workspace/robot_pi/api/http_server.py`, `RaspberryPi/Workspace/robot_pi/uart/uart_protocol.py`, `stm32_cube_test/App/Src/uart_protocol.c` | `RaspberryPi/Workspace/robot_pi/app/pi_service.py`, `stm32_cube_test/App/Src/motor_cmd.c`, `stm32_cube_test/App/Src/status.c` (ACK, tốc độ bánh `0x40/0x41`, IMU `0x42/0x43`) |

## Ranh giới cần giữ đúng

- **Camera nối với PC, không còn trên Pi** (ADR 0004, quyết định D25). Pi không mở camera, không nhận ảnh và các route `/v1/camera/*` trả 404; Pi chỉ nhận Pose xe qua `POST /v1/pose`. Mã camera Pi và công cụ thu ảnh đã bị xóa, xem lại bằng tag git `pre-prune-pi-camera`. Trong `RaspberryPi/Workspace/robot_pi/vision/` còn các công cụ ngoại tuyến (hiệu chuẩn nội tại, pose camera từ mốc) đọc ảnh đã lưu từ trước; chúng không chạy trong service và không có nguồn ảnh mới.
- Hợp đồng gói `POST /v1/pose` và các ngưỡng 300 ms, 2000 ms là **tạm, chưa đo** với Pi, camera và sân thật. Sơ đồ chỉ chứng minh mã, không chứng minh luồng đã chạy trên phần cứng.
- **Bộ lọc vị trí (EKF) chưa có trong sơ đồ.** Mã EKF (ADR 0006, `robot_pi/ekf/`) và route `GET /v1/pose/estimate` được thêm sau commit mà các sơ đồ Pi, tổng quan và giao tiếp ghim, và chưa commit khi viết dòng này. Các sơ đồ đó chưa vẽ EKF; đọc [ekf-codebase-design.md](docs/feature-ekf/ekf-codebase-design.md) và tạo lại sơ đồ khi ghim commit mới.
- **ESP32 không còn được sử dụng.** `esp32_firmware/` và `esp32_test/` chỉ cần đọc cho câu hỏi lịch sử; không đưa vào luồng vận hành hiện tại.
- Map Pi chỉ lấy mã từ `RaspberryPi/Workspace/`. `RaspberryPi/src/robot_pi/` nằm ngoài phạm vi map này; không gộp hai entry point thành một luồng.
- Map STM32 lấy mã từ `stm32_cube_test/`. `stm32_firmware/` nằm ngoài phạm vi map này.
- Map PC lấy mã từ `pc_software/src/autonomous_robot_pc/`. Cấu hình đầu vào nằm ở `config/` nhưng không được vẽ như mã thực thi PC.
- Trong Pi Workspace, `ARM` và `START` chưa có backend điều khiển mission; `STOP` có đường yêu cầu UART. Mission được lưu nhưng chưa tự chạy trên STM32.
- Trong `stm32_cube_test`, `safety_manager.c` và `tof_manager.c` còn TODO. ACK từ UART hoặc motor task không thay thế phép đo bánh đã dừng trên phần cứng thật.

## Cập nhật map

Khi thay đổi entry point, quan hệ gọi, API HTTP, frame UART, trạng thái an toàn hoặc quyền sở hữu dữ liệu, kiểm tra file bị ảnh hưởng và cập nhật JSON cùng HTML Archify liên quan. Ghi lại commit mới khi dẫn chứng đã được xác minh; không gắn dẫn chứng của `HEAD` cho mã chưa commit.
