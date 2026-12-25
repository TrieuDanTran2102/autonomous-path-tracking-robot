# 05: Chuyển hẳn sang đường pose mới

**What to build:** Dashboard dùng camera cục bộ gửi **Pose xe** về Pi và hiện trạng thái POSE LINK; nguồn `PI CAMERA`, Camera link và công cụ chụp ảnh cũ không còn ở giao diện hay lúc khởi động. Pi tắt đường camera mặc định nhưng giữ nguyên code. Đây là bước hoàn tất đổi hướng.

**Blocked by:** 03 — PC gửi pose và bộ giả lập nghiệm thu; 04 — PC dùng camera cục bộ trong dashboard.

**Status:** ready-for-agent

- [x] Khi `LOCAL CAMERA` mở và đã cấu hình Pi (IP, token), kết quả `PoseEstimator` đi vào `PoseSender`; đóng camera thì gửi `/v1/pose/end`. Nguồn `DEMO` có thể gửi tới Pi giả (`DemoPiTransport`) để thử không cần phần cứng.
- [x] Dashboard hiện POSE LINK với các trạng thái `SENDING`, `RETRYING`, `SUPERSEDED`, `UNAUTHORIZED` và lý do bằng chữ. `SUPERSEDED` không tự mở phiên mới; người vận hành mở lại camera để có phiên mới.
- [x] Giao diện không còn nút `PI CAMERA`, nhãn `PI CAMERA CONNECTED/LIVE/OFFLINE`, hay Camera link. Công cụ `capture_main` không còn là lối vào của dashboard. `pi_camera.py`, `pi_aruco.py`, `capture_main.py`, `capture_window.py` và các hàm camera/capture của `PiHttpClient` vẫn nằm trong cây mã nguồn, **không** được nạp khi khởi động dashboard (có test kiểm tra điều này), và `test_pi_camera`, `test_capture_window` vẫn qua.
- [x] Pi: `PI_CAMERA_ENABLED` mặc định `0` (thêm vào `CONFIG_KEYS` và `main.env.example`). Khi tắt, `CameraComponent` không khởi động `CameraFeed` hay `ArucoObservationFeed`; `/v1/status` trả `camera_link: {"online": false, "enabled": false}`; các route camera và capture trả 503 `camera_disabled`. Khi bật, hành vi như trước và trường `camera_session_id` cũ được ghi chú là của camera Pi.
- [x] Test Pi hiện có (`test_camera_http`, `test_pi_lifecycle`, `test_main_config`, các test ArUco/capture) vẫn qua, dùng `feed` giả hoặc đặt cờ khi cần. Có test mới cho trạng thái camera tắt.
- [x] Bài thử từ đầu đến cuối không cần phần cứng: nguồn `DEMO` → `PoseSender` → `PiHttpServer` trong tiến trình; Pi thấy phiên, `usable` đúng, `pose_sessions/` có file; mở lại camera tạo phiên mới và `camera_session_epoch` tăng.
- [ ] Cần người kiểm tra với Pi, camera USB và Wi-Fi thật: mở camera → Pi `usable: true`; che marker xe → `usable: false`; rút camera → POSE LINK/Pi nhận `CAMERA_OFFLINE`; tắt dashboard đột ngột → phiên hết hạn trên Pi; mở dashboard thứ hai → phiên bị thay và dashboard thứ nhất báo `SUPERSEDED`. Ghi độ trễ đo được vào báo cáo; quyết định bật keep-alive hay không dựa trên số này.
- [x] Hiệu chuẩn camera với mặt sàn vẫn là hiệu chuẩn 4 góc hiện có; ticket này không đổi phương pháp.

> **Ghi chú sau ticket 06.** Tiêu chí thứ 3, 4 và 5 ở trên mô tả mã camera Pi được đóng băng hoặc tắt bằng cờ; quyết định D25 sau đó **xóa** mã đó (cờ `PI_CAMERA_ENABLED` không còn, các route camera trả 404; tag git `pre-prune-pi-camera`). Kết quả đo độ trễ của bộ giả lập với Pi thật qua mạng LAN: POST trung vị 12–27 ms, p95 25–47 ms, tối đa 54 ms, không mẫu nào bị bỏ, nên chưa cần HTTP keep-alive. Tiêu chí kiểm tra phần cứng còn lại (Pi, camera USB, Wi-Fi, sân đã hiệu chuẩn) vẫn chưa làm.
