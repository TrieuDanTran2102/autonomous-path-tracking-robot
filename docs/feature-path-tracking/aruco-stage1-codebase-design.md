# Thiết kế mã nguồn chuẩn bị ArUco giai đoạn 1

> Trạng thái: thiết kế để review, **chưa triển khai mã**. Nguồn quyết định: [kế hoạch trước/sau khi gắn camera](aruco-stage1-before-after-mount.md), [spec ArUco](../../.scratch/path-tracking-aruco/spec.md). Thiết kế này xét mã hiện tại trong `RaspberryPi/Workspace/` và `pc_software/src/autonomous_robot_pc/`; không dùng `RaspberryPi/src/robot_pi/` làm điểm khởi động Pi.

## Kết luận cấu trúc

Giữ **một chủ camera** trong PiService. Ứng dụng PC mới chỉ hiển thị ảnh và yêu cầu Pi lưu frame; phép hiệu chuẩn và tính pose chạy trên Pi. Không tạo ba dự án `calibration/`, `aruco/`, `collector/` có `camera.py`, `main.py` và dependency riêng. Chia module theo trách nhiệm có interface rõ: cấp frame, lưu bộ ảnh, hiệu chuẩn nội tại, đọc danh mục mốc và ước lượng pose.

Thiết kế đi theo bốn lát cắt có thể kiểm chứng độc lập:

1. **Thu ảnh:** Pi lưu PNG/JSON; ứng dụng PC có hai khung ảnh, ba mode và đếm ngược 3 giây.
2. **Hiệu chuẩn nội tại:** lệnh offline trên Pi dùng ảnh `calibration`, đánh giá bằng ảnh `validation` và xuất file nội tại có phiên bản.
3. **Pose camera trước khi gắn xe:** đọc danh mục mốc thử, dùng bộ quét ArUco hiện có và PnP trên ảnh `pose_test`; không gọi kết quả này là pose tâm xe.
4. **Sau khi gắn xe:** đo phép lắp camera–tâm xe, biến đổi pose camera sang pose xe và kiểm chứng ở các điểm đo độc lập; chưa thêm EKF hoặc điều khiển motor.

## Điểm nối và interface

| Module | Interface dành cho nơi gọi | Phần được giữ bên trong module |
| --- | --- | --- |
| `CameraFeed` hiện có, mở rộng | `latest_raw()` trả frame BGR mới nhất còn tươi; `latest()` tiếp tục trả preview JPEG như hiện tại; `status()` báo tuổi frame. | Một `VideoCapture`, mã frame và timestamp; công bố frame BGR trước, mã hóa JPEG theo nhịp preview. Không mở camera thứ hai khi chụp PNG hoặc chạy ArUco. |
| `CaptureArchive` trên Pi | `capture(request) -> capture_record`; `read_image(session_id, capture_id) -> PNG bytes`. | Kiểm tra mode/session/frame tươi, tạo `session.json`, lưu cặp PNG/JSON, kiểm tra trùng ID, đọc ảnh và báo lỗi lưu trữ. Lệnh HTTP không xử lý tên file trực tiếp. |
| `PiHttpClient` hiện có, mở rộng | `capture_image(...) -> capture_record`; `read_captured_image(...) -> PNG bytes`. | Bearer token, timeout, kiểm tra JSON/PNG và mã lỗi. Cửa sổ Qt không tự ghép URL hay parse HTTP. |
| `CameraIntrinsics` trên Pi | `fit(calibration_images, board) -> result`; `validate(result, validation_images) -> report`; `load(path, camera_mode) -> intrinsics`. | Nhận dạng góc chessboard, loại ảnh không dùng được, tính ma trận/hệ số méo và kiểm tra dữ liệu đầu vào. Lệnh offline chỉ chuyển đường dẫn và ghi đầu ra. |
| `MarkerCatalog` trên Pi | `load(path) -> catalog`; cùng bộ kiểm tra payload JSON sẽ dùng khi PC nạp map về sau. | Quy tắc `schema_version`, `map_version`, từ điển, ID duy nhất 0–49, cạnh dương, pose và quy ước tọa độ đã ghi trong spec. |
| `ArucoPoseEstimator` trên Pi | `estimate(observations, intrinsics, catalog) -> camera_pose_or_reason`. | PnP một marker, kiểm tra nghiệm/sai số chiếu lại, marker không biết, phiên bản sai và trạng thái `pose = null`. Sau khi có phép lắp mới đổi sang tâm xe. |
| `PoseResultLog` trên Pi | `append(result)` và `close()`. | Ghi bản ghi pose/trạng thái cùng frame, timestamp, ID, phiên bản map/hiệu chuẩn và thời gian xử lý ra JSONL để phát lại, đo và điều tra; dùng cùng dạng bản ghi cho ảnh lưu và luồng trực tiếp. |

