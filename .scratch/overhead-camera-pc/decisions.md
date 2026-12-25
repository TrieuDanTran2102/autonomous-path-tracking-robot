# Camera trên cao nối với PC: các quyết định

Ghi ngày 2026-12-25, nhánh `feature/overhead-camera-pc` (tách từ `904be93` của `feature/path-tracking`). Đây là bản ghi quyết định sau buổi thảo luận, chưa phải spec. Spec và issues sẽ được viết ở bước P0 dựa trên file này.

## Hướng mới

Camera không gắn trên Pi nữa. Camera được lắp cố định trên cao, nối trực tiếp với PC. Marker gắn trên xe (**Marker xe**) và các marker cố định trên sân cùng nằm trong ảnh. PC chạy thuật toán ArUco để tính **Pose xe** rồi gửi về Pi. Pi không gửi ảnh lên PC nữa.

Pi vẫn chịu trách nhiệm **Bộ lập đường** và **Bộ bám đường** (ADR 0003 giữ nguyên). STM32 vẫn là nơi duy nhất cấp PWM.

## Quyết định

| # | Chủ đề | Quyết định |
| --- | --- | --- |
| D1 | Nguồn ảnh của dashboard | PC tự chạy mã lấy ảnh từ camera cục bộ và hiện preview. Bỏ cơ chế Camera link và mọi cơ chế liên quan camera gắn trên Pi khỏi dashboard. |
| D2 | Đường truyền pose PC→Pi | Dùng lại hạ tầng HTTP hiện có (tiền tố `/v1/`, Bearer token), vì chỉ gửi pose, không gửi ảnh. Chưa đo thì chưa đổi sang UDP/TCP. |
| D3 | Phiên camera | Mỗi lần mở camera là một **Phiên camera** mới, mã định danh `camera_session_id` (thuật ngữ trong `GLOSSARY.md`). Pose được lưu theo `camera_session_id`. Phải có xử lý mất kết nối (PC↔Pi, camera, mất marker xe). Tên này trùng `camera_session_id` cũ của Pi (uuid mỗi lần khởi động camera Pi); xem D17. |
| D4 | Session mới khi mission đang RUNNING | Session mới nghĩa là camera hoặc PC vừa reset. Pi dừng xe và chờ người vận hành xác nhận, không tự chạy tiếp. Cơ chế đồng bộ để không phải chạy lại từ đầu sẽ bàn sau (xem danh sách tạm hoãn). |
| D5 | Bản đồ marker sân | Pi giữ một bản sao tọa độ marker, người dùng nhập tay. **Vòng 1 (Q4) hoãn phần kiểm tra hash**: gói pose chưa mang `map_version`/`map_sha256`, Pi chưa từ chối pose vì lệch bản đồ. Người dùng tự giữ hai bản khớp nhau. Cơ chế PC gửi danh mục sang Pi cũng hoãn. Xem [deferred-work.md](deferred-work.md). |
| D6 | Code camera trên Pi và stage0/stage1 | **Phần mã camera Pi bị thay bởi D25** (xóa); stage0/stage1 vẫn hoãn. Giữ nguyên làm nguồn tham khảo, không xóa. Tắt mặc định bằng cờ cấu hình để Pi không khởi động camera khi chạy bình thường. Tạm hoãn mọi việc phát triển thêm. |
| D7 | Quy trình | Mọi chỉnh sửa nằm trên nhánh `feature/overhead-camera-pc`, không sửa trực tiếp `feature/path-tracking`. Các file agent (`AGENTS.md`, `GLOSSARY.md`, `docs/`, `.scratch/`) không còn bị `.gitignore` chặn. |
| D8 | Phạm vi (vòng 1, Q1) | Phiên này chỉ giao **đầu vào pose** trên Pi: nhận, kiểm tra, lưu, tính tuổi pose, quản lý phiên camera, kèm một cổng đọc (pose mới nhất, tuổi, trạng thái phiên) cho Bộ bám đường sau này. **Tạm hoãn Bộ bám đường và Bộ lập đường.** |
| D9 | Route pose (Q2) | `POST /v1/pose` gửi mẫu, `POST /v1/pose/end` khi đóng camera, `GET /v1/pose` đọc mới nhất và trạng thái. Cùng Bearer token hiện có. Thay dòng `POST /v1/mission/pose` đã dành trước trong `deferred-work.md` của path tracking. |
| D10 | Giao thức HTTP (Q3) | Giữ HTTP/1.0 hiện có của Pi. Bộ giả lập đo độ trễ; chỉ bật HTTP/1.1 keep-alive khi số đo cho thấy cần (ticket riêng, sau). |
| D11 | Quy tắc phiên camera (Q5) | PC sinh `camera_session_id` (UUID4) khi mở camera; `seq` bắt đầu 1, tăng 1 mỗi mẫu gửi. Pi giữ đúng một phiên hoạt động; phiên lạ đến lần đầu thay phiên cũ, quy tắc dừng xe khi mission RUNNING (D4) **không cài trong phiên này**, Pi chỉ cung cấp `camera_session_epoch` và `session_changed_at` (D18). Gói của phiên cũ nhận 409 `session_superseded`; `seq` bằng seq cuối trả 200 và bỏ qua; `seq` nhỏ hơn trả 409 `stale_seq`. PC đóng camera gọi `/v1/pose/end`; PC chết thì Pi tự hết hạn phiên. Mất mạng tạm thời trong cùng phiên: PC bỏ mẫu cũ, chỉ gửi mẫu mới nhất, `seq` vẫn tăng. |
| D12 | Ngưỡng thời gian (Q6) | Giá trị tạm, ghi chú "chưa đo": `pose_timeout_ms: 300` (khóa **đã có** trong `config/safety.yaml`, dùng lại thay vì tạo `pose_stale_ms`) và `pose_session_expiry_ms: 2000` (thêm mới). Code Pi trong `Workspace/` không đọc YAML nên nạp từ biến môi trường `PI_POSE_TIMEOUT_MS`, `PI_POSE_SESSION_EXPIRY_MS` qua `main.env`; `safety.yaml` ghi giá trị chuẩn. Tuổi pose tính theo đồng hồ Pi lúc nhận gói. |
| D13 | Lưu pose trên Pi (Q7) | Lưu cục bộ ngoài repo, dưới thư mục dữ liệu `~/.local/share/robot-pi/aruco/` như ảnh hiệu chuẩn (`PI_ARUCO_DATA_DIR`), không đưa vào repo. Mỗi mẫu nhận được, kể cả `lost`, ghi một dòng JSONL; kèm metadata phiên (bắt đầu, lý do kết thúc). Giới hạn dung lượng và số phiên giữ lại là ước đoán, xem `deferred-work.md`. Thư mục: `pose_sessions/<camera_session_id>/` gồm `pose.jsonl` và `session.json`, tách khỏi `sessions/` của ảnh chụp (D17). |
| D14 | Kiến trúc PC (Q8) | Tách `LocalCameraWorker` (luồng riêng, giữ khung mới nhất, tự mở lại), `PoseEstimator` hiện có (luồng xử lý) và `PoseSender` (luồng riêng, một request đang bay, bỏ mẫu cũ). GUI chỉ nhận tín hiệu hiển thị; `gui.py` chỉ nối dây, không viết lại cả file. Một tiến trình dashboard. Nguồn DEMO (`DemoCamera`, `DemoPiTransport`) giữ làm nguồn khung giả. |
| D15 | Code camera Pi bên PC (Q9) | **Thay thế bởi D25.** Đóng băng như phía Pi: giữ `pi_camera.py`, `pi_aruco.py`, `capture_main.py`, `capture_window.py`, các hàm camera/capture trong `PiHttpClient` và test liên quan; gỡ khỏi dashboard, không import khi khởi động, test vẫn chạy. Không xóa. |
| D16 | Test (Q10) | Bỏ các dòng `.gitignore` chặn `pc_software/tests/*` và `RaspberryPi/Workspace/test/*`; chỉ ignore `__pycache__/` và `picture/`, để test mới commit được. Làm trong ticket đầu tiên. |
| D17 | Tên trường và thư mục (vòng 2, Q12) | `GET /v1/pose` trả `camera_session_id` của phiên PC. Pose lưu ở `<data_root>/pose_sessions/<camera_session_id>/`, tách khỏi `sessions/` của ảnh chụp. `camera_session_id` cũ trong `/v1/status` chỉ còn khi camera Pi được bật (D21) và được ghi chú là của camera Pi, di sản. |
| D18 | Quy tắc D4 (Q13) | Không cài quy tắc dừng xe khi mission RUNNING trong phiên này. `GET /v1/pose` cung cấp `camera_session_epoch` (số đếm tăng mỗi lần phiên hoạt động đổi) và `session_changed_at` để mission sau này cài D4. Ghi vào `deferred-work.md`. |
| D19 | Gói pose (Q14, **bản tạm**) | Body JSON dưới 4096 byte, khung của Bản đồ điều hướng, đơn vị m và rad. Trường: `schema_version: 1`, `camera_session_id`, `seq`, `capture_time_ms` (đồng hồ PC, chỉ tham khảo), `status`, `pose: {x_m, y_m, heading_rad}` hoặc `null`, `quality`. `status` dùng lại `PoseStatus` của PC. Pi chỉ coi là dùng được khi `status = VALID` và `pose` không null. `heading_rad` chuẩn hóa về (−π, π]; giá trị không hữu hạn bị từ chối với 400. `quality` chỉ để hiển thị. PC gửi mỗi mẫu theo tốc độ camera, tối đa 30 Hz, và gửi `CAMERA_OFFLINE` mỗi 200 ms khi camera không ra khung. **Gói `POST` vẫn là bản tạm: các trường có thể đổi khi chạy với camera thật.** Danh sách trường của `GET /v1/pose` (9 trường cấp trên cùng: `state`, `camera_session_id`, `camera_session_epoch`, `session_changed_at`, `latest`, `sample_age_ms`, `pose_age_ms`, `usable`, `storage_ok`; trong `latest`: `seq`, `status`, `quality`, `pose`) đã được người dùng duyệt nguyên trạng ngày 2026-12-25 sau khi xem dữ liệu thật. |
| D20 | PC khi Pi từ chối hoặc im lặng (Q15) | 401: dừng gửi, báo `UNAUTHORIZED`. 409 `session_superseded` hoặc `stale_seq`: dừng gửi, POSE LINK `SUPERSEDED`, không tự mở phiên mới (người vận hành mở lại camera). Timeout, không tới được Pi hoặc 5xx: POSE LINK `RETRYING`, chỉ giữ mẫu mới nhất, `seq` vẫn tăng, nối lại thì gửi tiếp cùng phiên. |
| D21 | Cờ camera Pi (Q16) | **Thay thế bởi D25.** `PI_CAMERA_ENABLED`, mặc định `0`. Khi tắt: `CameraComponent` không khởi động `CameraFeed` hay `ArucoObservationFeed`; `/v1/status` trả `camera_link: {"online": false, "enabled": false}`; các route camera trả 503 `camera_disabled`. Stage0/1 và `camera_probe` đặt `=1`. Test hiện có truyền `feed` giả vẫn chạy. |
| D22 | Lỗi ghi lưu trữ pose (Q17) | Pi vẫn nhận và phục vụ pose. `GET /v1/pose` báo `storage_ok: false` và Pi ghi cảnh báo. Không từ chối pose vì lỗi ghi log. |
| D23 | Bộ giả lập PC (Q18) | `python -m autonomous_robot_pc.pose_simulator --scenario <file.json> --host ...`, dùng lại `PoseSender` và `PiHttpClient`; sinh pose đứng yên, đường thẳng hoặc vòng tròn. Test tự động dùng `PiHttpServer` trong tiến trình trên cổng ngẫu nhiên. Kịch bản nghiệm thu: 30 Hz bình thường; `MARKER_MISSING` và `POSE_LOST`; `seq` trùng, cũ, đảo thứ tự; phiên mới thay phiên cũ và gói phiên cũ đến muộn; `/v1/pose/end`; PC im lặng đến hết hạn; mất mạng rồi nối lại cùng phiên; Pi khởi động lại giữa phiên; token sai; body quá lớn; JSON hỏng; NaN hoặc vô cực. |
| D24 | ADR (Q20) | Đã viết [ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md), thay thế ADR 0001 và 0002 (hai file đó có dòng "Superseded"). ADR 0003 giữ nguyên. |
| D25 | Gỡ mã camera Pi (sau ticket 05) | Thay D15 và D21: mã camera Pi không còn đóng băng mà **bị xóa**, vì `PI_CAMERA_ENABLED=0` mặc định đã chứng tỏ không ai dùng. PC: xóa `pi_camera.py`, `pi_aruco.py`, `capture_main.py`, `capture_window.py`, lối vào `autonomous-robot-capture` và các hàm camera/capture của `PiHttpClient`. Pi: xóa `robot_pi/camera/`, `aruco_observations.py`, `aruco_pose_log.py`, các route `/v1/camera/*` (nay trả 404), `CameraComponent`, trường `camera_link` của `/v1/status`, cờ `PI_CAMERA_ENABLED` và `camera_probe`. **Giữ** làm công cụ ngoại tuyến tham chiếu cho phương án hiệu chuẩn PnP: `vision/` (`camera_intrinsics`, `marker_map`, `pose_inputs`, `aruco_scan`, `camera_pose`), `diagnostics/calibrate_camera` và `replay_aruco_pose`. `main.env` cũ có `PI_CAMERA_DEVICE` hoặc `PI_CAMERA_ENABLED` vẫn nạp được (hai khóa bị bỏ qua). Thư mục `markers/` chuyển sang `pc_software/markers/`. Mã cũ tra lại bằng tag git `pre-prune-pi-camera`. |

