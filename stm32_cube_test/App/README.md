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
- `motor_control_set_normalized(motor, -1.0F ... 1.0F)` đặt duty đích; `motor_control_update()` thay đổi PWM theo ramp. Giá trị 0 giảm dần về coast. `motor_control_set_inverted()` đổi quy ước chiều motor bị lắp ngược.
- `app_step()` lấy mẫu encoder khoảng 10 ms/lần. Nếu một motor đã chạy mà không được cập nhật lệnh trong 250 ms, `motor_control_update()` kéo `nSLEEP` xuống và dừng toàn bộ xe. Cần gọi `motor_control_enable()` lại sau timeout.
- `motor_control_stop_all()` đặt 8 input về 0 và cho cả hai driver ngủ.

## Điều khiển motor vòng hở: giới hạn, ramp và dừng

- Duty vòng hở mặc định của UART console: FL/FR/RL/RR đều 84%, theo lần thử bốn bánh của người dùng (hai encoder sau báo xấp xỉ 83 RPM). Đây chưa phải bù PWM cho bộ P/I. Trần PWM thử nghiệm mặc định 100%; `limit` đọc lại trần hiện tại và `limit 100` cho phép đủ mức duty 84%. Trần áp dụng cho cả bốn bánh, kể cả lệnh rẽ/đảo chiều. Giảm trần khi bánh đang chạy sẽ kẹp PWM đầu ra ngay. Đây là giới hạn **duty**, không thay cho giới hạn dòng điện của driver.
- Ramp tăng duty ở 2.0 đơn vị chuẩn hóa/giây (0→100% khoảng 0,5 s), giảm ở 3.0/giây (100→0 khoảng 0,33 s). Đảo chiều đi qua 0 và có ít nhất một chu kỳ cập nhật ở 0 trước khi quay chiều mới. `ramp stop` giảm duty về 0 rồi chuyển sang coast; `stop` và watchdog 250 ms bỏ qua ramp để tắt driver ngay.
- `coast`: `IN1=IN2=0`, `nSLEEP` HIGH, bánh thả trôi. `brake`: `IN1=IN2=1`, `nSLEEP` HIGH, hai đầu motor được nối về mức thấp qua cầu H. `stop`: `IN1=IN2=0`, `nSLEEP` LOW, driver ngủ. `coast` và `brake` có hiệu lực ngay, không đi qua ramp; dùng `stop` cho dừng an toàn/tắt nguồn driver.
- Lệnh UART kết thúc bằng CRLF. Ví dụ thử khi đã nhấc bánh khỏi mặt đất: `limit 100` → `forward` → `ramp stop` → `brake` → `coast` → `stop`. Theo dõi log `limit updated`, `command accepted`, `ramp stop complete` và đo PWM/nhiệt/dòng trên phần cứng. Duty 84% chỉ trở thành PWM thực tế sau ramp nếu trần thử ít nhất là 84%.

## Thử lần lượt 1, 2 rồi 4 bánh

Firmware khởi động ở trạng thái `stop`; không tự chạy. Dùng UART1 ở 921600 baud, 8N1. Nhấc cả bốn bánh khỏi mặt đất trước khi thử và chọn trần PWM phù hợp với mức duty cần kiểm tra. Dùng `start front left`, `start front right`, `start left`, `start right` để thử riêng từng bánh; sau đó `start group left`, `start group right`, cuối cùng `forward` để thử cả bốn bánh. `stop` tắt driver ngay. Kiểm tra chiều quay, dòng, nhiệt và nguồn trên phần cứng.

## Demo vòng vuông liên tục

`route square <turn_ms>` bắt đầu một vòng lặp trong STM32: đi thẳng 10 giây, tắt driver
và dừng 0,5 giây, quay phải tại chỗ trong `<turn_ms>`, tắt driver và dừng 0,5 giây.
Trình tự này lặp bốn lần cho bốn cạnh, gồm cả cú quay phải sau cạnh thứ tư để hướng xe
sẵn sàng cho vòng kế tiếp. Chu kỳ lặp tiếp tục khi đóng cổng UART/PC; `route stop` hoặc
`stop` dừng ngay, lỗi motor cũng dừng route. `route status` đọc bước đang chạy. Lệnh nhận
`turn_ms` trong khoảng 100–5000 ms; `route square 1000` chỉ là thời gian thử ban đầu.

USART1 RX/PA10 dùng điện trở kéo lên nội để giữ mức nghỉ khi rút CH340. Firmware bỏ qua
chuỗi UART lạ trong lúc route chạy; chỉ lệnh điều khiển hợp lệ mới hủy route. Nếu xe vẫn
dừng sau khi rút CH340, cắm lại và gửi `route status`: khi `idle`, trường `last` cho biết
lý do dừng gần nhất. Kiểm tra bo vẫn có **3,3 V riêng** và GND STM32–driver vẫn nối chung
khi rút CH340; không dựa vào VCC/GND của CH340 làm nguồn hay đường mass duy nhất cho xe.

