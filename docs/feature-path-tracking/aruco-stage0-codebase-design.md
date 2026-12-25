# Đề xuất cấu trúc mã nguồn Pi cho ArUco giai đoạn 0

> Phạm vi chạy được đầu tiên đã được thu hẹp thành [một marker → ID trên terminal](aruco-stage0-minimum-design.md). Các thay đổi frame gốc, thống kê và bằng chứng dưới đây là hướng hoàn thiện tiếp theo.

Trạng thái: đề xuất để duyệt trước khi tách ticket và viết mã. Mục tiêu của giai đoạn 0 là chạy một lệnh trên Raspberry Pi 4 với camera đặt ngoài xe, nhận đúng ID Mốc ArUco và bốn góc ảnh, đồng thời có kết quả kiểm tra lại được. Chưa tính Pose xe.

## Điều kiện từ mã hiện có

- [CameraFeed](../../RaspberryPi/Workspace/robot_pi/camera/camera_service.py) là nơi duy nhất trong chương trình Pi chính mở camera USB. Hiện nó chỉ công bố frame sau bước giới hạn JPEG preview, mặc định 10 FPS; camera yêu cầu chụp 15 FPS. Vì vậy bộ nhận dạng không nên lấy đầu vào từ ảnh preview nếu muốn đo nhịp camera thật.
- [PiService](../../RaspberryPi/Workspace/robot_pi/app/pi_service.py) quản lý camera, UART và HTTP. [main.py](../../RaspberryPi/Workspace/main.py) yêu cầu token dù chỉ thử camera. [camera_probe.py](../../RaspberryPi/Workspace/test/camera_probe.py) đã là tiền lệ cho lệnh chẩn đoán chạy độc lập, không cần UART hoặc token.
- Pipeline ArUco hiện có trên PC dùng camera nhìn từ trên cao và marker trên xe. Nó không cung cấp phép tính cần cho camera trên xe nhìn marker dưới sàn; giai đoạn 0 không cần chuyển pipeline đó sang Pi.

## Hình dạng đề xuất

```text
RaspberryPi/Workspace/
├── robot_pi/
│   ├── camera/
│   │   └── camera_service.py       # mở camera một lần; thêm đầu ra frame gốc
│   ├── vision/                     # mới: nhận dạng ảnh, không sở hữu camera
│   │   ├── __init__.py
│   │   └── aruco_scan.py            # ID + bốn góc; chưa có pose/map
│   └── diagnostics/
│       └── aruco_probe.py           # mới: lệnh thử độc lập trên Pi
└── test/
    └── test_aruco_probe.py          # mới: kiểm tra từ frame đến kết quả lệnh
```

Luồng chạy:

```mermaid
flowchart LR
    USB[Camera USB] --> FEED[CameraFeed]
    FEED -->|frame gốc mới nhất| SCAN[ArUco scanner]
    FEED -->|JPEG theo nhịp preview| OLD[Đường xem ảnh hiện có]
    SCAN -->|ID và bốn góc| PROBE[Lệnh aruco_probe]
    PROBE --> OUT[Terminal và ảnh mẫu tùy chọn]
```

Chọn một lệnh chẩn đoán độc lập làm đường chạy đầu tiên. Lệnh này dùng `CameraFeed` trong **một tiến trình riêng**, nên không chạy đồng thời với `main.py` trên cùng camera. Nó không cần thêm route HTTP hoặc thay đổi luồng UART. Khi cần tích hợp Pi chính về sau, cùng module nhận dạng có thể được gọi từ vòng đời Pi mà không chép lại thuật toán.

## Module và interface

### CameraFeed: thêm một seam frame gốc

Giữ interface preview hiện có cho HTTP/PC. Thêm một kiểu frame gốc bất biến về metadata, chứa `frame_id: int`, thời điểm đọc frame theo đồng hồ đơn điệu, `capture_time_ms: int` ghi ngay sau `capture.read()`, và ảnh BGR. Ảnh được coi là chỉ đọc; caller không sửa mảng ảnh do camera cung cấp.

Interface mới đề xuất: `wait_for_capture(after_frame_id, timeout_s) -> CapturedFrame | None`. Nó trả **frame gốc mới nhất** có ID lớn hơn `after_frame_id`, hoặc `None` nếu chưa có frame mới trong thời gian chờ. Chỉ giữ một frame gốc mới nhất, không dựng hàng đợi ảnh tăng vô hạn. Nếu bộ nhận dạng chậm hơn camera, ID có thể nhảy; đó là frame được bỏ qua, không phải lỗi thứ tự. Camera tiếp tục cấp preview theo interface cũ.

`CameraFeed` tăng ID theo từng frame gốc đã đọc. JPEG preview mang ID của frame gốc tương ứng, nên ID preview có thể không liên tiếp. Cần giữ các kiểm tra hiện có về frame mới, frame hết hạn và phục hồi camera. Bản đầu có thể tiếp tục mã hóa JPEG trong luồng chụp; đo trên Pi thật rồi mới quyết định có cần tách việc mã hóa sang luồng khác.

