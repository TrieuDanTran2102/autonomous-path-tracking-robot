# Tổng kết demo STM32 và bàn giao sang Raspberry Pi

## Kết quả đã thử trên xe

- STM32F407VET6 đã điều khiển được xe đi thẳng, dừng và xoay tại chỗ. Đã thử xoay trái và xoay phải ở mức đặt 90% cho cả bốn bánh.
- Demo hình vuông đã chạy được trên xe. Sau khi gửi lệnh qua CH340, STM32 tự chạy lặp và tiếp tục chạy khi tháo CH340 với nguồn xe vẫn được cấp.
- Demo hiện quay **phải** tại mỗi góc. Xoay trái là thao tác riêng đã thử trong GUI.
- Ở mức quay 80%, xe từng thiếu lực để bắt đầu xoay trên sàn. Mức quay 90% đã giúp xe xoay được. Góc thực tế từng góc và sai số khi về điểm xuất phát chưa có số đo.

## Thông số dùng cho demo

| Thông số | Giá trị |
| --- | --- |
| Bánh trước trái (FL), trước phải (FR) | Motor TT, không có encoder |
| Bánh sau trái (RL), sau phải (RR) | Motor TT có encoder A/B |
| Đi thẳng | PWM đích mặc định **84%** mỗi bánh, chạy **10 giây** mỗi cạnh |
| Dừng ở góc | Phanh **0,5 giây trước** và **0,5 giây sau** khi xoay |
| Quay phải tại chỗ | PWM đích **90%** mỗi bánh, bên trái tiến và bên phải lùi |
| Thời gian quay | `--turn-ms 2000` là giá trị đã dùng để thử. Script mặc định `1000`, hỗ trợ `100–5000 ms` |
| Giới hạn PWM chung | `limit` mặc định **100%**. Giới hạn thấp hơn 90% đặt trước khi chạy sẽ kẹp PWM quay |
| Ramp tăng PWM | **200 điểm phần trăm/giây**, tương đương khoảng **0,45 giây** từ 0% lên 90% |
| Chu kỳ lặp | **4 cạnh và 4 lần quay phải** mỗi vòng. Khoảng **52 giây/vòng** nếu đặt mỗi lần quay 2 giây |
| Phản hồi tốc độ trong demo | Vòng hở, P tắt. Hai encoder sau vẫn có thể gửi số đo qua UART |
| Encoder | Firmware đặt **2.142 count/vòng bánh** cho cả RL và RR. Đây là số count mà timer đọc ở trục bánh |
| Đường kính bánh | **65 mm**, đang dùng trong firmware để đổi sang m/s |
| Kích thước khung ước tính | Khoảng cách trục trước–sau **160 mm**. Tâm bánh trái–phải khoảng **152 mm** từ khe trong 125 mm cộng bề rộng một lốp 27 mm |

Kích thước khung là số ước tính đã trao đổi. Các trường tương ứng trong `config/robot.yaml` hiện còn `null`. Demo hình vuông dùng thời gian để chuyển pha và chưa dùng các kích thước này để tính góc. [Mã demo](../App/Src/motor_console.c) · [Ramp và giới hạn PWM](../App/Src/motor_control.c) · [Hiệu chuẩn encoder trong firmware](../App/Src/app_main.c) · [Cấu hình robot](../../config/robot.yaml)

## Chạy lại bằng CH340

CH340 nối vào **USART1** qua J6. `TXD` của CH340 nối `PA10/RX`, `RXD` nối `PA9/TX`, GND nối chung, dùng logic 3,3 V. Cổng chạy demo trên Windows là `COM13`, tốc độ **921600 baud, 8N1**. Bootloader dùng khi nạp ở **115200 baud, parity even**. [Hướng dẫn đấu dây và nạp](../README.md)

Nếu cần nạp phiên bản firmware hiện tại, mở PowerShell trong `stm32_cube_test`, build, đặt **BOOT0 = 1**, nhấn **RST** rồi chạy lệnh nạp. Sau khi thấy `Download verified successfully`, đưa **BOOT0 về 0** và nhấn **RST** để chạy firmware.

```powershell
make BUILD_DIR=build_square
make flash BUILD_DIR=build_square FLASH_PORT=COM13
```

