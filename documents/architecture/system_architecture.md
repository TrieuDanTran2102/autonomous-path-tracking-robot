# Kiến trúc hệ thống

## Thành phần và quyền điều khiển

| Thành phần | Input chính | Output chính | Quyền quyết định |
|---|---|---|---|
| PC | Camera, quỹ đạo người dùng | Pose, waypoint, lệnh cấp cao | Tạo quỹ đạo và ước lượng vị trí |
| Raspberry Pi 4 | Wi-Fi từ PC, USART3/UART từ STM32 (dự kiến) | Lệnh/telemetry hai chiều | Thành phần trung gian; không trực tiếp tạo PWM motor |
| STM32F407 | Pose, waypoint, encoder, ToF | PWM/direction, telemetry, fault | Điều khiển chuyển động và dừng an toàn |

## Vòng dữ liệu chính

1. Người dùng vẽ đường trên ảnh sân đã hiệu chuẩn; PC chuyển đường thành waypoint theo mét.
2. Camera nhận marker; PC tính pose và kiểm tra timestamp/chất lượng.
3. PC dự kiến gửi pose, waypoint và heartbeat tới Raspberry Pi 4 qua Wi-Fi; giao thức ứng dụng cần xác nhận.
4. Raspberry Pi 4 dự kiến trao đổi lệnh/telemetry với STM32 qua USART3/UART; frame, sequence và CRC cần kiểm chứng trên hai đầu.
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
