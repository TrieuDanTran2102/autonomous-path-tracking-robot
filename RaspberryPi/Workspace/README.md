# Raspberry Pi Workspace

`main.py` là entry point vận hành trên Pi. Mã nguồn nằm trong `robot_pi/`;
`test/` chứa simulator, công cụ thử thủ công và test tự động.

| Thư mục | Trách nhiệm |
| --- | --- |
| `robot_pi/app/` | Cấu hình, vòng đời component, shutdown và đường dẫn dữ liệu |
| `robot_pi/api/` | HTTP API cho dashboard |
| `robot_pi/mission/` | Kiểm tra và lưu waypoint |
| `robot_pi/camera/` | Sở hữu USB camera, cung cấp frame mới nhất |
| `robot_pi/uart/` | Frame STM32, heartbeat, lệnh và telemetry |
| `robot_pi/hardware/` | Đèn trạng thái Pi |
| `robot_pi/diagnostics/` | Console bàn thử khi chạy `main.py --bench-console` |

Hướng dẫn chi tiết: [camera](docs/CAMERA.md),
[thử motor](docs/MOTOR_SEQUENCE.md), [simulator](docs/SIMULATOR.md).

## Cấu hình

Chạy từ gốc repository trên Pi:

```bash
python3 RaspberryPi/Workspace/main.py
```

Đặt token thật và thiết bị camera trong `~/.config/robot-pi/main.env` theo
[file mẫu](config/main.env.example). File riêng này không nằm trong Git.
`main.env` hiện nhận `PI_API_TOKEN`, `PI_CAMERA_DEVICE`, `PI_CAMERA_ENABLED` và các khóa pose; biến môi trường
đã đặt trong terminal có quyền ưu tiên hơn file.

| Thông số | Mặc định | Cách đặt | File chứa giá trị | Ý nghĩa |
| --- | --- | --- | --- | --- |
| `PI_API_TOKEN` | Không có; bắt buộc | `main.env` hoặc biến môi trường | [main_config.py](robot_pi/app/main_config.py), [http_server.py](robot_pi/api/http_server.py) | Bearer token cho các route cần xác thực; không ghi token vào log. |
| `PI_CAMERA_ENABLED` | `0` | `main.env` hoặc biến môi trường | [main_config.py](robot_pi/app/main_config.py), [pi_service.py](robot_pi/app/pi_service.py) | Bật đường camera cũ của Pi (`1`). Mặc định tắt vì camera nối với PC: không mở camera, `camera_link` là `{"online": false, "enabled": false}` và các route camera/capture trả 503 `camera_disabled`. |
| `PI_CAMERA_DEVICE` | `0` | `main.env` hoặc biến môi trường | [main_config.py](robot_pi/app/main_config.py), [camera_service.py](robot_pi/camera/camera_service.py) | Chỉ số camera hoặc đường dẫn `/dev/v4l/by-id/...`. |
| `PI_CAMERA_WIDTH` | `1280` | Chỉ biến môi trường | [camera_service.py](robot_pi/camera/camera_service.py) | Chiều rộng ảnh yêu cầu, pixel. |
| `PI_CAMERA_HEIGHT` | `720` | Chỉ biến môi trường | [camera_service.py](robot_pi/camera/camera_service.py) | Chiều cao ảnh yêu cầu, pixel. |
| `PI_CAMERA_FPS` | `15` | Chỉ biến môi trường | [camera_service.py](robot_pi/camera/camera_service.py) | FPS yêu cầu khi mở camera; FPS thực nhận tùy thiết bị. |
| `PI_CAMERA_PREVIEW_FPS` | `10` | Chỉ biến môi trường | [camera_service.py](robot_pi/camera/camera_service.py) | Giới hạn tốc độ tạo JPEG preview trên Pi. |
| `LOG_LEVEL` | `INFO` | Chỉ biến môi trường | [main.py](main.py) | Mức log trên terminal. |

Các giá trị dưới đây **đang cố định trong mã**, chưa phải biến cấu hình:

