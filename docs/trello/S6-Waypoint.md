# S6: Công cụ waypoint và thuật toán bám quỹ đạo

> Export từ Trello vào 12/12/2026 00:46:13

---

## Tổng quan

- Số lượng Card: 4

---

## Công cụ vẽ và lưu waypoint — P1

- **Trello:** https://trello.com/c/Ux3TKNsf/36-c%C3%B4ng-c%E1%BB%A5-v%E1%BA%BD-v%C3%A0-l%C6%B0u-waypoint-p1
- **Cập nhật lần cuối:** 2026-12-11T16:39:50.633Z

### Mô tả

**Output kỳ vọng:** Người dùng tạo được quỹ đạo hợp lệ và lưu dưới dạng CSV.

### Checklist

#### Việc cần làm

**Tiến độ: 0/12**

- [ ] Hiển thị ảnh sân hoặc mặt phẳng tọa độ.
- [ ] Cho phép người dùng chọn điểm bằng chuột.
- [ ] Hiển thị thứ tự waypoint.
- [ ] Cho phép xóa hoặc di chuyển waypoint.
- [ ] Cho phép lưu file CSV.
- [ ] Cho phép mở lại file CSV.
- [ ] Quy định cột id, x, y và tốc độ nếu cần.
- [ ] Kiểm tra waypoint nằm trong sân.
- [ ] Loại waypoint trùng nhau.
- [ ] Bổ sung nội suy để khoảng cách các điểm đều hơn.
- [ ] Hiển thị chiều di chuyển của quỹ đạo.
- [ ] ửi danh sách waypoint xuống xe trước lệnh Start.

### Bình luận

_Chưa có bình luận._
### Tệp đính kèm

_Không có tệp đính kèm._

---

## Quản lý waypoint trên STM32 — P0

- **Trello:** https://trello.com/c/bS56eO7M/37-qu%E1%BA%A3n-l%C3%BD-waypoint-tr%C3%AAn-stm32-p0
- **Cập nhật lần cuối:** 2026-12-08T16:52:58.701Z

### Mô tả

**Output kỳ vọng:** STM32 nhận, kiểm tra và lưu đúng toàn bộ quỹ đạo.

### Checklist

#### Việc cần làm

**Tiến độ: 0/9**

- [ ] Quy định số waypoint tối đa.
- [ ] Cấp phát vùng nhớ tĩnh cho waypoint.
- [ ] Nhận số lượng waypoint.
- [ ] Kiểm tra giới hạn tọa độ.
- [ ] Kiểm tra thứ tự và CRC.
- [ ] Từ chối quỹ đạo vượt dung lượng.
- [ ] Trả ACK khi nhận đủ.
- [ ] Không cho Start nếu quỹ đạo chưa hợp lệ.
- [ ] Cho phép Reset để xóa quỹ đạo cũ.

### Bình luận

_Chưa có bình luận._
### Tệp đính kèm

_Không có tệp đính kèm._

---

## Pure Pursuit — P0

- **Trello:** https://trello.com/c/geX1c00v/38-pure-pursuit-p0
- **Cập nhật lần cuối:** 2026-12-08T16:53:05.698Z

### Mô tả

**Output kỳ vọng:** STM32 tạo tốc độ trái và phải để xe bám quỹ đạo.

### Checklist

#### Việc cần làm

**Tiến độ: 0/14**

- [ ] Tìm điểm gần nhất trên quỹ đạo.
- [ ] Chọn điểm lookahead phía trước.
- [ ] Chuyển điểm lookahead sang hệ tọa độ xe.
- [ ] Tính độ lệch hướng.
- [ ] Tính độ cong yêu cầu.
- [ ] Chuyển độ cong thành tốc độ trái và phải.
- [ ] Giới hạn tốc độ tuyến tính.
- [ ] Giới hạn tốc độ góc.
- [ ] Giảm tốc tại đoạn cong gấp.
- [ ] Không cho thuật toán chọn waypoint phía sau.
- [ ] Xử lý khi xe lệch xa khỏi quỹ đạo.
- [ ] Phát hiện xe đến waypoint cuối.
- [ ] Dừng khi vào vùng đích.
- [ ] Gửi waypoint hiện tại và sai lệch về PC.

### Bình luận

_Chưa có bình luận._
### Tệp đính kèm

_Không có tệp đính kèm._

---

## Điều chỉnh tham số bám quỹ đạo — P0

- **Trello:** https://trello.com/c/GNOEGZRz/39-%C4%91i%E1%BB%81u-ch%E1%BB%89nh-tham-s%E1%BB%91-b%C3%A1m-qu%E1%BB%B9-%C4%91%E1%BA%A1o-p0
- **Cập nhật lần cuối:** 2026-12-08T16:53:13.849Z

### Mô tả

**Output kỳ vọng:** Xe bám được đường thẳng và đường cong với sai lệch trong giới hạn.

### Checklist

#### Việc cần làm

**Tiến độ: 0/11**

- [ ] Chạy đường thẳng ở tốc độ thấp.
- [ ] Điều chỉnh lookahead cho đường thẳng.
- [ ] Chạy đường cong bán kính lớn.
- [ ] Chạy đường cong gấp hơn.
- [ ] Thử nhiều mức tốc độ.
- [ ] Tìm quan hệ giữa tốc độ và lookahead.
- [ ] Kiểm tra dao động quanh quỹ đạo.
- [ ] Tính sai lệch ngang trung bình.
- [ ] Tính sai lệch ngang cực đại.
- [ ] Kiểm tra sai số vị trí cuối.
- [ ] Lưu bộ tham số ổn định.

### Bình luận

_Chưa có bình luận._
### Tệp đính kèm

_Không có tệp đính kèm._

