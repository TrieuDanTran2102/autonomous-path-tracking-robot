# Raspberry Pi Workspace

`main.py` là entry point vận hành trên Pi. Mã nguồn nằm trong `robot_pi/`;
`test/` chứa simulator, công cụ thử thủ công và test tự động.

| Thư mục | Trách nhiệm |
| --- | --- |
| `robot_pi/app/` | Cấu hình, vòng đời component, shutdown và đường dẫn dữ liệu |
| `robot_pi/api/` | HTTP API cho dashboard |
| `robot_pi/mission/` | Kiểm tra và lưu waypoint |
| `robot_pi/pose/` | Nhận, kiểm tra và lưu Pose xe do PC gửi |
| `robot_pi/vision/` | Công cụ ngoại tuyến (hiệu chuẩn nội tại, pose camera từ mốc); không chạy trong service |
| `robot_pi/uart/` | Frame STM32, heartbeat, lệnh và telemetry |
| `robot_pi/drive/` | Lượt chạy có thời hạn từ `drive.py`: PWM đã lưu, chuỗi lệnh, CSV |
| `robot_pi/hardware/` | Đèn trạng thái Pi |
| `robot_pi/diagnostics/` | Console bàn thử (`main.py --bench-console`) và hai lệnh ngoại tuyến `calibrate_camera`, `replay_aruco_pose` |

Hướng dẫn chi tiết: [danh sách endpoint](docs/ENDPOINTS.md),
[nhận pose](docs/POSE_INTAKE.md),
[pose camera ngoại tuyến](docs/ARUCO_CAMERA_POSE.md),
[chạy xe từ Pi](docs/DRIVE.md), [thử motor](docs/MOTOR_SEQUENCE.md), [simulator](docs/SIMULATOR.md).

## Cấu hình

Chạy từ gốc repository trên Pi:

```bash
python3 RaspberryPi/Workspace/main.py
```

Đặt token thật trong `~/.config/robot-pi/main.env` theo
[file mẫu](config/main.env.example). File riêng này không nằm trong Git.
`main.env` hiện nhận `PI_API_TOKEN` và các khóa pose; biến môi trường
đã đặt trong terminal có quyền ưu tiên hơn file. Camera nối với PC nên Pi không còn cấu hình camera; hai dòng
`PI_CAMERA_DEVICE` và `PI_CAMERA_ENABLED` trong `main.env` cũ vẫn được đọc nhưng bị bỏ qua.

| Thông số | Mặc định | Cách đặt | File chứa giá trị | Ý nghĩa |
| --- | --- | --- | --- | --- |
| `PI_API_TOKEN` | Không có; bắt buộc | `main.env` hoặc biến môi trường | [main_config.py](robot_pi/app/main_config.py), [http_server.py](robot_pi/api/http_server.py) | Bearer token cho các route cần xác thực; không ghi token vào log. |
| `LOG_LEVEL` | `INFO` | Chỉ biến môi trường | [main.py](main.py) | Mức log trên terminal. |

Các giá trị dưới đây **đang cố định trong mã**, chưa phải biến cấu hình:

| Thông số | Giá trị | File chứa giá trị |
| --- | --- | --- |
| UART vận hành | `/dev/serial0`, 115200 baud | [pi_service.py](robot_pi/app/pi_service.py), [uart_protocol.py](robot_pi/uart/uart_protocol.py) |
| HTTP bind và cổng | `0.0.0.0:8000` | [pi_service.py](robot_pi/app/pi_service.py), [http_server.py](robot_pi/api/http_server.py) |
| Chu kỳ heartbeat | 100 ms | [heartbeat_state.py](robot_pi/uart/heartbeat_state.py) |
| MOTOR LINK hết hạn khi thiếu ACK | 500 ms | [http_server.py](robot_pi/api/http_server.py) |
| Chu kỳ giám sát của service | 50 ms | [pi_service.py](robot_pi/app/pi_service.py) |

Mission vận hành được lưu ở
`~/.autonomous-path-tracking-robot/robot/missions/`; simulator dùng kho riêng.
Log shutdown và log thử motor mới nằm trong
`~/.local/state/robot-pi/`. Các file cũ trong `Workspace/logs/` và `test/`
không được di chuyển tự động. Đường dẫn được định nghĩa trong
[mission_store.py](robot_pi/mission/mission_store.py) và
[paths.py](robot_pi/app/paths.py).

