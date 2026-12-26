# Configuration

Các file YAML là nguồn tham số chuẩn cho từng lần chạy. Giá trị `null` là thông số bắt buộc phải đo hoặc chốt trước khi xe chạy.

- `robot.yaml`: kích thước xe, bánh, encoder và giới hạn chuyển động.
- `control.yaml`: chu kỳ điều khiển, PID và Pure Pursuit.
- `camera.yaml`: marker xe, lọc pose, hiệu chuẩn sân và camera USB nối PC (`local_camera`).
- `network.yaml`: PC-Pi Wi-Fi và Pi-STM32 UART; địa chỉ/API/frame còn `null` cho tới khi chốt, không chứa mật khẩu.
- `safety.yaml`: timeout và khoảng cách cảnh báo/dừng.
- `paths/*.csv`: waypoint đã được xác thực.

Không chỉnh tham số ngay trong source nếu tham số đó cần thay đổi khi thử nghiệm.

Camera USB cố định trên cao nối thẳng với PC. Dashboard mở camera, tìm marker ArUco, tính Pose xe và chỉ gửi pose tới Pi (không gửi ảnh); Pi không còn cấu hình hay mở camera. `camera.yaml` chứa tham số xử lý trên PC: marker xe (`aruco`), bộ lọc pose (`pose_filter`), tên file hiệu chuẩn sân (`calibration.pi_homography_file`, tên cũ nhưng thuộc camera trên cao) và thiết bị camera (`local_camera`). Hiệu chuẩn nội tại chưa làm (`intrinsics_file: null`), hoãn cùng stage0/stage1. `safety.yaml` có hai ngưỡng pose `pose_timeout_ms` và `pose_session_expiry_ms`: giá trị tạm, **chưa đo**, Pi nạp qua `PI_POSE_TIMEOUT_MS` và `PI_POSE_SESSION_EXPIRY_MS`, phải giữ bằng nhau. Các giá trị `null` trong `network.yaml` là chủ ý: không giả định địa chỉ Pi hoặc packet đã hoàn tất.