### ArUco scanner: một interface nhận ảnh, trả quan sát

Module `vision/aruco_scan.py` giữ một interface chính: `scan(CapturedFrame) -> ScanResult`. Phần bên trong chọn từ điển, gọi OpenCV, đổi ID sang `int` Python và đổi bốn góc thành các cặp số thực pixel. Module này không mở camera, không ghi file và không biết Bản đồ điều hướng.

`ScanResult` chứa ID frame, `capture_time_ms`, tên từ điển và danh sách `MarkerObservation`. Mỗi quan sát chứa `marker_id: int` và đúng bốn góc ảnh. Danh sách rỗng nghĩa là **có frame nhưng không thấy marker**; không dùng nó để biểu thị camera ngừng cấp frame. Giai đoạn 0 dùng `DICT_4X4_50` như cấu hình ban đầu của dự án; ID hợp lệ là số nguyên `0–49`. Nhận mọi ID trong từ điển, không lọc theo danh mục marker của map ở bước này.

Một kết quả có thể chứa nhiều marker, kể cả hai bản in trùng ID; không tự gộp các quan sát. Việc phát hiện ID trùng trong sân và quyết định có dùng nó để tính pose thuộc giai đoạn sau. Không thêm tâm marker, pose, độ tin cậy giả định hay trạng thái mission vào interface này.

### Lệnh aruco_probe: nhìn thấy kết quả trên Pi

Lệnh chẩn đoán tạo `CameraFeed` và scanner, xử lý từng frame gốc mới, rồi in ID, góc ảnh và `frame_id`. Có thể cho người vận hành truyền danh sách ID dự kiến và thời gian thử; cuối lượt in số frame đã xử lý, số frame không thấy marker, số lần thấy từng ID, FPS đo được và các ID dự kiến còn thiếu. Nếu camera không mở/không cấp frame, lệnh báo lỗi camera riêng; khi hết thời gian hoặc người dùng dừng, nó đóng camera.

Chỉ lưu **một ảnh mẫu khi người thử yêu cầu** để đối chiếu ID/góc ảnh. Đây là thao tác chẩn đoán chủ động, không phải dịch vụ tự động lưu ảnh trên Pi đã được [để sau](deferred-work.md). Đầu ra terminal đủ để kiểm tra lần đầu; định dạng log dài hạn và công cụ phát lại thuộc bước tiếp theo.

## Vì sao chọn seam này

- Seam ngoài là frame gốc đi vào scanner và `ScanResult` đi ra. Một lời gọi trả toàn bộ quan sát của một frame; caller không phải biết cách dựng từ điển hay đọc ma trận ID của OpenCV. Đây là module đủ sâu cho giai đoạn 0.
- Seam camera đã có khả năng thay nguồn chụp trong test. Dùng nó để đưa ảnh giả/ảnh đã ghi vào lệnh thử; không tạo thêm một interface nguồn ảnh chỉ để có một adapter giả.
- Lệnh chẩn đoán là adapter vận hành đầu tiên. Nó chứng minh nhận dạng trên Pi thật trước khi thêm bộ đọc PC, catalog marker, hiệu chuẩn và pose.

## Kiểm chứng giai đoạn 0

1. Với frame chứa marker ArUco đã biết ID, lệnh in đúng ID và bốn góc hữu hạn, nằm trong kích thước ảnh. Với frame trống, kết quả có danh sách quan sát rỗng.
2. Với nguồn chụp giả nhanh hơn nhịp JPEG preview, scanner vẫn nhận frame gốc mới; không xử lý hai lần cùng ID. Đường preview hiện có vẫn trả JPEG và trạng thái camera như trước.
3. Với camera không có frame, lệnh báo lỗi hoặc timeout camera; không báo nhầm thành một frame không có marker.
4. Trên Pi và camera thật, người vận hành thử từng marker đã in ở các điều kiện ánh sáng/khoảng cách đã ghi; lệnh báo ID dự kiến thấy/không thấy và FPS thực đo. Có ảnh mẫu để điều tra khi một ID bị nhận sai.

Cổng hoàn thành ở đây là **nhận dạng ID hoạt động và kiểm tra lại được**. Không lấy một lần chạy thành công để kết luận độ chính xác pose, độ trễ đạt mục tiêu hay bố trí marker cuối cùng.

## Chưa đưa vào mã giai đoạn 0

Danh mục marker gắn map, hiệu chuẩn camera, PnP, Pose xe, EKF, luồng kết quả PC–Pi và chạy motor được giữ cho các bước sau. [Spec ArUco](../../.scratch/path-tracking-aruco/spec.md) vẫn mô tả các giai đoạn tiếp theo; [deferred-work.md](deferred-work.md) giữ những quyết định đã hoãn.
