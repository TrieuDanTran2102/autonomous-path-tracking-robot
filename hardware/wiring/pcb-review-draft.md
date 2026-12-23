# Bản nháp kết nối PCB robot (2026-12-13)

**Trạng thái: CHƯA CHỐT ĐỂ GỬI SẢN XUẤT.** Đây là netlist theo tên tín hiệu để đối chiếu với dự án EasyEDA khi có file gốc. Chưa gán số chân U1/U2/H1–H6 vì ảnh chụp không cho biết thứ tự chân và hướng cắm của module.

## Căn cứ

- Firmware board đang dùng: `stm32_cube_test/stm32_cube_test.ioc`, `Core/Src/main.c`, `Core/Src/stm32f4xx_hal_msp.c`, `App/Src/motor_control.c`, `App/Src/app_main.c`.
- Người dùng xác nhận: STM32F407, Raspberry Pi 4, 2 cảm biến ToF, 1 DRV8833, 1 driver ghi tên "TB6615N", nguồn 9 V, hai buck 5 V và 6 V.
- `hardware/wiring/pin_mapping.csv` và BOM hiện còn thông tin ESP32/ba ToF cũ; không dùng các dòng TBD làm kết nối đã xác nhận.

## Các net đã xác định từ firmware

| Net | Chân STM32 | Ý nghĩa |
|---|---|---|
| FL_IN1 / FL_IN2 | PE9 / PA6 | Motor trước trái, TIM1 CH1 / TIM3 CH1 |
| RL_IN1 / RL_IN2 | PE11 / PA7 | Motor sau trái, TIM1 CH2 / TIM3 CH2 |
| FR_IN1 / FR_IN2 | PE13 / PB0 | Motor trước phải, TIM1 CH3 / TIM3 CH3 |
| RR_IN1 / RR_IN2 | PE14 / PB1 | Motor sau phải, TIM1 CH4 / TIM3 CH4 |
| MOTOR_ENABLE | PD5 | Firmware kéo LOW khi dừng/lỗi; hiện dùng cho nSLEEP của hai DRV8833 |
| ENC_RL_A / ENC_RL_B | PA0 / PA1 | TIM2 CH1 / CH2 |
| ENC_RR_A / ENC_RR_B | PD12 / PD13 | TIM4 CH1 / CH2 |
| PI_UART_TX / PI_UART_RX | PB10 / PB11 | USART3, 115200 8N1 trong firmware; giao thức Pi chưa tích hợp/kiểm chứng |
| DEBUG_UART_TX / DEBUG_UART_RX | PA9 / PA10 | USART1, 921600 8N1, CH340 TTL 3,3 V |
| TOF_SCL / TOF_SDA | PB8 / PB9 | I2C1, 400 kHz; driver ToF trong firmware còn TODO |

