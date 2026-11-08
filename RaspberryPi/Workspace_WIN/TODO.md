<!--
Workflow khi làm việc:

1. Khi bắt đầu một chức năng: chuyển chức năng từ TO DO sang IN PROGRESS.

2. Trong IN PROGRESS: cập nhật phần tóm tắt công việc và checklist mục tiêu tiếp theo.

3. Khi hoàn thành: chuyển toàn bộ chức năng sang DONE và đánh dấu các task bằng [x].
-->

<!--
Nhấn Ctrl + Shift + V để mở Markdown Preview.
Nhấn Ctrl + K, sau đó V để mở Preview bên cạnh editor.
Nhấn Alt + C để đánh dấu [x] nhanh.
-->


# 📋 RASPBERRY PI DEVELOPMENT TODO LIST

---

# 📌 TO DO (Chưa thực hiện)

## 1. UART
- [ ] Kết nối và kiểm thử điều khiển Motor qua UART
- [ ] Triển khai Heartbeat, timeout và phản hồi cho lệnh quan trọng
- [ ] Triển khai cơ chế chống tràn bộ đệm
- [ ] Kiểm tra truyền liên tục ít nhất 30 phút

## 2. WIFI
- [ ] Khảo sát module WIFI
- [ ] Implement WIFI Connection
- [ ] Kiểm tra kết nối Internet

## 3. CAMERA
- [ ] Khảo sát Camera Module
- [ ] Implement Camera Driver
- [ ] Kiểm tra chức năng chụp ảnh

---

# 🔄 IN PROGRESS (Đang thực hiện)

## 1. UART

**Chức năng:** Porting C to Python (ESP32 → Pi)

### Tóm tắt công việc đang thực hiện
- Đã hoàn thành triển khai các chức năng chính.
- Đã triển khai thêm trường seq vào gói

### Mục tiêu tiếp theo
- [x] Tìm hiểu phương pháp thử nghiệm không cần Raspberry Pi.
- [ ] Kiểm tra truyền và nhận dữ liệu bằng Hercules.
- [ ] Kiểm tra truyền và nhận dữ liệu giữa Raspberry Pi và STM32.

### Work Log
- [08/11/2026] Hoàn thành triển khai các nội dung:
  - Post Command
  - CRC
  - Packet Packing
  - Packet Transmit
  - Packet Receive
  - Log Status
  - Bổ sung trường `seq` vào cấu trúc packet

---

<!-- ## 2. WIFI

**Chức năng:** <name>

### Work Log
- [xx/xx/202x] ...

### Tóm tắt công việc đang thực hiện
- ...

### Mục tiêu tiếp theo
- [ ] ...

--- -->

<!-- ## 3. CAMERA

**Chức năng:** <name>

### Work Log
- [xx/xx/202x] ...

### Tóm tắt công việc đang thực hiện
- ...

### Mục tiêu tiếp theo
- [ ] ...

--- -->

# ✅ DONE (Đã hoàn thành)

## 1. UART
- [x] Khảo sát giao thức UART.
- [x] Xác định baud rate sử dụng.

<!-- ## 2. WIFI
- [ ]  -->

<!-- ## 3. CAMERA
- [ ]   -->

