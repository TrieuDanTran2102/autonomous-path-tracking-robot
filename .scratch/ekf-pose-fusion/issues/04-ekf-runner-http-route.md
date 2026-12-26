# 04: Vòng lọc trong pi_service và route GET /v1/pose/estimate

**What to build:** Nối lõi vào dữ liệu thật trên Pi. Một component chạy vòng lọc 50 Hz, gộp gz, pose và tốc độ bánh theo `received_at`, và route quan sát `GET /v1/pose/estimate`. Lát cắt này cho người vận hành thấy **Pose ước lượng** chạy trên xe, chưa điều khiển gì.

**Parent:** [spec.md](../spec.md)

**Blocked by:** [01](01-pose-intake-sample-buffer.md) — có `samples_since` của pose; [03](03-ekf-wheel-speed-sources-recovery.md) — lõi đủ hành vi.

**Status:** ready-for-agent

- [x] Component mới trong `robot_pi/app/pi_service.py` (như `PoseComponent`, có `start/health/stop`), chạy vòng lọc ở 50 Hz bằng bộ đếm riêng, không theo mẫu IMU. Lỗi của lọc không làm Pi dừng và không đổi an toàn motor: `essential_when` trả `False`, `health()` không báo hỏng. Khi UART không mở được, lọc vẫn chạy chỉ với camera.
- [x] Mỗi vòng đọc `UartProtocol.imu_samples_since(last_id)`, `PoseIntake.samples_since(last_id)` và mẫu tốc độ bánh mới (theo `sample_id` của `TelemetryAssembler`, không xử lý một mẫu hai lần), gộp thành một danh sách sắp theo `received_at`, dự đoán đến từng thời điểm trước khi áp dụng sự kiện. Mất mẫu IMU (khoảng trống `sample_id`) ghi cảnh báo và tiếp tục.
- [x] Mẫu IMU bị xóa vì STM32 hiệu chuẩn lại (trạng thái 0 hoặc 1) thì lọc giữ θ và chờ mẫu mới (đã xử lý ở lõi), không dừng.
- [x] Route `GET /v1/pose/estimate` cần token Bearer, trả 204 khi chưa khởi tạo, ngược lại JSON `x_m`, `y_m`, `heading_rad`, `v_mps`, `usable`, `age_ms`, `camera_age_ms`, `sources: {gyro, wheel, camera}`. **Không có σ.** Route được nối trong `HttpComponent` bằng một hàm đọc như `read_imu_telemetry`, không import trực tiếp lõi vào `http_server.py`.
- [x] `RaspberryPi/Workspace/docs/ENDPOINTS.md` có mục route mới (`test_endpoints_doc.py` bắt buộc), ghi rõ các ngưỡng tạm và rằng `usable` không thay `usable` của `GET /v1/pose`.
- [x] Test với đồng hồ và nguồn giả: vòng lọc xử lý mỗi sự kiện một lần, gộp đúng thứ tự `received_at` giữa ba nguồn, vòng trễ mất mẫu IMU thì ghi cảnh báo và tiếp tục, route có/không token, 204 trước khi khởi tạo, các trường đúng sau pose đầu, `usable=false` sau 1000 ms không có pose. Các test Pi cũ (`test_pose_http`, `test_imu_telemetry`, `test_endpoints_doc`) vẫn qua.

## Ghi chú khi triển khai

- Tốc độ bánh lấy từ `UartProtocol.read_motor_telemetry()`, `received_at = bây giờ − age_ms/1000` (độ phân giải 1 ms), vì `TelemetryAssembler` chỉ lộ mẫu mới nhất. Khi ACK heartbeat offline, `PiService.wait` xóa bộ đệm IMU và bánh nên lọc chạy chỉ với camera.
- Khóa `PI_EKF_*` được đăng ký vào `CONFIG_KEYS` của `main_config.py` để đặt được trong `main.env`; không có thì `main.env` chứa chúng sẽ bị từ chối khi khởi động.
- `test_pi_lifecycle.py` ghim danh sách component, đã thêm `ekf`.
