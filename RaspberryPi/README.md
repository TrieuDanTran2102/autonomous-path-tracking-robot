# Raspberry Pi 4: camera, pose và gateway chẩn đoán

Ứng dụng Python trong `src/robot_pi/` chạy trên Ubuntu/WSL hoặc Pi 4 4GB. Nó đọc camera/video, tìm ArUco, tính pose, mở **dashboard web** và API HTTP, đọc status UART và ghi JSONL. `Workspace_WIN/` và `SETUP/Setup_backup.sh` là prototype/script cũ; entry point mới là `robot-pi`.

## Đối chiếu tài liệu

| Nguồn | Nội dung Pi | Trong source |
| --- | --- | --- |
| [Sơ đồ hệ thống Pi 4](../output/pdf/autonomous_project_raspberry_pi4_flowchart.pdf) | Camera trên cao, ArUco ID 0, homography 4 góc, lọc pose, mất pose 300 ms, PC–Pi–STM32 | `vision.py`, `service.py`, `http_api.py`, `uart.py` |
| [Pi FlowChart](../output/pdf/RaspberryPi_FlowChart.pdf) | USB camera, Wi-Fi, UART 3,3 V, ví dụ classifier | Camera/API/UART status có; classifier cần dataset/weights/spec |
| [Kiến trúc PC](../output/pdf/pc_software_architecture_flowchart.pdf) | PC GUI tính pose, waypoint, log trong bản cũ | Pi dùng cùng thuật toán pose, không phụ thuộc PySide6; PC GUI chưa gọi API này |
| [HTML workflow](../output/html/robot_workflow_animation.html) | Boot → calibration → waypoint → ARM/START → tránh vật cản → kết thúc | Chỉ là mô phỏng luồng; waypoint hiện chỉ lưu chờ |

### Ranh giới thực tế

- UART dùng packet **8 byte** của `stm32_cube_test`: `AA | id | 02 | uint16 little-endian | seq | CRC8/AUTOSAR | 55`, 115200 8N1. `robot-pi check` đối chiếu frame `AA01022301019E55`, CRC của `123456789` là `DF`.
- STM32 hiện nhận và ACK packet nhưng đoạn gọi `command_handlers[packet.command]` đang bị comment trong `App/Src/uart_protocol.c`. `ACK_UART` không có nghĩa motor đã chạy. Chưa có lệnh heartbeat, pose hoặc waypoint. Pi **chỉ đọc status**, không gửi lệnh motor.
- API trả `409` cho ARM/START/STOP. Đây không phải E-stop. STM32 phải có E-stop, watchdog, ToF và quyền dừng riêng trước khi thử xe.
- Các mốc valid Hz ≥10, valid ratio ≥95%, pose timeout 300 ms là **mục tiêu cần đo trên sân thật**, chưa phải kết quả đã đạt.

## Cấu trúc

```text
RaspberryPi/
├── config.example.yaml       cấu hình mẫu
├── pyproject.toml            dependencies và lệnh robot-pi
├── src/robot_pi/
│   ├── cli.py                run/check/calibrate
│   ├── config.py             kiểm cấu hình
│   ├── vision.py             ArUco, homography, lọc pose
│   ├── uart.py               CRC8, parser, serial status monitor
│   ├── service.py            camera, metrics, waypoint, JSONL
│   └── http_api.py           API HTTP v1
└── tests/                   kiểm thử offline
```

## Cài trên WSL Ubuntu 22.04

Chạy tại repo trong WSL. Nếu repo Windows và WSL là hai clone riêng, cần chuyển các thay đổi qua Git hoặc copy trước khi chạy.

```bash
cd ~/autonomous-path-tracking-robot/RaspberryPi
sudo apt update
sudo apt install -y python3-venv python3-pip libgl1 libglib2.0-0
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[test]'
cp config.example.yaml config.local.yaml
robot-pi check --config config.local.yaml
python -m pytest tests -q
robot-pi run --config config.local.yaml
```

Sau khi service in ra `Robot Pi API: http://127.0.0.1:8765/v1/health`, mở trình duyệt tại **`http://127.0.0.1:8765/`** để xem camera, pose, UART, metrics và nhập waypoint. Trang tự cập nhật; nếu mở cho PC khác trên LAN, nhập bearer token đã đặt trong `config.local.yaml` vào ô trên trang rồi bấm **Kết nối**. Giao diện không mở quyền điều khiển motor.

Ở WSL chưa có camera USB, trạng thái `camera: OFFLINE` là bình thường, HTTP vẫn chạy. Có thể đặt `camera.source` thành đường dẫn video để chạy lại. Package `opencv-contrib-python-headless` cung cấp `cv2.aruco`; dùng venv sạch để tránh nhiều bản OpenCV cùng lúc. `config.local.yaml` được ignore, không commit token.

```bash
curl -s http://127.0.0.1:8765/v1/health
curl -s http://127.0.0.1:8765/v1/status
curl -s http://127.0.0.1:8765/v1/pose
curl -s http://127.0.0.1:8765/v1/metrics
```

## Hiệu chuẩn sân

Lắp camera cố định. Chọn bốn góc ảnh đúng thứ tự **trái trên, phải trên, phải dưới, trái dưới**; đo chiều rộng/cao sân bằng mét. Ví dụ ảnh 1280×720, sân 2,0×1,2 m:

```bash
mkdir -p calibration
robot-pi calibrate \
  --corners 100,80 1180,75 1190,650 90,660 \
  --width-m 2.0 --height-m 1.2 \
  --output calibration/floor.npy
```