`CameraFeed` là điểm nối với phần cứng thật; thử qua `opener` giả đang có. `CaptureArchive` nhận nguồn frame và thư mục dữ liệu từ bên ngoài, nên có thể thử bằng frame giả và thư mục tạm. Phép tính hiệu chuẩn, danh mục và PnP nhận dữ liệu đã đọc; không phụ thuộc Qt, HTTP hoặc UART. Không tạo thêm interface trừu tượng chỉ có một adapter và không có nhu cầu thay thế thực tế.

### Luồng frame cần sửa trước PnP trực tiếp

[Mã hiện tại](../../RaspberryPi/Workspace/robot_pi/camera/camera_service.py) chỉ công bố frame sau khi tạo JPEG theo `preview_fps` mặc định 10; [luồng quan sát](../../RaspberryPi/Workspace/robot_pi/vision/aruco_observations.py) đọc chính frame này. Để đáp ứng spec giai đoạn 1:

1. Mỗi lần `VideoCapture.read()` thành công tăng `frame_id` và công bố frame BGR mới nhất với timestamp ghi ngay sau lần đọc. Không gọi timestamp này là thời điểm phơi sáng của cảm biến.
2. Nhánh preview mã hóa JPEG ở nhịp riêng, chỉ từ các frame đã công bố; `GET /v1/camera/frame` tiếp tục có hành vi JPEG/204 và token như giai đoạn 0. `camera_link.online` hiện có tiếp tục phản ánh preview tươi để dashboard cũ không đổi nghĩa.
3. Thu ảnh PNG và quét ArUco đọc nhánh BGR. Bộ quét xử lý tối đa một frame ID một lần, bỏ frame cũ nếu xử lý chậm; HTTP chỉ đọc kết quả đã tính. Quan sát ID/bốn góc của giai đoạn 0 vẫn giữ định dạng hiện tại.
4. `CaptureArchive` sao chép frame được chọn trước khi nén PNG, không giữ khóa camera trong lúc ghi đĩa. Chỉ nhận frame chưa quá ngưỡng tuổi hiện có; đo trên Pi trước khi chỉnh ngưỡng hay đặt mục tiêu FPS.

Tiếp tục dùng chế độ camera native khi không có ghi đè đã thử thành công. Kích thước 640 × 480 là số đo của thiết bị trong lần thử trước, không phải cấu hình ép cho mọi camera. `session.json` ghi cả cấu hình được yêu cầu và kích thước frame thực nhận để phát hiện lệch chế độ.

Khi thêm PnP, luồng ArUco công bố quan sát ngay sau bước nhận ID/bốn góc, sau đó tính và ghi kết quả pose. Vì vậy lỗi hoặc thời gian xử lý PnP không biến kết quả nhận ID của giai đoạn 0 thành pose giả. Kết quả pose chỉ dùng trong Pi và log thử nghiệm của giai đoạn này; chưa thêm route pose cho PC.

Việc sửa nhịp frame sẽ làm `frame_id` preview có thể nhảy số. Mã PC hiện chỉ yêu cầu ID tăng; bài thử giai đoạn 0 phải được chạy lại để xác nhận hành vi này.

## Hợp đồng thu ảnh Pi–PC đề xuất

