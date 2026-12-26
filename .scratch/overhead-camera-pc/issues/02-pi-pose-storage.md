# 02: Pi lưu pose theo phiên camera

**What to build:** Mỗi mẫu pose Pi nhận được ghi vào thư mục dữ liệu cục bộ theo từng **Phiên camera**, để sau này điều tra hoặc phát lại. Dữ liệu nằm ngoài repo như ảnh hiệu chuẩn. Lỗi ghi file không bao giờ làm Pi từ chối pose.

**Blocked by:** 01 — Pi nhận pose theo phiên camera (cả 01a, 01b và 01c).

**Status:** ready-for-agent

- [x] Dữ liệu ghi dưới `aruco_data_directory()` (tôn trọng `PI_ARUCO_DATA_DIR`, mặc định `~/.local/share/robot-pi/aruco/`) tại `pose_sessions/<camera_session_id>/`, tách khỏi `sessions/` của ảnh chụp. Không có gì ghi vào cây mã nguồn; có test xác nhận thư mục đích nằm ngoài repo.
- [x] `pose.jsonl` có một dòng cho mỗi mẫu **được chấp nhận**, kể cả `POSE_LOST` và `CAMERA_OFFLINE`: gồm `seq`, `status`, `pose`, `quality`, `capture_time_ms` của PC và thời điểm nhận theo đồng hồ Pi. Mẫu bị từ chối (409, 400) không vào file nhưng được đếm.
- [x] `session.json` ghi `camera_session_id`, thời điểm bắt đầu, thời điểm và lý do kết thúc (`END`, `SUPERSEDED`, `EXPIRED`, `PI_STOPPED`), số mẫu theo từng `status`, số mẫu bị từ chối theo từng mã, và cờ `truncated`. Cập nhật khi phiên đổi trạng thái và khi Pi dừng.
- [x] Ghi đệm và flush khoảng mỗi giây; Pi dừng bình thường thì flush nốt. Pi bị tắt đột ngột chỉ mất tối đa phần đệm chưa flush.
- [x] Giới hạn 50 MB mỗi phiên và giữ 20 phiên gần nhất là giá trị tạm: chạm giới hạn dung lượng thì ngừng ghi mẫu, đặt `truncated`, `storage_ok: false`; khi một phiên mới bắt đầu, xóa các phiên cũ nhất vượt quá 20. Hai con số lấy từ hằng số có tên, dễ đổi, và ghi nhận trong [deferred-work.md](deferred-work.md).
- [x] Lỗi mở hoặc ghi file (đầy ổ, quyền, thư mục biến mất): Pi vẫn chấp nhận pose, `GET /v1/pose` trả `storage_ok: false`, có một cảnh báo log duy nhất cho mỗi lần chuyển trạng thái, và khi ghi lại được thì `storage_ok` trở về `true`.
- [x] Hai phiên liên tiếp có thư mục riêng; phiên thay phiên không ghi mẫu của phiên cũ vào thư mục phiên mới.
- [x] Test với thư mục tạm: nội dung dòng và `session.json`, các lý do kết thúc, giới hạn dung lượng, giữ 20 phiên, bộ ghi cố ý lỗi (pose vẫn được chấp nhận, `storage_ok` đổi đúng), flush khi dừng. Test ticket 01 vẫn qua.
