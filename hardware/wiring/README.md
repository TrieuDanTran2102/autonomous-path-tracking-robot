# Wiring

- `pin_mapping.csv` là nguồn chính thức cho mọi chân tín hiệu.
- Tách đường công suất motor khỏi dây camera/encoder/I2C khi có thể.
- Tất cả logic dùng chung GND; kiểm tra tương thích mức 3.3 V.
- Dùng tụ decoupling gần driver và buck converter.
- Nút E-stop phải đưa xe về trạng thái không tạo mô-men dù phần mềm treo.
- Ba ToF cùng loại cần chân XSHUT riêng hoặc mạch multiplexer để gán địa chỉ I2C.
