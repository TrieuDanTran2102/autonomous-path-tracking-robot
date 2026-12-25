# 01c: Pi biết pose còn mới hay không

**What to build:** Bộ bám đường sau này đọc `GET /v1/pose` và biết ngay pose có dùng được không: mẫu mới nhất phải là `VALID` và còn mới. Pi nhận ra PC im lặng, cho phép phiên tiếp tục khi mạng rớt tạm thời, và không bao giờ đọc nhầm một pose cũ còn nằm trong bộ nhớ thành pose còn hiệu lực.

**Parent:** [01](01-pi-pose-intake.md)

**Blocked by:** [01b](01b-pi-pose-camera-session.md) — Pi giữ đúng một phiên camera hoạt động.

**Status:** ready-for-agent

- [ ] Hai ngưỡng nạp từ biến môi trường `PI_POSE_TIMEOUT_MS` và `PI_POSE_SESSION_EXPIRY_MS` (thêm vào `CONFIG_KEYS` của `main_config.py` và `main.env.example`), mặc định 300 và 2000. `config/safety.yaml` giữ `pose_timeout_ms: 300` và thêm `pose_session_expiry_ms: 2000` ghi chú "chưa đo". Giá trị không phải số nguyên dương làm Pi từ chối khởi động với lý do rõ.
- [ ] `GET /v1/pose` trả thêm: tuổi của pose `VALID` gần nhất, `usable` và trạng thái `EXPIRED`. `usable` chỉ đúng khi mẫu mới nhất là `VALID` có pose **và** tuổi mẫu ≤ `pose_timeout_ms`. Một mẫu `MARKER_MISSING`, `POSE_LOST` hay `CAMERA_OFFLINE` làm `usable` sai ngay dù trước đó có pose `VALID` còn trong bộ nhớ.
- [ ] Phiên hoạt động không có gói nào quá `pose_session_expiry_ms` thành `EXPIRED`. Cùng `camera_session_id` gửi lại thì trở về `ACTIVE` mà **không** tăng `camera_session_epoch`. Một `camera_session_id` khác đến khi phiên đang `EXPIRED` thay phiên như ở 01b.
- [ ] Tuổi và hết hạn tính hoàn toàn bằng đồng hồ monotonic của Pi (đồng hồ tiêm vào được trong test); lệch đồng hồ giữa PC và Pi không ảnh hưởng.
- [ ] Test thuần với đồng hồ giả: `usable` đổi đúng tại ranh giới ngưỡng, từng `status` không phải `VALID`, hết hạn rồi quay lại cùng phiên không đổi epoch, phiên khác thay phiên `EXPIRED`, giá trị ngưỡng sai. Test HTTP thật cho các trường mới của `GET /v1/pose`. Test của 01a và 01b vẫn qua.
- [ ] Tài liệu route cập nhật các trường mới và hai ngưỡng, ghi rõ chúng là giá trị tạm chưa đo. Việc đo độ trễ và tần số thật qua Wi-Fi chưa thuộc ticket này.
