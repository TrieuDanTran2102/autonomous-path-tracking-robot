# Spec: Bộ lọc vị trí (EKF) hợp nhất pose camera, gyro và tốc độ bánh trên Pi

Status: ready-for-human
Review: ticket 01 đến 05 đã triển khai ngày 2026-12-26 và qua test bằng dữ liệu tổng hợp (xem [workflow.md](workflow.md) và [ekf-codebase-design.md](../../docs/feature-ekf/ekf-codebase-design.md)); **chưa chạy trên xe thật**. Còn việc của người vận hành ở cuối tài liệu này. Các ngưỡng và giá trị nhiễu là **tạm, chưa đo** (ghi rõ ở từng chỗ).

Nguồn quyết định: [ADR 0006](../../docs/adr/0006-ekf-on-pi-gz-as-input-wheel-speed-only.md), [ADR 0005](../../docs/adr/0005-imu-on-stm32-gz-over-uart3-ekf-on-pi.md) (gz, bộ đệm IMU), [ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md) (pose từ PC), [ADR 0003](../../docs/adr/0003-pi-runs-path-tracker.md) (Bộ bám đường chạy trên Pi), [rear-wheel-speed-telemetry-decision](../../docs/feature-path-tracking/rear-wheel-speed-telemetry-decision.md). Thuật ngữ theo [GLOSSARY.md](../../GLOSSARY.md): **Bộ lọc vị trí**, **Pose ước lượng**, **Pose xe**, **Tốc độ yaw (gz)**, **Mẫu IMU**, **Tốc độ bánh**, **Tuổi pose**, **Phiên camera**.

## Problem Statement

Xe có ba nguồn định vị, và mỗi nguồn hỏng theo một cách riêng. **Pose xe** từ camera trên cao ([ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md)) là nguồn duy nhất cho vị trí tuyệt đối, nhưng đến chậm, đến rời rạc và mất khi che marker hay rớt Wi-Fi. **Tốc độ bánh** chỉ có hai bánh sau, khoảng 5 Hz, đã lọc, và sai khi bánh trượt (xe skid-steer 4WD). **Tốc độ yaw (gz)** ở 50 Hz thì mượt nhưng chỉ cho tốc độ quay, nên trôi theo thời gian. Hiện chưa ai hợp nhất ba nguồn này, nên Bộ bám đường sau này sẽ phải tự chọn một nguồn và chịu điểm yếu của nó, và phải nhảy khi camera mất.

## Solution

Một **Bộ lọc vị trí** (EKF) chạy trong tiến trình Pi, cạnh `PoseIntake` và `UartProtocol`. Nó dự đoán bằng gz và vận tốc, cập nhật bằng pose camera và tốc độ bánh, rồi giữ một **Pose ước lượng** liên tục kể cả khi camera mất trong thời gian ngắn. Lần này chỉ xây lõi lọc, đường nối dữ liệu vào, route quan sát `GET /v1/pose/estimate` và log để chỉnh nhiễu. Chưa nối vào dừng khẩn hay Bộ bám đường (chưa có). Thực hiện theo sáu lát cắt, xem [workflow.md](workflow.md).

## User Stories

1. Là người phát triển Bộ bám đường, tôi muốn đọc một **Pose ước lượng** liên tục, để không phải tự xử lý lúc camera mất hay pose nhảy.
2. Là người phát triển Bộ bám đường, tôi muốn biết `usable` và tuổi lần cập nhật camera gần nhất, để quyết định tin ước lượng hay dừng xe.
3. Là người vận hành, tôi muốn heading ước lượng không nhảy khi camera mất vài trăm mili giây, để quan sát xe quay mượt.
4. Là người vận hành, tôi muốn `GET /v1/pose/estimate` trả 204 khi chưa có ước lượng và thấy từng nguồn (gyro, bánh, camera) còn sống hay không, để biết vì sao ước lượng kém.
5. Là người chỉnh nhiễu, tôi muốn log JSONL chứa đầu vào thô (gz, tốc độ bánh, pose, kèm `received_at`) và ước lượng ở 10 Hz, để phát lại ngoại tuyến và chỉnh nhiễu mà không cần chạy lại xe.
6. Là người phát triển EKF, tôi muốn nhận mỗi pose camera đúng một lần, kèm thời gian nhận trên đồng hồ Pi, để cập nhật không trùng hay sót.
7. Là người vận hành, tôi muốn bộ lọc tự khởi tạo lại khi nó lệch khỏi camera quá lâu, để không bị khóa mãi ở trạng thái sai sau một lần mất camera dài.
8. Là người vận hành, tôi muốn MPU6050 vắng mặt hoặc đang hiệu chuẩn lại không làm Bộ lọc vị trí dừng, để xe vẫn có ước lượng (kém hơn) từ camera và bánh.
9. Là người kiểm tra không có xe, tôi muốn test lõi lọc bằng dữ liệu tổng hợp và đồng hồ giả, để không cần Pi hay phần cứng.

