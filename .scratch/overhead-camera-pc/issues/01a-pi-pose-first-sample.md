# 01a: Pi nhận một mẫu pose, kiểm tra và đọc lại

**What to build:** Một PC hoặc bộ giả lập gửi một mẫu **Pose xe** tới Pi qua HTTP có token. Pi kiểm tra mẫu, từ chối mẫu sai bằng mã lỗi riêng, giữ mẫu hợp lệ mới nhất trong bộ nhớ, và `GET /v1/pose` trả lại mẫu đó kèm tuổi của nó theo đồng hồ Pi. Đây là lát mỏng đầu tiên đi hết các tầng; quy tắc phiên camera và độ mới của pose là các lát sau.

**Parent:** [01](01-pi-pose-intake.md)

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] `POST /v1/pose` yêu cầu Bearer token và nhận JSON theo hợp đồng D19 trong [spec.md](../spec.md). Mẫu hợp lệ trả 200. Trước mẫu đầu tiên, `GET /v1/pose` trả trạng thái `NO_SESSION` và không có mẫu; sau mẫu hợp lệ, nó trả `camera_session_id`, mẫu mới nhất (`seq`, `status`, `pose`, `quality`) và tuổi mẫu. Tuổi tính bằng đồng hồ monotonic của Pi tại lúc nhận gói; `capture_time_ms` của PC không tham gia.
- [ ] Mẫu bị từ chối với mã lỗi riêng và **không** thay mẫu đã giữ: JSON hỏng (400 `invalid_json`), thiếu trường hoặc sai kiểu (400 `invalid_schema`), `schema_version` khác 1 (400 `unsupported_schema`), `x_m`/`y_m`/`heading_rad` không hữu hạn (400 `non_finite`), `status` lạ, `status = VALID` mà `pose` là null, body quá 4096 byte (đường 413 sẵn có), thiếu hoặc sai token (401). `heading_rad` được chuẩn hóa về (−π, π] khi lưu. Mẫu không phải `VALID` được phép có `pose` null.
- [ ] Ở lát này Pi giữ mẫu hợp lệ mới nhất **bất kể `camera_session_id` và `seq`**; quy tắc phiên và `seq` thuộc [01b](01b-pi-pose-camera-session.md). Tài liệu route ghi rõ đây là hành vi tạm của lát đầu.
- [ ] `PoseIntake` là lớp thuần nhận đồng hồ tiêm vào; `http_server.py` chỉ phân tích và ánh xạ mã. `PiService` có component `pose_intake` khởi động trước `http_task` và không thiết yếu: lỗi của nó không làm dịch vụ motor dừng. Các route hiện có và `/v1/ping` không đổi hành vi.
- [ ] Bỏ các dòng `.gitignore` chặn `pc_software/tests/*` và `RaspberryPi/Workspace/test/*` (D16): chỉ còn ignore `__pycache__/` và `picture/`. Kiểm tra `RaspberryPi/Workspace/test/.gitignore`. Một test mới trong hai thư mục đó hiện lên `git status` mà không cần `-f`.
- [ ] Test thuần cho `PoseIntake` với đồng hồ giả, và test HTTP thật trên cổng ngẫu nhiên theo mẫu `test_camera_http.py`: mẫu hợp lệ, từng mã lỗi ở trên, mẫu lỗi không thay mẫu đã giữ, route cũ không đổi. Các test Pi hiện có vẫn qua.
- [ ] Có tài liệu ngắn trong `RaspberryPi/Workspace/docs/` mô tả route, trường và mã lỗi; ghi rõ hợp đồng là bản tạm.