Sửa `config.local.yaml`: `calibration.homography_file: calibration/floor.npy`. Trục thế giới `x` từ trái sang phải, `y` từ dưới lên; gốc góc trái dưới. Cạnh **trên** marker là hướng tiến. Đo offset từ tâm marker đến tâm xe theo hướng tiến/trái, sửa `marker_offset_forward_m`, `marker_offset_left_m`. Đổi vị trí camera, độ phân giải hoặc crop thì hiệu chuẩn lại. Kiểm homography bằng các điểm đo **độc lập** trước khi tin pose.

`quality` là thang hình học 0..1 theo kích thước/hình dạng marker, không phải xác suất đúng. Bộ lọc EMA từ chối bước nhảy vượt giới hạn. Marker/frame mất quá 300 ms trả `POSE_LOST`, `pose: null`. `/v1/metrics` đo valid Hz và ratio trong 5 giây; cần kiểm thực nghiệm với ánh sáng/sân/xe thật.

## API PC ↔ Pi

Mặc định bind `127.0.0.1:8765`. Nếu PC khác truy cập qua LAN: đặt `http.host: 0.0.0.0` và `http.token` tối thiểu 16 ký tự. Tất cả endpoint cần header `Authorization: Bearer TOKEN`. Dùng trên LAN tin cậy; HTTP thường không mã hóa token. Không bật CORS.

| Method | Path | Kết quả |
| --- | --- | --- |
| GET | `/` | Trang dashboard chạy trong trình duyệt |
| GET | `/v1/frame.jpg` | Ảnh camera mới nhất, tối đa khoảng 2 frame/giây; 503 nếu chưa có camera |
| GET | `/v1/health` | Service, camera, calibration |
| GET | `/v1/status` | Camera, UART, status STM32 mới nhất, motion flag |
| GET | `/v1/pose` | Pose mới nhất hoặc `null`, timestamp ms, trạng thái, quality |
| GET | `/v1/metrics` | valid Hz, valid ratio trong 5 giây |
| GET | `/v1/events` | 100 sự kiện mới nhất; log đầy đủ trong JSONL |
| GET | `/v1/waypoints` | Waypoint đang lưu RAM; `sent_to_stm32: false` |
| POST | `/v1/waypoints` | Kiểm và lưu 2..256 waypoint; 202, chưa gửi STM32 |
| POST | `/v1/arm`, `/v1/start`, `/v1/stop`, `/v1/commands` | 409 cho tới khi motor bridge được kiểm chứng |

```bash
curl -X POST http://127.0.0.1:8765/v1/waypoints \
  -H 'Content-Type: application/json' \
  -d '{"waypoints":[{"x_m":0,"y_m":0,"target_speed_mps":0.1},{"x_m":1,"y_m":0.5,"target_speed_mps":0.2}]}'
```

Waypoint mới là dữ liệu chuẩn bị; chưa có planner và chưa đi tới motor.

## Đưa từ WSL lên Pi qua SSH

Khi có thẻ nhớ: cài OS 64-bit, boot, kết nối mạng và bật SSH. Clone cùng commit lên Pi, chạy các lệnh cài venv ở trên, gắn camera USB và hiệu chuẩn tại vị trí thật. Chạy `robot-pi check` trước `robot-pi run`. Điều chỉnh `config.local.yaml` cho device/độ phân giải/port của Pi; đường dẫn WSL không chuyển nguyên sang Pi.

UART theo sơ đồ: Pi GPIO14 TX pin vật lý 8 → STM32 PB11 USART3 RX; STM32 PB10 TX → Pi GPIO15 RX pin vật lý 10; nối GND chung. Dùng TTL **3,3 V**, không đưa 5 V vào GPIO Pi. Đo nguồn Pi/camera khi motor khởi động. Kiểm tra `ls -l /dev/serial*`, tắt serial login console theo OS, cấp quyền serial cho user và đăng nhập lại. Chỉ khi **đọc status** ổn mới điền `uart.device: /dev/serial0`; mặc định `null`.

Sau khi chạy tay thành công, có thể cài user service (sửa đường dẫn trong `deploy/robot-pi.service` nếu tên/thư mục clone khác):

```bash
mkdir -p ~/.config/systemd/user
cp deploy/robot-pi.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now robot-pi.service
journalctl --user -u robot-pi.service -f
```

Nếu muốn tự chạy sau boot khi chưa đăng nhập SSH, cần bật lingering cho user bằng `sudo loginctl enable-linger "$USER"` sau khi đã xác nhận service hoạt động.

## Log và việc còn lại

Mỗi lần chạy ghi `logs/pi-YYYYMMDD-HHMMSS.jsonl` (pose, camera, UART, waypoint). Epoch milliseconds dùng cho timestamp; monotonic clock dùng cho timeout. `logs/`, `calibration/`, `config.local.yaml` nằm trong `.gitignore`.

1. Hoàn thiện STM32 command dispatch, ACK thực thi, watchdog, E-stop, ToF; kiểm thử dừng độc lập trên phần cứng.
2. Thiết kế packet mới có version, đơn vị, sequence, ACK và timeout cho pose/waypoint. Frame 8 byte chỉ chứa `uint16 data`, không chứa được `(x,y,θ)` hay path đầy đủ.
3. Nối PC GUI với API Pi và chỉ định rõ chủ sở hữu camera/pose. Kiểm tra network thật.
4. Đo độ trễ camera→pose→STM32, valid Hz/ratio, sai số homography và power budget trên Pi 4 4GB trước khi mở ARM/START.
5. Nếu cần nhận dạng biển báo, cung cấp dataset, model weights và hợp đồng tiền/hậu xử lý; PDF chỉ có ví dụ “Speed Limit 60”.
