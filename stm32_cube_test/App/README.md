# Điều khiển 4 motor TT bằng 2 DRV8833

Phần code trong `App/` dùng cấu hình thực tế của `stm32_cube_test.ioc`. Không copy nguyên `RoboticsLib-main/Src/motor.c`: thư viện đó cần một chân PWM và hai chân GPIO chiều, còn board này dùng hai ngõ PWM `IN1/IN2` trên mỗi motor. Thư mục `DRV8833-master` là code Arduino, không được build vào STM32. Ví dụ Blue Pill chỉ dùng để tham khảo cách đọc TIM encoder và vòng PID.

## Đấu dây

| Vị trí | Driver | IN1 (TIM1) | IN2 (TIM3) | Encoder |
|---|---|---|---|---|
| Trước trái TT thường | DRV8833 trái, A | PE9/CH1 | PA6/CH1 | Không có |
| Sau trái IC20773 | DRV8833 trái, B | PE11/CH2 | PA7/CH2 | PA0/PA1, TIM2 |
| Trước phải TT thường | DRV8833 phải, A | PE13/CH3 | PB0/CH3 | Không có |
| Sau phải IC20773 | DRV8833 phải, B | PE14/CH4 | PB1/CH4 | PD12/PD13, TIM4 |

Nối **PD5 tới `nSLEEP` của cả hai module** và thêm điện trở kéo xuống GND để driver giữ trạng thái tắt trong lúc STM32 khởi động. Nối GND chung. Cấp nguồn motor phù hợp vào VM riêng, không lấy từ chân STM32. Nếu module đã kéo `nSLEEP` lên sẵn, xác nhận sơ đồ module trước khi nối PD5.

## Hành vi của firmware

- `app_init()` khởi động 8 PWM ở duty 0 và hai timer encoder. `nSLEEP` vẫn ở mức LOW, nên xe đứng yên sau khi flash.
- `motor_control_enable()` cho phép hai driver hoạt động; chỉ gọi sau khi kiểm tra nguồn, hướng bánh và khu vực thử.
- `motor_control_set_normalized(motor, -1.0F ... 1.0F)` đặt chiều và duty; giá trị 0 thả trôi. `motor_control_set_inverted()` đổi quy ước chiều motor bị lắp ngược.
- `app_step()` lấy mẫu encoder khoảng 10 ms/lần. Nếu một motor đã chạy mà không được cập nhật lệnh trong 250 ms, `motor_control_update()` kéo `nSLEEP` xuống và dừng toàn bộ xe. Cần gọi `motor_control_enable()` lại sau timeout.
- `motor_control_stop_all()` đặt 8 input về 0 và cho cả hai driver ngủ.

## Thử lần lượt 1, 2 rồi 4 bánh

Khối `THU BANH XE` ở cuối `app_step()` trong `App/Src/app_main.c` đang nằm trong `/* ... */`, nên firmware mặc định **không làm bánh quay**. Khi thử, nhấc cả bốn bánh khỏi mặt đất, kiểm tra nguồn và dây trước; chỉ xóa hai dấu `/*` và `*/` bao quanh **khối lệnh thử** (không xóa dấu của phần hướng dẫn ở ngay phía trên). Chọn một phép thử, build và nạp lại:

- `WHEEL_TEST_MODE = 1`: thử một bánh; đổi `WHEEL_TEST_MOTOR` qua `MOTOR_FRONT_LEFT`, `MOTOR_REAR_LEFT`, `MOTOR_FRONT_RIGHT`, `MOTOR_REAR_RIGHT` để thử từng bánh.
- `WHEEL_TEST_MODE = 2`: thử hai bánh cùng bên; `WHEEL_TEST_PAIR_LEFT = 1` là bên trái, `0` là bên phải.
- `WHEEL_TEST_MODE = 4`: thử cả bốn bánh. Chỉ thử khi từng bánh và hai cặp đã đúng chiều.

Mặc định duty là `0.20F` (20%), thời gian chạy là `1500U` ms. Code gửi lại lệnh ở mỗi vòng lặp để không hết hạn watchdog 250 ms; hết thời gian sẽ kéo `nSLEEP` xuống và **không tự chạy lại**, trừ khi reset MCU. Nếu motor không khởi động ở 20%, tăng duty từng chút một sau khi kiểm tra dây và nguồn. Sau khi thử, thêm lại hai dấu comment, build và nạp lại để trở về firmware đứng yên. Không thử cả bốn bánh khi xe đặt trên mặt đất.

## Encoder và RPM

`TIM2` và `TIM4` ở `TIM_ENCODERMODE_TI12`, đếm cả A và B (x4). Đọc xung thô ngay qua `encoder_get_delta_counts()` và `encoder_get_total_counts()`; API này dùng được trước khi hiệu chuẩn.

Để `encoder_get_rpm()` cho số đúng, phải đo **số count của TIM trên một vòng quay trục ra/bánh xe**, không lấy số PPR trên trục motor rồi dùng trực tiếp. Quay bánh đúng một vòng, lấy chênh lệch `encoder_get_total_counts()` trước/sau rồi đặt riêng cho hai bánh:

```c
encoder_set_counts_per_wheel_rev(MOTOR_REAR_LEFT,  measured_left_counts);
encoder_set_counts_per_wheel_rev(MOTOR_REAR_RIGHT, measured_right_counts);
encoder_set_wheel_diameter_m(measured_diameter_m);
```

Sau đó đọc `encoder_get_rpm(MOTOR_REAR_LEFT/RIGHT)` và `encoder_get_speed_mps(...)`. Trước khi đặt counts/vòng và đường kính, RPM và m/s sẽ trả 0 để tránh dùng giá trị tự đoán. Nếu đẩy xe tiến mà tổng xung giảm, gọi `encoder_set_inverted(motor, 1)` cho bánh đó. TIM4 là 16 bit: giữ chu kỳ đọc đủ ngắn để chênh lệch dưới 32768 count mỗi lần lấy mẫu.

Vòng PID tốc độ, UART và cảm biến vật cản chưa được nối vào lớp này; không dùng bản build này để chạy tự hành ngoài thử nghiệm từng bánh.
