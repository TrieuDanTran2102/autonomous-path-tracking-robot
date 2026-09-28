# Kiến trúc hệ thống

## Thành phần và quyền điều khiển

| Thành phần | Input chính | Output chính | Quyền quyết định |
|---|---|---|---|
| PC | Camera, quỹ đạo người dùng | Pose, waypoint, lệnh cấp cao | Tạo quỹ đạo và ước lượng vị trí |
| ESP32-S3 | Wi-Fi từ PC, UART từ STM32 | Frame chuyển tiếp hai chiều | Quản lý kết nối, không điều khiển motor |
| STM32F407 | Pose, waypoint, encoder, ToF | PWM/direction, telemetry, fault | Điều khiển chuyển động và dừng an toàn |

## Vòng dữ liệu chính

1. Người dùng vẽ đường trên ảnh sân đã hiệu chuẩn; PC chuyển đường thành waypoint theo mét.
2. Camera nhận marker; PC tính pose và kiểm tra timestamp/chất lượng.
3. PC gửi pose, waypoint và heartbeat tới ESP32 qua TCP.
4. ESP32 đóng gói/chuyển frame qua UART, giữ sequence và CRC.
5. STM32 chọn điểm lookahead, tính vận tốc Pure Pursuit, chuyển sang tốc độ bánh và chạy PID.
6. Encoder đóng vòng tốc độ; ToF và safety manager có quyền ghi đè lệnh thành STOP.
7. Telemetry quay về PC để hiển thị và ghi log.

## Trạng thái vận hành tối thiểu

```text
BOOT -> SAFE_IDLE -> ARMED -> RUNNING -> GOAL_REACHED
                  |         |
                  +-------> STOPPED
                              |
                           FAULT/E-STOP
```

Từ `FAULT/E-STOP` không tự chuyển về `RUNNING`; cần xóa nguyên nhân và ARM lại.

## Phân kỳ tránh vật cản

- Giai đoạn A: ToF phát hiện vật cản và dừng có kiểm soát.
- Giai đoạn B: chọn hướng trống trái/phải, tạo đoạn tránh cục bộ và quay về quỹ đạo.
- Nếu không có khoảng trống hoặc pose/link mất ổn định: dừng và chờ người vận hành.
