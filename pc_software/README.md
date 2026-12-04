# PC software

Ứng dụng Python chạy trên máy tính, hiện xử lý camera USB local và quản lý quỹ đạo. Theo kiến trúc đích mới, camera USB sẽ cắm vào Raspberry Pi 4; pipeline local trên PC là bản thử thuật toán/giao diện và chưa phải client nhận ảnh/pose từ Pi.

## Chức năng

- Hiệu chuẩn camera và phép biến đổi pixel → tọa độ sân thử.
- Nhận ArUco gắn trên xe, xuất pose `(x, y, heading, timestamp)`.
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

### Camera USB mở trên web nhưng không mở trong ứng dụng

Ứng dụng dùng OpenCV, nên chỉ số `Device` có thể khác thứ tự camera trong trình duyệt. Nếu `Device 0` cho hình camera laptop, hãy chọn `Device 1` để thử camera USB. Nếu hình vẫn không đúng, thử `Device 2`, `3`; nhận diện nguồn bằng hình hiển thị trong dashboard. Trên Windows, ứng dụng mặc định dùng backend `dshow` (DirectShow). Hãy đóng tab web hoặc ứng dụng khác đang phát hình camera trước khi bấm **Open camera**. Nếu không mở được với `dshow`, thử `msmf`. Chỉ thử lại sau khi nút **Open camera** bật lên; driver có thể cần vài giây để giải phóng lần mở trước.

`Device` ban đầu lấy từ `camera.device_index` trong `config/camera.yaml`; bạn có thể sửa giá trị này để dùng làm mặc định ở lần chạy sau. Nếu đã mở được camera nhưng ứng dụng báo ngừng nhận frame, thử giảm `width_px`, `height_px`, `fps` trong cùng file xuống 640, 480, 15 rồi khởi động lại. Cần hiệu chuẩn lại mặt sàn sau khi thay độ phân giải ảnh.

## Nếu đang ở trong thư mục `pc_software`

```powershell
python -m pip install -e .
python -m autonomous_robot_pc.main --config ../config
```

## Thử ngay khi chưa có camera USB

Mở ứng dụng rồi bấm **Start demo** trong khung CAMERA, hoặc chạy thẳng từ gốc repository:

```powershell
python -m autonomous_robot_pc.main --config ./config --demo
```

Sân và marker ArUco sẽ chuyển động giả lập; ảnh vẫn đi qua cùng bộ phát hiện, hiệu chuẩn tạm, lọc pose và đồng hồ Hz như camera thật.

- Bật **Hide marker** và đợi hơn 300 ms để thấy `MARKER_MISSING` chuyển thành `POSE_LOST`; bỏ chọn để thấy pose xuất hiện lại.
- Bấm **Inject jump** để tạo một frame nhảy vị trí; trạng thái thành `OUTLIER_REJECTED`, rồi trở lại `VALID` ở các frame sau. Dòng `LAST POSE EVENT` giữ lại sự kiện để bạn kịp xem.
- Bấm **Close** để kết thúc demo. Hiệu chuẩn tạm trong demo không được lưu vào `config` và hiệu chuẩn camera thật được khôi phục.

Demo giúp kiểm tra giao diện và pipeline xử lý; FPS, chất lượng ảnh và sai số tọa độ thực tế vẫn phải đo với camera USB trên sân thật.

Giao diện hiện có:

- Dashboard Qt nền tối theo phong cách `stm32_cube_test/software_read_encoder/com_gui.py`, có sơ đồ robot bốn bánh và ô trạng thái FL/FR/RL/RR.
- Mở camera và nhận diện ArUco theo `config/camera.yaml`.
- Mở/đọc camera ở luồng riêng; khi không có camera hoặc driver không phản hồi, giao diện vẫn hoạt động và báo lỗi sau thời gian chờ.
- Mỗi frame đã xử lý tạo một `PoseSample` trong `RobotApp.pose_stream`: thời điểm nhận frame, pose hoặc trạng thái không hợp lệ, và điểm chất lượng 0–1. Điểm chất lượng là ước lượng từ kích thước/hình dạng marker, không phải xác suất tin cậy đã hiệu chuẩn.
- Dòng `POSE STREAM` dưới ảnh hiển thị tần số pose hợp lệ (Hz) và tỷ lệ hợp lệ trên số frame đã xử lý trong 5 giây gần nhất. Khi chưa hiệu chuẩn, marker có thể được nhận diện nhưng pose vẫn không hợp lệ.
- `fps` trong `config/camera.yaml` được gửi tới driver camera như mức mong muốn; số Hz trên giao diện là tần số pose thực tế sau xử lý, có thể thấp hơn FPS camera.
- Hiệu chuẩn mặt phẳng: nhập chiều rộng/cao sân theo mét, rồi nhấp 4 góc trên ảnh theo thứ tự trái-trên, phải-trên, phải-dưới, trái-dưới. Ma trận được lưu trong `config/camera_homography.npy` và tự nạp ở lần chạy sau.
- Hiển thị pose tâm xe sau khi hiệu chuẩn. Hướng tiến được hiểu là phía cạnh trên của marker ArUco; gắn marker đúng chiều trên xe.
- Nhấp vào ảnh đã hiệu chuẩn để thêm waypoint; nạp/lưu CSV, xóa điểm hoặc xóa toàn bộ đường.