Đây là **điều khiển theo thời gian, không đo góc hay vị trí**. Hai encoder bánh sau đo tốc độ
bánh, nhưng xe không có phản hồi góc quay/vị trí được dùng trong route này; trượt bánh và
độ dài thực tế có thể khiến xe không rẽ đúng 90° hoặc không về đúng điểm đầu. Cần hiệu chuẩn
`turn_ms` trên mặt sàn dùng thật, bắt đầu với bánh nhấc khỏi sàn để kiểm tra trình tự và
`route stop`, rồi mới thử trên sàn có giám sát và đủ không gian.

## API chuyển động public

Module C khác có thể `#include "robot_motion.h"` và gọi trực tiếp API cấp cao thay vì tạo
chuỗi lệnh UART. Các API dùng chung đúng state machine và duty đã hiệu chỉnh của UART console:

```c
robot_result_t result = robot_forward();
if (result != ROBOT_OK)
{
    (void)DEBUG_LOG_ERROR("forward failed: %s", robot_result_name(result));
    (void)robot_stop();
}
```

`app_step()` vẫn phải được gọi liên tục vì `motor_console_process()` làm mới lệnh motor, áp
dụng ramp và xử lý tuyến tự động. `robot_stop()` là dừng tức thời; `robot_ramp_stop()` giảm PWM
về 0 trước khi coast. Tất cả API trong `robot_motion.h` trả `robot_result_t`; `ROBOT_OK` nghĩa
lệnh đã được tầng motor chấp nhận, không khẳng định bánh thực tế đã quay. Phát hiện bánh quay
phải dựa vào encoder.

Tầng thấp `motor_control.h` trả `motor_control_result_t` với lỗi riêng cho chưa khởi tạo, motor
không hợp lệ, tham số không hợp lệ, driver chưa enable, lỗi khởi động PWM và command timeout.
Không bỏ qua kết quả trả về trong code tự hành hoặc code xử lý an toàn.

## Encoder và RPM

`TIM2` và `TIM4` ở `TIM_ENCODERMODE_TI12`, đếm cả A và B (x4). Đọc xung thô ngay qua `encoder_get_delta_counts()` và `encoder_get_total_counts()`; API này dùng được trước khi hiệu chuẩn.

UART console phát dòng `encoder rear` cho cả RL và RR mỗi 100 ms ngay cả khi motor đang `stop`, `coast`, `brake` hoặc chưa nhận lệnh chạy. Có thể quay bánh bằng tay để xem `total`, `period`, counts/s, RPM, rad/s và m/s mà không cấp PWM cho motor. Để tránh bật hỗ trợ `printf` số thực trên STM32, UART truyền các giá trị số nguyên đã scale; GUI tự đổi lại đơn vị thực.

Để `encoder_get_rpm()` cho số đúng, phải đo **số count của TIM trên một vòng quay trục ra/bánh xe**, không lấy số PPR trên trục motor rồi dùng trực tiếp. Quay bánh đúng một vòng, lấy chênh lệch `encoder_get_total_counts()` trước/sau rồi đặt riêng cho hai bánh:

```c
encoder_set_counts_per_wheel_rev(MOTOR_REAR_LEFT,  measured_left_counts);
encoder_set_counts_per_wheel_rev(MOTOR_REAR_RIGHT, measured_right_counts);
encoder_set_wheel_diameter_m(measured_diameter_m);
```

Firmware hiện cấu hình RL và RR ở `2142.0F` TIM counts/vòng bánh, lấy từ hai lần đo thủ công 10 vòng, và đường kính ngoài bánh là `0.065F` m (65 mm). Chu vi dùng để tính vận tốc là `pi * 0.065`, xấp xỉ 0.2042 m. Đo lại và cập nhật các giá trị này nếu thay motor, hộp số, bánh xe hoặc cách gá bánh.

Sau đó đọc `encoder_get_rpm(MOTOR_REAR_LEFT/RIGHT)` và `encoder_get_speed_mps(...)`. Dòng UART dùng chênh lệch count trên toàn cửa sổ báo cáo 100 ms để tính raw RPM/rad/s/m/s. Firmware đồng thời áp dụng EMA riêng cho mỗi bánh:

```text
filtered = filtered + 0.20 * (raw - filtered)
```

