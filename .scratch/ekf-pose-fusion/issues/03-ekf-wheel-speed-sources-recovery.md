# 03: Tốc độ bánh, nguồn thiếu, cổng loại và tự phục hồi

**What to build:** Hoàn thiện lõi lọc: cập nhật `v` bằng tốc độ bánh sau, xử lý đúng khi mỗi nguồn thiếu, loại pose lạ, và tự khởi tạo lại khi lọc lệch khỏi camera. Sau lát cắt này, lõi cho đủ hành vi của spec; chưa có luồng dữ liệu thật (sang 04).

**Parent:** [spec.md](../spec.md)

**Blocked by:** [02](02-ekf-core-gyro-camera.md) — lõi dự đoán và cập nhật pose đã có.

**Status:** ready-for-agent

- [x] `update_wheel_speed(left_mps, right_mps, at)` cập nhật `v` bằng `(RL + RR) / 2`. Không suy ω từ hiệu hai bánh. Nhiễu đo tăng khi `|gz|` lớn (bánh trượt ngang khi xe quay).
- [x] Mỗi nguồn có tuổi mẫu cuối và cờ: gyro thiếu khi không có mẫu trong 200 ms; bánh thiếu khi không có mẫu trong 1000 ms; camera thiếu khi không có cập nhật được chấp nhận. Gyro thiếu thì `θ̇ = 0`, tăng mạnh nhiễu quá trình của θ, **giữ θ** (không nhảy) và chờ mẫu mới. Bánh thiếu thì giữ `v` và tăng nhiễu quá trình của `v`. Camera thiếu thì chỉ dự đoán.
- [x] Pose chỉ được dùng khi `status = VALID` (điều này đã thỏa ở 01; lõi nhận thêm pose từ bên ngoài nên vẫn bỏ qua đầu vào không hợp lệ hoặc không hữu hạn). Phép đo qua cổng Mahalanobis 3 bậc tự do, ngưỡng cấu hình mặc định khoảng 11,3 (tạm, chưa đo).
- [x] Khi **5 pose VALID liên tiếp** bị cổng loại (số cấu hình, tạm), lõi khởi tạo lại từ pose camera như lúc khởi tạo, ghi một dòng log, và đặt một cờ để bên ngoài biết đã khởi tạo lại. Một pose được chấp nhận ở giữa đặt bộ đếm về 0.
- [x] `usable` đúng khi đã khởi tạo và lần cập nhật camera được chấp nhận gần nhất không quá 1000 ms (cấu hình, tạm). Quá ngưỡng thì vẫn xuất ước lượng nhưng `usable = false`. Không dùng `pose_timeout_ms` (300 ms) của `PoseIntake`.
- [x] Test thuần: bánh kéo `v` về giá trị đúng, xe quay gắt không tin bánh quá mức, gz mất thì θ không nhảy và nhiễu θ tăng, bánh mất thì `v` được giữ và nhiễu `v` tăng, pose lạ bị loại, 5 pose liên tiếp bị loại thì khởi tạo lại và ước lượng khớp lại camera, `usable` đổi đúng tại 1000 ms, và mất camera 1 giây không làm θ trôi quá một ngưỡng hợp lý với gz sạch.
