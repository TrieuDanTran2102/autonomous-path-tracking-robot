# Bố trí module trên xe

## Nguyên tắc

- STM32 và Raspberry Pi 4 đặt chắc chắn, dễ cắm debug; Pi cần thoáng nhiệt, tránh gần dây motor và nguồn nhiễu.
- Motor driver đặt gần động cơ để dây dòng lớn ngắn.
- Buck converter và cầu chì đặt gần đầu vào pin.
- ToF trái/giữa/phải đặt ở đầu xe, không bị bánh hoặc khung che vùng nhìn.
- ArUco marker đặt nằm ngang trên đỉnh xe, tâm marker có offset được đo so với tâm điều khiển của xe.
- Camera USB đặt trên cao nhìn toàn sân, dây USB về Pi 4 phải cố định và không kéo căng khi xe chạy; kiểm tra lại vị trí Pi theo chiều dài dây/cấp nguồn thực tế.
- Nút E-stop ở vị trí dễ bấm, không bị che bởi pin hoặc dây.
- MPU6050 (GY-521) nằm phẳng, mặt linh kiện hướng lên, **trục module trùng trục xe**: +X chỉ về phía trước, +Y chỉ sang trái, +Z hướng lên. Gz dương khi xe quay trái, và nếu sau này dùng `ax/ay` thì `a_tiến = ax`, `a_trái = ay` (không đảo dấu). Theo ảnh module, +X đi từ hàng chân pin về phía tụ màu vàng, nên tụ vàng ở phía đầu xe và hàng chân pin ở phía đuôi xe; hướng này suy ra từ ảnh, hãy đối chiếu với mũi tên X/Y in trên mạch trước khi dùng `ax/ay`.

## Dữ liệu cần ghi

- Ảnh bố trí nhìn từ trên và cạnh bên trong `hardware/photos/`.
- Khoảng cách/offset marker so với tâm xe.
- Góc lắp và chiều cao ba ToF.
- Vị trí pin, tâm khối lượng gần đúng và cách cố định dây.
- Vị trí MPU6050 so với tâm xe và chiều lắp (ảnh nhìn từ trên xuống, thấy rõ hàng chân pin, tụ vàng và mũi tên X/Y in trên mạch).