## Implementation Decisions

- **Phạm vi:** lõi lọc, đường nối dữ liệu, route quan sát, log chỉnh nhiễu. Không nối vào dừng khẩn hay Bộ bám đường. Không bù độ trễ pose.
- **Trạng thái và mô hình:** `[x, y, θ, v]` trong khung **Bản đồ điều hướng**. Dự đoán: `θ̇ = gz` (gz là đầu vào, giữ giá trị mẫu mới nhất giữa hai mẫu), `ẋ = v·cosθ`, `ẏ = v·sinθ`, `v` là bước ngẫu nhiên (vận tốc không đổi cộng nhiễu quá trình). Không có bias gyro trong trạng thái: STM32 đã trừ bias lúc khởi động và bias trôi chưa đo.
- **Cập nhật pose camera:** phép đo `[x, y, θ]`; hiệu góc chuẩn hóa về (−π, π]. Chỉ mẫu `status = VALID` được dùng. Qua cổng Mahalanobis 3 bậc tự do (ngưỡng khoảng 11,3, tạm). Nếu **5 mẫu VALID liên tiếp** bị cổng loại (tạm) thì khởi tạo lại ước lượng từ pose camera và ghi log.
- **Cập nhật tốc độ bánh:** phép đo của `v` là `(RL + RR) / 2` (m/s). Không suy ω từ hiệu hai bánh (gyro cho ω, bánh trượt khi quay, và `track_width_m` còn `null`). Nhiễu đo tăng khi `|gz|` lớn (trượt ngang).
- **Khởi tạo:** chưa có **Pose ước lượng** cho tới khi có pose `VALID` đầu tiên. Lúc đó x, y, θ lấy từ camera, `v = 0`, hiệp phương sai khởi tạo lấy từ nhiễu đo pose. Gyro và bánh một mình không tạo được vị trí tuyệt đối.
- **Nguồn bị thiếu (mỗi nguồn có cờ riêng):** gyro thiếu (không có mẫu trong 200 ms, vì MPU vắng, đang hiệu chuẩn lại hoặc bộ đệm bị xóa): `θ̇ = 0`, tăng mạnh nhiễu quá trình của θ, giữ θ (không nhảy) và chờ mẫu mới. Bánh thiếu (không có mẫu trong 1000 ms, cùng giới hạn tuổi của `TelemetryAssembler`): bỏ cập nhật `v`, giữ `v`, tăng nhiễu quá trình của `v`. Camera thiếu: chỉ dự đoán.
- **`usable`:** đúng khi đã khởi tạo và lần cập nhật camera được chấp nhận gần nhất cách đây không quá **1000 ms** (tạm, `PI_EKF_*`, xem cấu hình). Quá ngưỡng thì vẫn xuất ước lượng nhưng `usable = false`. Không dùng `pose_timeout_ms = 300` của `PoseIntake`, vì mục đích của bộ lọc là lấp khoảng trống camera.
- **Thời gian:** dùng thời điểm Pi nhận (`time.monotonic()`) cho cả ba nguồn; không dùng `capture_time_ms` của PC. Không bù độ trễ camera trong bản này (ở 0,30 m/s, 100 ms trễ khoảng 3 cm). Log độ trễ để đo trước khi bù.
- **Nhịp và thứ tự:** vòng lọc chạy theo bộ đếm 50 Hz (20 ms), không theo mẫu IMU. Mỗi vòng lấy mọi sự kiện mới (gz, pose, tốc độ bánh), gộp và sắp theo `received_at`, dự đoán đến thời điểm của từng sự kiện trước khi áp dụng nó. Nếu vòng lọc trễ quá bộ đệm IMU (256 mẫu, khoảng 5 giây) thì ghi cảnh báo mất mẫu và tiếp tục.
- **Nối pose vào lọc:** `PoseIntake` hiện chỉ giữ mẫu mới nhất và không lộ `received_at`. Thêm một bộ đệm vòng (khoảng 128 mẫu) cho các mẫu `VALID` đã chấp nhận, mỗi mẫu có `sample_id` không bao giờ dùng lại, `received_at` (đồng hồ Pi), `camera_session_epoch`, pose và `quality`, cùng `samples_since(sample_id)` giống `UartProtocol.imu_samples_since`. Không đổi câu trả lời hiện có của `GET /v1/pose`.
- **Đổi Phiên camera không reset lọc:** một **Phiên camera** mới không có nghĩa là Mission mới và không có nghĩa là camera đã dịch chỗ (camera cố định trên cao). Cổng Mahalanobis và cơ chế khởi tạo lại sau 5 mẫu bị loại xử lý mọi dịch chuyển bất thường.
- **Mã:** package mới `RaspberryPi/Workspace/robot_pi/ekf/`, tên file gợi ý: lõi lọc thuần (predict/update, không I/O, không đồng hồ, test bằng dữ liệu tổng hợp), cấu hình (nhiễu và ngưỡng, đọc từ biến môi trường theo mẫu `pose_config.py`, giá trị sai làm Pi từ chối khởi động với lý do rõ), bộ gộp sự kiện và vòng lọc, bộ ghi log. **Python chuẩn, không numpy** và không thêm phụ thuộc: ma trận 4×4 đủ nhanh ở 50 Hz trên Pi 4. Một `Component` mới trong `pi_service.py` (như `PoseComponent`), lỗi của lọc không được làm Pi dừng và không đổi an toàn motor.
- **Giá trị nhiễu:** chỉ dùng số đã đo khi có (gz đứng yên khoảng ±0,002 rad/s, theo spec IMU), còn lại là giá trị tạm, đánh dấu "chưa chỉnh" trong cấu hình và trong tài liệu. Không tự gán covariance từ `quality`. Bổ sung khi triển khai: thêm `heading_drift_noise_rad_s` (0,03, tạm) vì nhiễu đứng yên một mình làm lọc quá tin gyro (bias 0,05 rad/s làm heading lệch tới 0,14 rad dù có camera 10 Hz).
- **HTTP:** `GET /v1/pose/estimate` cần token như các route khác, 204 khi chưa khởi tạo, và phải có trong `RaspberryPi/Workspace/docs/ENDPOINTS.md` (`test_endpoints_doc.py` bắt buộc). Trả `x_m`, `y_m`, `heading_rad`, `v_mps`, `usable`, `age_ms` (tuổi lần dự đoán gần nhất), `camera_age_ms` (tuổi lần cập nhật camera gần nhất) và `sources: {gyro, wheel, camera}`. **Không có σ trên HTTP** (phụ thuộc nhiễu chưa đo, dễ đọc nhầm thành độ tin cậy thật); σ chỉ nằm trong log. Trong tiến trình, Bộ bám đường sau này đọc thẳng đối tượng ước lượng, không qua HTTP.
- **Log chỉnh nhiễu:** JSONL có giới hạn dung lượng, mỗi lỗi ghi file được nuốt và ghi log một lần theo mẫu `PoseStore`, không bao giờ làm lọc lỗi. Chứa đầu vào thô (gz, tốc độ bánh, pose, kèm `received_at`) và ước lượng ở 10 Hz. Đặt ngoài cây mã nguồn, cạnh `pose_sessions/`.
- **Dấu:** gz dương khi xe quay trái. Nếu phần cứng cho thấy pose heading và gz ngược dấu, sửa bằng một hệ số dấu cấu hình trong Bộ lọc vị trí, không sửa firmware.

