# Configuration

Các file YAML là nguồn tham số chuẩn cho từng lần chạy. Giá trị `null` là thông số bắt buộc phải đo hoặc chốt trước khi xe chạy.

- `robot.yaml`: kích thước xe, bánh, encoder và giới hạn chuyển động.
- `control.yaml`: chu kỳ điều khiển, PID và Pure Pursuit.
- `camera.yaml`: ArUco, lọc pose và hiệu chuẩn ảnh camera Pi trên dashboard.
- `network.yaml`: PC-Pi Wi-Fi và Pi-STM32 UART; địa chỉ/API/frame còn `null` cho tới khi chốt, không chứa mật khẩu.
- `safety.yaml`: timeout và khoảng cách cảnh báo/dừng.
- `paths/*.csv`: waypoint đã được xác thực.

Không chỉnh tham số ngay trong source nếu tham số đó cần thay đổi khi thử nghiệm.

Camera USB được mở trên Pi; dashboard nhận ảnh qua HTTP và xử lý ArUco/pose trên PC. Cấu hình thiết bị, kích thước ảnh và FPS nằm ở Pi. `camera.yaml` chỉ chứa tham số xử lý trên PC và đường dẫn `camera_homography_pi.npy`. Các giá trị `null` trong `network.yaml` là chủ ý: không giả định địa chỉ Pi hoặc packet đã hoàn tất.
