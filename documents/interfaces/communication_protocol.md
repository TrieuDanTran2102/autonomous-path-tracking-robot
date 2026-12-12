# Giao thức dự kiến PC–Raspberry Pi 4–STM32

Tài liệu này là đặc tả ban đầu từ kiến trúc ESP32 trước đây, được giữ làm tham khảo cho kiến trúc Raspberry Pi 4. Phải xác nhận giao thức PC–Pi, byte order, payload và frame Pi–STM32 từ mã nguồn thực tế trước khi tích hợp; chưa được coi là giao thức đã triển khai.

## Frame đề xuất

```text
+------+---------+------+----------+--------+---------+-------+
| SOF  | VERSION | TYPE | SEQUENCE | LENGTH | PAYLOAD | CRC16 |
| 1 B  | 1 B     | 1 B  | 2 B      | 2 B    | N B     | 2 B   |
+------+---------+------+----------+--------+---------+-------+
```

- `SOF`: `0xA5`.
- Kiểu số nhiều byte: little-endian.
- `LENGTH`: số byte payload, tối đa 256.
- `CRC16`: CRC-16/MODBUS trên mọi byte từ `VERSION` tới hết `PAYLOAD`.
- `SEQUENCE`: tăng theo từng frame để phát hiện mất/lặp dữ liệu.

## Message type tối thiểu

| Type | Tên | Hướng | Nội dung |
|---:|---|---|---|
| `0x01` | HEARTBEAT | Hai chiều | Version, uptime, link state. |
| `0x10` | POSE | PC → STM32 | `x`, `y`, `heading`, timestamp, quality. |
| `0x11` | PATH_CHUNK | PC → STM32 | Path ID, offset, số waypoint, dữ liệu. |
| `0x12` | COMMAND | PC → STM32 | ARM, START, STOP, CLEAR_FAULT. |
| `0x20` | TELEMETRY | STM32 → PC | Tốc độ bánh, PWM, ToF, state, target. |
| `0x21` | FAULT | STM32 → PC | Fault code, timestamp, thông tin phụ. |

## Quy tắc an toàn

- Pose cũ hơn `pose_timeout_ms` không được dùng để tạo lệnh mới.
- Mất heartbeat quá `communication_timeout_ms` phải dừng motor.
- `STOP` và `FAULT` được ưu tiên hơn mọi lệnh chạy.
- Raspberry Pi 4 không được tự tạo lệnh chuyển động ngoài cơ chế điều khiển đã được duyệt khi mất PC.
- Parser phải bỏ frame sai length/CRC và không dùng payload chưa kiểm tra.

## Tương thích

Nếu đổi layout payload hoặc ý nghĩa field không tương thích, tăng `MAJOR` của protocol và system version.
