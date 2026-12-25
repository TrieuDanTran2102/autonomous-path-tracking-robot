# Spec: Camera cố định trên cao nối PC, PC gửi Pose xe về Pi

Status: ready-for-agent

Nguồn quyết định: [decisions.md](decisions.md) (D1–D24), [deferred-work.md](deferred-work.md), [ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md). Thuật ngữ theo [GLOSSARY.md](../../GLOSSARY.md). Danh sách trường của gói pose (D19) là **bản tạm**; ticket được phép đổi tên hoặc thêm trường nhưng phải sửa D19 và tài liệu route cho khớp.

## Problem Statement

Dự án đang xử lý ArUco từ camera gắn trên Pi: Pi chụp ảnh, quét marker và gửi ảnh hoặc quan sát lên PC. Nhóm đổi hướng: camera gắn cố định trên cao và nối trực tiếp với PC. Dashboard PC hiện chỉ lấy ảnh từ Pi qua HTTP (`PI CAMERA`, Camera link), không tự mở được camera cục bộ. Pi không có nơi nhận **Pose xe** từ bên ngoài, không có khái niệm **Phiên camera**, và không có cách biết **Tuổi pose** hay phân biệt "camera không thấy xe" với "PC ngừng gửi". Vì PC giờ nằm trong vòng an toàn, mất kết nối hoặc PC treo phải được Pi nhận ra.

## Solution

PC tự mở camera cục bộ, hiện preview, chạy pipeline pose hiện có (không viết lại) trong luồng riêng, rồi gửi **Pose xe** về Pi qua HTTP hiện có theo từng **Phiên camera**. Mỗi lần mở camera là một phiên mới với `camera_session_id`. Pi nhận pose, kiểm tra, giữ pose mới nhất cùng **Tuổi pose** theo đồng hồ của Pi, chỉ giữ một phiên hoạt động, lưu pose theo phiên vào thư mục dữ liệu cục bộ ngoài repo, và cung cấp một cổng đọc cho Bộ bám đường sau này. Bộ bám đường và Bộ lập đường **không** thuộc phiên này. Một bộ giả lập PC phát pose có lỗi chủ ý để nghiệm thu phía Pi mà không cần camera thật. Đường camera trên Pi được tắt mặc định, code giữ nguyên làm tham khảo.

## User Stories

