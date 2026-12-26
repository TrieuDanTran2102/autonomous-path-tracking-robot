# 02: Trạng thái ArUco, dữ liệu hết hạn và phục hồi

**What to build:** Người vận hành nhìn thấy đúng trạng thái khi Pi chưa quét, camera ngừng cho frame, bộ quét lỗi, HTTP lỗi hoặc Pi khởi động lại. Dashboard xóa ID cũ ngay khi không còn chứng cứ tươi, nhưng preview JPEG vẫn hoạt động nếu riêng luồng ArUco lỗi. Pi tiếp tục quét frame mới để tự phục hồi mà không cần PC kích hoạt.

**Blocked by:** 01 — Hiển thị ID ArUco từ Pi trên dải gọn dashboard.

**Status:** ready-for-agent

- [x] Endpoint phân biệt `WAITING_FOR_SCAN`, `NO_FRESH_FRAME`, `SCAN_ERROR`, `NO_MARKER` và `DETECTED`; các trạng thái ngoài `DETECTED` có danh sách quan sát rỗng. `NO_MARKER` chỉ xuất hiện sau frame thật đã quét rỗng.
- [x] Frame/kết quả quá giới hạn tạm 1.500 ms không được trả ID như đang thấy. Lỗi quét mới nhất ưu tiên kết quả cũ dù còn trong ngưỡng, nhưng không dừng camera, preview hoặc PiService; frame tiếp theo có thể phục hồi.
- [x] Mã phiên thay khi PiService khởi động lại, giữ nguyên khi camera mở lại trong cùng tiến trình; frame ID tiếp tục tăng trong phiên. PC không giữ ID cũ sau khởi động lại.
- [x] PC tính cả thời gian GET vào tuổi kết quả, không so đồng hồ tường PC với Pi. Kết quả endpoint lỗi/404, xác thực sai hoặc kết nối lỗi đều xóa ID và báo lỗi ArUco riêng, trong khi preview còn hoạt động thì vẫn hiển thị.
- [x] Hai marker vật lý trùng ID được giữ thành hai quan sát; dashboard hiển thị hai mục. Khi đóng `PI CAMERA`, PC dừng polling ArUco và xóa ID.
- [x] Kiểm tra tự động qua frame giả → HTTP thật và phản hồi HTTP giả → dashboard Qt cho dữ liệu cũ, lỗi quét, lỗi endpoint, mất/khôi phục camera, restart, marker trùng ID và demo không bị ảnh hưởng.
- [x] Có checklist thử trên Pi+PC thật: ID `07`, `17`, cả hai, bỏ marker, ngắt camera, khởi động lại Pi; ghi nhịp quét/độ trễ đo được mà không tự đặt ngưỡng đạt.

## Comments

- 2026-12-17: Mã và các test giả lập nằm trong `85e3520` và `0364f44`. Checklist trên bàn thử đã viết, nhưng kết quả Pi+PC thật và số đo nhịp quét/tuổi dữ liệu chưa có. Để tiêu chí cuối chưa đánh dấu cho đến khi người vận hành chạy thử.
