# Configuration

Các file YAML là nguồn tham số chuẩn cho từng lần chạy. Giá trị `null` là thông số bắt buộc phải đo hoặc chốt trước khi xe chạy.

- `robot.yaml`: kích thước xe, bánh, encoder và giới hạn chuyển động.
- `control.yaml`: chu kỳ điều khiển, PID và Pure Pursuit.
- `camera.yaml`: camera, ArUco và hiệu chuẩn mặt phẳng.
- `network.yaml`: địa chỉ/port; không chứa mật khẩu.
- `safety.yaml`: timeout và khoảng cách cảnh báo/dừng.
- `paths/*.csv`: waypoint đã được xác thực.

Không chỉnh tham số ngay trong source nếu tham số đó cần thay đổi khi thử nghiệm.
