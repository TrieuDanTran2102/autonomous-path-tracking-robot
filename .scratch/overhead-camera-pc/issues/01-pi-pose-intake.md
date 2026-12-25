# 01: Pi nhận pose theo phiên camera

**What to build:** Một PC hoặc bộ giả lập gửi mẫu **Pose xe** tới Pi qua HTTP có token, và Pi trả lại qua `GET /v1/pose` mẫu mới nhất, **Tuổi pose**, trạng thái phiên cùng việc pose có dùng được hay không. Pi chỉ giữ một **Phiên camera** hoạt động, từ chối gói phiên cũ, gói `seq` cũ, và nhận ra PC im lặng. Phần này chỉ giữ dữ liệu trong bộ nhớ; ghi file là ticket 02.

**Blocked by:** none.

**Status:** ready-for-agent

- [ ] `POST /v1/pose` yêu cầu Bearer token và nhận JSON theo hợp đồng D19 trong [spec.md](spec.md). Mẫu hợp lệ trả 200; mẫu lặp đúng `seq` cuối trả 200 và không đổi trạng thái; `seq` nhỏ hơn cuối trả 409 `stale_seq`.
- [ ] Mẫu bị từ chối với mã lỗi riêng: JSON hỏng (400 `invalid_json`), thiếu trường hoặc sai kiểu (400 `invalid_schema`), `schema_version` khác 1 (400 `unsupported_schema`), `x_m`/`y_m`/`heading_rad` không hữu hạn (400 `non_finite`), `status = VALID` mà `pose` là null, `status` lạ, body quá 4096 byte (đường 413 sẵn có), thiếu hoặc sai token (401). `heading_rad` được chuẩn hóa về (−π, π] khi lưu.
- [ ] Pi giữ đúng một phiên hoạt động. Mẫu đầu của `camera_session_id` lạ thay phiên cũ và tăng `camera_session_epoch`, cập nhật `session_changed_at`; gói đến sau từ phiên bị thay nhận 409 `session_superseded`. `POST /v1/pose/end` đặt phiên về `ENDED`; mẫu sau đó của phiên đó nhận 409 `session_ended`.
- [ ] Phiên không có gói quá `pose_session_expiry_ms` thành `EXPIRED`; cùng `camera_session_id` gửi lại thì trở về `ACTIVE` mà **không** tăng epoch. Pi khởi động lại không có phiên nào.
- [ ] `GET /v1/pose` trả: trạng thái phiên (`NO_SESSION`, `ACTIVE`, `ENDED`, `EXPIRED`), `camera_session_id`, `camera_session_epoch`, `session_changed_at`, mẫu mới nhất (`seq`, `status`, `pose`, `quality`), tuổi mẫu mới nhất, tuổi của pose `VALID` gần nhất, và `usable`. `usable` chỉ đúng khi mẫu mới nhất là `VALID` có pose **và** tuổi ≤ `pose_timeout_ms`. Một mẫu `MARKER_MISSING` hay `POSE_LOST` làm `usable` sai ngay dù trước đó có pose `VALID`.
- [ ] Tuổi tính bằng đồng hồ monotonic của Pi tại lúc nhận gói; `capture_time_ms` của PC không tham gia. Hai ngưỡng nạp từ `PI_POSE_TIMEOUT_MS` và `PI_POSE_SESSION_EXPIRY_MS` (thêm vào `CONFIG_KEYS` của `main_config.py` và `main.env.example`), mặc định 300 và 2000; `config/safety.yaml` giữ `pose_timeout_ms: 300` và thêm `pose_session_expiry_ms: 2000` ghi chú "chưa đo". Giá trị sai hoặc không dương làm Pi từ chối khởi động với lý do rõ.
- [ ] `PoseIntake` là lớp thuần nhận đồng hồ tiêm vào; `http_server.py` chỉ phân tích và ánh xạ mã. `PiService` có component `pose_intake` khởi động trước `http_task`, không thiết yếu: lỗi của nó không làm dịch vụ motor dừng. Các route hiện có và `/v1/ping` không đổi hành vi.
- [ ] Bỏ các dòng `.gitignore` chặn `pc_software/tests/*` và `RaspberryPi/Workspace/test/*` (D16): chỉ còn ignore `__pycache__/` và `picture/`. Kiểm tra `RaspberryPi/Workspace/test/.gitignore`. Một test mới trong hai thư mục đó hiện lên `git status` mà không cần `-f`.
- [ ] Test thuần cho `PoseIntake` với đồng hồ giả: các chuyển trạng thái phiên, `seq`, hết hạn, quay lại cùng phiên, `usable`, tuổi. Test HTTP thật trên cổng ngẫu nhiên theo mẫu `test_camera_http.py`: mọi mã lỗi ở trên và route cũ không đổi. Các test Pi hiện có vẫn qua.
- [ ] Có một tài liệu ngắn trong `RaspberryPi/Workspace/docs/` mô tả route, trường và mã lỗi; ghi rõ hợp đồng là bản tạm. Việc kiểm tra bằng PC, Wi-Fi và Pi thật chưa thuộc ticket này.