## Testing Decisions

- Lõi lọc: dữ liệu tổng hợp với đồng hồ và mô phỏng xe giả, kiểm hành vi quan sát được: heading liên tục khi mất camera, hội tụ về pose camera, cổng loại phép đo lạ, khởi tạo lại sau 5 mẫu bị loại, nguồn thiếu giữ θ và `v` đúng quy tắc, `usable` đổi đúng tại 1000 ms, chuẩn hóa góc qua ±π, sắp xếp sự kiện theo `received_at`. Không test chi tiết nội bộ của ma trận.
- Bộ đệm `samples_since` của `PoseIntake`: sót/trùng, vòng đầy, `sample_id` không dùng lại, không đổi `GET /v1/pose`.
- Route: có/không token, 204 khi chưa khởi tạo, các trường, `test_endpoints_doc.py`.
- Log: giới hạn dung lượng, lỗi ghi file không làm lọc lỗi.
- Phần cứng (người vận hành làm, test host không thay được): (1) quay trái bằng tay thì `heading_rad` từ pose và `yaw_rate_rad_s` từ gz cùng tăng, gồm xác nhận hệ tọa độ sàn (`pixel_to_world`) là hệ phải; (2) đẩy xe tiến thì `RL + RR` dương; (3) trên xe có motor chạy, gz và tốc độ bánh đủ sạch để lọc ổn định; (4) đo độ trễ pose thực để quyết định có bù trễ không.

