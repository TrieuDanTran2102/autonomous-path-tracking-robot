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

`robot.yaml` hiện dùng đường kính bánh danh định 65 mm, khoảng cách hai trục ước tính 160 mm (người dùng cho biết khoảng 150–170 mm) và bề rộng vệt bánh ước tính 152 mm (khoảng hở 125 mm giữa hai mép trong cộng bề rộng lốp 27 mm). Tỉ số truyền danh định 1:90 lấy từ trang sản phẩm động cơ IC18091 người dùng gửi; cần kiểm tra đó là đúng mẫu đã lắp trên xe. Trang sản phẩm ghi rõ **không có encoder**, nên chưa thể gán PPR cho encoder thực tế trên xe. Firmware đang dùng 2142 **TIM count/vòng bánh** sau phép đo thủ công; giá trị này không tự động tương đương PPR encoder và không chứng minh IC18091 có encoder.
