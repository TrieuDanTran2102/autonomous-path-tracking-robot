# 📋 STM32 DEVELOPMENT TODO LIST

---

# 📌 TO DO (Chưa thực hiện)

- [ ] Kết nối và kiểm thử chức năng điều khiển Motor thông qua UART.
- [ ] Triển khai cơ chế Heartbeat, Timeout và phản hồi đối với các lệnh quan trọng.
- [ ] Triển khai cơ chế chống tràn bộ đệm (Buffer Overflow Protection).
- [ ] Kiểm tra khả năng truyền dữ liệu liên tục trong ít nhất 30 phút.

---

# 🔄 IN PROGRESS (Đang thực hiện)

## **Chức năng: Packet Sequence & Loss Detection**

### Tóm tắt công việc đang thực hiện
- Đã bổ sung trường `seq` và tích hợp vào quy trình đóng gói, truyền và nhận packet.
- Đã triển khai cơ chế phát hiện mất gói dựa trên giá trị sequence.
- Đang tiến hành kiểm thử tính chính xác của cơ chế truyền và nhận dữ liệu.

### Mục tiêu tiếp theo
- [ ] Kiểm tra truyền và nhận dữ liệu bằng Hercules.
- [ ] Kiểm tra truyền và nhận dữ liệu giữa Raspberry Pi và STM32.

### Work Log
- [08/11/2026] Hoàn thành triển khai các nội dung:
  - Bổ sung trường `seq` vào cấu trúc packet.
  - Cập nhật cơ chế quản lý `seq` vào các hàm xử lý packet hiện có.
  - Triển khai cơ chế phát hiện mất gói dữ liệu (Packet Loss Detection).

---

# ✅ DONE (Đã hoàn thành)

- [x] Khảo sát và xác định giao thức truyền thông UART.
- [x] Xác định định dạng và cấu trúc packet.
- [x] Xây dựng Enum cho Command và Status.
- [x] Triển khai cơ chế kiểm tra và đóng gói packet.
- [x] Triển khai cơ chế truyền và nhận packet.
- [x] Hoàn thiện taskUart.
- [x] Hoàn thiện taskStatus.
- [x] Chuyển đổi cơ chế kiểm tra dữ liệu từ Checksum sang CRC.