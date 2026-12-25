# STM32 firmware

Firmware cho STM32F407VET6, chịu trách nhiệm điều khiển thời gian thực và là lớp an toàn cuối cùng của xe.

## Module

| Module | File | Trách nhiệm |
|---|---|---|
| Application | `App/Src/app_main.c` | Khởi tạo và điều phối state machine. |
| Motor | `motor_control.*` | Chiều quay, PWM và enable/disable bốn motor. |
| Encoder | `encoder.*` | Đọc xung và tính tốc độ từng bánh. |
| PID | `pid_controller.*` | Điều khiển tốc độ đóng vòng. |
| Path tracking | `pure_pursuit.*` | Tính lệnh vận tốc từ pose và waypoint. |
| Obstacle | `tof_manager.*` | Đọc ba cảm biến ToF và lọc khoảng cách. |
| Safety | `safety_manager.*` | E-stop, timeout, heartbeat và giới hạn lệnh. |
| Protocol | `uart_protocol.*` | Frame UART dự kiến giữa STM32 và Raspberry Pi 4. |

## Tích hợp với STM32CubeIDE

1. Tạo project cho đúng part number `STM32F407VET6`.
2. Cấu hình clock, GPIO motor, PWM timer, encoder timer, I2C ToF, UART3 với Pi 4 và watchdog.
3. Giữ code CubeMX trong `Core/`; đặt code tự viết trong `App/`.
4. Thêm `App/Inc` vào include path và toàn bộ `App/Src/*.c` vào build.
5. Chỉ gọi `app_init()` sau khi HAL/peripheral đã khởi tạo; gọi `app_step()` theo chu kỳ điều khiển xác định.

## Quy tắc an toàn

- Khi mất heartbeat, pose quá cũ, UART lỗi hoặc ToF dưới ngưỡng dừng: PWM phải về 0.
- Watchdog chỉ được refresh khi vòng điều khiển, liên lạc và cảm biến đều còn sống.
- Khi mới bật nguồn, motor ở trạng thái disable cho tới khi nhận lệnh ARM hợp lệ.
- Phải chuẩn hóa chiều dương bốn motor trước khi tuning PID.

Các file `.c/.h` hiện chỉ là API skeleton; chưa chứa driver HAL theo pin thực tế.

`stm32_cube_test/` có firmware thử nghiệm motor/encoder/P tốc độ và USART3 PB10 TX/PB11 RX ở 115200 8N1. Parser prototype `AA…55`/CRC16 chưa nối command handler; không xem phần mềm Pi–STM32 đã điều khiển xe. Payload pose/waypoint, ACK/sequence và timeout cần chốt theo `documents/interfaces/communication_protocol.md`.
