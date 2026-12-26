# EKF trên Pi: gz là đầu vào dự đoán, tốc độ bánh chỉ cho v, thời gian theo đồng hồ nhận

**Bộ lọc vị trí** là một EKF bốn trạng thái `[x, y, θ, v]` chạy trong tiến trình Pi, cạnh `PoseIntake` và `UartProtocol` ([ADR 0003](0003-pi-runs-path-tracker.md), [ADR 0005](0005-imu-on-stm32-gz-over-uart3-ekf-on-pi.md)). **Tốc độ yaw (gz)** là đầu vào của bước dự đoán (`θ̇ = gz`), không phải phép đo. **Pose xe** từ camera ([ADR 0004](0004-overhead-camera-pc-computes-pose.md)) cập nhật `x, y, θ`. **Tốc độ bánh** chỉ cập nhật `v`, qua `(RL + RR) / 2`; ω không được suy từ hiệu hai bánh. Cả ba nguồn dùng thời điểm Pi nhận (`time.monotonic()`) và bản đầu không bù độ trễ pose. Kết quả là **Pose ước lượng**, mà **Bộ bám đường** sau này đọc thay cho **Pose xe**. Lõi lọc viết bằng Python chuẩn, không numpy.

Quyết định này **có thể thay đổi**: nhiễu, ngưỡng và độ trễ chưa được đo, và các điểm bên dưới chọn đơn giản nhất đủ cho giai đoạn đầu.

## Considered Options

- **gz là phép đo của θ̇ (trạng thái `[x, y, θ, θ̇, v]`):** hợp nhất đúng hơn khi gz nhiễu, nhưng thêm một trạng thái và phải tin mô hình quay không đổi. gz ở 50 Hz mượt hơn nhiều so với bất cứ mô hình nào của ta, nên dùng làm đầu vào là đủ.
- **Suy ω từ hiệu tốc độ hai bánh sau để làm phép đo thứ hai của θ̇:** thêm một nguồn độc lập, nhưng xe skid-steer 4WD trượt khi quay, chỉ có encoder hai bánh sau, và `track_width_m` còn `null`. Hoãn.
- **Thêm bias gyro vào trạng thái:** bù được trôi, nhưng STM32 đã trừ bias lúc khởi động và độ trôi chưa được đo, nên chỉ làm lọc khó chỉnh hơn. Hoãn cho tới khi có số đo.
- **Dùng `capture_time_ms` của PC hoặc timestamp STM32 và bù độ trễ:** chính xác hơn trên lý thuyết, nhưng đồng hồ PC và Pi không so trực tiếp được, STM32 không gửi timestamp, và độ trễ thật chưa đo. Hoãn, nhưng log đầu vào thô (có `received_at`) để đo trước.
- **numpy:** tiện hơn, nhưng service Pi hiện không phụ thuộc numpy; ma trận 4×4 đủ nhanh ở 50 Hz bằng Python chuẩn.
- **Chạy EKF trên STM32 hoặc PC:** STM32 không có pose camera, PC không có gz và odometry ở gần; chỉ Pi đã nhận cả ba ([ADR 0005](0005-imu-on-stm32-gz-over-uart3-ekf-on-pi.md)).

## Consequences

- `PoseIntake` phải lộ từng mẫu `VALID` cùng `received_at` qua một bộ đệm vòng có `sample_id` không dùng lại (`samples_since`), vì `snapshot()` chỉ có mẫu mới nhất. Bộ đệm này không đổi câu trả lời của `GET /v1/pose`.
- Gyro hay bánh thiếu thì lọc vẫn chạy: gz thiếu thì giữ θ và tăng nhiễu của θ, bánh thiếu thì giữ `v` và tăng nhiễu của `v`. Mất camera chỉ dự đoán. `usable` chỉ đúng khi lần cập nhật camera được chấp nhận gần nhất không quá 1000 ms (tạm). Mỗi nguồn có cờ riêng.
- Chỉ pose `VALID` qua cổng Mahalanobis (khoảng 11,3) mới cập nhật. Sau 5 mẫu `VALID` liên tiếp bị loại, lọc khởi tạo lại từ camera. Cả ba ngưỡng là số tạm, chưa đo.
- Một **Phiên camera** mới không reset lọc: camera cố định trên cao, nên cùng khung tọa độ. Đổi chỗ camera hay hiệu chuẩn lại là việc của cổng loại và khởi tạo lại.
- Không bù độ trễ nghĩa là ước lượng tụt sau xe thật một khoảng bằng độ trễ pose nhân vận tốc (ví dụ 3 cm ở 100 ms và 0,30 m/s). Điều này chấp nhận được cho giai đoạn đầu; mở lại khi đo thấy sai số đáng kể.
- Pose camera chưa có covariance (không tự gán từ `quality`), nên nhiễu của phép đo pose là tham số cấu hình tạm. σ của ước lượng chỉ nằm trong log, không trên HTTP.
- Bộ lọc phải chịu mất gz đột ngột: bộ đệm IMU bị xóa mỗi khi STM32 hiệu chuẩn lại hoặc mất MPU.
- Dấu: gz dương khi quay trái và `heading_rad` phải tăng theo cùng chiều. Nếu phần cứng cho thấy ngược nhau thì sửa bằng một hệ số dấu trong cấu hình Bộ lọc vị trí, không sửa firmware.
- Spec và các quyết định chi tiết: [.scratch/ekf-pose-fusion/spec.md](../../.scratch/ekf-pose-fusion/spec.md).