| Thông số | Giá trị | File chứa giá trị |
| --- | --- | --- |
| UART vận hành | `/dev/serial0`, 115200 baud | [pi_service.py](robot_pi/app/pi_service.py), [uart_protocol.py](robot_pi/uart/uart_protocol.py) |
| HTTP bind và cổng | `0.0.0.0:8000` | [pi_service.py](robot_pi/app/pi_service.py), [http_server.py](robot_pi/api/http_server.py) |
| Chu kỳ heartbeat | 100 ms | [heartbeat_state.py](robot_pi/uart/heartbeat_state.py) |
| MOTOR LINK hết hạn khi thiếu ACK | 500 ms | [http_server.py](robot_pi/api/http_server.py) |
| Frame camera được xem là mới | Dưới 1500 ms | [camera_service.py](robot_pi/camera/camera_service.py) |
| Chu kỳ giám sát của service | 50 ms | [pi_service.py](robot_pi/app/pi_service.py) |

Mission vận hành được lưu ở
`~/.autonomous-path-tracking-robot/robot/missions/`; simulator dùng kho riêng.
Log shutdown, log thử motor và ảnh camera probe mới nằm trong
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
    SERVICE --> CAMERA["CameraFeed<br/>frame mới nhất"]
    USB[USB camera] --> CAMERA
    SERVICE --> HTTP["HTTP server<br/>cổng 8000"]
    SERVICE --> LED[Đèn trạng thái]
    PC[Dashboard PC] <--> HTTP
    HTTP --> MISSION["MissionStore<br/>lưu waypoint"]
    HTTP -.->|status, telemetry, STOP| UART
    HTTP -.->|status, JPEG| CAMERA
```

1. `main.py` nạp cấu hình, sau đó `PiService` khởi động đèn, UART, camera và
   HTTP theo thứ tự phụ thuộc. Camera là component tùy chọn; nếu chưa có frame,
   HTTP vẫn phục vụ ping và các route khác. Nếu không mở được UART, HTTP vẫn
   chạy nhưng `motor_link.online` là `false`.
2. Vòng giám sát gọi `uart.alive()` mỗi 50 ms và kiểm tra sức khỏe component.
   UART phát heartbeat khoảng 100 ms. `/v1/status` lấy tuổi ACK và tuổi frame
   để báo `motor_link` và `camera_link`. Hai link xanh không xác nhận lệnh điều
   khiển đã được STM32 thực thi.
3. HTTP trả ảnh JPEG mới nhất từ `CameraFeed` và RPM từ UART khi có mẫu cùng ACK
   heartbeat còn mới. HTTP kiểm tra hash/waypoint rồi lưu mission; mission hiện
   chỉ được lưu. Với entry
   point thật, ARM và START chưa có backend điều khiển; STOP được xếp qua UART
   và phải theo dõi ACK tương ứng. Pose/AI của ảnh Pi hiện vẫn xử lý trên PC.
4. Khi nhận Ctrl+C hoặc SIGTERM, service thử STOP ưu tiên nếu UART khả dụng,
   ghi kết quả vào `~/.local/state/robot-pi/pi_uart_shutdown.log`, rồi đóng các
   component. ACK STOP xác nhận firmware xử lý lệnh, không phải phép đo bánh
   đã đứng yên.

## Tiến độ

- [x] HTTP ping, status, mission upload, camera frame và các đường command/
  telemetry đã có trong mã Pi.
- [x] Camera USB trên Pi đã chạy và lấy được ảnh.
- [x] Bàn thử web và lệnh `front-left` đã chạy với STM32 phụ, chưa nối động cơ thật.
- [x] Simulator và test HTTP/UART giả đã dùng để kiểm tra các luồng độc lập.
- [ ] Xác minh điều khiển và STOP với STM32 nối động cơ thật; hiện còn đang kiểm tra.
- [ ] Nối ARM/START, lựa chọn mission và điều khiển đường đi vào UART thật.
- [ ] Chuyển xử lý pose/AI từ dashboard PC sang Pi.

## Công cụ thử nghiệm

Chạy các tool dưới dạng module từ gốc repository để Python tìm được cả
`RaspberryPi.Workspace.test` và `robot_pi`:

```bash
PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.camera_probe --device 0
PI_API_TOKEN=your-private-token PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.simulate_stm32
PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.motor_sequence_test
```
