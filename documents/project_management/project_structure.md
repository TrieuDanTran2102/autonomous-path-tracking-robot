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
├── esp32_firmware/          # ESP-IDF Wi-Fi/UART gateway
│   ├── main
│   ├── components/robot_protocol
│   └── tests
├── pc_software/             # Python: camera, ArUco, path, monitoring
│   ├── src/autonomous_robot_pc
│   └── tests
├── hardware/                # BOM, dây nối, nguồn, vị trí module
├── config/                  # YAML và waypoint CSV
├── test_data/               # Dataset/log thử nghiệm
├── documents/               # Kiến trúc, giao thức, WBS, kiểm thử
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
- ESP32 không chạy PID/Pure Pursuit; chỉ quản lý mạng, đóng gói và chuyển tiếp dữ liệu.
- STM32 là nơi duy nhất ra lệnh motor và thực thi dừng khẩn cấp.
- Tham số dùng khi chạy phải lấy từ `config/` hoặc được ghi lại cùng log thử nghiệm.
