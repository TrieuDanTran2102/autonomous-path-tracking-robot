# Raspberry Pi chạy Bộ bám đường, STM32 giữ quyền cấp PWM

Tài liệu kiến trúc và S6-Waypoint trước đây giao Pure Pursuit cho STM32; `pure_pursuit.c/.h` trong `stm32_cube_test` chỉ là bộ khung rỗng. Nhóm chọn để Pi chạy **Bộ bám đường** vì Pose xe từ ArUco (và EKF sau này) nằm ở Pi, nên vòng "pose → lệnh" không phải đẩy cả đường lẫn pose xuống STM32. Pi gửi định kỳ vận tốc thân xe `(v, ω)`; STM32 đổi sang tốc độ bánh, chạy PID, và vẫn là nơi duy nhất cấp PWM, giữ watchdog và dừng khẩn.

Quyết định này **có thể thay đổi**. Nếu độ trễ hoặc độ tin cậy Wi-Fi/UART/Pi đo được không đủ cho vòng bám đường, Bộ bám đường có thể chuyển xuống STM32 mà không đổi Bộ lập đường, vì hai bên chỉ nối nhau qua một kiểu dữ liệu "đường".

## Considered Options

- **STM32 chạy Pure Pursuit** (kế hoạch cũ): vòng điều khiển chịu được Pi chậm hoặc mất liên lạc, nhưng Pi phải đẩy đường và pose xuống STM32, và mọi thay đổi thuật toán phải nạp lại firmware. Bị bỏ vì pose ở Pi và tốc độ thử nghiệm quan trọng hơn khả năng tự chạy độc lập của STM32 ở giai đoạn này.

## Consequences

- Giao diện xuống STM32 là lệnh `(v, ω)` định kỳ; STM32 dừng khi quá hạn không nhận lệnh mới. Tần số và hạn timeout chốt sau khi đo độ trễ thật trên Pi.
- Đường kính bánh và bề rộng cơ sở xe cần nằm ở STM32 (đường kính bánh đã có; xem [rear-wheel-speed-telemetry-decision.md](../feature-path-tracking/rear-wheel-speed-telemetry-decision.md) cho hướng ngược lại, telemetry m/s).
- `system_architecture.md` bước 5 và `S6-Waypoint.md` (các card Quản lý waypoint trên STM32, Pure Pursuit) còn mô tả kế hoạch cũ; cập nhật khi đến đợt Bộ bám đường.