## Workflow hiện tại

```mermaid
flowchart LR
    MAIN["main.py<br/>nạp cấu hình"] --> SERVICE["PiService<br/>vòng đời và sức khỏe"]
    SERVICE --> UART["UART<br/>heartbeat và ACK"]
    UART <--> STM[STM32]
    SERVICE --> POSE["PoseIntake<br/>nhận và lưu Pose xe"]
    SERVICE --> HTTP["HTTP server<br/>cổng 8000"]
    SERVICE --> LED[Đèn trạng thái]
    PC[Dashboard PC] <--> HTTP
    HTTP --> MISSION["MissionStore<br/>lưu waypoint"]
    HTTP -.->|status, telemetry, STOP| UART
    HTTP -.->|POST /v1/pose| POSE
```

1. `main.py` nạp cấu hình, sau đó `PiService` khởi động đèn, UART, bộ nhận pose và
   HTTP theo thứ tự phụ thuộc. Nếu không mở được UART, HTTP vẫn
   chạy nhưng `motor_link.online` là `false`.
2. Vòng giám sát gọi `uart.alive()` mỗi 50 ms và kiểm tra sức khỏe component.
   UART phát heartbeat khoảng 100 ms. `/v1/status` lấy tuổi ACK
   để báo `motor_link`. Link xanh không xác nhận lệnh điều
   khiển đã được STM32 thực thi.
3. HTTP trả tốc độ bánh sau (m/s) từ UART khi có mẫu cùng ACK
   heartbeat còn mới. HTTP kiểm tra hash/waypoint rồi lưu mission; mission hiện
   chỉ được lưu. Với entry
   point thật, ARM và START chưa có backend điều khiển; STOP được xếp qua UART
   và phải theo dõi ACK tương ứng. Pose xe do PC tính từ camera nối với PC và gửi lên `POST /v1/pose`; Pi không nhận ảnh.
4. Khi nhận Ctrl+C hoặc SIGTERM, service thử STOP ưu tiên nếu UART khả dụng,
   ghi kết quả vào `~/.local/state/robot-pi/pi_uart_shutdown.log`, rồi đóng các
   component. ACK STOP xác nhận firmware xử lý lệnh, không phải phép đo bánh
   đã đứng yên.

## Tiến độ

- [x] HTTP ping, status, mission upload, nhận pose và các đường command/
  telemetry đã có trong mã Pi.
- [x] Bàn thử web và lệnh `front-left` đã chạy với STM32 phụ, chưa nối động cơ thật.
- [x] Simulator và test HTTP/UART giả đã dùng để kiểm tra các luồng độc lập.
- [ ] Xác minh điều khiển và STOP với STM32 nối động cơ thật; hiện còn đang kiểm tra.
- [ ] Nối ARM/START, lựa chọn mission và điều khiển đường đi vào UART thật.
- [ ] Chuyển xử lý pose/AI từ dashboard PC sang Pi.

## Thử đường nhận pose từ PC

Pi nhận pose do PC gửi (`POST /v1/pose`), nên không cần camera để thử. Chạy `main.py` trên Pi, rồi từ máy PC chạy bộ giả lập, gửi pose giả có lỗi chủ ý và nhận báo cáo (xem [POSE_SIMULATOR.md](../../pc_software/docs/POSE_SIMULATOR.md)):

```powershell
$env:PI_API_TOKEN = "<token trong main.env của Pi>"
cd pc_software
.venv\Scripts\python.exe -m autonomous_robot_pc.pose_simulator --scenario pose_scenarios\normal_30hz.json --host <IP của Pi>
```

Dashboard thật cũng gửi pose khi mở **Open CAMERA** (xem [README của pc_software](../../pc_software/README.md)). Hợp đồng gói pose, phiên camera và file ghi theo phiên: [POSE_INTAKE.md](docs/POSE_INTAKE.md).

## Công cụ thử nghiệm

Chạy các tool dưới dạng module từ gốc repository để Python tìm được cả
`RaspberryPi.Workspace.test` và `robot_pi`:

```bash
PI_API_TOKEN=your-private-token PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.simulate_stm32
PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.motor_sequence_test
```
