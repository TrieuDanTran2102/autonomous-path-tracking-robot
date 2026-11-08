# Autonomous Path Tracking Robot

Xe robot tự hành bốn bánh bám quỹ đạo được vẽ trước, định vị bằng camera đặt trên cao và ArUco, điều khiển thời gian thực bằng STM32F407VET6. **Kiến trúc đích dùng Raspberry Pi 4 thay ESP32-S3**: camera USB vào Pi, PC giao tiếp Wi-Fi với Pi, Pi giao tiếp UART với STM32. Cảm biến khoảng cách và encoder nối với STM32. Pi đã có module UART thử nghiệm; ứng dụng camera và liên lạc end-to-end chưa hoàn thành.

## Phạm vi dự án

- Khung xe, bánh xe và động cơ được mua sẵn; dự án chỉ bố trí và lắp các module lên xe.
- Máy tính tạo/nạp quỹ đạo và giám sát. Mã PC hiện còn mở camera USB, tính `(x, y, heading)` và lưu CSV để thử thuật toán; về kiến trúc đích, camera chuyển sang Pi.
- Raspberry Pi 4 dự kiến nhận camera, xử lý ArUco/model và làm cầu nối Wi-Fi với PC, UART với STM32. `RaspberryPi/Workspace_WIN/uart_protocol.py` đã có codec/queue UART thử nghiệm; chưa có ứng dụng tích hợp camera, pose và PC API.
- STM32F407 điều khiển động cơ, đọc encoder, chạy PID tốc độ, Pure Pursuit và xử lý an toàn.
- Cảm biến ToF phát hiện vật cản gần. Phiên bản đầu ưu tiên dừng an toàn; tránh cục bộ được tích hợp sau khi bám quỹ đạo ổn định.
- Không sử dụng ROS 2, SLAM hoặc LiDAR trong phạm vi cơ sở.

## Luồng hệ thống

```text
PC: vẽ/nạp waypoint, giám sát, lệnh cấp cao
                 | Wi-Fi (API chưa chốt)
                 v
Camera USB ---> Raspberry Pi 4: ArUco pose, model tùy chọn, cầu nối
                 | UART3: Pi GPIO14/15 <-> STM32 PB11/PB10
                 v
             STM32F407: safety, Pure Pursuit, vòng tốc độ
               |                    |
          Driver -> 4 motor      Encoder, ToF, E-stop

Telemetry/fault: STM32 -> Pi -> PC (chưa tích hợp)
```

## Cấu trúc repository

| Thư mục | Vai trò |
|---|---|
| `stm32_firmware/` | Điều khiển động cơ, encoder, PID, Pure Pursuit, ToF và fail-safe. |
| `stm32_cube_test/` | Mã STM32 thử nghiệm đang có motor, encoder và P tốc độ; UART frame/autonomous chưa tích hợp hoàn chỉnh. |
| `RaspberryPi/` | Script setup và module UART 8 byte `AA…55`/CRC16 thử nghiệm; `main.py` còn trống. |
| `raspberry_pi_software/` | Tài liệu ứng dụng Pi đích; camera/pose/API còn phải triển khai. |
| `esp32_firmware/`, `esp32_test/` | Mẫu thử ESP32 lịch sử, không thuộc kiến trúc đích. |
| `pc_software/` | GUI, camera/ArUco chạy trên PC để thử thuật toán, hiệu chuẩn, waypoint và CSV; chưa nhận dữ liệu Pi. |
| `hardware/` | BOM, pin mapping, sơ đồ dây, nguồn và bố trí module trên xe. |
| `config/` | Tham số robot, camera, điều khiển, mạng, an toàn và quỹ đạo mẫu. |
| `test_data/` | Dữ liệu đầu vào, log chạy thử và bộ dữ liệu kiểm thử. |
| `documents/` | Kiến trúc, giao thức, WBS, kế hoạch và biên bản nghiệm thu. |
| `scripts/` | Công cụ kiểm tra cấu hình, phân tích log và hỗ trợ phát triển. |
| `output/pdf/` | Sơ đồ kiến trúc và flowchart PDF. |

Chi tiết xem [cấu trúc dự án](documents/project_management/project_structure.md), [quyết định chuyển sang Pi](documents/architecture/raspberry_pi_migration.md) và [sơ đồ tổng thể 12 trang](output/pdf/autonomous_project_raspberry_pi4_flowchart.pdf). `RaspberryPi_FlowChart.pdf` là tài liệu tham khảo; sơ đồ tổng thể phân biệt rõ thiết kế và mã đang chạy.

## Thứ tự triển khai bắt buộc

1. Điều khiển bốn động cơ và chuẩn hóa chiều dương.
2. Đọc encoder, điều khiển PID tốc độ và đo sai số.
3. Thiết lập nguồn/camera Pi, liên lạc PC–Pi–STM32 và heartbeat.
4. Port/kiểm thử định vị camera trên Pi, hiệu chuẩn và xác định pose.
5. Vẽ/nạp waypoint và bám quỹ đạo bằng Pure Pursuit.
6. Phát hiện vật cản, dừng an toàn và sau đó mới bổ sung tránh cục bộ.
7. Hoàn thiện fail-safe, kiểm thử lặp lại và nghiệm thu.

## Bắt đầu

- Phần STM32: đọc `stm32_firmware/README.md`, sau đó tạo project STM32CubeIDE cho STM32F407VET6 và giữ đúng ranh giới `Core`/`App`.
- Phần Pi 4: đọc `RaspberryPi/README.md` và `raspberry_pi_software/README.md`; cần hoàn thiện app camera/pose, API PC–Pi, payload UART và nguồn trước khi chạy thật.
- Phần PC: từ thư mục gốc, cài bằng `python -m pip install -e ./pc_software`, rồi chạy `python -m autonomous_robot_pc.main --config ./config`. Xem thêm [pc_software/README.md](pc_software/README.md).
- Phần cứng: hoàn tất BOM, pin mapping và power budget trước khi cấp nguồn chung.

## Phiên bản

Dự án dùng Semantic Versioning. Phiên bản khởi tạo là `0.1.0-dev`. Quy tắc tag, firmware banner và mốc phát hành nằm trong [documents/project_management/versioning.md](documents/project_management/versioning.md).

## Trạng thái

PC camera/pose có thể thử bằng demo; `stm32_cube_test` đã có vòng motor/encoder/P và parser UART CRC16 thử nghiệm. Pi có module UART tương ứng nhưng chưa có app camera/định vị hay API PC–Pi; UART chưa dispatch lệnh motor. Pure Pursuit và ToF end-to-end chưa được nghiệm thu. Không coi mô tả kiến trúc là bằng chứng đã chạy trên phần cứng. Tài liệu M0 `.docx` và các thư mục ESP32 là baseline lịch sử trước quyết định chuyển sang Pi.
