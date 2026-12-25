# USB camera trong dịch vụ Workspace

> **Đường camera này mặc định đang tắt.** Camera hiện nối với PC, PC gửi Pose xe qua
> `POST /v1/pose` (xem [POSE_INTAKE.md](POSE_INTAKE.md)). Đặt `PI_CAMERA_ENABLED=1` để bật lại
> tài liệu bên dưới; khi tắt, Pi không mở camera, `GET /v1/status` trả
> `camera_link: {"online": false, "enabled": false}` và mọi route `/v1/camera/*` trả 503
> `camera_disabled`. Trường `camera_session_id` trong tài liệu này là của camera Pi, không
> phải `camera_session_id` của camera PC trong `/v1/pose`.

`main.py` là entry point Pi trên cổng 8000. Camera là component tùy chọn: khi chưa cắm
camera, ping, UART và các route HTTP khác vẫn chạy; `camera_link.online` là `false`.
Chỉ `CameraFeed` mở USB camera. HTTP đọc snapshot mới nhất và không gọi `VideoCapture`.

## Cấu hình và chạy trên Pi

Trong terminal của Pi, từ gốc repository:

```bash
export PI_API_TOKEN='your-private-token'
export PI_CAMERA_DEVICE='0'             # hoặc /dev/v4l/by-id/<tên camera>
# Chỉ đặt PI_CAMERA_WIDTH/HEIGHT/FPS khi chế độ đó đã chạy được với camera thật.
python3 RaspberryPi/Workspace/main.py
```

Để không cần `export` token và thiết bị mỗi lần chạy, tạo file riêng trên Pi:

```bash
install -m 700 -d ~/.config/robot-pi
install -m 600 RaspberryPi/Workspace/config/main.env.example ~/.config/robot-pi/main.env
nano ~/.config/robot-pi/main.env
python3 RaspberryPi/Workspace/main.py
```

File `main.env` nhận `PI_API_TOKEN`, `PI_CAMERA_DEVICE` và tùy chọn
`PI_ARUCO_DATA_DIR` (đường dẫn tuyệt đối tới gốc bộ ảnh). Khi không đặt
`PI_CAMERA_WIDTH`, `PI_CAMERA_HEIGHT` và `PI_CAMERA_FPS`, service dùng chế độ
native của camera. Có thể `export` từng giá trị đã thử thành công. Nhịp công bố
JPEG `PI_CAMERA_PREVIEW_FPS` mặc định là 10; ArUco đọc nhánh frame nguồn mới
nhất, không bị giới hạn bởi nhịp JPEG. Biến môi trường đã đặt trong
terminal được ưu tiên hơn file.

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

Mẫu để thử: [marker `DICT_4X4_50` ID 7](../markers/aruco_4x4_50_id07.png)
(hoặc [ID 17](../markers/aruco_4x4_50_id17.png)). “4×4” là 16 ô dữ liệu ở
giữa; ảnh còn có viền đen và khoảng trắng xung quanh. In ảnh trên giấy hoặc
mở ảnh trên màn hình khác, giữ nguyên hình vuông và để camera thấy trọn marker
cùng khoảng trắng. **Không cần chép file ảnh marker vào Pi** để nhận dạng:
camera đọc marker ở bên ngoài. Mã `robot_pi` vẫn phải có trên Pi.

Kết nối camera với Pi, để `main.py` và các chương trình camera khác dừng, rồi đặt một
marker thuộc từ điển `DICT_4X4_50` trước camera. Chạy từ gốc repository:

```bash
export PI_CAMERA_DEVICE=0  # đổi thành đường dẫn /dev/v4l/by-id/... nếu cần
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.aruco_probe --seconds 10
```

Để có thời gian đưa marker vào khung hình, có thể đổi thành `--seconds 30`.
Với ảnh mẫu ID 7, kết quả mong đợi là `MARKER_ID=7`. Trước khi đưa marker vào,
terminal có thể in `NO_MARKER`. Đây là bước nhận ID khi camera còn rời xe;
chưa cần marker trên sàn hoặc tính pose.

