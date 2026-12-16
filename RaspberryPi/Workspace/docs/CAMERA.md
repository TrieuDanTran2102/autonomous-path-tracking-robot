# USB camera trong dịch vụ Workspace

`main.py` là entry point Pi trên cổng 8000. Camera là component tùy chọn: khi chưa cắm
camera, ping, UART và các route HTTP khác vẫn chạy; `camera_link.online` là `false`.
Chỉ `CameraFeed` mở USB camera. HTTP đọc snapshot mới nhất và không gọi `VideoCapture`.

## Cấu hình và chạy trên Pi

Trong terminal của Pi, từ gốc repository:

```bash
export PI_API_TOKEN='your-private-token'
export PI_CAMERA_DEVICE='0'             # hoặc /dev/v4l/by-id/<tên camera>
export PI_CAMERA_WIDTH=1280
export PI_CAMERA_HEIGHT=720
export PI_CAMERA_FPS=15
export PI_CAMERA_PREVIEW_FPS=10
python3 RaspberryPi/Workspace/main.py
```

Để không cần `export` token và thiết bị mỗi lần chạy, tạo file riêng trên Pi:

```bash
install -m 700 -d ~/.config/robot-pi
install -m 600 RaspberryPi/Workspace/config/main.env.example ~/.config/robot-pi/main.env
nano ~/.config/robot-pi/main.env
python3 RaspberryPi/Workspace/main.py
```

File `main.env` chỉ nhận `PI_API_TOKEN` và `PI_CAMERA_DEVICE`. Bốn thông số
`PI_CAMERA_WIDTH`, `PI_CAMERA_HEIGHT`, `PI_CAMERA_FPS`, `PI_CAMERA_PREVIEW_FPS`
có mặc định lần lượt là 1280, 720, 15, 10; dùng `export` nếu cần đổi cho một
lần chạy. Biến môi trường đã đặt trong terminal được ưu tiên hơn file.

Cần `cv2` trên Pi. Không chạy đồng thời `camera_probe.py`, service `robot-pi` cũ,
hoặc ứng dụng khác đang sở hữu cùng USB camera. Đường dẫn `/dev/v4l/by-id/` giúp
tránh phụ thuộc thứ tự `video0`, `video1` khi cắm lại thiết bị.

Kiểm tra nhanh camera, không mở UART hoặc dịch vụ robot:

```bash
PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.camera_probe --device 0 --seconds 3
```

Chương trình in số frame, FPS thực nhận và lưu ảnh tại
`~/.local/state/robot-pi/camera_probe.jpg`. Có thể chép ảnh về PC để xem qua SSH;
Pi không cần màn hình hoặc Desktop. Nếu file video có nhiều node, dùng đường dẫn
thiết bị chính xác với `--device`.

## Thử nhận ID ArUco trên Pi (giai đoạn 0)

Kết nối camera với Pi, để `main.py` và các chương trình camera khác dừng, rồi đặt một
marker thuộc từ điển `DICT_4X4_50` trước camera. Chạy từ gốc repository:

```bash
export PI_CAMERA_DEVICE=0  # đổi thành đường dẫn /dev/v4l/by-id/... nếu cần
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.aruco_probe --seconds 10
```

Lệnh không cần `PI_API_TOKEN`, UART hay STM32. Mỗi frame mới được đọc tối đa một lần;
terminal in `MARKER_ID=<số>` khi nhận được marker hoặc `NO_MARKER` khi frame không
có marker. `CAMERA_ERROR` cho biết camera không mở/đọc được; `CAMERA_NO_FRAME` cho
biết hết thời gian mà chưa có frame. Có thể dùng `--frames 1` để lấy kết quả một
frame. Lệnh giải phóng camera khi kết thúc. Cần bản OpenCV có module `cv2.aruco`
và `ArucoDetector` (ví dụ `opencv-contrib-python-headless`). Phép thử này chỉ
kiểm tra ID; chưa tính pose xe hoặc đo hiệu năng camera trên Pi.

## HTTP và dashboard

- `GET /v1/ping` giữ nguyên, không cần token.
- `GET /v1/status` giữ `motor_link` và thêm `camera_link` gồm `online`, `frame_id`,
  `frame_age_ms`. Trước frame đầu tiên, ID và tuổi là `null`. Camera online khi
  JPEG mới nhất chưa quá 1500 ms.
- `GET /v1/camera/frame` cần Bearer token; trả JPEG cùng các header
  `X-Frame-Id`, `X-Frame-Age-Ms`, `X-Capture-Time-Ms`. Trả `204` body rỗng khi
  chưa có frame mới. Các route xác thực trả `401` khi token sai.

```bash
curl http://PI_IP:8000/v1/ping
curl -H "Authorization: Bearer $PI_API_TOKEN" http://PI_IP:8000/v1/status
curl -H "Authorization: Bearer $PI_API_TOKEN" \
  -o /tmp/pi_camera_frame.jpg \
  http://PI_IP:8000/v1/camera/frame
```

Trên dashboard chế độ thường, nhập IP Pi và token, bấm **Test connection**, rồi
**Open PI CAMERA**. Dashboard không mở USB camera trực tiếp trên PC. Ảnh Pi
hiện vẫn đi qua bộ xử lý pose trên PC. Dashboard lưu hiệu chuẩn PI CAMERA riêng
tại `config/camera_homography_pi.npy` (hoặc `calibration.pi_homography_file`
trong `config/camera.yaml`); cần hiệu chuẩn lại sau khi đặt camera trên Pi hoặc
đổi kích thước ảnh. Bước chuyển xử lý pose/AI sang Pi sẽ dùng chính frame
từ `CameraFeed`, không mở thiết bị thêm một lần.

## Kiểm tra không có phần cứng

`test/test_camera_http.py` dùng camera giả để kiểm tra xác thực, ảnh mới, ảnh quá
hạn, phục hồi, ping độc lập và đóng camera. Test dashboard ở
`pc_software/tests/test_pi_camera.py` dùng JPEG giả. Kết quả trên USB camera và
LAN thật cần xác nhận khi có thiết bị.
