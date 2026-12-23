# PC software

Ứng dụng Python chạy trên máy tính, nhận ảnh camera USB và kết quả quan sát ArUco từ Raspberry Pi qua HTTP, rồi quản lý quỹ đạo. Dashboard không mở camera USB trực tiếp trên PC. Với `PI CAMERA`, Pi nhận dạng marker và PC chỉ hiển thị ID; bộ tính pose ArUco cũ trên PC chỉ chạy trong demo.

## Chức năng

- Hiệu chuẩn camera và phép biến đổi pixel → tọa độ sân thử.
- Hiển thị ID marker do Pi nhận diện trong dải gọn bên dưới camera. Demo cũ vẫn tính pose `(x, y, heading, timestamp)` trên PC.
- Vẽ, kiểm tra, lưu và nạp waypoint dạng CSV.
- Kiểm tra kết nối Raspberry Pi và gửi waypoint qua HTTP. Hợp đồng nhận mission vẫn cần xác minh với Pi thật.
- Nhận telemetry, hiển thị trạng thái và lưu log định lượng.

## Cài đặt và chạy từ thư mục gốc repository (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ./pc_software
pythonw -m autonomous_robot_pc.main --config ./config
```

Nếu prompt đã có `(.venv)`, chỉ cần chạy hai lệnh cuối. `pyproject.toml` nằm trong `pc_software`, còn thư mục cấu hình nằm tại `config` ở gốc repository.

### Camera từ Raspberry Pi

Chạy `RaspberryPi/Workspace/main.py` trên Pi, nhập IP và token vào dashboard rồi bấm **Test connection**. Khi PI LINK lên, bấm **Open PI CAMERA** để xem ảnh và dải kết quả ArUco. Dải này chỉ hiện ID đang thấy hoặc `NO_MARKER`, `WAITING_FOR_SCAN`, `NO_FRESH_FRAME`, `SCAN_ERROR`; lỗi riêng endpoint ArUco không đóng preview JPEG. Nếu camera tạm mất frame, dashboard báo CAMERA OFFLINE và chờ ảnh mới; PI LINK vẫn hoạt động nếu ping còn phản hồi. Bấm **Close** để ngừng đọc ảnh và kết quả ArUco.

Pi dùng chế độ camera native theo mặc định; có thể chủ động ghi đè độ phân giải/FPS đã thử thành công. Xem [hướng dẫn camera Pi](../RaspberryPi/Workspace/docs/CAMERA.md). `config/camera.yaml` trên PC còn giữ thông số cho pipeline pose demo và các thao tác hiệu chuẩn cũ; chúng chưa tạo pose xe từ marker dưới sàn khi dùng `PI CAMERA`.

### Công cụ thu ảnh ArUco giai đoạn 1

Chạy PiService như trên, sau đó mở ứng dụng PC riêng bằng `autonomous-robot-capture`
(hoặc `python -m autonomous_robot_pc.capture_main` sau khi cài package). Nhập IP Pi và
token trong **PI LINK**, bấm **Test connection**. Khi **CAMERA LINK** báo LIVE, xem ảnh
ở khung trái, chọn **Hiệu chuẩn**, **Kiểm tra hiệu chuẩn** hoặc **Thử pose ArUco**, rồi
bấm **Chụp sau 3 giây**. Có thể bấm **Hủy** trong lúc đếm ngược. Khung phải chỉ thay
khi công cụ đã lấy lại đúng PNG vừa lưu từ Pi; ảnh cũ được ghi là lịch sử nếu
camera/link mất hoặc lần chụp tiếp theo thất bại.

Pi lưu ảnh gốc và JSON cạnh ảnh dưới `~/.local/share/robot-pi/aruco/sessions/`
theo phiên và loại ảnh. Đây là công cụ thu dữ liệu; nó chưa tính pose, chưa hiệu
chuẩn nội tại và không thay đổi dashboard mission.

## Nếu đang ở trong thư mục `pc_software`

```powershell
python -m pip install -e .
python -m autonomous_robot_pc.main --config ../config
```

## Thử khi chưa kết nối camera Pi

Mở ứng dụng rồi bấm **Start demo** trong khung CAMERA, hoặc chạy thẳng từ gốc repository:

```powershell
python -m autonomous_robot_pc.main --config ./config --demo
```

Sân và marker ArUco sẽ chuyển động giả lập; ảnh vẫn đi qua cùng bộ phát hiện, hiệu chuẩn tạm, lọc pose và đồng hồ Hz như camera thật.

- Bật **Hide marker** và đợi hơn 300 ms để thấy `MARKER_MISSING` chuyển thành `POSE_LOST`; bỏ chọn để thấy pose xuất hiện lại.
- Bấm **Inject jump** để tạo một frame nhảy vị trí; trạng thái thành `OUTLIER_REJECTED`, rồi trở lại `VALID` ở các frame sau. Dòng `LAST POSE EVENT` giữ lại sự kiện để bạn kịp xem.
- Bấm **Close** để kết thúc demo. Hiệu chuẩn tạm trong demo không được lưu vào `config` và hiệu chuẩn camera thật được khôi phục.

Demo giúp kiểm tra giao diện và pipeline xử lý; FPS, chất lượng ảnh và sai số tọa độ thực tế vẫn phải đo với camera trên Pi tại sân thật.

Giao diện hiện có:

- Dashboard Qt nền tối theo phong cách `stm32_cube_test/software_read_encoder/com_gui.py`, có sơ đồ robot bốn bánh và ô trạng thái FL/FR/RL/RR.
- Nhận ảnh và kết quả quan sát ArUco do Pi tính; dải A hiện các ID hai chữ số. PC không tự tính pose từ ảnh `PI CAMERA`.
- Đọc ảnh Pi ở luồng riêng; khi camera tạm mất frame, giao diện vẫn hoạt động và chờ kết nối phục hồi.
- Trong demo, mỗi frame đã xử lý tạo một `PoseSample` trong `RobotApp.pose_stream`: thời điểm nhận frame, pose hoặc trạng thái không hợp lệ, và điểm chất lượng 0–1. Điểm chất lượng là ước lượng từ kích thước/hình dạng marker, không phải xác suất tin cậy đã hiệu chuẩn.
- Trong demo, dòng `POSE STREAM` dưới ảnh hiển thị tần số pose hợp lệ (Hz) và tỷ lệ hợp lệ trên số frame đã xử lý trong 5 giây gần nhất.
- FPS thu ảnh và JPEG preview đặt trên Pi. Với `PI CAMERA`, dashboard chưa có chỉ số Hz pose; nhịp nhận dạng thực tế cần đo trên Pi.
- Hiệu chuẩn mặt phẳng: nhập chiều rộng/cao sân theo mét, rồi nhấp 4 góc trên ảnh theo thứ tự trái-trên, phải-trên, phải-dưới, trái-dưới. Ma trận được lưu trong `config/camera_homography_pi.npy` và tự nạp ở lần chạy sau.
- Demo hiển thị pose tâm xe sau khi hiệu chuẩn theo mô hình marker gắn trên xe. Với `PI CAMERA`, nhãn pose báo chưa có pose xe.
- Nhấp vào ảnh đã hiệu chuẩn để thêm waypoint; nạp/lưu CSV, xóa điểm hoặc xóa toàn bộ đường.

Trong demo, `PoseStream.latest()` đọc mẫu pose mới nhất; `PoseStream.drain()` lấy các mẫu chờ xử lý. Logger CSV ghi trực tiếp từng mẫu, độc lập với bộ đệm này. Bộ đệm giữ tối đa 512 mẫu và bỏ mẫu cũ nhất nếu không được đọc kịp. Các trạng thái pose demo gồm `VALID`, `MARKER_MISSING`, `OUTLIER_REJECTED`, `POSE_LOST`, `UNCALIBRATED`, `INVALID_GEOMETRY` và `CAMERA_OFFLINE`. Quan sát ArUco từ Pi không được ghi như pose xe trong giai đoạn 0.

## Ghi pose và đo kết quả cả buổi chạy

Khi mở demo, ứng dụng tạo CSV `pose_demo_*.csv` trong `test_data/runs/`. Mỗi frame demo đã xử lý có một dòng, kể cả khi không thấy marker hoặc pose bị loại. `PI CAMERA` không sinh pose CSV mới từ kết quả ArUco giai đoạn 0.

Khi đóng demo, dòng `RUN SUMMARY` dưới ảnh hiển thị Hz pose hợp lệ, số frame hợp lệ/tổng frame, tỷ lệ hợp lệ, Hz frame và thời lượng. Thống kê được đọc lại từ CSV của cả buổi, không chỉ từ cửa sổ 5 giây trên dòng `POSE STREAM`. Mẫu số của tỷ lệ hợp lệ chỉ gồm các dòng `has_frame=1`; các sự kiện không có frame không được tính thành frame mất marker. Thời lượng là từ frame đầu tới frame cuối; `frame Hz = (số frame - 1) / thời lượng`, `valid Hz = frame Hz × tỷ lệ hợp lệ`. Buổi chỉ có 0–1 frame sẽ báo 0 Hz vì chưa thể đo chu kỳ.

Có thể tính lại từ file bất kỳ sau buổi chạy:

```powershell
python -m autonomous_robot_pc.monitoring.logger .\test_data\runs\pose_real_YYYYMMDD_HHMMSS_xxxxxx_00.csv
```

Tên file demo thực tế hiển thị ở dòng `RUN LOG`. Phần thống kê pose cũ chỉ áp dụng demo, không áp dụng cho kết quả ArUco Pi giai đoạn 0.

## Lọc pose và mất marker

Trong demo, các ngưỡng nằm trong `pose_filter` của `config/camera.yaml`. Bộ lọc EMA làm mượt tọa độ và heading; chênh lệch heading được tính theo cung ngắn nhất qua ±180°. Mẫu vượt giới hạn quãng đường, tốc độ, góc hoặc tốc độ quay sẽ bị loại với trạng thái `OUTLIER_REJECTED` và không cập nhật bộ lọc. Các giới hạn này không áp dụng cho kết quả ID từ Pi.

Trong demo, khi không thấy marker, luồng xuất `MARKER_MISSING` với `pose=None`. Nếu quá `lost_timeout_ms` kể từ lần cuối thấy marker (mặc định 300 ms), luồng phát `POSE_LOST`, kể cả khi camera ngừng trả frame nhưng vẫn đang mở. Khi marker xuất hiện lại, bộ lọc bắt đầu một đoạn theo dõi mới. `POSE_LOST` chỉ là trạng thái pose demo trên PC; dải ArUco từ Pi dùng các trạng thái riêng.

## Offset marker → tâm xe

Thông số `aruco.marker_to_robot_center` trong `config/camera.yaml` chỉ còn phục vụ pipeline pose demo theo mô hình marker gắn trên xe. Nó chưa được dùng để tính pose từ marker cố định dưới sàn khi chọn `PI CAMERA`.

## Kiểm tra sai số homography trên sân thật

1. Hiệu chuẩn bằng bốn góc sân như trên.
2. Đo ít nhất 9 điểm kiểm tra **khác bốn góc hiệu chuẩn**, phủ cả giữa sân và gần các mép. Ghi tọa độ thật `(X, Y)` theo mét từ gốc ở góc trái-dưới.
3. Trong `INDEPENDENT GRID CHECK`, nhập `X`, `Y`, bấm `Click measured point on image`, rồi nhấp đúng điểm đó trên ảnh. Lặp lại cho từng điểm.
4. Xem sai số trung bình, RMSE và sai số lớn nhất theo cm; bấm `Export errors CSV` để lưu sai số từng điểm. Khi hiệu chuẩn lại, các điểm kiểm tra cũ được xóa vì không còn thuộc ma trận mới.

Các con số này chỉ có ý nghĩa khi tọa độ thật được đo độc lập trên sân. Test tự động dùng lưới giả lập để kiểm tra phép tính, chưa thay thế phép đo trên phần cứng.

Ô motor hiện hiển thị `No telemetry`. Các nút ARM, START, STOP đang khóa. Xem [quyết định chuyển kiến trúc](../documents/architecture/raspberry_pi_migration.md) để biết kiến trúc đích.

## PI LINK và Send mission

Nhập IP và token trong **PI LINK**. Biến môi trường `PI_API_TOKEN` điền sẵn token. Dashboard chỉ lưu IP. **Test connection** gửi `GET /v1/ping` trên cổng 8000 và hiển thị **CONNECTED** khi ping thành công. **Send text** gửi `POST /v1/echo` để kiểm tra token.

Bấm **Send mission** trong **WAYPOINTS** để gửi danh sách điểm hiện tại sau khi chạy `validate_waypoints()`. Khi cửa sổ thấp, cuộn cột trái để tới danh sách và nút gửi. `gui.py` quản lý dashboard, `connection_panel.py` quản lý ô nhập và kết quả PI LINK, `communication/connection_service.py` chạy tác vụ nền dùng chung, và `communication/http_client.py` thực hiện HTTP, độc lập với Qt.

### Hợp đồng PC đề xuất cho `POST /v1/mission`

- Request đến cổng 8000 với `Authorization: Bearer <token>`, `Content-Type: application/json` và `X-Mission-SHA256: <sha256>`.
- Body là đối tượng JSON có khóa `waypoints`. Mảng giữ thứ tự chạy, với ít nhất hai điểm. Mỗi điểm có `index` nguyên liên tiếp từ 0, `x_m` và `y_m` hữu hạn theo mét, và `target_speed_mps` hữu hạn, lớn hơn 0. Payload chỉ chứa waypoint.
- PC dùng `json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")`. SHA-256 là chuỗi hex chữ thường 64 ký tự của **toàn bộ byte body gửi đi**, không BOM và không newline ở cuối. Pi băm byte body nhận được trước khi parse JSON. Header, URL và token nằm ngoài nội dung băm.
- Pi phải xác thực token, kiểm tra hash và schema rồi lưu mission theo SHA-256. Việc kiểm tra và lưu theo khóa phải nguyên tử để các request trùng nhau cũng chỉ tạo một bản. Khi đã chấp nhận, kể cả lần gửi lại, trả HTTP 2xx và JSON `{"accepted":true,"sha256":"<sha256>"}`. PC chỉ báo thành công nếu `accepted` là boolean `true` và hash khớp.
- Có thể trả HTTP 401 nếu token sai, 400 nếu hash sai, hoặc 422 nếu schema sai, kèm `{"error":"<ma_loi>"}`. Tiếp nhận mission chỉ lưu dữ liệu. Các thao tác điều khiển robot không thuộc endpoint này.

