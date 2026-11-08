# Hardware

Phạm vi phần cứng của dự án là chọn thiết bị, bố trí module, đi dây, phân phối nguồn và kiểm thử; không thiết kế khung, bánh hoặc động cơ.

Trình tự:

1. Chốt điện áp/dòng stall của động cơ và chọn driver đủ dòng.
2. Hoàn tất BOM và power budget.
3. Chốt pin mapping STM32–driver–encoder–ToF–Raspberry Pi 4 và USB camera vào Pi.
4. Vẽ sơ đồ dây nguồn/tín hiệu và xác định mass chung.
5. Bố trí module, camera marker, cảm biến và nút dừng khẩn cấp.
6. Kiểm tra ngắn mạch, cực tính và điện áp từng rail trước khi gắn tải.

Mọi thay đổi dây phải được cập nhật trong `wiring/pin_mapping.csv` trước khi cấp nguồn lại.

Phương án Pi 4 thay ESP32 là kiến trúc đích; bảng BOM/nguồn/dây hiện vẫn có nhiều giá trị chưa đo. Kiểm thử mức UART 3,3 V, mass chung và nguồn Pi/camera trước khi nối với STM32. Sơ đồ nối GPIO14/15 và PB11/PB10 ở `documents/architecture/raspberry_pi_migration.md`.
