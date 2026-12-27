# Demo hình vuông rẽ phải qua UART

Firmware nhận `route square <turn_ms>` qua USART1 (CH340, 921600 baud, 8N1). STM32 tự chạy lặp: đi thẳng 10 giây, dừng 0,5 giây, quay phải tại chỗ trong `turn_ms`, dừng 0,5 giây; lặp bốn cạnh rồi bắt đầu vòng mới. Script đóng COM sau khi nhận xác nhận. STM32 tiếp tục chạy nếu nguồn STM32 và driver còn ổn định khi tháo CH340. Góc quay được tính theo thời gian, **chưa có phản hồi góc**, nên cần chỉnh `turn_ms` trên mặt sàn thực để đạt khoảng 90°.

Khi quay phải, demo đặt PWM đích 90% cho cả bốn bánh. Khi đi thẳng, xe dùng duty của từng bánh (mặc định 84%). Cả hai pha đều áp dụng ramp và giới hạn PWM chung `limit`.

Từ thư mục `stm32_cube_test`:

```powershell
make
make flash FLASH_PORT=COM13
```

`make flash` dùng UART bootloader: nối BOOT0 với 3V3 rồi reset trước khi nạp. Nếu chưa thêm STM32CubeProgrammer vào PATH, truyền `PROGRAMMER="C:/Program Files/STMicroelectronics/STM32Cube/STM32CubeProgrammer/bin/STM32_Programmer_CLI.exe"`. Xem [hướng dẫn nạp firmware](../README.md) để đấu dây. Sau khi nạp, đưa BOOT0 về 0 và reset để chạy firmware mới. Không thể chỉ chạy script Python với firmware cũ chưa có lệnh `route square`.

Để thử lệnh (đóng GUI đang giữ COM13 trước):

```powershell
python software_read_encoder/square_route_uart.py --port COM13 --probe
python software_read_encoder/square_route_uart.py --port COM13 --turn-ms 1000
python software_read_encoder/square_route_uart.py --port COM13 --status
python software_read_encoder/square_route_uart.py --port COM13 --stop
```

Trong lúc demo chạy, STM32 tiếp tục trả lời `--status` và các lệnh đọc. Các lệnh chạy tay, đổi duty hoặc giới hạn PWM, bật P và đổi demo đều bị chặn. `p off` giữ P tắt và demo tiếp tục. `Stop` trong GUI, `route stop` (`--stop` trong script), STOP khẩn cấp từ Pi và các bảo vệ của firmware vẫn có hiệu lực.

Chỉ khởi chạy khi xe ở vùng thử trống và có thể ngắt nguồn motor nhanh. Muốn đổi `--turn-ms`, dùng `--stop` rồi chạy lại với giá trị mới. Gửi lại lệnh chạy khi demo đang hoạt động sẽ giữ nguyên lượt hiện tại. Nếu giao tiếp mất hẳn, ngắt nguồn motor để dừng.