## Điều kiện mở lại stage0/stage1

Chỉ điều chỉnh stage0 và stage1 sau khi cả bốn điều kiện sau đã được kiểm chứng:

1. Camera mới kết nối được với PC và preview chạy trên dashboard.
2. Pi nhận được pose từ PC, kiểm thử bằng bộ giả lập PC.
3. Pose được lưu theo `session_id` (mỗi lần mở camera là session mới).
4. Các trường hợp mất kết nối được xử lý: mất mạng PC↔Pi, PC dừng, camera rút ra, camera không thấy marker xe, session cũ gửi muộn.

### Kết quả đối chiếu bốn điều kiện (ticket 06, 2026-12-25)

Cột "Test tự động" là các file test đang qua trong cây mã hiện tại; cột "Phần cứng" là thứ đã hoặc chưa được người vận hành kiểm. Không điều kiện nào được ghi là đạt hoàn toàn khi phần cứng chưa kiểm.

| # | Điều kiện | Test tự động | Phần cứng | Kết luận |
| --- | --- | --- | --- | --- |
| 1 | Camera kết nối PC, preview chạy trên dashboard | `test_local_camera.py` (mở, mất, mở lại, phiên mới, khóa phơi sáng), `test_local_camera_gui.py` (nút **Open CAMERA**, xóa khung khi LOST), `test_marker_strip.py` | **Đã kiểm:** camera USB thật chạy trên laptop, rút cắm thì `LOST` rồi phiên mới (có sửa lỗi DirectShow khung đen), nhận ra nhiều marker | **Đạt** |
| 2 | Pi nhận pose từ PC, thử bằng bộ giả lập | `test_pose_simulator.py` (mười kịch bản chạy với Pi trong tiến trình), `test_pose_http.py`, `test_pose_intake.py`, `test_pose_sender.py` | **Đã kiểm:** bộ giả lập chạy với Pi thật qua mạng LAN: độ trễ POST trung vị 12–27 ms, p95 25–47 ms, tối đa 54 ms, không mẫu nào bị bỏ | **Đạt** |
| 3 | Pose lưu theo `session_id` | `test_pose_store.py`, `test_pose_service.py`, `test_pose_link_gui.py` (khung giả → dashboard → Pi: có `pose_sessions/<camera_session_id>/`, mở lại camera thì phiên mới và `camera_session_epoch` +1) | Chưa mở thư mục lưu trên Pi thật sau một buổi chạy dashboard | **Đạt bằng test**; chờ xem file thật trên Pi |
| 4a | Mất mạng PC↔Pi | `test_pose_uplink.py`, `test_pose_sender.py` (RETRYING, chỉ giữ mẫu mới nhất, `seq` vẫn tăng, nối lại cùng phiên); kịch bản `network_loss` và `pi_restart` chỉ chạy trong test tự động (bộ giả lập không điều khiển được mạng hay tiến trình Pi) | **Chờ:** rút mạng và khởi động lại Pi thật rồi đối chiếu `GET /v1/pose` | **Đạt bằng test**; chờ phần cứng |
| 4b | PC dừng | `test_pose_intake.py` (phiên `EXPIRED` sau 2000 ms), `test_pose_uplink.py` (đóng camera gửi `/v1/pose/end`); kịch bản `silence_expires`, `end_of_session` | **Chờ:** tắt đột ngột dashboard với Pi thật | **Đạt bằng test**; chờ phần cứng |
| 4c | Camera rút ra | `test_local_camera.py`, `test_pose_uplink.py` (`camera_lost` gửi `CAMERA_OFFLINE`, `usable` false) | **Đã kiểm trên dashboard:** `LOST` rồi phiên mới. **Chờ:** thấy `CAMERA_OFFLINE` trên Pi thật | **Đạt bằng test**; chờ phần cứng |
| 4d | Không thấy marker xe | `test_pose_stream.py`, `test_pose_processor.py`; kịch bản `marker_missing_and_pose_lost` | **Chờ:** che marker thật; cần hiệu chuẩn sân (chưa có sân) để có `VALID` rồi `usable: false` | **Đạt bằng test**; chờ phần cứng |
| 4e | Phiên cũ gửi muộn | `test_pose_intake.py`, `test_pose_uplink.py` (`SUPERSEDED` không tự lấy lại phiên, kể cả khi camera tự mở lại; đổi token không gỡ `SUPERSEDED`); kịch bản `session_replaced`, `seq_faults` | **Chờ:** hai dashboard cùng lúc với Pi thật | **Đạt bằng test**; chờ phần cứng |