Khi dùng UART trên GPIO header Pi 4: chân vật lý **8/GPIO14 TX** → PB11, chân vật lý **10/GPIO15 RX** ← PB10, và chân **6/GND** ↔ GND chung. Đây là pinout phần cứng theo [tài liệu Raspberry Pi](https://www.raspberrypi.com/documentation/computers/configuration.html); cấu hình UART trong Raspberry Pi OS vẫn phải xác nhận trước khi dùng.

TIM1/TIM3 và hai timer encoder được đối chiếu với `.ioc` và HAL MSP. PD0, PD1, PD3, PD4 là GPIO output khởi tạo LOW nhưng chưa có chức năng cảm biến trong mã. PD2 là input interrupt chưa có chức năng đấu nối được xác nhận. PA11/PA12 được cấu hình USB FS nhưng USB CDC không khởi tạo trong luồng hiện tại.

## Phương án driver có điều kiện

Nếu IC thứ hai được xác nhận **đúng là TB6612FNG** và module đưa đủ các chân ra ngoài, có thể giữ 8 chân PWM hiện tại: đặt `PWMA` và `PWMB` của TB6612FNG lên mức HIGH 3,3 V; đưa các cặp `IN1/IN2` tương ứng từ STM32 vào AIN1/AIN2 và BIN1/BIN2; đưa `STBY` vào net MOTOR_ENABLE cùng với `nSLEEP` của DRV8833. Cả hai chân enable đều tác động mức HIGH. Cần kiểm tra module có pull-up/pull-down hoặc mạch khác trên các chân này. Phương án này dựa trên bảng trạng thái trong [datasheet TB6612FNG](https://toshiba-semicon-storage.com/info/TB6612FNG_datasheet_en_20141001.pdf?did=10660&prodName=TB6612FNG#page=4), chưa xác nhận cho linh kiện ghi "TB6615N".

Phân bổ tạm để giữ quy ước source: DRV8833 điều khiển FL/RL (bên trái), driver thứ hai điều khiển FR/RR (bên phải). Mỗi cầu H chỉ nối **một** motor; không gộp hai motor vào một kênh. Chỉ giữ phân bổ này sau khi xác nhận dòng khởi động/kẹt trục của từng motor nằm trong khả năng driver và buck 6 V.

## Nguồn và dừng vật lý

```
Nguồn 9 V -> cầu chì -> công tắc nguồn -> buck 5 V -> Pi 4, STM32 (qua đầu vào nguồn phù hợp của bo)
                                      \-> buck 6 V -> E-stop/cắt nguồn motor -> VM hai driver
GND nguồn, buck, Pi, STM32, driver, encoder, ToF nối chung.
```

- Pi 4 cần nguồn 5 V có khả năng cấp **3 A** theo [tài liệu Raspberry Pi](https://www.raspberrypi.com/documentation/computers/getting-started.html). Chưa có mã/rating buck 5 V, vì vậy chưa thể xác nhận đủ dòng cho Pi cộng STM32/ToF.
- Buck 6 V cấp **VM** cho hai driver chỉ khi motor định mức 6 V và tổng dòng tải/đỉnh phù hợp. Không nối 9 V trực tiếp vào motor trước khi kiểm tra định mức.
- E-stop vật lý cần ngắt đường công suất VM của cả hai driver hoặc mạch enable độc lập để motor không tạo mô-men kể cả khi STM32 treo. PD5 chỉ là đường dừng bằng firmware, cần pull-down giữ driver tắt khi STM32 reset.
- Với TB6612FNG, `VCC` là nguồn logic 2,7–5,5 V; phương án dùng 3,3 V. `VM` là nguồn motor. Với DRV8833, `VM` cũng là nguồn motor; kiểm tra đúng tên chân trên module cụ thể.
- I2C1 cấu hình open-drain không có pull-up nội; điện trở pull-up phải kéo về mức 3,3 V, sau khi xác nhận module ToF không kéo bus lên 5 V. Hai ToF cùng địa chỉ cần hai chân XSHUT riêng hoặc giải pháp đổi địa chỉ khác; firmware hiện chưa triển khai việc này.
- Không cấp cùng lúc nhiều nguồn vào bo STM32/Pi qua các đường khác nhau khi chưa xác minh sơ đồ nguồn của bo và khả năng backfeed USB.

## Việc cần có để chốt schematic/PCB

1. File hoặc link dự án EasyEDA để xác định chân/footprint U1/U2/H1–H6 và hướng cắm thực tế.
2. Ảnh/mã đúng của driver "TB6615N", pinout module DRV8833, hai module buck, bo STM32F407, hai ToF và encoder.
3. Kiểu nguồn 9 V, khả năng cấp dòng; điện áp định mức, dòng chạy và dòng stall của bốn motor; dòng định mức/đỉnh của hai buck.
4. Sơ đồ cấp nguồn của bo STM32 và Pi; xác nhận vị trí cầu chì, E-stop và đầu cấp nguồn.
5. Sau khi chốt các điểm trên: cập nhật `pin_mapping.csv`/BOM, vẽ schematic, chạy ERC, kiểm tra netlist theo bảng này, đặt footprint và chạy DRC; thử nguồn không tải, rồi test motor khi bánh được nhấc khỏi mặt đất.

