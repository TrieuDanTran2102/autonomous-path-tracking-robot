# Autonomous Path Tracking Robot

Xe robot tự hành bốn bánh bám quỹ đạo được vẽ trước, định vị bằng camera đặt trên cao và ArUco, điều khiển thời gian thực bằng STM32F407VET6, giao tiếp Wi-Fi qua ESP32-S3, đồng thời phát hiện vật cản bằng cảm biến khoảng cách.

## Phạm vi dự án

- Khung xe, bánh xe và động cơ được mua sẵn; dự án chỉ bố trí và lắp các module lên xe.
- Máy tính tạo/nạp quỹ đạo, xử lý ảnh camera, xác định `(x, y, heading)` và giám sát quá trình chạy.
- ESP32-S3 làm cầu nối Wi-Fi giữa máy tính và STM32.
- STM32F407 điều khiển động cơ, đọc encoder, chạy PID tốc độ, Pure Pursuit và xử lý an toàn.
- Cảm biến ToF phát hiện vật cản gần. Phiên bản đầu ưu tiên dừng an toàn; tránh cục bộ được tích hợp sau khi bám quỹ đạo ổn định.
- Không sử dụng ROS 2, SLAM hoặc LiDAR trong phạm vi cơ sở.

## Luồng hệ thống

```text
Quỹ đạo vẽ trên PC -> danh sách waypoint
Camera trên cao -> ArUco -> vị trí (x, y, heading)
                           |
                           v
                  PC gửi dữ liệu qua Wi-Fi
                           |
                           v
                       ESP32-S3
                           |
                         UART
                           |
                           v
                       STM32F407
                Pure Pursuit + PID tốc độ
                  |                    |
              Motor driver         ToF/encoder
                  |
                4 motor
```

## Cấu trúc repository

| Thư mục | Vai trò |
|---|---|
| `stm32_firmware/` | Điều khiển động cơ, encoder, PID, Pure Pursuit, ToF và fail-safe. |
| `esp32_firmware/` | Wi-Fi, giao thức mạng và cầu nối UART với STM32. |
| `pc_software/` | Camera, ArUco, hiệu chuẩn mặt phẳng, vẽ/nạp waypoint và giám sát. |
| `hardware/` | BOM, pin mapping, sơ đồ dây, nguồn và bố trí module trên xe. |
| `config/` | Tham số robot, camera, điều khiển, mạng, an toàn và quỹ đạo mẫu. |
| `test_data/` | Dữ liệu đầu vào, log chạy thử và bộ dữ liệu kiểm thử. |
| `documents/` | Kiến trúc, giao thức, WBS, kế hoạch và biên bản nghiệm thu. |
| `scripts/` | Công cụ kiểm tra cấu hình, phân tích log và hỗ trợ phát triển. |

Chi tiết xem [documents/project_management/project_structure.md](documents/project_management/project_structure.md).

## Thứ tự triển khai bắt buộc

1. Điều khiển bốn động cơ và chuẩn hóa chiều dương.
2. Đọc encoder, điều khiển PID tốc độ và đo sai số.
3. Thiết lập liên lạc STM32–ESP32–PC và heartbeat.
4. Hiệu chuẩn camera, nhận ArUco và xác định pose.
5. Vẽ/nạp waypoint và bám quỹ đạo bằng Pure Pursuit.
6. Phát hiện vật cản, dừng an toàn và sau đó mới bổ sung tránh cục bộ.
7. Hoàn thiện fail-safe, kiểm thử lặp lại và nghiệm thu.

## Bắt đầu

- Phần STM32: đọc `stm32_firmware/README.md`, sau đó tạo project STM32CubeIDE cho STM32F407VET6 và giữ đúng ranh giới `Core`/`App`.
- Phần ESP32: đọc `esp32_firmware/README.md`, mở bằng VS Code + ESP-IDF extension.
- Phần PC: vào `pc_software`, tạo môi trường Python và cài dependency bằng `pip install -e .`.
- Phần cứng: hoàn tất BOM, pin mapping và power budget trước khi cấp nguồn chung.

## Phiên bản

Dự án dùng Semantic Versioning. Phiên bản khởi tạo là `0.1.0-dev`. Quy tắc tag, firmware banner và mốc phát hành nằm trong [documents/project_management/versioning.md](documents/project_management/versioning.md).

## Trạng thái

Đây là bộ khung khởi tạo. Các module có file README hoặc stub để xác định đúng vị trí triển khai; chưa được xem là firmware hoàn chỉnh cho đến khi build và kiểm thử trên phần cứng.