## Out of Scope

| Mục | Quyết định hiện tại | Mở lại khi |
| --- | --- | --- |
| Nối ước lượng vào dừng khẩn hoặc Bộ bám đường | Chưa làm; chưa có Bộ bám đường. | Bộ bám đường được triển khai ([ADR 0003](../../docs/adr/0003-pi-runs-path-tracker.md)). |
| Bù độ trễ pose (giữ lịch sử, cập nhật rồi tính lại) | Không bù. Log đo độ trễ trước. | Số đo cho thấy độ trễ gây sai số đáng kể ở tốc độ chạy thật. |
| Bias gyro trong trạng thái lọc | Không có; bias do STM32 đo lúc khởi động. | Đo thấy bias trôi đáng kể (xem [deferred-work](../../docs/feature-imu-gyro/deferred-work.md)). |
| σ (độ bất định) trên HTTP | Chỉ ghi trong log. | Nhiễu đã đo và có người dùng cần độ tin cậy thật. |
| Timestamp STM32 trên dây | Pi gán lúc nhận. | Đo thấy sai số đồng bộ gyro, bánh, pose là nguồn lỗi chính. |
| ω từ hiệu tốc độ hai bánh | Không dùng. | Cần ω khi gyro hỏng, và đã đo `track_width_m` cùng độ trượt. |
| Hiển thị ước lượng trên dashboard PC | Chưa làm; xem bằng route Pi. | Cần xem trực quan. |
| numpy hoặc thư viện lọc ngoài | Không dùng. | Trạng thái lớn hơn nhiều so với 4 hoặc cần tốc độ hơn. |

## Further Notes

- Chưa có số đo phần cứng nào về nhiễu pose, nhiễu tốc độ bánh, độ trễ pose, hay bias trôi. Mọi giá trị trong cấu hình ngoài gz đứng yên là tạm.
- Chưa kiểm chứng: hệ tọa độ sàn của PC (`pixel_to_world`) là hệ phải, nên `heading_rad = atan2(dy, dx)` tăng khi quay ngược chiều kim đồng hồ. Mã `aruco_localizer.py` dùng quy ước đó cho offset "left", nhưng không chứng minh được chiều trục y.
- Chưa kiểm chứng: `RaspberryPi/Workspace/venv` mà mình thấy chỉ có flask, click, werkzeug, itsdangerous (không có numpy). Pi thật có thể khác, nhưng không còn quan trọng vì đã chọn Python chuẩn.
- Chưa kiểm chứng: độ trễ do bộ lọc của encoder lên tốc độ bánh (đã lọc, khoảng 5 Hz); có thể lệch pha so với gz và pose.
- Bộ đệm IMU bị xóa mỗi lần STM32 hiệu chuẩn lại, nên bộ lọc phải chịu mất gz đột ngột (user story 8).

## Việc còn lại cho người vận hành

Test host không thay được các việc sau; làm trên xe thật rồi ghi kết quả vào đây.

1. Quay xe sang trái bằng tay (motor tắt): `heading_rad` từ `GET /v1/pose` và `yaw_rate_rad_s` từ `GET /v1/telemetry/imu` phải **cùng tăng**. Nếu ngược nhau, đặt `PI_EKF_GYRO_SIGN=-1`. Đồng thời xác nhận hệ tọa độ sàn của PC (`pixel_to_world`) là hệ phải.
2. Đẩy xe tiến bằng tay: `RL + RR` trong `GET /v1/telemetry/motors` dương.
3. Chạy xe với motor bật: gz và tốc độ bánh đủ sạch để `GET /v1/pose/estimate` ổn định (`usable` đúng, heading không rung).
4. Chạy xe với log bật (`ekf_runs/`), rồi phát lại bằng `python -m robot_pi.diagnostics.replay_ekf <ekf.jsonl> --lag-scan` để đo độ trễ pose (cần xe đổi tốc độ hoặc tốc độ quay) và chỉnh nhiễu bằng `--set`. Số đo này quyết định có cần bù độ trễ pose hay không.
5. Thay các giá trị tạm bằng số đo: 1000 ms (`pose_max_age_ms`), 11,34 (`gate_chi2`), 5 mẫu (`gate_reset_count`) và các nhiễu trong bảng cấu hình của [ekf-codebase-design.md](../../docs/feature-ekf/ekf-codebase-design.md).
