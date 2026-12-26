# 03: PC gửi pose và bộ giả lập nghiệm thu

**What to build:** PC có thành phần `PoseSender` gửi **Pose xe** về Pi theo từng **Phiên camera** và xử lý đúng khi Pi từ chối hay mất kết nối. Kèm một bộ giả lập phát pose có lỗi chủ ý, chạy được với Pi thật hoặc với `PiHttpServer` trong tiến trình, dùng làm bài nghiệm thu phía Pi mà không cần camera.

**Blocked by:** 01 — Pi nhận pose theo phiên camera (cả 01a, 01b và 01c); 02 — Pi lưu pose theo phiên camera.

**Status:** ready-for-agent

- [x] `PiHttpClient` có `post_pose`, `end_pose_session`, `read_pose`, dùng lại token, timeout và `PiError`. Các mã 409 mới (`session_superseded`, `session_ended`, `stale_seq`) và 400 mới được ánh xạ thành loại lỗi riêng, không bị gộp vào `bad_request`.
- [x] `PoseSender` chạy luồng riêng: tối đa một request đang bay, chỉ gửi mẫu mới nhất (mẫu cũ bị bỏ khi mạng chậm), `seq` bắt đầu 1 và tăng 1 cho mỗi mẫu được gửi, giữ tăng kể cả khi `RETRYING`.
- [x] Phản ứng theo D20: 401 thì dừng gửi và trạng thái `UNAUTHORIZED`; 409 `session_superseded`/`session_ended`/`stale_seq` thì dừng gửi, trạng thái `SUPERSEDED`, **không** tự mở phiên mới; timeout, không tới được Pi hoặc 5xx thì `RETRYING`, nối lại thì gửi tiếp cùng phiên. Trạng thái POSE LINK được công bố qua một callback hoặc tín hiệu không phụ thuộc Qt để ticket 05 gắn vào dashboard.
- [x] Khi camera không ra khung, `PoseSender` gửi mẫu `CAMERA_OFFLINE` mỗi 200 ms. Khi phiên đóng, gọi `/v1/pose/end` một lần, lỗi thì bỏ qua và không chặn việc đóng.
- [x] Bộ giả lập chạy bằng `python -m autonomous_robot_pc.pose_simulator --scenario <file.json> --host ...` (cú pháp thật ghi trong [POSE_SIMULATOR.md](../../../pc_software/docs/POSE_SIMULATOR.md)). Pose sinh ra: đứng yên, đường thẳng, vòng tròn. Kịch bản là JSON mô tả chuỗi bước và lỗi chủ ý.
- [x] Bộ kịch bản nghiệm thu theo D23, mỗi kịch bản có kết quả mong đợi đối chiếu qua `GET /v1/pose` và file ở `pose_sessions/`: 30 Hz bình thường; `MARKER_MISSING` và `POSE_LOST` làm `usable` sai; `seq` trùng, cũ, đảo thứ tự; phiên mới thay phiên cũ và gói phiên cũ đến muộn; `/v1/pose/end`; PC im lặng đến hết hạn; mất mạng rồi nối lại cùng phiên; Pi khởi động lại giữa phiên; token sai; body quá lớn; JSON hỏng; NaN và vô cực.
- [x] Các kịch bản chạy tự động trong pytest với `PiHttpServer` trong tiến trình trên cổng ngẫu nhiên, thư mục dữ liệu tạm, đồng hồ giả khi kiểm hết hạn; không cần Pi, camera hay mạng thật.
- [x] Bộ giả lập báo thống kê độ trễ gửi→nhận (trung vị, p95, tối đa) và số mẫu bỏ; ghi con số lên báo cáo của lần chạy. Con số đo với Pi thật qua Wi-Fi là việc của người vận hành, không phải tiêu chí của test tự động.
- [x] Test hiện có của PC vẫn qua; `PiHttpClient` hiện có và `DemoPiTransport` không đổi hành vi với các route cũ.