1. Là người vận hành, tôi muốn mở camera nối với PC từ dashboard và thấy preview, để kiểm tra camera trên cao mà không cần Pi.
2. Là người vận hành, tôi muốn chọn giữa `LOCAL CAMERA` và `DEMO`, để thử dashboard khi chưa có phần cứng.
3. Là người vận hành, tôi muốn mỗi lần mở camera tạo một phiên mới, để dữ liệu mỗi lần thử không lẫn nhau.
4. Là người vận hành, tôi muốn camera tự mở lại khi bị rút rồi cắm lại, và phiên cũ được kết thúc, để không phải khởi động lại dashboard.
5. Là người vận hành, tôi muốn dashboard vẫn phản hồi khi camera hoặc mạng gặp sự cố, để thấy được trạng thái lỗi thay vì giao diện đơ.
6. Là người vận hành, tôi muốn thấy trạng thái POSE LINK (`SENDING`, `RETRYING`, `SUPERSEDED`, `UNAUTHORIZED`), để biết pose có đang tới Pi hay không.
7. Là người vận hành, tôi muốn thấy rõ khi phiên của mình bị một phiên khác thay thế, và không bị PC tự giành lại, để hai PC không tranh nhau gửi pose.
8. Là người vận hành, tôi muốn dashboard không còn nút `PI CAMERA` hay Camera link, để không nhầm với nguồn ảnh cũ.
9. Là người phát triển Pi, tôi muốn `POST /v1/pose` nhận một mẫu pose có token, để PC gửi pose về Pi.
10. Là người phát triển Pi, tôi muốn mẫu sai định dạng, quá lớn, sai phiên bản hoặc chứa giá trị không hữu hạn bị từ chối bằng mã lỗi riêng, để không có pose rác vào cổng đọc.
11. Là người phát triển Pi, tôi muốn Pi chỉ giữ một phiên camera hoạt động và từ chối gói của phiên cũ, để pose từ hai nguồn không trộn lẫn.
12. Là người phát triển Pi, tôi muốn gói trùng `seq` được bỏ qua êm và gói `seq` cũ bị từ chối, để mạng gửi lặp hoặc đảo thứ tự không làm hỏng pose mới nhất.
13. Là người phát triển Pi, tôi muốn `POST /v1/pose/end` kết thúc phiên, và phiên hết hạn khi PC im lặng, để Pi biết PC đã đóng hoặc chết.
14. Là người phát triển Pi, tôi muốn phiên hết hạn do mất mạng tạm thời tiếp tục được khi cùng `camera_session_id` quay lại, để không phải tạo phiên mới chỉ vì rớt Wi-Fi.
15. Là người phát triển Pi, tôi muốn `GET /v1/pose` trả mẫu mới nhất, **Tuổi pose**, trạng thái phiên, `camera_session_epoch` và `session_changed_at`, để Bộ bám đường và mission sau này quyết định dùng hay bỏ pose.
16. Là người phát triển Pi, tôi muốn một pose chỉ được coi là dùng được khi mẫu mới nhất là `VALID` và còn mới, để `MARKER_MISSING` hay `POSE_LOST` không bị đọc nhầm thành pose cũ còn hiệu lực.
17. Là người phát triển Pi, tôi muốn **Tuổi pose** tính theo đồng hồ Pi lúc nhận gói, để lệch đồng hồ PC–Pi không làm sai tuổi.
18. Là người phát triển Pi, tôi muốn mỗi mẫu nhận được, kể cả `POSE_LOST`, được ghi vào file theo phiên trong thư mục dữ liệu cục bộ ngoài repo, để điều tra và phát lại sau.
19. Là người phát triển Pi, tôi muốn lỗi ghi file không làm Pi từ chối pose và được báo qua `storage_ok: false`, để log không bao giờ cản an toàn.
20. Là người phát triển Pi, tôi muốn tắt camera Pi mặc định bằng một cờ cấu hình, để Pi chạy được khi không gắn camera và không tốn CPU.
21. Là người phát triển PC, tôi muốn `PoseSender` luôn chỉ có một request đang bay và chỉ gửi mẫu mới nhất, để mạng chậm không tích hàng đợi cũ.
22. Là người phát triển PC, tôi muốn `PoseSender` gửi `CAMERA_OFFLINE` đều đặn khi camera không ra khung, để Pi phân biệt với PC im lặng.
23. Là người phát triển, tôi muốn bộ giả lập PC phát pose đứng yên, đường thẳng và vòng tròn kèm các lỗi chủ ý, để nghiệm thu Pi mà không cần camera thật.
24. Là người phát triển, tôi muốn bộ giả lập đo và báo độ trễ gửi→nhận, để quyết định có cần bật HTTP/1.1 keep-alive hay không.
25. Là người phát triển, tôi muốn các module camera Pi bên PC được giữ nguyên nhưng không được nạp khi khởi động, để vẫn có nguồn tham khảo cho stage0/1.
26. Là người phát triển, tôi muốn test mới của PC và Pi commit được mà không phải `git add -f`, để quy trình ticket không bị chặn.

## Implementation Decisions