Lệnh không cần `PI_API_TOKEN`, UART hay STM32. Mỗi frame mới được đọc tối đa một lần;
terminal in `MARKER_ID=<số>` khi nhận được marker hoặc `NO_MARKER` khi frame không
có marker. `CAMERA_ERROR` cho biết camera không mở/đọc được; `CAMERA_NO_FRAME` cho
biết hết thời gian mà chưa có frame. Có thể dùng `--frames 1` để lấy kết quả một
frame. Lệnh giải phóng camera khi kết thúc. Cần bản OpenCV có module `cv2.aruco`
và `ArucoDetector` (ví dụ `opencv-contrib-python-headless`). Phép thử này chỉ
kiểm tra ID; chưa tính pose xe hoặc đo hiệu năng camera trên Pi.

Lệnh ArUco giai đoạn 0 và service chính đều dùng chế độ mặc định của thiết bị
khi không có ghi đè. Lệnh probe không áp dụng các biến ghi đè độ phân giải/FPS;
service chính chỉ áp dụng khi bạn chủ động đặt chúng.

## HTTP và dashboard

- `GET /v1/ping` giữ nguyên, không cần token.
- `GET /v1/status` giữ `motor_link` và thêm `camera_link` gồm `online`, `frame_id`,
  `frame_age_ms`. Trước frame đầu tiên, ID và tuổi là `null`. Camera online khi
  JPEG mới nhất chưa quá 1500 ms.
- `GET /v1/camera/frame` cần Bearer token; trả JPEG cùng các header
  `X-Frame-Id`, `X-Frame-Age-Ms`, `X-Capture-Time-Ms`. Trả `204` body rỗng khi
  chưa có frame mới. Các route xác thực trả `401` khi token sai.
- `GET /v1/camera/aruco` cần Bearer token; trả JSON về quan sát marker Pi đã
  quét, gồm `status`, ID và bốn góc pixel, frame, phiên camera, thời điểm nguồn
  và `age_ms`. GET chỉ đọc kết quả, Pi vẫn quét khi không có PC kết nối.
  `NO_MARKER` nghĩa là đã quét frame nhưng không thấy marker; `WAITING_FOR_SCAN`,
  `NO_FRESH_FRAME`, `SCAN_ERROR` không giữ ID cũ như đang nhìn thấy.

### Thu ảnh phục vụ ArUco giai đoạn 1

Xem [quy trình ticket 01–04](../../../.scratch/aruco-stage1/ARUCO_STAGE1_WORKFLOW.md) để biết đầu vào, đầu ra
và việc cần kiểm tra sau từng bước.

Ứng dụng `autonomous-robot-capture` trên PC dùng cùng PiService và camera với
preview/dashboard hiện có; không cần chạy chương trình camera thứ hai trên Pi.
`GET /v1/status` bổ sung `camera_session_id`, kích thước frame và chế độ camera
trong `camera_link`. `POST /v1/camera/captures` (Bearer token) yêu cầu Pi lưu
đúng một frame BGR còn tươi thành PNG gốc và JSON metadata. PC đọc lại bằng
`GET /v1/camera/captures/<session_id>/<capture_id>/image` trước khi hiện ở khung
ảnh đã chụp. Frame hết hạn hoặc phiên camera/kích thước không khớp sẽ không
được lưu. Lặp đúng request với cùng `capture_id` trả bản ghi đã lưu.

Dữ liệu mặc định ở `~/.local/share/robot-pi/aruco/`, hoặc đường dẫn tuyệt đối
trong `PI_ARUCO_DATA_DIR`, ngoài cây source. Mỗi phiên có `session.json`; ảnh
`calibration`, `validation`, `pose_test` nằm trong thư mục tương ứng theo cặp
`<capture_id>.png`/`<capture_id>.json`. Ảnh `camera_probe.jpg` vẫn chỉ là phép
kiểm tra nhanh và có thể bị ghi đè. Thao tác thu ảnh chưa tự tính nội tại hay pose xe.

### Hiệu chuẩn nội tại offline bằng chessboard A4 (ticket 02)

In **một** bàn cờ đen trắng trên A4 ở tỉ lệ 100%, không dùng "fit to page". Đếm
**góc trong** theo chiều ngang/dọc (không phải số ô), rồi đo cạnh ô **trên bản in
thật** bằng thước, đơn vị mm. Ghi thông số vào `<data_root>/chessboard.json`.
Ví dụ sau chỉ đúng nếu bản in của bạn thực sự có 7 × 5 góc trong và đo được
cạnh ô 21,4 mm; thay các số theo bản in của bạn:

```json
{
  "schema_version": 1,
  "inner_corners_x": 7,
  "inner_corners_y": 5,
  "square_size_mm": 21.4
}
```

Trong công cụ chụp PC, lưu ảnh bàn cờ ở nhiều vị trí/góc nhìn vào mode
`calibration`; lưu **ảnh khác** vào mode `validation`. Ảnh validation không được
dùng để tính ma trận camera. Tìm UUID của phiên trong thư mục `sessions/` rồi
chạy từ gốc repository trên Pi (không cần mở camera cho lệnh offline):

```bash
ls ~/.local/share/robot-pi/aruco/sessions
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.calibrate_camera \
  --session-id <session_uuid>
```

Lệnh dùng `PI_ARUCO_DATA_DIR` nếu đã đặt; cũng có thể truyền `--data-root
/đường/dẫn/tuyệt/đối`. Lặp `--session-id <uuid>` để dùng nhiều phiên có **cùng
chế độ camera**. Có thể truyền `--board /đường/dẫn/chessboard.json` và
`--version <uuid>`; mặc định lệnh tự tạo UUID phiên hiệu chuẩn mới và không ghi
đè kết quả cũ. Thiếu số góc/cạnh ô hoặc sai chế độ camera sẽ báo lỗi rõ ràng.

Lệnh in đường dẫn tới `intrinsics/<calibration_version>/intrinsics.json` và
`report.md`. File JSON giữ ma trận camera, hệ số méo, kích thước/chế độ ảnh,
thông số bàn cờ và ID những ảnh đã dùng để fit. Báo cáo liệt kê `USED_FOR_FIT`,
`VALIDATED_ONLY`, `SKIPPED` hoặc `REJECTED` theo từng ảnh; ảnh validation có
RMS chiếu lại tính bằng pixel. Ảnh không nhận đủ góc được đánh dấu
`selected: false` kèm lý do trong JSON cạnh ảnh, để lần chạy sau bỏ qua; PNG
gốc không bị sửa. Nếu hai ID ảnh thuộc `calibration` và `validation` trỏ tới
cùng một frame nguồn, ảnh validation bị loại để giữ phép đánh giá độc lập. Nếu
fit không thành công, lệnh vẫn xuất `report.md` liệt kê ảnh lỗi nhưng không tạo
`intrinsics.json`. Không có ngưỡng đạt/không đạt cố định trước khi thử bằng
camera và bản in thật. Lệnh xuất thông số khử méo để dùng về sau, **không tạo
hàng loạt ảnh đã khử méo**.

```bash
curl http://PI_IP:8000/v1/ping
curl -H "Authorization: Bearer $PI_API_TOKEN" http://PI_IP:8000/v1/status
curl -H "Authorization: Bearer $PI_API_TOKEN" \
  -o /tmp/pi_camera_frame.jpg \
  http://PI_IP:8000/v1/camera/frame
curl -H "Authorization: Bearer $PI_API_TOKEN" http://PI_IP:8000/v1/camera/aruco
```

Trên dashboard, nhập IP Pi và token, bấm **Test connection**, rồi **Open PI CAMERA**.
Dashboard không mở USB camera trực tiếp trên PC. Dải gọn dưới preview hiện các
ID Pi vừa nhận diện, chưa phải pose xe. Pipeline pose từ camera trên cao của PC
chỉ còn dùng trong demo. Các thao tác hiệu chuẩn và waypoint hiện có chưa được
chuyển sang mô hình camera gắn trên xe; không dùng waypoint tạo từ ảnh Pi để
chạy mission trong phép thử giai đoạn 0.

## Kiểm tra không có phần cứng

`test/test_camera_http.py` dùng camera giả để kiểm tra xác thực, ảnh mới, ảnh quá
hạn, phục hồi, ping độc lập và đóng camera. Test dashboard ở
`pc_software/tests/test_pi_camera.py` dùng JPEG giả. Kết quả trên USB camera và
LAN thật cần xác nhận khi có thiết bị.