- Ứng dụng PC tạo `session_id` mới khi mở và `capture_id` duy nhất cho mỗi lần bấm Chụp. Pi chỉ nhận ID đúng dạng UUID và mode thuộc `calibration`, `validation`, `pose_test`; không nhận đường dẫn file từ PC.
- `GET /v1/status` bổ sung `camera_session_id` và kích thước frame hiện có trong `camera_link`. Ứng dụng PC tách phiên bộ ảnh khi mã phiên Pi hoặc kích thước/chế độ thay đổi. Các trường status cũ giữ nguyên.
- `POST /v1/camera/captures` có Bearer token; body gồm `session_id`, `capture_id`, `mode`, `expected_camera_session_id` và kích thước frame mong đợi. Pi đối chiếu với frame BGR đang tươi, cố định cấu hình trong `session.json`, lưu PNG/JSON rồi trả bản ghi gồm ID, frame ID, thời điểm nguồn, mode và đường đọc ảnh. Cùng `capture_id` gửi lại cùng nội dung trả bản ghi cũ; cùng ID với nội dung khác bị từ chối. Điều này xử lý trường hợp PC mất phản hồi sau khi Pi đã lưu.
- `GET /v1/camera/captures/<session_id>/<capture_id>/image` có Bearer token, trả đúng PNG đã lưu. Khung ảnh đã chụp chỉ thay khi yêu cầu lưu **và** lấy lại ảnh thành công. Nếu lấy lại lỗi, Pi vẫn giữ file và UI báo chưa xác nhận được ảnh.
- Camera không có frame tươi hoặc phiên không khớp: trả lỗi có mã rõ và không tạo ảnh. Lỗi ghi đĩa: trả lỗi lưu trữ, preview và luồng ArUco tiếp tục hoạt động. Một cặp ảnh/metadata chỉ được coi hợp lệ khi cả hai file đã lưu xong; lệnh offline bỏ qua cặp thiếu và ghi lý do.

Đếm ngược 3 giây, hủy đếm ngược, PI LINK/CAMERA LINK và ảnh đã lưu gần nhất thuộc trạng thái của ứng dụng PC. Pi chỉ nhận yêu cầu một ảnh khi đếm ngược kết thúc và luôn tự kiểm tra frame tươi; trạng thái nút bấm trên PC không thay thế kiểm tra này.

`ConnectionPanel` hiện kiểm tra PI LINK qua `/v1/ping`; yêu cầu `/v1/status` có Bearer token sẽ quyết định CAMERA LINK và quyền chụp thực tế, vì ping thành công chưa chứng minh token đúng. `ConnectionService` hiện phát kết quả dưới dạng `object` ở Qt nhưng chú thích kiểu còn là `PiReply`; khi thêm phản hồi PNG, mở rộng kiểu phản hồi hoặc bọc PNG trong một kiểu kết quả rõ ràng, không gọi đọc ảnh đồng bộ trên luồng UI.

## Danh sách file mã nguồn

### Raspberry Pi Workspace

| File | Thay đổi |
| --- | --- |
| `robot_pi/camera/camera_service.py` | Sửa: công bố BGR cho xử lý, giữ preview JPEG tách nhịp. |
| `robot_pi/camera/capture_archive.py` | **Mới:** module sâu quản lý phiên, lưu cặp PNG/JSON và đọc ảnh theo ID. Không tự mở camera. |
| `robot_pi/vision/aruco_observations.py` | Sửa: đọc frame BGR mới nhất, công bố quan sát giai đoạn 0 như cũ; sau lát cắt PnP công bố thêm pose Pi. |
| `robot_pi/vision/aruco_scan.py` | Dùng lại bộ nhận diện `DICT_4X4_50`, không viết detector thứ hai. |
| `robot_pi/vision/camera_intrinsics.py` | **Mới ở lát cắt 2:** đọc/kiểm tra nội tại và tính/đánh giá chessboard. Nếu phần thuật toán lớn lên, tách nội bộ mà không mở rộng interface cho nơi gọi. |
| `robot_pi/vision/marker_catalog.py` | **Mới ở lát cắt 3:** danh mục JSON và quy tắc kiểm tra từ spec. |
| `robot_pi/vision/aruco_pose.py` | **Mới ở lát cắt 3:** PnP và kết quả pose camera hoặc nguyên nhân không hợp lệ. |
| `robot_pi/vision/pose_result_log.py` | **Mới ở lát cắt 3:** ghi bản ghi pose/trạng thái để phân tích trên Pi, tách khỏi thuật toán PnP. |
| `robot_pi/vision/camera_mount.py` | **Mới sau khi gắn xe:** đọc phép lắp 3D đã đo và đổi pose camera thành pose tâm xe 2D; chưa tạo trong phần chuẩn bị. |
| `robot_pi/diagnostics/calibrate_camera.py` | **Mới ở lát cắt 2:** entry point offline đọc phiên ảnh và bảng A4, tạo `intrinsics.json` + báo cáo. |
| `robot_pi/diagnostics/replay_aruco_pose.py` | **Mới ở lát cắt 3:** chạy cùng pipeline pose trên ảnh đã lưu, so với số đo giá đỡ khi có. |
| `robot_pi/api/http_server.py`, `robot_pi/app/pi_service.py` | Sửa ở lát cắt 1: nối `CaptureArchive` với HTTP, giữ camera một chủ và các route cũ. |
| `robot_pi/app/paths.py`, `robot_pi/app/main_config.py`, `config/main.env.example` | Sửa ở lát cắt 1: mặc định gốc dữ liệu và cho phép ghi đè bằng `PI_ARUCO_DATA_DIR` có kiểm tra. |
| `docs/CAMERA.md` | Sửa: lệnh chạy công cụ chụp, hiệu chuẩn offline, nơi lưu file và cách kiểm tra Pi thật. |

