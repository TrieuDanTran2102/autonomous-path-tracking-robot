# STM32 tests

Các nhóm test dự kiến:

- `motor_direction`: kiểm tra chiều dương và PWM từng bánh.
- `encoder_calibration`: kiểm tra PPR, chiều encoder và sai số tốc độ.
- `pid_step_response`: ghi đáp ứng bước, overshoot và settling time.
- `uart_protocol`: frame hợp lệ, CRC sai, timeout và sequence mất.
- `tof_safety`: ngưỡng cảnh báo/dừng, mất sensor và nhiễu.
- `path_tracking_hil`: hardware-in-the-loop cho Pure Pursuit.

Mỗi lần chạy phải lưu cấu hình, firmware version và log trong `test_data/runs/`.

## Kiểm tra điều khiển vòng hở trên máy tính

Hai chương trình C dùng HAL giả để kiểm tra code thật trong `App/Src`, gồm ramp, trần PWM, đảo chiều qua 0, coast/brake, watchdog và lệnh UART `limit`/`ramp stop`/`stop`. Từ thư mục `stm32_cube_test`, khi có GCC trên PATH:

```powershell
gcc -std=c11 -Wall -Wextra -Werror -I Test/mocks -I App/Inc App/Src/motor_control.c Test/motor_control_open_loop_test.c -lm -o motor_control_test.exe
.\motor_control_test.exe
gcc -std=c11 -Wall -Wextra -Werror -I Test/mocks -I App/Inc App/Src/motor_control.c App/Src/speed_controller.c App/Src/motor_console.c Test/motor_console_open_loop_test.c -lm -o motor_console_test.exe
.\motor_console_test.exe
```

Đây là kiểm tra logic, chưa thay cho thử trên xe thật. Khi thử phần cứng, ghi lại PWM, dòng, nhiệt driver, thời gian tăng/giảm và hành vi coast/brake cho từng bánh.

## Gyro MPU6050 (gz)

`Test/mpu6050_test.c` kiểm tra driver thật `App/Src/mpu6050.c` với I2C và đồng hồ giả: cấu hình thanh ghi, hiệu chuẩn bias 100 mẫu, đổi sang mrad/s, tích phân yaw, nhịp 50 Hz, khởi động lại hiệu chuẩn khi xe chuyển động hoặc motor bật, mất/cắm muộn cảm biến và luồng `imu on` 5 Hz. Lệnh `imu`/`imu on`/`imu off` của console được kiểm tra trong `motor_console_open_loop_test.c`.

```powershell
gcc -std=c11 -Wall -Wextra -Werror -I Test/mocks -I App/Inc App/Src/mpu6050.c Test/mpu6050_test.c -lm -o mpu6050_test.exe
.\mpu6050_test.exe
```

Hai test host cho phần gửi IMU lên Pi (status `0x42` gz, `0x43` trạng thái):

```powershell
gcc -std=c11 -Wall -Wextra -Werror -I Test/mocks -I App/Inc App/Src/imu_telemetry.c Test/imu_telemetry_test.c -o imu_telemetry_test.exe
.\imu_telemetry_test.exe
gcc -std=c11 -Wall -Wextra -Werror -I Test/uart_mocks -I App/Inc Test/imu_wire_test.c -o imu_wire_test.exe
.\imu_wire_test.exe
```

`imu_telemetry_test` kiểm tra khi nào gửi trạng thái (đổi trạng thái và mỗi 1 giây), chỉ gửi gz khi sẵn sàng, mỗi mẫu một khung, seq 1..255 bỏ qua 0. `imu_wire_test` đưa `status.c` thật qua `taskWireStatus` với RTOS giả: thứ tự ACK, cặp bánh, trạng thái IMU, gz; mẫu mới thay mẫu chưa gửi; seq 0 bị từ chối.

Test này không thay cho thử trên xe thật: dấu của gz, góc xoay 360° và độ ồn khi đứng yên phải đo trên phần cứng.

## Cấu trúc điều khiển tốc độ trái/phải

`speed_controller_pair_t` giữ hai trạng thái riêng. Mỗi phía liên kết encoder bánh sau
với motor trước và sau cùng phía; trạng thái target, feedback, tích phân và ngõ ra
không dùng chung. Module hiện tính P độc lập (`pwm = clamp(Kp * error, -1, 1)`);
`motor_console` là nơi đưa hai PWM đó đến nhóm motor trái/phải. Chu kỳ cố định mặc định là
10 ms; có thể xem hoặc đổi trong khoảng 10--100 ms bằng UART `pi period` hoặc `pi period 20`.
Test host kiểm tra mapping, scheduler, saturation P và lệnh UART P. Đây vẫn không thay thế
thử nghiệm trên xe thật với nguồn VM ổn định.

