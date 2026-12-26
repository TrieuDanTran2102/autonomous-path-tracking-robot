# 01b: Pi giữ đúng một phiên camera hoạt động

**What to build:** Pi chỉ coi một **Phiên camera** là hoạt động tại một thời điểm. Phiên mới thay phiên cũ và được đánh dấu để Bộ bám đường hay mission sau này nhận ra; gói của phiên cũ, gói `seq` cũ và gói sau khi phiên đã kết thúc bị từ chối rõ ràng. PC đóng camera thì báo kết thúc phiên.

**Parent:** [01](01-pi-pose-intake.md)

**Blocked by:** [01a](01a-pi-pose-first-sample.md) — Pi nhận một mẫu pose, kiểm tra và đọc lại.

**Status:** ready-for-agent

- [x] Mẫu đầu tiên của một `camera_session_id` lạ trở thành phiên hoạt động, thay phiên hiện tại (nếu có), tăng `camera_session_epoch` và cập nhật `session_changed_at`. Pi khởi động lại không có phiên nào và epoch đếm lại từ lúc khởi động.
- [x] Gói đến sau từ một phiên đã bị thay nhận 409 `session_superseded` và không thay đổi gì. `GET /v1/pose` trả thêm `camera_session_epoch` và `session_changed_at`.
- [x] Trong phiên hoạt động: `seq` bằng `seq` cuối trả 200 và bỏ qua mà không đổi trạng thái; `seq` nhỏ hơn `seq` cuối trả 409 `stale_seq` và không dùng mẫu đó; `seq` lớn hơn được nhận.
- [x] `POST /v1/pose/end` có token và nhận `camera_session_id`. Kết thúc phiên hoạt động đưa nó về `ENDED`; gói sau đó của phiên đó nhận 409 `session_ended`. Kết thúc lại phiên đã `ENDED` trả 200 (không đổi gì). Kết thúc một phiên không phải phiên hoạt động hiện tại trả 409 `session_superseded` và không đổi gì. Thân yêu cầu sai trả 400 theo cùng mã lỗi với `/v1/pose`.
- [x] Phiên `ENDED` không tự trở lại `ACTIVE`; chỉ một `camera_session_id` mới mới mở phiên mới và tăng epoch.
- [x] Test thuần với đồng hồ giả và test HTTP thật cho: phiên lạ thay phiên, gói phiên cũ đến muộn, `seq` trùng/cũ/mới, `/end` hợp lệ và không hợp lệ, mẫu sau `/end`, epoch tăng đúng số lần. Test của 01a vẫn qua.
- [x] Tài liệu route cập nhật phần phiên camera, bỏ ghi chú "hành vi tạm" của 01a về phiên và `seq`.