Các đường dẫn tương đối trong bảng này tính từ `RaspberryPi/Workspace/`. Lệnh offline chạy bằng `PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.calibrate_camera ...`; không thêm script vào `RaspberryPi/pyproject.toml` vì package đó hiện trỏ tới cây `RaspberryPi/src/robot_pi/` khác với Pi Workspace.

### PC software

| File | Thay đổi |
| --- | --- |
| `src/autonomous_robot_pc/capture_main.py` | **Mới:** entry point riêng cho công cụ chụp, không sửa `main.py` để thêm chế độ. |
| `src/autonomous_robot_pc/capture_window.py` | **Mới:** hai khung ảnh, chọn mode, đếm ngược/hủy, PI LINK/CAMERA LINK và lỗi. Giữ logic giao diện tại đây; không đặt xử lý ảnh/hệ file ở cửa sổ. |
| `src/autonomous_robot_pc/camera/camera_view.py` | **Mới do tách:** chuyển `CameraView` đang nằm trong `gui.py` để cả dashboard chính và công cụ chụp dùng lại mà công cụ chụp không phải import toàn bộ dashboard. |
| `src/autonomous_robot_pc/gui.py` | Sửa nhỏ: nhập `CameraView` từ module dùng chung; không thêm nút chụp hoặc thay luồng mission. |
| `src/autonomous_robot_pc/communication/http_client.py` | Sửa: hai thao tác thu/đọc ảnh, kiểm tra metadata và PNG. |
| `src/autonomous_robot_pc/connection_panel.py`, `communication/connection_service.py`, `camera/pi_camera.py` | Dùng lại PI LINK, HTTP ngoài luồng Qt và preview; chỉ tách thêm logic CAMERA LINK khi thật sự có mã trùng. |
| `pyproject.toml` | Thêm console entry point riêng, ví dụ `autonomous-robot-capture`; giữ `autonomous-robot-pc`. |

`CameraView` hiện nằm trong [dashboard lớn](../../pc_software/src/autonomous_robot_pc/gui.py). Import nguyên `gui.py` từ công cụ chụp sẽ kéo theo mission, pose demo và các điều khiển không liên quan; đây là một lần tách có hai nơi gọi thật. Không tạo thêm file theme hay lớp điều khiển chung nếu chỉ dùng một lần.

## Dữ liệu sinh trên Pi

Gốc mặc định đề xuất: `~/.local/share/robot-pi/aruco/`, có thể ghi đè bằng cấu hình Pi. Đây là dữ liệu đo, không được tạo trong repository hay commit ảnh. Không thay `~/.local/state/robot-pi/camera_probe.jpg` vốn chỉ là ảnh kiểm tra nhanh.

