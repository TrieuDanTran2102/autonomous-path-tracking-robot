# ArUco giai đoạn 0: lát cắt chạy được đầu tiên

Trạng thái: đề xuất thu hẹp sau khi đối chiếu mục tiêu ngắn của người dùng. Người dùng đưa **một marker** trước camera đang nối với Raspberry Pi; Pi đọc ảnh và in **ID marker nhận được** lên terminal. Đây là phép thử nhận dạng ID, chưa phải kiểm tra Pose xe hoặc hoàn thành toàn bộ kế hoạch đo giai đoạn 0.

## Đường chạy tối thiểu

```mermaid
flowchart LR
    M[Marker trước camera] --> C[CameraFeed hiện có]
    C -->|frame BGR mới nhất| S[Module nhận dạng ArUco]
    S -->|ID hoặc không thấy marker| T[Lệnh chẩn đoán trên terminal Pi]
```

- Dùng interface `CameraFeed.latest()` hiện có để lấy ảnh BGR. Ở lát cắt đầu, nhịp ảnh vẫn bị giới hạn bởi JPEG preview; điều này đủ cho thử một marker đứng trước camera. Quyết định tách nhánh frame gốc khỏi preview đã thống nhất được giữ cho bước hoàn thiện sau, khi đo FPS trên Pi thật.
- Module nhận dạng chỉ nhận một frame và trả danh sách **Quan sát Mốc ArUco**: `marker_id` số nguyên cùng bốn góc ảnh. Dùng từ điển `DICT_4X4_50` hiện có. Module không mở camera, không đọc map và không tính pose.
- Lệnh chẩn đoán độc lập tạo `CameraFeed`, đọc mỗi `frame_id` tối đa một lần và in ID vừa thấy. Nếu frame hợp lệ không chứa marker, in `NO_MARKER`; nếu camera không mở hoặc không cấp frame, báo lỗi camera riêng. Lệnh đóng camera khi kết thúc. Không chạy lệnh này đồng thời với `main.py` trên cùng camera.
- Chưa sửa luồng UART, HTTP hoặc dashboard PC. Đường preview hiện có phải tiếp tục hoạt động như trước.

## Cấu trúc mã nguồn đề xuất

```text
RaspberryPi/Workspace/robot_pi/
├── camera/camera_service.py     # dùng nguyên CameraFeed.latest()
├── vision/aruco_scan.py          # mới: frame -> ID và bốn góc
└── diagnostics/aruco_probe.py    # mới: camera -> kết quả terminal
```

Một kiểm tra với ảnh marker có ID biết trước và một ảnh trống sẽ khóa hành vi nhận đúng ID/`NO_MARKER`. Bài kiểm tra nguồn camera giả có thể dùng seam `opener` sẵn có của `CameraFeed`; không cần tạo thêm tầng trừu tượng nguồn ảnh chỉ cho phép thử này. Kiểm tra cuối trên Pi thật do người vận hành đưa marker vào vùng nhìn và đối chiếu ID in trên terminal với ID đã in.

## Điều kiện hoàn thành lát cắt đầu

1. Chạy một lệnh trên Pi, không cần token hoặc STM32, khi camera đang rảnh.
2. Đưa marker thuộc `DICT_4X4_50` trước camera thì terminal in đúng ID số nguyên của marker. Không đưa marker thì terminal báo `NO_MARKER` sau khi có frame.
3. Lỗi mở/đọc camera được báo riêng; thoát lệnh giải phóng camera. Đường camera preview hiện có không bị hỏng.

Các việc đo FPS, kiểm tra nhiều marker/ID dự kiến, lưu ảnh mẫu có metadata, cấp frame gốc độc lập với preview và tích hợp vào vòng đời Pi chính nằm trong [thiết kế mở rộng giai đoạn 0](aruco-stage0-codebase-design.md) và [danh sách để sau](deferred-work.md). Không dùng kết quả của lát cắt này để kết luận độ chính xác pose hay độ tin cậy nhận dạng trong mọi điều kiện.
