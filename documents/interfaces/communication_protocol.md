# Giao thức PC–Raspberry Pi 4–STM32 (chưa chốt)

Kiến trúc đích: PC ↔ Pi 4 qua Wi-Fi và Pi 4 ↔ STM32 qua UART3. PDF `output/pdf/RaspberryPi_FlowChart.pdf` gợi ý HTTP cho PC–Pi nhưng ghi rõ phần đó còn nghiên cứu. Chưa có endpoint, schema request/response, auth, ACK/retry hay timeout được triển khai.

USART3 trên `stm32_cube_test` dùng PB10 TX, PB11 RX, 115200 baud 8N1. Sơ đồ Pi nối GPIO14 TX -> PB11 RX và PB10 TX -> GPIO15 RX. Mức tín hiệu TTL 3,3 V, GND chung; không nối chân nguồn qua UART. Xác nhận lại trên board thật trước khi cấp điện.

## Prototype UART hiện có và tài liệu cũ

| Nguồn | Dạng hiện có | Trạng thái |
|---|---|---|
| Tài liệu protocol cũ | SOF `0xA5`, sequence, length, CRC16/MODBUS | Đề xuất lịch sử, khác prototype Pi/STM32 |
| PDF Raspberry Pi | `AA ... 55`, ID_CMD, Data_len, Data, Checksum | Sơ đồ ý tưởng, không định nghĩa checksum byte-level |
| `RaspberryPi/Workspace_WIN/uart_protocol.py` và `stm32_cube_test/App/Inc/uart_protocol.h` | 8 byte `AA | command | 02 | data uint16 LE | CRC16 LE | 55` | Codec/parser hai đầu đã có; STM32 chưa dispatch lệnh motor |

CRC-16/MODBUS của prototype tính trên `command`, `length` và `data` (4 byte), rồi ghi little-endian. Pi có hàng đợi TX/RX và giải mã status; STM32 nhận qua DMA, kiểm CRC và có code gửi status. **Đây chưa phải protocol tự hành:** payload chỉ có 16 bit, chưa mang được pose/waypoint; sequence, heartbeat, timeout, ACK ứng dụng và command dispatch vẫn cần chốt/kiểm thử. `pc_software` có enum message type/CRC helper nhưng socket client chưa thực hiện. Không bật lệnh chạy thật chỉ vì parser nhận đúng một gói.

## Frame ứng viên từ tài liệu cũ - chỉ để đối chiếu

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

## Loại bản tin cần định nghĩa trong format cuối

| Type | Tên | Hướng | Nội dung |
|---:|---|---|---|
| `0x01` | HEARTBEAT | Hai chiều | Version, uptime, link state. |
| `0x10` | POSE | Pi → STM32 | `x`, `y`, `heading`, timestamp, quality/status. |
| `0x11` | PATH_CHUNK | PC → Pi → STM32 | Path ID, offset, số waypoint, dữ liệu. |
| `0x12` | COMMAND | PC → Pi → STM32 | ARM, START, STOP, CLEAR_FAULT. |
| `0x20` | TELEMETRY | STM32 → Pi → PC | Tốc độ bánh, PWM, ToF, state, target. |
| `0x21` | FAULT | STM32 → Pi → PC | Fault code, timestamp, thông tin phụ. |

Các giá trị type ở bảng là enum trong mã PC, **chưa phải byte mã lệnh đã thống nhất với firmware STM32**.

## Quy tắc an toàn

- Pose cũ hơn `pose_timeout_ms` không được dùng để tạo lệnh mới.
- Mất heartbeat quá `communication_timeout_ms` phải dừng motor.
- `STOP` và `FAULT` được ưu tiên hơn mọi lệnh chạy.
- Pi không được tự tạo lệnh chuyển động khi không có PC; ngoại lệ STOP khẩn cấp cần được đặc tả và kiểm thử trước.
- Parser phải bỏ frame sai length/CRC và không dùng payload chưa kiểm tra.

## Tương thích

Nếu đổi layout payload hoặc ý nghĩa field không tương thích, tăng `MAJOR` của protocol và system version.
