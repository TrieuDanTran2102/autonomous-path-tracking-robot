# Raspberry Pi 4 software - kiến trúc đích

Thư mục này mô tả ứng dụng **sẽ chạy trên Raspberry Pi 4** thay gateway ESP32. Mã thử UART hiện nằm trong `RaspberryPi/Workspace_WIN/uart_protocol.py` (frame 8 byte `AA…55`, CRC16/MODBUS); `main.py` ở đó còn trống. **Chưa có app camera/pose, model weights, kết nối PC-Pi hoặc luồng Pi-STM32 điều khiển xe end-to-end.**

## Vai trò

1. Nhận frame từ camera USB trên cao, gắn timestamp tại lúc nhận.
2. Tính ArUco pose tâm xe và trạng thái mất marker. Có thể port/reuse thuật toán trong `pc_software/src/autonomous_robot_pc/camera/` sau khi kiểm thử trên Pi.
3. Chạy model nhận dạng nếu đề tài cần; `output/pdf/RaspberryPi_FlowChart.pdf` minh họa preprocessing -> model -> postprocessing, không cung cấp model cụ thể.
4. Nhận waypoint/lệnh cấp cao từ PC qua Wi-Fi và chuyển dữ liệu đã kiểm tra đến STM32 bằng UART3.
5. Nhận telemetry/fault từ STM32, trả về PC và ghi log; phát heartbeat, phát hiện timeout.

Pi không điều khiển PWM. STM32 phải tự dừng khi pose/link quá hạn, gói lỗi hoặc E-stop.

## Kết nối dự kiến

- Camera USB -> cổng USB Pi 4.
- PC <-> Pi qua Wi-Fi; HTTP chỉ là phương án trong sơ đồ tham khảo, chưa chốt endpoint/payload.
- Pi GPIO14 TX (pin vật lý 8) -> STM32 PB11 USART3 RX.
- STM32 PB10 USART3 TX -> Pi GPIO15 RX (pin vật lý 10).
- Nối GND chung, TTL 3,3 V. USART3 hiện cấu hình 115200 baud 8N1 trong `stm32_cube_test`.

## Việc cần làm trước khi chạy thật

- Chốt nguồn cho Pi/camera bằng power budget đo thực; kiểm tra boot/USB/Wi-Fi khi motor khởi động.
- Lấy frame `AA…55`/CRC16 đang có ở Pi và STM32 làm **prototype để kiểm thử**, rồi chốt payload pose/waypoint, ACK, sequence/heartbeat và timeout. Tài liệu `0xA5` cũ không tương thích với prototype này.
- Port và test localizer trên Pi; đo valid Hz, tỷ lệ pose, sai số sân, độ trễ đến STM32.
- Tạo bộ dữ liệu và model nếu cần pipeline nhận dạng; bảo đảm kết quả model không vượt quyền dừng của STM32.

Chi tiết xem `documents/architecture/raspberry_pi_migration.md` và sơ đồ tổng thể mới ở `output/pdf/`.
