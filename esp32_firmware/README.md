# ESP32-S3 firmware

> **Mẫu thử lịch sử:** kiến trúc đích đã chuyển sang Raspberry Pi 4 theo `documents/architecture/raspberry_pi_migration.md`. Thư mục ESP-IDF này được giữ để đối chiếu, không phải firmware sẽ nạp cho hệ thống Pi.

Firmware ESP-IDF cho ESP32-S3 N16R8. ESP32 là gateway truyền dữ liệu, không trực tiếp điều khiển motor.

## Trách nhiệm

- Kết nối Wi-Fi theo cấu hình local.
- Nhận pose, waypoint và lệnh điều khiển cấp cao từ PC.
- Kiểm tra frame/sequence/CRC rồi chuyển tiếp qua UART tới STM32.
- Chuyển telemetry và trạng thái lỗi từ STM32 về PC.
- Phát heartbeat hai chiều và báo timeout.
- Không lưu SSID/mật khẩu thật trong Git.

## Cấu trúc

```text
esp32_firmware/
├── main/
│   ├── app_main.c
│   ├── wifi_manager.c/.h
│   ├── network_bridge.c/.h
│   ├── uart_bridge.c/.h
│   └── heartbeat.c/.h
├── components/robot_protocol/
├── tests/
├── CMakeLists.txt
└── sdkconfig.defaults
```

## Build bằng VS Code + ESP-IDF

```bash
idf.py set-target esp32s3
idf.py build
idf.py -p COMx flash monitor
```

Tạo file cấu hình local hoặc dùng menuconfig/NVS cho thông tin Wi-Fi. Không hard-code secret vào source.

Các module hiện là skeleton để chốt trách nhiệm và đường dẫn; cần hoàn thiện API ESP-IDF trước khi build.
