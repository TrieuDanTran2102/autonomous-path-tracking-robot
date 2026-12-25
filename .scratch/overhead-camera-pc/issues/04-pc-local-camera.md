# 04: PC dùng camera cục bộ trong dashboard

**What to build:** Người vận hành mở camera nối với PC từ dashboard, thấy preview, và mỗi lần mở là một **Phiên camera** mới. Camera mất thì dashboard báo rõ, tự mở lại, và không bị đơ. Phát hiện ArUco và ước lượng pose chạy ngoài luồng giao diện. Ticket này chưa gửi pose về Pi; việc đó là ticket 05.

**Blocked by:** none.

**Status:** ready-for-agent

- [x] Dashboard có nguồn camera cục bộ, mở bằng nút `Open CAMERA` (thay nút `Open PI CAMERA`) bên cạnh `DEMO`. Thiết bị lấy từ `local_camera.device` trong `config/camera.yaml` (mặc định 1), không có ô chọn trên giao diện. Mở thì hiện preview trên `CameraView`; đóng thì dừng luồng và xóa khung.
- [x] `LocalCameraWorker` chạy luồng riêng, luôn giữ khung mới nhất (bỏ khung cũ, không tích hàng đợi), đóng dấu thời gian wall và monotonic cho mỗi khung dưới dạng `CapturedFrame` sẵn có. Nó công bố trạng thái `CLOSED`, `OPENING`, `LIVE`, `LOST`, `REOPENING`.
- [x] Mỗi lần **mở** camera, kể cả tự mở lại sau khi mất, tạo một `camera_session_id` mới (UUID4) và đặt lại trạng thái của `PoseEstimator` (`start_tracking`). Phiên cũ được đóng; việc báo cho Pi thuộc ticket 05.
- [x] Camera bị rút hoặc không ra khung quá một ngưỡng cấu hình thì trạng thái là `LOST`, dashboard hiện lý do, worker thử mở lại định kỳ; mở lại được thì sang phiên mới. Dừng dashboard giữa lúc đang mở lại không treo tiến trình.
- [x] Phát hiện marker và `PoseEstimator` (không đổi) chạy trong luồng xử lý, không chạy trên luồng GUI; GUI chỉ nhận kết quả để hiển thị. Khi GUI bận, luồng xử lý không bị chặn và khung cũ bị bỏ.
- [x] Khóa exposure và gain nếu driver camera hỗ trợ; nếu không hỗ trợ thì ghi rõ trong trạng thái chứ không giả vờ đã khóa.
- [x] `gui.py` chỉ nối dây tới các thành phần mới; không viết lại file. Nguồn `DEMO` (`DemoCamera`, `DemoPiTransport`) và các chức năng hiện có (waypoint, hiệu chuẩn 4 góc, log pose CSV) hoạt động như cũ.
- [x] Test với nguồn khung giả và `DemoCamera`: mở/đóng, mở lại tạo phiên mới, mất khung rồi có khung lại, khung cũ bị bỏ, luồng xử lý không chạy trên luồng GUI, đóng giữa lúc mở lại. `test_demo_camera`, `test_pose_stream`, `test_pose_filter`, `test_pose_logger` vẫn qua.
- [x] Cần người kiểm tra với camera USB thật: preview hiện, rút rồi cắm lại camera thì dashboard báo `LOST` rồi vào phiên mới, dashboard không đơ khi camera chậm. Kết quả kiểm tra thật chưa nằm trong test tự động.
