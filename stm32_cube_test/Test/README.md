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

Test console giả lập một lệnh UART đến trọn vẹn giữa hai lần chạy task, tương tự
GUI gửi ở 921600 baud; firmware phải xử lý lệnh qua bộ đệm DMA vòng.

Test console cũng chạy thử route vuông lặp qua đủ bốn cạnh 10 giây, các lần dừng/quay phải,
lệnh đọc trạng thái, `route stop` và dừng khi driver bị vô hiệu hóa giữa route. Đây là
kiểm tra state machine, chưa xác nhận góc quay 90° hoặc vị trí xe trên sàn.

```powershell
gcc -std=c11 -Wall -Wextra -Werror -I Test/mocks -I App/Inc App/Src/motor_control.c Test/motor_control_open_loop_test.c -lm -o motor_control_test.exe
.\motor_control_test.exe
gcc -std=c11 -Wall -Wextra -Werror -I Test/mocks -I App/Inc App/Src/motor_control.c App/Src/speed_controller.c App/Src/motor_console.c Test/motor_console_open_loop_test.c -lm -o motor_console_test.exe
.\motor_console_test.exe
```

Đây là kiểm tra logic, chưa thay cho thử trên xe thật. Khi thử phần cứng, ghi lại PWM, dòng, nhiệt driver, thời gian tăng/giảm và hành vi coast/brake cho từng bánh.

## Cấu trúc điều khiển tốc độ trái/phải

`speed_controller_pair_t` giữ hai trạng thái riêng. Mỗi phía liên kết encoder bánh sau
với motor trước và sau cùng phía; trạng thái target, feedback, tích phân và ngõ ra
không dùng chung. Module tính PI độc lập với feedforward 84% tại khoảng 83 RPM,
giới hạn tích phân ±20% PWM và chặn tăng tích phân khi ngõ ra bão hòa;
`motor_console` là nơi đưa hai PWM đó đến nhóm motor trái/phải. Chu kỳ cố định mặc định là
10 ms; có thể xem hoặc đổi trong khoảng 10--100 ms bằng UART `pi period` hoặc `pi period 20`.
Test host kiểm tra mapping, scheduler, feedforward, giới hạn I, saturation và lệnh UART PI. Đây vẫn không thay thế
thử nghiệm trên xe thật với nguồn VM ổn định.

```powershell
gcc -std=c11 -Wall -Wextra -Werror -I App/Inc App/Src/speed_controller.c Test/speed_controller_structure_test.c -lm -o speed_controller_test.exe
.\speed_controller_test.exe
```