UART giữ song song raw và EMA; `total` và `period` không bị lọc. Các trường gồm `rpm_x100`, `rpm_ema_x100`, `rad_s_x1000`, `rad_s_ema_x1000`, `speed_mm_s` và `speed_ema_mm_s`. Trước khi đặt counts/vòng và đường kính, RPM và m/s sẽ trả 0 để tránh dùng giá trị tự đoán. Nếu đẩy xe tiến mà tổng xung giảm, gọi `encoder_set_inverted(motor, 1)` cho bánh đó. TIM4 là 16 bit: giữ chu kỳ đọc đủ ngắn để chênh lệch dưới 32768 count mỗi lần lấy mẫu.

`speed_mps` là vận tốc tiếp tuyến suy ra ở vành bánh. Nó chỉ gần bằng vận tốc thật của xe khi bánh không trượt và đường kính chịu tải vẫn gần 65 mm.

UART console để thử motor và vòng tốc độ PI đã hoạt động trong mã nguồn; chưa xác nhận PI trên xe thật. Thành phần D, giao thức UART đóng khung và cảm biến vật cản chưa được nối vào lớp này. Không dùng bản build này để chạy tự hành ngoài thử nghiệm có giám sát.

## Bộ điều khiển PI và chu kỳ cố định

Khung điều khiển tốc độ độc lập trái/phải dùng chu kỳ cố định **10 ms** mặc định. Chu kỳ này
đồng bộ việc cập nhật feedback RPM của hai phía và được giữ độc lập với chu kỳ telemetry UART
100 ms. Qua UART có thể gửi `pi period` để đọc, hoặc `pi period 20` để đổi trong phạm vi
10--100 ms. GUI cũng có ô **PI period** và nút **Set** cho cùng lệnh này.

Mỗi 10 ms (hoặc chu kỳ đã chọn), firmware lấy RPM EMA của encoder bánh sau và tính riêng cho
từng phía:

```text
error = target_rpm - measured_rpm
feedforward = sign(target_rpm) * 0.84 * min(abs(target_rpm) / 83, 1)
integral = clamp(integral + Ki * error * dt, -0.20, +0.20)
pwm_command = clamp(feedforward + Kp * error + integral, -limit, +limit)
```

Lệnh PWM của phía trái được đưa cùng dấu/cùng giá trị vào FL và RL; phía phải vào FR và RR.
Vì FL/FR không có encoder, chúng được điều khiển theo RL/RR tương ứng. Feedforward dùng một
điểm đo của người dùng: khoảng 83 RPM tại PWM 84% khi chạy tiến. Đoạn dưới 83 RPM chỉ là nội
suy tuyến tính, chạy lùi và các tốc độ khác chưa được hiệu chuẩn. Tích phân ngừng tăng theo
hướng bão hòa khi PWM chạm `limit`; `motor_control` còn áp dụng ramp. Vì xe chỉ bắt đầu quay
ổn định quanh 84%, `limit 30` không đủ để kiểm tra mức 83 RPM.

PI **mặc định tắt** sau khi flash; Ki mặc định bằng 0. Các lệnh UART:

```text
p                                  # đọc trạng thái, target, Kp, feedback và PWM
p target <left_rpm> <right_rpm>    # -500 .. 500 RPM
p gain <left_kp> <right_kp>        # 0.0000 .. 0.0500 PWM/RPM
pi gain                            # đọc Ki trái/phải
pi gain <left_ki> <right_ki>       # 0.00000 .. 0.01000 PWM/(RPM·s)
p on                               # bật PI; bắt đầu PWM từ 0 qua ramp
p off                              # tắt PI và stop driver ngay
```

`Kp` khởi tạo là `0.0080` PWM/RPM; chưa hiệu chuẩn trên xe. Để thử, nhấc bánh khỏi mặt đất,
giữ `pi period 10`, đặt `limit 100`, `p target 83 83`, `p gain 0.008 0.008`, giữ
`pi gain 0 0`, rồi `p on`. Quan sát RPM EMA và PWM hai bên trước khi tăng Ki từng bước nhỏ.
Nếu dao động hoặc chạm trần kéo dài, gửi `p off` và điều chỉnh Kp/target. Ki là hệ số tính
theo giây; ví dụ `pi gain 0.00010 0.00010` chỉ là một bước thử, không phải giá trị đã kiểm
chứng. Tắt/bật PI, đổi target hoặc đặt Ki bằng 0 sẽ xóa tích phân. Lệnh chạy vòng hở (`forward`,
`start`, rẽ, `stop`, `coast`, `brake`, `ramp stop`) tự tắt PI để tránh hai nguồn điều khiển PWM.

Feedforward bù phần lớn PWM tại điểm đo; P sửa sai số tức thời và I bù sai số còn lại. Khi
đánh giá kết quả, đo nhiều giây sau khi ramp kết thúc và so sánh tốc độ EMA hai bên. Việc
biên dịch thành công không xác nhận độ ổn định PI hay chuyển động thực tế của xe.