```text
<data_root>/
├── chessboard.json                    # Một tờ A4: góc trong, cạnh ô đo thực tế
├── marker_maps/
│   └── <map_version>.json             # Danh mục mốc thử/sân, cùng schema
├── sessions/
│   └── <session_id>/
│       ├── session.json               # Phiên ảnh + camera_session_id + cấu hình
│       ├── calibration/
│       │   ├── <capture_id>.png
│       │   └── <capture_id>.json
│       ├── validation/
│       │   ├── <capture_id>.png
│       │   └── <capture_id>.json
│       └── pose_test/
│           ├── <capture_id>.png
│           └── <capture_id>.json     # Có thể bổ sung số đo đối chiếu sau
├── intrinsics/
│   └── <calibration_version>/
│       ├── intrinsics.json            # Matrix, distortion, độ phân giải, nguồn
│       └── report.md                  # Ảnh dùng/loại và validation
├── pose_runs/
│   └── <run_id>/
│       ├── samples.jsonl              # Pose camera/xe hoặc lý do không hợp lệ
│       └── report.md                  # So sánh ở mốc đã đo, nếu có
└── mounts/                            # Chỉ tạo sau khi gắn camera lên xe
    └── <mount_version>.json           # Camera ↔ tâm xe, đo độc lập
```

`session.json` lưu `schema_version`, `session_id`, `camera_session_id`, thời điểm tạo, thiết bị/cấu hình yêu cầu và kích thước frame quan sát được. JSON cạnh ảnh lưu `schema_version`, `capture_id`, mode, `frame_id`, `capture_time_ms`, kích thước, tên PNG và trạng thái chọn/loại. Với `pose_test`, số đo giá đỡ và mức độ đầy đủ của số đo là trường tùy chọn. Khi đọc, kiểm tra JSON và PNG cùng ID; ảnh thiếu dữ liệu đối chiếu vẫn dùng được để xem kết quả pose nhưng không được tính sai số. `chessboard.json` chỉ có một bản in thật; số góc và cạnh ô phải điền trước khi chạy hiệu chuẩn, không cần hiện trên công cụ chụp.

`intrinsics.json` giữ bản sao thông số bảng, danh sách phiên/ảnh nguồn, độ phân giải và phiên bản để có thể truy vết khi bảng hoặc camera thay đổi. Nội tại camera và phép lắp camera–xe là hai dữ liệu khác nhau; đổi góc lắp không ghi đè nội tại. Danh mục marker dùng quy ước tọa độ và trường đã chốt trong spec. Không tạo `output/undistorted/` hàng loạt; chỉ tạo ảnh minh họa nếu báo cáo cần điều tra một trường hợp cụ thể.

## Kiểm chứng qua interface

- Dùng nguồn frame giả hiện có trong `test/test_camera_http.py` để kiểm tra từ yêu cầu HTTP có token đến cặp PNG/JSON, đọc lại đúng ảnh, frame quá hạn, phiên camera đổi, ID lặp và lỗi lưu trữ. Khẳng định preview/ArUco giai đoạn 0 vẫn chạy khi lưu ảnh lỗi.
- Dùng transport HTTP giả và Qt offscreen đang có trong `pc_software/tests/test_pi_camera.py` để kiểm tra đếm ngược/hủy, mode, hai khung ảnh, nhãn ảnh cũ và CAMERA LINK mất. Test chỉ quan sát trạng thái giao diện và file Pi trả về, không khóa vào hàm private.
- Với hiệu chuẩn, dùng ảnh chessboard thật và ảnh validation tách biệt; báo cáo phải ghi ảnh bị loại cùng nguyên nhân. Đo thời gian và sai số trên Pi thật trước khi chốt ngưỡng.
- Với PnP, phát lại ảnh `pose_test` có một marker, marker lạ, mất/che marker và ảnh có số đo giá đỡ. Kết quả không hợp lệ có `pose = null` cùng lý do; pose camera trên giá đỡ chưa được gắn nhãn pose xe.

## Việc cần đồng bộ trước ticket

[Spec ArUco](../../.scratch/path-tracking-aruco/spec.md) hiện ghi chưa cần tự lưu ảnh trên Pi; quyết định mới đã thay đổi phần này. Cập nhật spec với luồng chụp, lưu dữ liệu, entry point PC riêng và tiêu chí kiểm chứng trước khi chia ticket. Khi triển khai làm đổi entry point/HTTP/quan hệ gọi, cập nhật [SOURCE_MAP.md](../../SOURCE_MAP.md) và sơ đồ tương ứng theo hướng dẫn của repo. Chưa đặt ngưỡng số cho sai số, FPS hoặc kích thước chessboard khi chưa xem ảnh và số đo trên Pi thật.