```powershell
gcc -std=c11 -Wall -Wextra -Werror -I App/Inc App/Src/speed_controller.c Test/speed_controller_structure_test.c -lm -o speed_controller_test.exe
.\speed_controller_test.exe
```

## USART3 RX circular

Từ thư mục `stm32_cube_test`, chạy `python Test/run_uart_rx_test.py` với Python 3.10+ và GCC trên PATH. Runner gọi trực tiếp `encode()` của Pi, biên dịch parser, dispatch, watchdog, hàng đợi motor và hai đường status/debug của firmware với HAL/RTOS giả, rồi kiểm tra kết quả trên máy. Không cần cài pyserial. Build firmware riêng bằng `make -j4`.

### Checklist bàn thử STM32

Chỉ flash hoặc gửi lệnh khi được yêu cầu. Nâng tất cả bánh khỏi mặt bàn hoặc tách tải động cơ trước khi thử. Dùng nguồn motor có thể cắt nhanh. Ghi phiên bản firmware, capture USART3 hai chiều, log USART1 và mức nSLEEP/PWM. Dùng bộ phát test riêng trên Pi với 115200 8N1 và chung GND.

- [ ] Phát heartbeat `0x05` với `seq=0` theo chu kỳ của Pi. Quan sát `0x30` cùng sequence và không có chuyển động. Xen kẽ khung chẻ đoạn và nhiều khung liền qua điểm wrap để kiểm tra số ACK.
- [ ] Khi link đã ACTIVE, ngắt TX của Pi hoặc dừng phát. Quan sát FAILSAFE trên log USART1, nSLEEP thấp và đầu ra motor dừng khi quá 400 ms kể từ khung hợp lệ cuối, cộng thời gian đến lần kiểm tra watchdog kế tiếp (chu kỳ 20 ms). Trong lần thử riêng, phát khung CRC sai để kiểm tra chúng không kéo dài thời gian này.
- [ ] Nối lại Pi và tiếp tục heartbeat. Xác minh ACK `0x30` trở lại, FAILSAFE vẫn giữ và lệnh chạy bị chặn. Gửi STOP có tag khác 0 và đợi ACK_MOTOR. Đồng bộ bằng SYNC cùng tag rồi gửi `CMD_START=0x01` với sequence kế tiếp. Kiểm tra log ACTIVE và bánh đứng yên. Gửi lệnh chạy mới riêng để kiểm tra phục hồi.
- [ ] Lặp một frame có cùng sequence. Quan sát ACK nhận frame và lỗi duplicate `0x16`, đồng thời kiểm tra không có lần thực thi motor thứ hai.
- [ ] Dồn lệnh chạy cho đến khi thấy `ERR_MOTOR_CMD_QUEUE_FULL=0x24`, rồi gửi `CMD_STOP=0x02` với sequence mới. Xác minh nSLEEP xuống ngay khi task xử lý STOP, có ACK UART `0x10` và ACK motor `0x20` cùng sequence. Ngừng gửi lệnh chạy sau STOP và xác minh các lệnh cũ trong queue không làm motor chạy lại.
- [ ] Gửi opcode chưa hỗ trợ `0x03` với CRC và sequence hợp lệ. Xác minh `ACK_UART=0x10` và `ERR_MOTOR_INVALID_CMD=0x23` cùng sequence. Không có ACK thực thi hay chuyển động.
- [ ] Chèn rác, bỏ/thêm byte và làm hỏng CRC rồi gửi frame hợp lệ kế tiếp. Kiểm tra parser đồng bộ lại. Với cấu hình bàn thử, tạo framing error hoặc DMA error có kiểm soát và quan sát `uart_rx_diag`; xác minh RX tự phục hồi. Tạo trễ task RX trên 40 ms trong lúc DMA còn chạy để kiểm tra bộ đếm cửa sổ nghi tràn, sau đó xác minh frame mới được nhận. Không dùng breakpoint dừng CPU để tạo trễ task.

Checklist thử Pi và motor cố định nằm trong [hướng dẫn bàn thử](../../RaspberryPi/Workspace/SIMULATOR.md).
