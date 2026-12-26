# 02: Lõi lọc dự đoán bằng gz và cập nhật bằng pose camera

**What to build:** Lõi của **Bộ lọc vị trí**, không I/O, không đồng hồ, viết bằng Python chuẩn. Lát cắt này đã cho heading ước lượng liên tục khi camera mất: dự đoán `θ̇ = gz` cùng `v`, cập nhật bằng pose camera, và khởi tạo từ pose `VALID` đầu tiên. Chưa có tốc độ bánh và chưa có quy tắc nguồn thiếu (sang 03).

**Parent:** [spec.md](../spec.md)

**Blocked by:** không (độc lập với 01; lõi chỉ nhận dữ liệu qua tham số).

**Status:** ready-for-agent

- [x] Package mới `RaspberryPi/Workspace/robot_pi/ekf/`. Lõi giữ trạng thái `[x, y, θ, v]` và ma trận hiệp phương sai 4×4, **không import `time`, `threading`, UART hay HTTP**, và **không dùng numpy** (không thêm phụ thuộc cho service Pi).
- [x] Giao diện nhỏ: tạo lõi từ cấu hình nhiễu, `predict(to_time)` đến một thời điểm cho trước, `update_yaw_rate(gz, at)` đặt giá trị gz giữ cho các bước dự đoán sau, `update_pose(x, y, heading, at)`, và đọc trạng thái hiện tại. Thời gian là số giây do bên gọi cấp (đồng hồ Pi).
- [x] Chưa khởi tạo cho tới khi `update_pose` đầu tiên: lúc đó x, y, θ lấy từ pose, `v = 0`, hiệp phương sai khởi tạo lấy từ nhiễu đo pose. Trước đó đọc trạng thái trả "chưa có", không phải số 0.
- [x] Dự đoán: `θ̇ = gz`, `ẋ = v·cosθ`, `ẏ = v·sinθ`, `v` là bước ngẫu nhiên. θ luôn được chuẩn hóa về (−π, π]. Cập nhật pose dùng hiệu góc chuẩn hóa, nên heading không nhảy khi qua ±π.
- [x] Cấu hình nhiễu và hệ số dấu của gz (mặc định +1) trong file cấu hình riêng, đọc từ biến môi trường theo mẫu `pose_config.py`; giá trị không phải số dương làm Pi từ chối khởi động với lý do rõ. Mỗi giá trị chưa đo được đánh dấu "tạm, chưa chỉnh" trong chú thích; chỉ nhiễu gz đứng yên (khoảng ±0,002 rad/s) là số đã đo.
- [x] Test thuần, dữ liệu tổng hợp từ một mô phỏng xe giả: xe đứng yên thì ước lượng đứng yên; xe quay đều với gz đúng thì heading bám theo và không nhảy khi camera mất vài trăm ms; pose camera kéo ước lượng về giá trị đúng khi gz có sai số hằng; heading qua ±π không nhảy; khởi tạo đúng từ pose đầu; hệ số dấu −1 đảo hướng quay. Chỉ test hành vi quan sát được, không kiểm chi tiết nội bộ của ma trận.

## Ghi chú khi triển khai

- Thêm `heading_drift_noise_rad_s` (0,03, tạm) ngoài nhiễu gz đứng yên đã đo (0,002). Chỉ dùng nhiễu đứng yên thì lọc quá tin gyro: trong test, bias gz 0,05 rad/s làm heading lệch tới 0,14 rad dù camera 10 Hz kéo về. Mặc định này chưa chỉnh trên xe.
- Một mẫu gz chỉ có hiệu lực từ lúc nhận, và chỉ tối đa 200 ms (`gyro_max_age_s`); quá hạn coi như thiếu (xem ticket 03).
