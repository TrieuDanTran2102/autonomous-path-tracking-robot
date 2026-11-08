# Wiring

- `pin_mapping.csv` là nguồn chính thức cho mọi chân tín hiệu.
- Tách đường công suất motor khỏi dây camera/encoder/I2C khi có thể.
- Tất cả logic dùng chung GND; kiểm tra tương thích mức 3.3 V.
- Dùng tụ decoupling gần driver và buck converter.
- Nút E-stop phải đưa xe về trạng thái không tạo mô-men dù phần mềm treo.
- Ba ToF cùng loại cần chân XSHUT riêng hoặc mạch multiplexer để gán địa chỉ I2C.

Với kiến trúc Pi 4, nối GPIO14 TX (pin vật lý 8) sang STM32 PB11 USART3 RX, và STM32 PB10 USART3 TX sang GPIO15 RX (pin vật lý 10); nối GND chung, chỉ dùng TTL 3,3 V. Các dòng này trong `pin_mapping.csv` mới ở trạng thái `proposed`. Cần bật UART và bỏ serial console khỏi cổng được chọn trên Pi trước khi thử. Xem [Raspberry Pi UART documentation](https://www.raspberrypi.com/documentation/computers/configuration.html#primary-and-secondary-uarts).

Với kiến trúc Pi 4, nối GPIO14 TX (pin vật lý 8) sang STM32 PB11 USART3 RX, và STM32 PB10 USART3 TX sang GPIO15 RX (pin vật lý 10); nối GND chung, chỉ dùng TTL 3,3 V. Các dòng này trong `pin_mapping.csv` mới ở trạng thái `proposed`. Cần bật UART và bỏ serial console khỏi cổng được chọn trên Pi trước khi thử. Xem [Raspberry Pi UART documentation](https://www.raspberrypi.com/documentation/computers/configuration.html#primary-and-secondary-uarts).