Tóm lại: điều kiện 1 và 2 đạt có cả phần cứng; điều kiện 3 và 4 đạt bằng test tự động, còn chờ một lần chạy dashboard thật với Pi, camera USB và Wi-Fi (bước cuối của [ticket 05](issues/05-switch-to-pose-path.md)). Bước đó cần sân đã hiệu chuẩn vì chỉ khi có hiệu chuẩn pose mới có tọa độ mét và `VALID`. Quyết định có mở lại stage0/stage1 hay không thuộc về người dùng.

## Danh sách tạm hoãn

Xem [deferred-work.md](deferred-work.md): Bộ bám đường và Bộ lập đường, mission RUNNING thật, hash bản đồ marker, cơ chế PC gửi danh mục marker, phương pháp hiệu chuẩn camera với mặt sàn, pose pipeline PC, stage0/stage1, HTTP/1.1 keep-alive.

## Đề xuất chưa chốt (từ thảo luận)

Các mục này chưa được duyệt; chỉ ghi để vòng 2 và P0 xét lại.

- Cấu hình PC cần độ cao marker xe so với sàn và độ lệch marker so với tâm hình chiếu thân xe.
- Camera: khóa exposure.

## Còn mở sau vòng 2

- Danh sách trường của gói pose (D19) là bản tạm, xét lại khi làm ticket 01.

