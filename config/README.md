# Configuration

Các file YAML là nguồn tham số chuẩn cho từng lần chạy. Giá trị `null` là thông số bắt buộc phải đo hoặc chốt trước khi xe chạy.

- `robot.yaml`: kích thước xe, bánh, encoder và giới hạn chuyển động.
- `control.yaml`: chu kỳ điều khiển, PID và Pure Pursuit.
- `camera.yaml`: camera, ArUco và hiệu chuẩn mặt phẳng.
- `network.yaml`: PC-Pi Wi-Fi và Pi-STM32 UART; địa chỉ/API/frame còn `null` cho tới khi chốt, không chứa mật khẩu.
- `safety.yaml`: timeout và khoảng cách cảnh báo/dừng.
- `paths/*.csv`: waypoint đã được xác thực.

Không chỉnh tham số ngay trong source nếu tham số đó cần thay đổi khi thử nghiệm.

`camera.yaml` hiện được ứng dụng PC dùng để thử localizer trực tiếp với camera; ở kiến trúc đích camera USB vào Pi 4. Việc dùng lại schema/thuật toán trên Pi cần triển khai và kiểm thử. Các giá trị `null` trong `network.yaml` là chủ ý: không giả định địa chỉ Pi hoặc packet đã hoàn tất.
