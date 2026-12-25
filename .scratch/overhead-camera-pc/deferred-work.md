# Những việc và quyết định để sau (feature camera trên cao nối PC)

Tài liệu này giữ các mục đã được nói rõ là **chưa làm trong phiên này**, hoặc chỉ chốt được sau phép đo hay thảo luận khác. Nó bổ sung cho [decisions.md](decisions.md) và không thay thế [deferred-work của feature path tracking](../../docs/feature-path-tracking/deferred-work.md). Khi mở lại một mục, đối chiếu quyết định mới với cả hai tài liệu.

## Ngoài phạm vi phiên này

| Mục | Quyết định hiện tại | Mở lại khi |
| --- | --- | --- |
| Bộ bám đường trên Pi | Không làm. [ADR 0003](../../docs/adr/0003-pi-runs-path-tracker.md) vẫn đúng. Phiên này chỉ chuẩn bị đầu vào pose cho nó (nhận, kiểm tra, lưu, tuổi pose, trạng thái phiên camera). | Đầu vào pose đã kiểm chứng theo bốn điều kiện trong `decisions.md` và bắt đầu làm Bộ bám đường. |
| Bộ lập đường | Không làm thêm trong feature này. Dòng `POST /v1/mission/pose` trong `deferred-work.md` của path tracking được thay bằng `POST /v1/pose`; cập nhật dòng đó khi làm route. | Mở lại endpoint pose/plan/accept của Bộ lập đường. |
| Tự chạy mission và trạng thái RUNNING | Không có trong mã (`START` trả `mission_start_unavailable`). Quy tắc "phiên camera mới khi mission RUNNING thì dừng xe và chờ người vận hành" (D4) **không được cài trong phiên này**; Pi chỉ cung cấp `camera_session_epoch` và `session_changed_at` trong `GET /v1/pose` để mission sau này dùng. | Có trạng thái mission chạy thật. Cần chốt cách xác nhận của người vận hành và cơ chế đồng bộ để không phải chạy lại từ đầu. |

## Tạm hoãn bằng quyết định

| Mục | Quyết định hiện tại | Mở lại khi |
| --- | --- | --- |
| Kiểm tra khớp bản đồ marker (hash) và bản sao danh mục marker trên Pi | Chưa làm. Gói pose chưa mang `map_version` hay `map_sha256`; Pi chưa từ chối pose vì lệch bản đồ. Người dùng tự giữ hai bản danh mục khớp nhau. | Dùng pose để chạy xe thật, hoặc tích hợp tạo/chọn mission. Quyết định lúc đó: đưa hash vào gói pose (cần `schema_version` hoặc trường tùy chọn để không đổi hợp đồng), và Pi fail-closed khi lệch. |
| Cơ chế PC gửi danh mục marker sang Pi | Chưa làm. Định dạng `marker_map_from_payload` của Pi đã sẵn cho việc này. | Cùng mục trên. |
| Phương pháp hiệu chuẩn camera với mặt sàn | **Tạm chọn hướng (A)** (2026-12-25, do hết thời gian): giữ homography từ 4 góc sân do người dùng click như `FloorCalibration.from_corners`, **không hiệu chuẩn nội tại và không khử méo** (`calibration.intrinsics_file: null` trong `config/camera.yaml`). Giới hạn đã biết: méo ống kính không được bù nên sai số vị trí và heading có thể lớn hơn ở rìa ảnh so với giữa sân; marker xe nằm cao hơn mặt sàn nên tâm marker lệch xuyên tâm so với điểm dưới sàn (thị sai, có cả khi đã khử méo); `marker_to_robot_center` vẫn là 0.0 cho đến khi đo trên xe thật. Sai số đo được tại các điểm biết trước: **chưa đo**. Hai hướng còn lại: (B) homography từ các Mốc ArUco có tọa độ đã đo; (C) PnP với hiệu chuẩn nội tại, bù được méo ống kính và độ cao marker xe. Không đổi hợp đồng gửi pose. | Phép đo sai số tại các điểm biết trước (giữa sân và sát mép) vượt ngưỡng chấp nhận, đặc biệt nếu rìa sai rõ rệt hơn giữa sân. Khi đó làm hiệu chuẩn nội tại và khử méo (hướng C) rồi so lại trên cùng dữ liệu. |
| Pose pipeline của PC | Chưa quyết định dùng lại `aruco_localizer.py`, `pose_filter.py`, `pose_stream.py` hay viết lại. | Dashboard mới đã đi vào hoạt động; người dùng sẽ yêu cầu hoàn thiện. |
| Stage0 và stage1 ArUco | Tạm hoãn đến khi bốn điều kiện trong `decisions.md` đạt. Khi mở lại cần xác định lại phạm vi: hiệu chuẩn nội tại vẫn cần cho camera mới nhưng chạy trên PC. | Bốn điều kiện trong `decisions.md` đạt. |
| HTTP/1.1 keep-alive trên Pi | Giữ HTTP/1.0 hiện có. Chỉ bật khi số đo độ trễ của bộ giả lập cho thấy cần; đổi giao thức chạm các đường lỗi của route mission và command. | Đo độ trễ chụp→nhận vượt ngân sách của Bộ bám đường. |

## Chờ phép đo thật trước khi chốt

| Mục | Điều đã thống nhất | Dữ liệu cần có |
| --- | --- | --- |
| Ngưỡng thời gian | Giá trị tạm, ghi chú "chưa đo": `pose_timeout_ms: 300` (khóa đã có trong `config/safety.yaml`) và `pose_session_expiry_ms: 2000`; Pi nạp qua `PI_POSE_TIMEOUT_MS` và `PI_POSE_SESSION_EXPIRY_MS`. Tuổi pose tính theo đồng hồ Pi lúc nhận gói. | Đo độ trễ và tần số gói pose thật từ PC qua Wi-Fi tới Pi. |
| Giới hạn lưu trữ pose trên Pi | Con số ban đầu (50 MB mỗi phiên camera, giữ 20 phiên gần nhất) là ước đoán, nằm ở hằng số `MAX_SESSION_BYTES` và `MAX_SESSIONS_KEPT` trong `pose_store.py`. | Dung lượng thẻ nhớ Pi và thời lượng một buổi thử thực tế. |
| Tốc độ gửi và chất lượng pose | Chưa đặt ngưỡng FPS, sai số vị trí/hướng hay tỷ lệ pose hợp lệ. Trường `quality` chỉ để tham khảo, Pi không dùng nó làm ngưỡng. | Log thật từ camera trên cao, cả khi xe đứng yên và di chuyển. |