**Pi.**
- Thêm package mới trong `RaspberryPi/Workspace/robot_pi/` cho pose (đề xuất tên `pose/`). `PoseIntake` là một máy trạng thái thuần, không biết HTTP, nhận đồng hồ monotonic được tiêm vào để test. Tầng HTTP trong `http_server.py` chỉ phân tích, gọi `PoseIntake`, rồi ánh xạ kết quả sang mã HTTP.
- Thêm vào `do_POST` các đường `/v1/pose` và `/v1/pose/end`, và vào `do_GET` đường `/v1/pose`. Dùng lại `_auth_ok`, giới hạn `MAX_BODY = 4096` và `_send`. Giữ HTTP/1.0 (D10).
- `PiService` thêm một component `pose_intake`, khởi động trước `http_task` (dùng `before`), **không** thuộc nhóm thiết yếu: lỗi của nó không được làm sập dịch vụ motor.
- Ngưỡng: `pose_timeout_ms` (giá trị chuẩn đã có trong `config/safety.yaml` = 300) và `pose_session_expiry_ms` (thêm vào `safety.yaml` = 2000, ghi chú "chưa đo"). Code Pi trong `Workspace/` không đọc YAML, nên hai ngưỡng nạp từ biến môi trường `PI_POSE_TIMEOUT_MS` và `PI_POSE_SESSION_EXPIRY_MS` (thêm vào `CONFIG_KEYS` của `main_config.py` và `main.env.example`), mặc định khớp `safety.yaml`.
- Mã phản hồi: 200 chấp nhận hoặc trùng `seq`; 400 `invalid_json`, `invalid_schema`, `unsupported_schema`, `non_finite`; 401; 409 `session_superseded`, `session_ended`, `stale_seq`; 413 dùng đường sẵn có; 503 `pose_unavailable`.
- Máy trạng thái phiên: `NO_SESSION`, `ACTIVE`, `ENDED`, `EXPIRED`. Mẫu đầu tiên của `camera_session_id` lạ thay phiên hiện tại và tăng `camera_session_epoch`; phiên bị thay là `SUPERSEDED`. Mẫu của phiên `ENDED` bị 409 `session_ended`. Phiên `EXPIRED` (quá `pose_session_expiry_ms` không có gói) trở lại `ACTIVE` khi cùng `camera_session_id` gửi tiếp, **không** tăng epoch. Pi khởi động lại thì không có phiên, epoch đếm lại từ lúc khởi động.
- `usable = (mẫu mới nhất có status VALID và pose không null) và (tuổi mẫu ≤ pose_timeout_ms)`. `GET /v1/pose` trả cả tuổi mẫu mới nhất và tuổi của pose `VALID` gần nhất để phân biệt.
- Lưu trữ (ticket 02): thư mục `pose_sessions/<camera_session_id>/` dưới `aruco_data_directory()`, tách khỏi `sessions/` của ảnh chụp. `pose.jsonl` mỗi mẫu nhận được một dòng (kèm thời điểm nhận của Pi), `session.json` ghi bắt đầu, kết thúc, lý do kết thúc và bộ đếm. Flush khoảng mỗi giây. Giới hạn 50 MB mỗi phiên và giữ 20 phiên gần nhất là ước đoán; chạm giới hạn thì ngừng ghi và đặt `storage_ok: false`. Không ghi vào cây mã nguồn.
- Camera Pi tắt mặc định bằng `PI_CAMERA_ENABLED` (D21) ở ticket 05.

**PC.**
- `PiHttpClient` thêm `post_pose`, `end_pose_session`, `read_pose`, dùng lại cơ chế token, timeout và lỗi `PiError`; thêm mã lỗi 409 mới.
- `PoseSender` chạy luồng riêng, một request đang bay, chỉ giữ mẫu mới nhất, `seq` bắt đầu 1 và tăng 1 mỗi mẫu, giữ nguyên trong cùng phiên kể cả khi `RETRYING`. Phản ứng khi Pi từ chối hoặc im lặng theo D20.
- `LocalCameraWorker` chạy luồng riêng, luôn giữ khung mới nhất, tự mở lại. Mỗi lần **mở** camera, kể cả tự mở lại sau khi mất, tạo `camera_session_id` mới (UUID4) và kết thúc phiên cũ bằng `/v1/pose/end` nếu gửi được. Khi camera đang mất và chưa mở lại, `PoseSender` gửi `CAMERA_OFFLINE` mỗi 200 ms trong phiên cũ.
- Phát hiện ArUco và `PoseEstimator` chạy trong luồng xử lý, không chạy trên luồng GUI. `PoseEstimator`, `FloorCalibration` (hiệu chuẩn 4 góc) và `PoseFilter` dùng nguyên như hiện có; phương pháp hiệu chuẩn thuộc [deferred-work.md](deferred-work.md).
- `gui.py` chỉ nối dây: chọn nguồn, nhận tín hiệu để hiển thị, không viết lại cả file. Nguồn `DEMO` và `DemoPiTransport` giữ nguyên làm nguồn khung giả.
- Các module camera Pi bên PC (`pi_camera.py`, `pi_aruco.py`, `capture_main.py`, `capture_window.py`, các hàm camera/capture trong `PiHttpClient`) được đóng băng: giữ file và test, gỡ khỏi dashboard, không nạp khi khởi động.
- Bộ giả lập `python -m autonomous_robot_pc.pose_simulator` dùng lại `PoseSender` và `PiHttpClient`, đọc kịch bản JSON, sinh pose đứng yên, đường thẳng hoặc vòng tròn, và báo độ trễ gửi→nhận.