`PoseStream.latest()` đọc mẫu mới nhất; `PoseStream.drain()` lấy các mẫu chờ xử lý để truyền mạng sau này. Logger CSV ghi trực tiếp từng mẫu, độc lập với bộ đệm này. Bộ đệm giữ tối đa 512 mẫu và bỏ mẫu cũ nhất nếu không được đọc kịp. Mẫu hợp lệ có `pose=(x_m, y_m, heading_rad, timestamp_ms)`, `capture_timestamp_ms`, `quality` và trạng thái `VALID`. Mẫu không hợp lệ có `pose=None` cùng trạng thái `MARKER_MISSING`, `OUTLIER_REJECTED`, `POSE_LOST`, `UNCALIBRATED`, `INVALID_GEOMETRY` hoặc `CAMERA_OFFLINE`.

## Ghi pose và đo kết quả cả buổi chạy

Mỗi lần camera mở thành công, ứng dụng tự tạo một CSV mới trong `test_data/runs/`: `pose_real_*.csv` cho camera thật hoặc `pose_demo_*.csv` cho demo. Mỗi frame đã xử lý có một dòng, kể cả khi không thấy marker hoặc pose bị loại. CSV gồm thời điểm nhận frame (`capture_timestamp_ms`), đồng hồ monotonic để đo Hz, `has_frame`, `status`, `valid`, `quality`, và tọa độ/hướng (để trống nếu không hợp lệ). Sự kiện `POSE_LOST` khi camera không trả frame và `CAMERA_OFFLINE` cũng được ghi với `has_frame=0`.

Khi bấm **Close**, dòng `RUN SUMMARY` dưới ảnh hiển thị Hz pose hợp lệ, số frame hợp lệ/tổng frame, tỷ lệ hợp lệ, Hz frame và thời lượng. Thống kê được đọc lại từ CSV của cả buổi, không chỉ từ cửa sổ 5 giây trên dòng `POSE STREAM`. Mẫu số của tỷ lệ hợp lệ chỉ gồm các dòng `has_frame=1`; các sự kiện không có frame không được tính thành frame mất marker. Thời lượng là từ frame đầu tới frame cuối; `frame Hz = (số frame - 1) / thời lượng`, `valid Hz = frame Hz × tỷ lệ hợp lệ`. Buổi chỉ có 0–1 frame sẽ báo 0 Hz vì chưa thể đo chu kỳ.

Có thể tính lại từ file bất kỳ sau buổi chạy:

```powershell
python -m autonomous_robot_pc.monitoring.logger .\test_data\runs\pose_real_YYYYMMDD_HHMMSS_xxxxxx_00.csv
```

Tên file thực tế hiển thị ở dòng `RUN LOG`. Chưa có camera USB trong môi trường hiện tại nên chưa thể báo Hz hay tỷ lệ hợp lệ của một buổi chạy thật; hai số đó sẽ xuất hiện sau khi bạn chạy và đóng camera thật.

## Lọc pose và mất marker

Các ngưỡng nằm trong `pose_filter` của `config/camera.yaml`. Bộ lọc EMA làm mượt tọa độ và heading; chênh lệch heading được tính theo cung ngắn nhất qua ±180°. Mẫu vượt giới hạn quãng đường, tốc độ, góc hoặc tốc độ quay sẽ bị loại với trạng thái `OUTLIER_REJECTED` và không cập nhật bộ lọc. Các giới hạn mặc định chỉ là điểm khởi đầu; cần chỉnh theo tốc độ xe và nhiễu đo thật.

Khi không thấy marker, luồng xuất `MARKER_MISSING` với `pose=None`. Nếu quá `lost_timeout_ms` kể từ lần cuối thấy marker (mặc định 300 ms), luồng phát `POSE_LOST`, kể cả khi camera ngừng trả frame nhưng vẫn đang mở. Khi marker xuất hiện lại, bộ lọc bắt đầu một đoạn theo dõi mới. `POSE_LOST` chỉ là trạng thái PC; phần truyền trạng thái đến STM32 vẫn cần tích hợp giao thức.

## Offset marker → tâm xe

Đo khoảng cách từ tâm marker tới tâm quay của xe trên xe thật, rồi sửa `aruco.marker_to_robot_center` trong `config/camera.yaml`. `forward_m` dương nếu tâm xe nằm về phía **trước** marker; `left_m` dương nếu tâm xe nằm về phía **trái** marker. Ví dụ marker nằm trước tâm xe 8 cm thì đặt `forward_m: -0.08`. Hai giá trị mặc định `0.0` chỉ phù hợp khi marker trùng tâm xe. Khởi động lại ứng dụng sau khi sửa file.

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
