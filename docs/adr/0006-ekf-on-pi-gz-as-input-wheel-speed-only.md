# EKF trên Pi: gz là đầu vào dự đoán, tốc độ bánh chỉ cho v, thời gian theo đồng hồ nhận

**Bộ lọc vị trí** là một EKF bốn trạng thái `[x, y, θ, v]` chạy trong tiến trình Pi, cạnh `PoseIntake` và `UartProtocol` ([ADR 0003](0003-pi-runs-path-tracker.md), [ADR 0005](0005-imu-on-stm32-gz-over-uart3-ekf-on-pi.md)). **Tốc độ yaw (gz)** là đầu vào của bước dự đoán (`θ̇ = gz`), không phải phép đo. **Pose xe** từ camera ([ADR 0004](0004-overhead-camera-pc-computes-pose.md)) cập nhật `x, y, θ`. **Tốc độ bánh** chỉ cập nhật `v`, qua `(RL + RR) / 2`; ω không được suy từ hiệu hai bánh. Cả ba nguồn dùng thời điểm Pi nhận (`time.monotonic()`); riêng pose camera được coi là xảy ra sớm hơn một độ trễ đã đo (`pose_delay_ms`, mặc định 150 ms), và bộ lọc áp nó vào quá khứ rồi tính lại các sự kiện sau đó (xem phần Cập nhật bên dưới). Kết quả là **Pose ước lượng**, mà **Bộ bám đường** sau này đọc thay cho **Pose xe**. Lõi lọc viết bằng Python chuẩn, không numpy.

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
- Bản đầu không bù độ trễ pose. Đã mở lại sau khi đo (xem Cập nhật bên dưới).
- Pose camera chưa có covariance (không tự gán từ `quality`), nên nhiễu của phép đo pose là tham số cấu hình tạm. σ của ước lượng chỉ nằm trong log, không trên HTTP.
- Bộ lọc phải chịu mất gz đột ngột: bộ đệm IMU bị xóa mỗi khi STM32 hiệu chuẩn lại hoặc mất MPU.
- Dấu: gz dương khi quay trái và `heading_rad` phải tăng theo cùng chiều. Nếu phần cứng cho thấy ngược nhau thì sửa bằng một hệ số dấu trong cấu hình Bộ lọc vị trí, không sửa firmware.
- Spec và các quyết định chi tiết: [.scratch/ekf-pose-fusion/spec.md](../../.scratch/ekf-pose-fusion/spec.md).

## Cập nhật 2026-12-27: bù độ trễ pose

Ba lượt quay tay (60 đến 89 giây, camera luôn thấy Marker xe) được phát lại bằng `replay_ekf --lag-scan`. Cả ba cho `rms_heading` nhỏ nhất ở **150 ms**; số pose bị cổng loại giảm 60 đến 80% (38 → 11, 24 → 5, 28 → 10) và `rms_heading` giảm 14 đến 27%. Khi chưa bù, lọc khởi tạo lại 5 đến 6 lần mỗi phút trong lúc quay.

Quyết định: **bù độ trễ.** Mẫu pose được áp tại `received_at − pose_delay_ms`; bộ lọc giữ một nhật ký ngắn các sự kiện đã áp (độ trễ cộng 0,5 giây) cùng trạng thái ngay trước mỗi sự kiện, quay lại trạng thái trước pose, áp pose rồi phát lại gz và tốc độ bánh sau đó. Kết quả giống hệt việc sắp mọi sự kiện theo thời điểm thật rồi lọc một lần (đã kiểm). Chỉ pose bị dịch; gz và tốc độ bánh vẫn dùng thời điểm Pi nhận.

- Đây là độ trễ **tương đối** giữa pose và gz, không phải độ trễ tuyệt đối của camera, và là một hằng số cấu hình. Nó có thể đổi khi đổi camera, độ phơi sáng hay tải PC, nên đo lại bằng `--lag-scan` sau mỗi thay đổi đó.
- Số đo lấy từ chuyển động quay tay, chưa phải xe có motor chạy (bước 4).
- Nhật ký vẫn ghi pose tại thời điểm nhận (không dịch), để `replay_ekf` và `--lag-scan` đọc được cả log cũ lẫn mới; `replay_ekf` tự áp `pose_delay_ms` trong cấu hình đã ghi.
- `camera_age_ms` và `usable` giờ tính từ lúc camera thấy xe (sớm hơn lúc nhận một độ trễ), nên `usable` tắt sớm hơn 150 ms so với trước.
- Mỗi pose đến làm lọc phát lại vài chục sự kiện (khoảng 150 ms gz ở 50 Hz); chi phí này nằm trong ngân sách của vòng 20 ms trên Pi nhưng chưa đo thời gian chạy thật trên Pi.