**Hợp đồng gói pose (D19, bản tạm).** JSON dưới 4096 byte: `schema_version` (=1), `camera_session_id`, `seq`, `capture_time_ms` (đồng hồ PC, chỉ để tham khảo), `status` (một trong `VALID`, `MARKER_MISSING`, `OUTLIER_REJECTED`, `POSE_LOST`, `UNCALIBRATED`, `INVALID_GEOMETRY`, `CAMERA_OFFLINE`), `pose` (`x_m`, `y_m`, `heading_rad` hoặc `null`), `quality`. Khung của Bản đồ điều hướng, m và rad, `heading_rad` chuẩn hóa về (−π, π]. `quality` chỉ để hiển thị. Pi không kiểm tra hay lưu hash bản đồ marker (hoãn).

## Testing Decisions

- **Pi, logic thuần:** test `PoseIntake` với đồng hồ giả, không HTTP: máy trạng thái phiên, `seq`, hết hạn, quay lại cùng phiên, `usable`, tuổi pose.
- **Pi, HTTP thật:** `PiHttpServer` trong tiến trình trên cổng ngẫu nhiên, gọi bằng HTTP thật có token, theo mẫu của `test_camera_http.py`. Kiểm tra mã lỗi, body quá lớn, JSON hỏng, token sai, route cũ không đổi.
- **Pi, lưu trữ:** thư mục tạm và bộ ghi cố ý lỗi; kiểm tra nội dung dòng, `session.json`, giới hạn và `storage_ok`.
- **PC:** `PiHttpClient` dùng `transport` giả sẵn có; `LocalCameraWorker` dùng nguồn khung giả và `DemoCamera`; không test phụ thuộc camera thật.
- **Nghiệm thu bằng bộ giả lập** theo D23: 30 Hz bình thường; `MARKER_MISSING` và `POSE_LOST`; `seq` trùng, cũ, đảo thứ tự; phiên mới thay phiên cũ và gói phiên cũ đến muộn; `/v1/pose/end`; PC im lặng đến hết hạn; mất mạng rồi nối lại cùng phiên; Pi khởi động lại giữa phiên; token sai; body quá lớn; JSON hỏng; NaN hoặc vô cực.
- Test hiện có phải tiếp tục qua, đặc biệt `test_camera_http`, `test_pi_lifecycle`, `test_pi_camera`, `test_capture_window`, `test_pose_stream`, `test_demo_camera`.
- Cần kiểm tra bằng người với camera USB thật, Pi thật và Wi-Fi thật trước khi chốt ngưỡng thời gian hay độ trễ. Kết quả test tự động không thay thế phép đo này.

## Out of Scope

- Bộ bám đường, Bộ lập đường, và quy tắc dừng xe khi phiên camera mới xuất hiện giữa mission RUNNING (D4); chỉ cung cấp `camera_session_epoch` và `session_changed_at`.
- Hash và đồng bộ danh mục marker giữa PC và Pi; PC gửi bản đồ marker sang Pi.
- Phương pháp hiệu chuẩn camera với mặt sàn, hiệu chuẩn nội tại, bù thị sai theo độ cao marker xe, và việc dùng lại hay viết lại pose pipeline PC.
- Stage0 và stage1 ArUco; EKF; điều khiển motor từ pose.
- HTTP/1.1 keep-alive (chỉ bật khi số đo của bộ giả lập cho thấy cần).
- Xóa code camera Pi hoặc các công cụ stage0/1.

## Further Notes

- Tên `camera_session_id` trùng với trường cũ của camera Pi trong `/v1/status`; trường cũ chỉ còn khi camera Pi được bật và được ghi chú là di sản (D17).
- Các ngưỡng 300 ms, 2000 ms, 50 MB và 20 phiên đều là giá trị tạm chưa đo.
