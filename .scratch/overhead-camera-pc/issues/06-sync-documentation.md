# 06: Đồng bộ tài liệu với hướng mới

**What to build:** Các tài liệu dẫn đường cho agent và người đọc phản ánh đúng hướng camera trên cao nối PC, để không ai theo sơ đồ hay README cũ mà hiểu nhầm camera vẫn gắn trên Pi.

**Blocked by:** 05 — Chuyển hẳn sang đường pose mới.

**Status:** ready-for-agent

- [x] `SOURCE_MAP.md`: sửa bảng "Chọn file theo task" (ảnh và ArUco từ Pi, công cụ thu ảnh, pose PC, HTTP/camera Pi, thêm dòng cho pose intake trên Pi, camera cục bộ và bộ giả lập trên PC), phần "Ranh giới cần giữ đúng" (camera Pi **đã bị xóa** theo D25, không còn tắt/đóng băng; Pi nhận pose thay vì ảnh) và ghi commit ghim mới chỉ khi dẫn chứng đã được xác minh trên commit đó.
- [x] Cập nhật JSON và HTML Archify trong `documents/diagrams/source_map/` cho các vùng bị ảnh hưởng: tổng quan, PC, Pi, giao tiếp, và sơ đồ thu ảnh (đánh dấu là hoãn). Chỉ vẽ mũi tên có dẫn chứng trong mã đã commit; không gắn dẫn chứng của `HEAD` cho mã chưa commit.
- [x] `config/README.md` bỏ câu "Camera USB được mở trên Pi" và mô tả đúng nguồn ảnh mới; `config/camera.yaml` ghi chú `pi_homography_file` và hiệu chuẩn thuộc camera trên cao; `config/safety.yaml` có `pose_timeout_ms` và `pose_session_expiry_ms` kèm ghi chú "chưa đo".
- [x] Đánh dấu stage0 và stage1 là **hoãn** ở đầu `.scratch/aruco-stage0-dashboard/spec.md`, `.scratch/aruco-stage1/spec.md` và `ARUCO_STAGE1_WORKFLOW.md`, kèm liên kết tới [decisions.md](decisions.md) và bốn điều kiện mở lại. Không sửa nội dung ticket cũ.
- [x] Dòng `POST /v1/mission/pose` trong `docs/feature-path-tracking/deferred-work.md` được ghi là bị thay bằng `POST /v1/pose`; thêm con trỏ tới `.scratch/overhead-camera-pc/deferred-work.md`.
- [x] README của `pc_software` và của Pi Workspace nói đúng cách chạy dashboard với camera cục bộ và lệnh bộ giả lập thật đã có sau ticket 03. Cờ `PI_CAMERA_ENABLED` không còn (D25); README ghi `main.env` cũ vẫn nạp được. (README hai bên đã được viết lại khi dọn mã camera Pi; ticket này kiểm lại và thêm liên kết tới hai file endpoint.) Không ghi lệnh chưa tồn tại.
- [x] Có một file tổng hợp endpoint cho mỗi phía, kiểm tra lại với mã tại thời điểm viết (không chép từ tài liệu cũ):
  - Pi: `RaspberryPi/Workspace/docs/ENDPOINTS.md` có bảng method, route, có cần token không, mã lỗi chính và trạng thái (đang dùng / legacy / tạm). Route camera không còn (trả 404, ghi một dòng về D25); route pose ghi là hợp đồng tạm. Có liên kết tới `POSE_INTAKE.md`, `CAMERA.md`, `SIMULATOR.md`.
  - PC: `pc_software/docs/PI_CLIENT_ENDPOINTS.md` ghi PC gọi route nào trên Pi, hàm client nào gọi, và `PoseSender` (ticket 03) gọi gì.
  - README của Pi Workspace và của `pc_software` liên kết tới hai file này.
  - Một test hoặc script nhỏ so danh sách route trong `ENDPOINTS.md` với route khai báo trong `http_server.py`, để file không lệch khi thêm route.
- [x] Đối chiếu bốn điều kiện mở lại stage0/stage1 trong `decisions.md` với kết quả thật của ticket 01–05 và ghi lại điều kiện nào đã đạt bằng test tự động, điều kiện nào còn chờ kiểm tra bằng phần cứng.

> **Ghi chú khi hoàn thành.** Sơ đồ overview, PC, Pi, giao tiếp và thu ảnh đã tạo lại bằng Archify và qua bốn cổng tự động (validate, deliver, check, browser-check) với dẫn chứng xác minh tại commit `52788c5`; chưa xem bằng mắt. Sơ đồ STM32 không đổi. Phần tiêu chí về README, `SOURCE_MAP.md`, `decisions.md` và ghi chú sau D25 đã được làm sớm ở commit xóa mã camera Pi; ticket này kiểm lại từng mục với mã hiện tại. Lần đối chiếu bốn điều kiện nằm ở cuối `decisions.md`; điều kiện 3 và 4 còn chờ một lần chạy với phần cứng.