## Ticket (đã chốt: 6 ticket)

Xem [spec.md](spec.md), [issues/](issues/) và [workflow.md](workflow.md). Thứ tự: 01 Pi nhận pose → 02 Pi lưu pose → 03 PC gửi pose và bộ giả lập; 04 PC camera cục bộ (song song); 05 chuyển hẳn sang đường pose mới (sau 03 và 04); 06 đồng bộ tài liệu (sau 05). Ticket 1 của phương án 5 ticket được tách làm 01 và 02 theo yêu cầu. Sau đó ticket 01 được tách tiếp thành ba lát cắt dọc 01a → 01b → 01c (chuỗi tuyến tính); 01 giữ vai trò ticket cha và "Blocked by: 01" nghĩa là cả ba lát đã xong. Mẫu không hợp lệ được gộp vào 01a theo yêu cầu.

## Hệ quả với tài liệu

- ADR 0001 (camera trên xe) và ADR 0002 (Pi sở hữu pose ArUco) bị thay thế bởi một ADR mới. ADR 0003 giữ nguyên.
- `GLOSSARY.md`: thêm **Marker xe**, **Session**, **Pose bị mất**; sửa nghĩa **Mốc ArUco** thành marker sân dùng để xác định quan hệ camera với mặt sàn.
- `SOURCE_MAP.md` và các sơ đồ Archify (overview, pc, pi, interfaces, capture) cần cập nhật khi mã thay đổi.

## Lộ trình

- **P0 – Tài liệu:** ADR mới, glossary, spec, issues cho tính năng này.
- **P1 – Pi nhận pose:** endpoint, session, timeout, log, kèm bộ giả lập PC phát pose có lỗi chủ ý.
- **P2 – PC mở camera:** preview, vòng đời session, xử lý mất kết nối, dashboard bỏ nguồn Pi camera.
- **P3 – PC tính pose thật:** marker sân và marker xe, gửi về Pi; so với vị trí đo tay.
- **P4 – Mở lại stage0/stage1** theo phạm vi mới, và quyết định pose pipeline PC.