Trong hiệu chuẩn PC, bốn góc được chọn theo thứ tự trái-trên `(0,H)`, phải-trên `(W,H)`, phải-dưới `(W,0)`, trái-dưới `(0,0)`. Trục +X hướng từ trái sang phải và +Y từ dưới lên trên theo quy ước chọn góc trên ảnh hiệu chuẩn. Cần chốt các mốc vật lý tương ứng trên sân và xác nhận hệ tọa độ mà bộ định vị phía Pi xuất ra. CSV phải dùng cùng hệ tọa độ vì file không chứa định danh hệ trục.

Entry point `RaspberryPi/Workspace/main.py` dùng hợp đồng upload này để lưu dữ liệu trên Pi.

Dashboard bật **STOP** khi cả PI LINK và MOTOR LINK đang kết nối. API trên Pi vẫn tiếp nhận STOP khi MOTOR LINK xuống. Khi Pi trả ID lệnh, dashboard theo dõi kết quả qua GET ở tác vụ nền riêng. ACK_UART cho biết STM32 đã nhận frame, còn ACK_MOTOR cùng sequence xác nhận STM32 đã xử lý STOP. Dashboard hiển thị **Chưa xác nhận** nếu chưa có bằng chứng thực thi khi hết hạn. Phản hồi của simulator có nhãn **Simulated**. Xem hợp đồng và checklist bàn thử trong [SIMULATOR.md](../RaspberryPi/Workspace/SIMULATOR.md).

```powershell
python -m pip install '.[dev]'
python -m pytest -q tests/test_pi_link.py tests/test_calibration_ui.py
```
