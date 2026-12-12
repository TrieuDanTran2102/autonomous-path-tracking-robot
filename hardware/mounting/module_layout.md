# Bố trí module trên xe

## Nguyên tắc

- Dự kiến đặt STM32 và Raspberry Pi 4 ở vị trí dễ cắm debug nhưng tránh gần dây motor; xác nhận nguồn và tản nhiệt cho Pi trước khi cố định.
- Motor driver đặt gần động cơ để dây dòng lớn ngắn.
- Buck converter và cầu chì đặt gần đầu vào pin.
- ToF trái/giữa/phải đặt ở đầu xe, không bị bánh hoặc khung che vùng nhìn.
- ArUco marker đặt nằm ngang trên đỉnh xe, tâm marker có offset được đo so với tâm điều khiển của xe.
- Nút E-stop ở vị trí dễ bấm, không bị che bởi pin hoặc dây.

## Dữ liệu cần ghi

- Ảnh bố trí nhìn từ trên và cạnh bên trong `hardware/photos/`.
- Khoảng cách/offset marker so với tâm xe.
- Góc lắp và chiều cao ba ToF.
- Vị trí pin, tâm khối lượng gần đúng và cách cố định dây.
