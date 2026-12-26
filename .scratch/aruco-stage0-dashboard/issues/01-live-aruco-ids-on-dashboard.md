# 01: Hiển thị ID ArUco từ Pi trên dải gọn dashboard

**What to build:** Khi camera Pi chạy, Pi tự nhận diện marker trên các frame mới và PC mở `PI CAMERA` có thể xem các ID đang thấy trong **mẫu A — Dải gọn** ngay dưới preview. Đường dữ liệu đầu tiên chạy từ camera Pi qua HTTP GET có token đến dashboard; người vận hành thấy `07`, `17`, cả hai hoặc `NO_MARKER`. Kết quả chỉ là **Quan sát marker ArUco**, chưa phải **Pose xe**.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [x] PiService mở camera ở chế độ native khi không có cấu hình độ phân giải/FPS; ghi đè chủ động vẫn được áp dụng và kiểm tra hợp lệ. Nhận diện hoạt động dù không nối STM32 hoặc không có PC đang GET.
- [x] Pi dùng chung camera feed cho preview và nhận diện; quét frame mới đã công bố, mỗi `frame_id` tối đa một lần, không mở camera thứ hai và không tích hàng đợi frame.
- [x] GET ArUco có Bearer token chỉ đọc kết quả quét đã hoàn tất, không kích hoạt OpenCV; trả JSON `DETECTED` với mọi quan sát `DICT_4X4_50` hoặc `NO_MARKER` sau frame mới đã quét rỗng. Quan sát có ID nguyên và bốn góc pixel; metadata có từ điển, kích thước ảnh, frame, phiên PiService, thời điểm nguồn và tuổi dữ liệu.
- [x] PC chỉ lấy kết quả khi `PI CAMERA` mở, hiển thị trạng thái và lời giải thích bên trái, các ID hai chữ số bên phải trên dải A dưới preview. Mỗi kết quả mới thay toàn bộ ID; không vẽ góc/ID lên preview và không yêu cầu JSON trùng frame JPEG.
- [x] `PI CAMERA` không chạy hoặc hiển thị pose từ bộ tính camera trên cao của PC; demo vẫn chạy pipeline pose cũ. Không sửa calibration, nhấp waypoint, CSV hoặc mission.
- [x] Kiểm tra qua frame giả → HTTP thật trên Pi và phản hồi HTTP giả → dashboard Qt trên PC; xác nhận ID `07`, `17`, cả hai, `NO_MARKER` và Bearer token.

## Comments

- 2026-12-17: Đã triển khai trong commit `85e3520`, bổ sung kiểm tra trong `0364f44`. Test giả lập tại hai seam được xác nhận; phép thử phần cứng thật nằm ở ticket 02.
