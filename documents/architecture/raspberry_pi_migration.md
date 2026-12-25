# Chuyển kiến trúc gateway ESP32 sang Raspberry Pi 4

## Quyết định kiến trúc

Sơ đồ đích dựa trên `output/pdf/RaspberryPi_FlowChart.pdf`:

```text
Camera USB trên cao ──USB──> Raspberry Pi 4 ──UART3 3,3 V──> STM32F407 ──PWM/DIR──> driver + 4 motor
PC (waypoint, giám sát) <──Wi-Fi, giao thức chưa chốt──> Pi 4
STM32 <── encoder, ToF, E-stop, nguồn/pin
```

- **Pi 4** là máy tính trên xe: nhận camera, xử lý ảnh/ArUco và (khi có model) suy luận, chuyển dữ liệu cấp cao tới STM32, chuyển telemetry về PC. Pi không phát PWM và không thay quyền dừng an toàn của STM32.
- **PC** là trạm vận hành: tạo/nạp waypoint, theo dõi pose/trạng thái và lưu log. `pc_software` hiện có mô-đun camera chạy **trực tiếp trên PC**; đây là bản thử thuật toán/giao diện, chưa phải client nhận luồng từ Pi.
- **STM32** giữ vòng điều khiển thời gian thực, encoder, ToF, motor, watchdog và E-stop. Dữ liệu từ Pi quá hạn hoặc sai phải đưa xe về trạng thái an toàn.
- `esp32_firmware/` và `esp32_test/` được giữ làm **mẫu thử lịch sử**, không thuộc đường triển khai đích. Không nạp chúng lên phần cứng của kiến trúc Pi.

## Đầu vào và đầu ra từng khối

| Khối | Đầu vào | Xử lý | Đầu ra đích | Tình trạng |
|---|---|---|---|---|
| Camera trên cao | Hình sân và marker | Chụp ảnh qua USB gắn Pi | Frame + thời điểm nhận | Chưa thử trên Pi |
| Pi - định vị | Frame, camera config, homography, offset | ArUco, tâm/hướng, tọa độ sân, lọc, LOST | Pose `(x, y, heading, timestamp, quality, status)` | Thuật toán tương ứng hiện ở PC; chưa port/chạy trên Pi |
| Pi - model tùy chọn | Frame đã crop/resize/normalize | Suy luận TFLite/ONNX/OpenCV DNN, hậu xử lý | Nhãn/hộp phát hiện/giới hạn tốc độ đề xuất | PDF mô tả ý tưởng; repo chưa có model/weights/dataset/inference code |
| PC | Người dùng, waypoint CSV, pose/telemetry tương lai | Hiệu chuẩn/giám sát, dựng đường, log | Waypoint/lệnh cấp cao, báo cáo | GUI camera/waypoint/CSV có; Wi-Fi client chưa có |
| Pi - cầu nối | Bản tin từ PC và STM32 | Kiểm tra phiên bản, sequence, timeout, framing | UART tới STM32; dữ liệu phản hồi về PC | Có module UART 8 byte/CRC16 thử nghiệm trong `RaspberryPi/`; chưa có app tích hợp |
| STM32 | Pose/waypoint/lệnh, encoder, ToF, E-stop | Safety, Pure Pursuit, tốc độ bánh, PWM | Motor PWM, telemetry, fault | `stm32_cube_test` có motor/encoder/P tốc độ; tự hành và UART frame chưa nối hoàn chỉnh |

## Nối phần cứng được PDF đề xuất

| Hướng | Pi 4 | STM32F407VET6 | Tình trạng |
|---|---|---|---|
| Pi -> STM32 | GPIO14 / TXD (chân vật lý 8) | PB11 / USART3_RX | Khớp với cấu hình GPIO của `stm32_cube_test`; cần kiểm trên board thật |
| STM32 -> Pi | GPIO15 / RXD (chân vật lý 10) | PB10 / USART3_TX | Khớp với cấu hình GPIO của `stm32_cube_test`; cần kiểm trên board thật |
| Tham chiếu | GND | GND | Bắt buộc nối chung mass, mức TTL 3,3 V; không cấp nguồn qua chân UART |

USART3 trong `stm32_cube_test` đang cấu hình **115200 baud, 8N1**. USART1 là cổng console/debug riêng ở 921600 baud. Giá trị cấu hình đích phải được kiểm tra đồng nhất trên Pi và STM32 trước khi nối. Camera USB và Pi cần nguồn đủ tải theo số đo thực; bảng power budget hiện còn TBD.

## Giao thức chưa được chốt

PDF Pi gợi ý PC-Pi qua Wi-Fi/HTTP nhưng ghi rõ phần này đang nghiên cứu. Tài liệu cũ lại đề xuất TCP PC-ESP32. Không coi endpoint, payload, ACK, timeout hay cơ chế xác thực PC-Pi là đã triển khai.

Trên UART, mã `RaspberryPi/Workspace_WIN/uart_protocol.py` và `stm32_cube_test` cùng dùng **prototype 8 byte**: `AA | command | 02 | data uint16 LE | CRC16/MODBUS LE | 55`. CRC tính trên `command`, `length`, `data`. Tài liệu cũ đề xuất frame `0xA5` khác format; PDF Pi chỉ minh họa `AA…55` và chưa chốt checksum. Prototype hiện chỉ có lệnh/dữ liệu 16 bit, **chưa chứa pose/waypoint, sequence hay heartbeat**. Parser STM32 nhận/kiểm CRC nhưng phần gọi command handler vẫn bị comment; phản hồi và kiểm thử phần cứng chưa hoàn chỉnh. Cần chốt contract byte-level và test vector chung trước khi cho xe nhận lệnh chạy.

## Trình tự di chuyển

1. Lắp Pi 4 và camera USB lên sơ đồ nguồn; đo dòng Pi/camera cùng motor và xác nhận UART TTL 3,3 V, GND chung.
2. Tạo ứng dụng Pi: camera capture, timestamp, localizer từ logic đã kiểm thử ở PC, cấu hình và log; kiểm thử pose/LOST trên Pi trước khi nối STM32.
3. Nếu cần model, thu thập dữ liệu và chọn runtime/weights. PDF minh họa tensor RGB `64 x 64 x 3`, float32, `[0,1]`; đây **không phải contract đã chốt**. Kết quả model chỉ là dữ liệu cảm nhận/cấp cao, không trực tiếp điều khiển PWM.
4. Chốt PC-Pi API và mở rộng prototype UART hiện có cho pose/waypoint, ACK/sequence/heartbeat; thử test vector, loopback và bánh nâng khỏi sàn.
5. Bổ sung pose/waypoint/telemetry trên PC, heartbeat và fail-safe trên STM32; xác minh mất Pi, mất Wi-Fi, pose cũ và CRC sai đều dừng an toàn.
6. Chạy thử sân, ghi CSV/video và nghiệm thu theo `documents/testing/acceptance_criteria.md`.

## Tài liệu cũ và ranh giới thay đổi

`ĐẶT TẢ ĐỀ TÀI & KẾ HOẠCH 13 TUẦN (M0).docx` và sơ đồ PC xuất trước đợt chuyển kiến trúc là **baseline lịch sử**; chúng còn mô tả ESP32 hoặc camera chạy trên PC. Quyết định kiến trúc Pi trong tài liệu này và sơ đồ tổng thể mới là nguồn tham chiếu cho thiết kế đích. Các file nguồn ESP-IDF được giữ để đối chiếu, không đổi tên thành mã Pi.
