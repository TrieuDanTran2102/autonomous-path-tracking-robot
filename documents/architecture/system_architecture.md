# Kiến trúc hệ thống - Raspberry Pi 4

Kiến trúc đích thay gateway ESP32 bằng Raspberry Pi 4 theo `output/pdf/RaspberryPi_FlowChart.pdf`. Đây là mô tả trách nhiệm và luồng dự kiến, không khẳng định các nhánh chưa viết mã đã chạy. Bảng chuyển đổi và những mâu thuẫn protocol xem `raspberry_pi_migration.md`.

## Thành phần và quyền điều khiển

| Thành phần | Input chính | Output chính | Quyền quyết định |
|---|---|---|---|
| PC | Quỹ đạo người dùng, pose/telemetry sẽ nhận từ Pi | Waypoint, lệnh cấp cao, log và GUI | Tạo quỹ đạo, giám sát; camera PC hiện là công cụ thử thuật toán |
| Raspberry Pi 4 | Camera USB, Wi-Fi PC, UART STM32 | Pose, kết quả model tùy chọn, dữ liệu chuyển tiếp hai chiều | Định vị và cầu nối; không trực tiếp điều khiển PWM |
| STM32F407 | Pose, waypoint, encoder, ToF | PWM/direction, telemetry, fault | Điều khiển chuyển động và dừng an toàn |

## Vòng dữ liệu chính

1. Người dùng vẽ đường trên PC; PC chuyển điểm ảnh sang waypoint theo mét khi có hiệu chuẩn. Hiện chỉ lưu/nạp CSV, chưa gửi.
2. Kiến trúc đích: camera USB vào Pi; Pi nhận marker, tính pose với timestamp/chất lượng, phát trạng thái mất marker. Mã tương ứng hiện chạy trên PC, chưa port lên Pi.
3. PC và Pi trao đổi waypoint/lệnh, pose/preview/telemetry qua Wi-Fi. PDF tham khảo gợi ý HTTP; endpoint và payload chưa chốt.
4. Prototype Pi/STM32 hiện dùng frame UART3 8 byte `AA…55`/CRC16 ở 115200 8N1. Chưa có payload pose/waypoint, sequence hay heartbeat; parser STM32 chưa gọi command handler, nên luồng điều khiển đích chưa hoạt động.
5. STM32 chọn điểm lookahead, tính vận tốc Pure Pursuit, chuyển sang tốc độ bánh và chạy PID.
6. Encoder đóng vòng tốc độ; ToF và safety manager có quyền ghi đè lệnh thành STOP.
7. Telemetry/fault dự kiến từ STM32 qua Pi về PC. Hiện GUI motor vẫn hiển thị `No telemetry`.

## Trạng thái vận hành tối thiểu

```text
BOOT -> SAFE_IDLE -> ARMED -> RUNNING -> GOAL_REACHED
                  |         |
                  +-------> STOPPED
                              |
                           FAULT/E-STOP
```

Đây là state machine **đích**, chưa chạy end-to-end. Từ `FAULT/E-STOP` không tự chuyển về `RUNNING`; cần xóa nguyên nhân và ARM lại.

## Phân kỳ tránh vật cản

- Giai đoạn A: ToF phát hiện vật cản và dừng có kiểm soát.
- Giai đoạn B: chọn hướng trống trái/phải, tạo đoạn tránh cục bộ và quay về quỹ đạo.
- Nếu không có khoảng trống hoặc pose/link mất ổn định: dừng và chờ người vận hành.

## Ranh giới an toàn và module model

- STM32 là nơi duy nhất cấp PWM, thực hiện timeout và dừng khẩn. Pi không tự phát lệnh chuyển động khi PC mất kết nối; kết quả model cũng không vượt quyền dừng của STM32.
- PDF Pi minh họa preprocessing, tensor `64 x 64 x 3`, inference và hậu xử lý. Repo chưa có model weights, **runtime suy luận** hay dữ liệu đánh giá. Đây là nhánh tùy chọn, không được mô tả như bộ né vật cản đã hoạt động.
- `stm32_firmware/` là bộ khung; `stm32_cube_test/` có điều khiển motor/encoder/P tốc độ thử nghiệm. Pure Pursuit, ToF, UART command path và tích hợp Pi cần hoàn thiện riêng.
