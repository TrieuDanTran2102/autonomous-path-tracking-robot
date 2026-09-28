# STM32 tests

Các nhóm test dự kiến:

- `motor_direction`: kiểm tra chiều dương và PWM từng bánh.
- `encoder_calibration`: kiểm tra PPR, chiều encoder và sai số tốc độ.
- `pid_step_response`: ghi đáp ứng bước, overshoot và settling time.
- `uart_protocol`: frame hợp lệ, CRC sai, timeout và sequence mất.
- `tof_safety`: ngưỡng cảnh báo/dừng, mất sensor và nhiễu.
- `path_tracking_hil`: hardware-in-the-loop cho Pure Pursuit.

Mỗi lần chạy phải lưu cấu hình, firmware version và log trong `test_data/runs/`.
