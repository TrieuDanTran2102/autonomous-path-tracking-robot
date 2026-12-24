# Source map

Mục lục này giúp agent chọn một lát cắt mã nguồn trước khi đọc file. Các sơ đồ Archify cũ ghim tại commit `0364f4416eeafa7cbd261970652ee513d6edfc60`; sơ đồ thu ảnh ArUco ghim tại `3a4856a1f2494a67265bf6cc953e1a9c2a1e87d9`. Nếu `HEAD` hoặc working tree đã thay đổi, kiểm tra lại những file liên quan tới task trước khi tin vào một mũi tên hay kết luận trong sơ đồ.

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
| Thu ảnh ArUco | [Dashboard chụp ảnh PC–Pi](documents/diagrams/source_map/capture.architecture.html) | `documents/diagrams/source_map/capture.architecture.json` |

## Chọn file theo task

| Task | Đọc trước | Mở tiếp khi cần |
| --- | --- | --- |
| Khởi động, GUI, trạng thái PC | `pc_software/src/autonomous_robot_pc/main.py`, `gui.py` | `communication/connection_service.py`, `communication/http_client.py`, `monitoring/dashboard.py` trong cùng package |
| Ảnh và ArUco từ Pi trên PC | `pc_software/src/autonomous_robot_pc/camera/pi_camera.py`, `camera/pi_aruco.py` | `communication/http_client.py`, `gui.py` |
| Công cụ thu ảnh ArUco | `pc_software/src/autonomous_robot_pc/capture_main.py`, `capture_window.py` | `camera/camera_view.py`, `camera/pi_camera.py`, `communication/http_client.py`, `connection_panel.py` |
| Waypoint và pose demo PC | `pc_software/src/autonomous_robot_pc/gui.py`, `path/csv_io.py`, `path/path_validation.py` | `camera/aruco_localizer.py`, `camera/pose_filter.py`, `camera/pose_stream.py`, `monitoring/logger.py`; pose PC thuộc luồng demo |
| Khởi động và sức khỏe Pi | `RaspberryPi/Workspace/main.py`, `robot_pi/app/pi_service.py` | `robot_pi/app/main_config.py`, `robot_pi/app/shutdown.py` |
| HTTP, camera và ArUco Pi | `RaspberryPi/Workspace/robot_pi/api/http_server.py`, `robot_pi/camera/camera_service.py` | `robot_pi/vision/aruco_observations.py`, `robot_pi/app/pi_service.py` |
| Lưu ảnh PNG/JSON trên Pi | `RaspberryPi/Workspace/robot_pi/camera/capture_archive.py`, `robot_pi/api/http_server.py` | `robot_pi/app/pi_service.py`, `robot_pi/app/paths.py` |
| Hiệu chuẩn nội tại camera offline trên Pi | `RaspberryPi/Workspace/robot_pi/diagnostics/calibrate_camera.py`, `robot_pi/vision/camera_intrinsics.py` | `robot_pi/camera/capture_archive.py` (định dạng PNG/JSON), `robot_pi/app/paths.py`, `RaspberryPi/Workspace/test/test_camera_intrinsics.py` |
| Pose camera ArUco từ mốc khảo sát | `RaspberryPi/Workspace/robot_pi/diagnostics/replay_aruco_pose.py`, `robot_pi/vision/camera_pose.py`, `robot_pi/vision/marker_map.py` | `robot_pi/vision/pose_inputs.py`, `robot_pi/vision/aruco_pose_log.py`, `robot_pi/vision/aruco_observations.py`, `robot_pi/app/pi_service.py`, `RaspberryPi/Workspace/test/test_aruco_camera_pose.py` |
| Mission và lệnh Pi | `RaspberryPi/Workspace/robot_pi/api/http_server.py`, `robot_pi/mission/mission_store.py`, `robot_pi/app/pi_service.py` | `robot_pi/uart/uart_protocol.py`, `robot_pi/uart/uart_commands.py` |
| UART, heartbeat, telemetry Pi | `RaspberryPi/Workspace/robot_pi/uart/uart_protocol.py`, `uart_frame.py` | `uart_link.py`, `heartbeat_state.py`, `uart_commands.py`, `uart_telemetry.py` trong cùng thư mục |
| Boot và lệnh STM32 | `stm32_cube_test/Core/Src/main.c`, `App/Src/uart_protocol.c`, `App/Src/motor_cmd.c` | `App/Src/link_watchdog.c`, `App/Src/status.c`, các header tương ứng trong `App/Inc/` |
| Motor, encoder, vòng tốc độ STM32 | `stm32_cube_test/App/Src/app_main.c`, `encoder.c`, `speed_controller.c`, `motor_control.c` | `motor_console.c`, `pid_controller.c`, các header tương ứng trong `App/Inc/` |
| Giao tiếp PC–Pi–STM32 | `pc_software/src/autonomous_robot_pc/communication/http_client.py`, `RaspberryPi/Workspace/robot_pi/api/http_server.py`, `RaspberryPi/Workspace/robot_pi/uart/uart_protocol.py`, `stm32_cube_test/App/Src/uart_protocol.c` | `RaspberryPi/Workspace/robot_pi/app/pi_service.py`, `stm32_cube_test/App/Src/motor_cmd.c`, `stm32_cube_test/App/Src/status.c` |

## Ranh giới cần giữ đúng

- **ESP32 không còn được sử dụng.** `esp32_firmware/` và `esp32_test/` chỉ cần đọc cho câu hỏi lịch sử; không đưa vào luồng vận hành hiện tại.
- Map Pi chỉ lấy mã từ `RaspberryPi/Workspace/`. `RaspberryPi/src/robot_pi/` nằm ngoài phạm vi map này; không gộp hai entry point thành một luồng.
- Map STM32 lấy mã từ `stm32_cube_test/`. `stm32_firmware/` nằm ngoài phạm vi map này.
- Map PC lấy mã từ `pc_software/src/autonomous_robot_pc/`. Cấu hình đầu vào nằm ở `config/` nhưng không được vẽ như mã thực thi PC.
- Trong Pi Workspace, `ARM` và `START` chưa có backend điều khiển mission; `STOP` có đường yêu cầu UART. Mission được lưu nhưng chưa tự chạy trên STM32.
- Trong `stm32_cube_test`, `safety_manager.c` và `tof_manager.c` còn TODO. ACK từ UART hoặc motor task không thay thế phép đo bánh đã dừng trên phần cứng thật.

## Cập nhật map

Khi thay đổi entry point, quan hệ gọi, API HTTP, frame UART, trạng thái an toàn hoặc quyền sở hữu dữ liệu, kiểm tra file bị ảnh hưởng và cập nhật JSON cùng HTML Archify liên quan. Ghi lại commit mới khi dẫn chứng đã được xác minh; không gắn dẫn chứng của `HEAD` cho mã chưa commit.