Đóng GUI nếu đang giữ COM13. Chạy lệnh khởi động và chờ `route square started`. Có thể tháo CH340 sau khi nhận xác nhận nếu nguồn STM32 và nguồn driver vẫn ổn định. Gửi `--status` để xem pha hiện tại hoặc `--stop` để kết thúc. Muốn đổi thời gian quay, dừng lượt hiện tại rồi chạy lại với giá trị mới.

```powershell
python software_read_encoder/square_route_uart.py --port COM13 --turn-ms 2000
python software_read_encoder/square_route_uart.py --port COM13 --status
python software_read_encoder/square_route_uart.py --port COM13 --stop
```

Trong lúc demo chạy, STM32 giữ quyền điều khiển bánh. Các lệnh chạy tay, đổi duty, giới hạn PWM và bật P bị chặn. `p off` từng làm lộ trình bị hủy và đã được sửa. `stop`, `route stop`, STOP khẩn cấp từ Pi và các lớp bảo vệ firmware vẫn có hiệu lực. Sau khi mất nguồn hoặc reset, gửi lại lệnh khởi động để chạy tiếp. [Script chạy demo](square_route_uart.py) · [Hướng dẫn demo](README_square_route.md)

## Bước tiếp theo với Raspberry Pi

Mục tiêu là chuyển phần lên lịch các pha sang một script chạy trên Pi. STM32 tiếp tục phát PWM, đọc encoder và xử lý dừng. Thử luồng Pi riêng sau khi kết thúc demo chạy bằng CH340. Hiện demo cục bộ sẽ chặn lệnh motor thông thường từ Pi trong khi nó đang hoạt động.

| Kết nối Pi dự kiến | Chân STM32 |
| --- | --- |
| GPIO14 / TXD, chân vật lý 8 | PB11 / USART3_RX |
| GPIO15 / RXD, chân vật lý 10 | PB10 / USART3_TX |
| GND | GND chung |

Pi dùng `/dev/serial0` với **115200 baud, 8N1**. USART3 dùng khung nhị phân của dự án. Script PC hiện gửi lệnh chữ qua USART1, nên script Pi cần dùng bộ giao thức trong `RaspberryPi/Workspace`. [Sơ đồ dây Pi](../../documents/architecture/raspberry_pi_migration.md) · [Cấu hình Pi](../../RaspberryPi/Workspace/README.md) · [Mã lệnh STM32](../App/Inc/uart_protocol.h)

1. Kiểm tra UART Pi trên bàn thử. Dùng luồng `STOP → SYNC → START` của giao thức và kiểm tra ACK. `SYNC` dùng lại tag của `STOP` đã được xác nhận. Duy trì heartbeat khoảng **100 ms**. Watchdog STM32 có ngưỡng **400 ms** khi link đã hoạt động.
2. Thử từng thao tác qua Pi trước khi ghép lộ trình. Firmware có `FORWARD` (`0x50`), `BRAKE` (`0x62`), `ROTATE_LEFT` (`0x54`) và `ROTATE_RIGHT` (`0x55`). Dùng `BRAKE` cho các khoảng dừng ở góc và `STOP` (`0x02`) để kết thúc hoặc ngắt khẩn cấp. Dùng module lệnh hiện có để nhận ACK và giữ đúng sequence.
3. Mã đã có cách đặt **84% khi tiến/lùi và 90% khi xoay** từ Pi qua `SET_WHEEL_DUTY` (`0x74`), **chưa thử trên xe**. Cần nạp firmware mới trước khi dùng. Cách chạy và file CSV: [DRIVE.md](../../RaspberryPi/Workspace/docs/DRIVE.md).
4. Ghép chuỗi `FORWARD 10 s → BRAKE 0,5 s → ROTATE_RIGHT theo thời gian đã chỉnh → BRAKE 0,5 s`, lặp bốn cạnh. Ghi ACK, thời gian quay và góc thực tế từng góc trước khi chạy lặp liên tục.

[Giao thức UART và bàn thử STM32](../App/README.md) · [Module gửi lệnh Pi](../../RaspberryPi/Workspace/robot_pi/uart/uart_commands.py)
