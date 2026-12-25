# Cấu trúc dự án

```text
autonomous-path-tracking-robot/
├── stm32_firmware/          # Điều khiển thời gian thực
│   ├── App/Inc              # Header do nhóm phát triển
│   ├── App/Src              # Source do nhóm phát triển
│   ├── Core/Inc             # CubeMX/CubeIDE generated headers
│   ├── Core/Src             # CubeMX/CubeIDE generated sources
│   ├── Drivers              # HAL/CMSIS hoặc driver ngoài
│   └── tests                # Unit/HIL test cho STM32
├── RaspberryPi/             # Setup và codec/queue UART thử nghiệm trên Pi
├── raspberry_pi_software/   # Thiết kế app Pi 4: camera, pose, model, bridge
├── esp32_firmware/          # Mã gateway ESP-IDF cũ - lưu để đối chiếu
├── esp32_test/              # Thử nghiệm ESP32 cũ - không phải kiến trúc đích
├── pc_software/             # GUI và thuật toán camera chạy local để thử
│   ├── src/autonomous_robot_pc
│   └── tests
├── stm32_cube_test/         # STM32 thử nghiệm motor/encoder/P, UART đang tích hợp
├── hardware/                # BOM, dây nối, nguồn, vị trí module
├── config/                  # YAML và waypoint CSV
├── test_data/               # Dataset/log thử nghiệm
├── documents/               # Kiến trúc, giao thức, WBS, kiểm thử
├── output/pdf/              # Sơ đồ PDF
└── scripts/                 # Công cụ hỗ trợ
```

## Quy tắc đặt tên

- Thư mục, file C và Python: `snake_case`.
- Kiểu dữ liệu C: hậu tố `_t`; macro: `UPPER_SNAKE_CASE`.
- Python package/module: `snake_case`; class: `PascalCase`.
- ID test: `T-<nhom>-<so>`, ví dụ `T-MOTOR-001`.
- Log chạy: `YYYYMMDD_HHMMSS_<scenario>_<run_id>.csv`.
- Quỹ đạo: `<scenario>_v<so>.csv`, ví dụ `corridor_v1.csv`.

## Ranh giới trách nhiệm

- PC không phát PWM và không đóng vòng điều khiển motor.
- Raspberry Pi 4 sẽ nhận camera, tính pose và làm cầu nối; nhánh model là tùy chọn. `RaspberryPi/` đã có module UART thử nghiệm nhưng chưa có ứng dụng camera/pose hoặc API PC–Pi tích hợp.
- `pc_software` đang xử lý camera trên PC và chuẩn bị waypoint; chưa giao tiếp với Pi. Phải port hoặc chia sẻ localizer trước khi nối hệ thống thật.
- STM32 là nơi duy nhất ra lệnh motor và thực thi dừng khẩn cấp.
- Tham số dùng khi chạy phải lấy từ `config/` hoặc được ghi lại cùng log thử nghiệm.
- ESP32 code và tài liệu M0 là bằng chứng lịch sử của phương án cũ, không phải module sẽ nạp cho kiến trúc Pi.
