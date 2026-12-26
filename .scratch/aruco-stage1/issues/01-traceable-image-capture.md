# 01: Thu ảnh ArUco có thể truy vết

**What to build:** Người vận hành mở công cụ PC riêng, xem camera Pi, chọn loại ảnh và chụp một frame nguồn sau ba giây. Pi lưu ảnh PNG cùng metadata, trả định danh; công cụ đọc lại đúng file đã lưu để hiển thị. Luồng preview và Quan sát marker ArUco của giai đoạn 0 tiếp tục hoạt động.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [x] PiService tiếp tục mở một camera. Mỗi lần đọc thành công công bố frame BGR với frame ID và thời điểm ghi ngay sau lần đọc; JPEG preview chạy theo nhịp riêng. Chế độ camera native là mặc định, không ép kích thước hoặc FPS từ số đo thử trước.
- [x] API chụp ảnh có Bearer token chỉ nhận yêu cầu gồm định danh phiên, định danh ảnh, mode và phiên/chế độ camera mong đợi. Pi từ chối yêu cầu khi không có frame tươi, phiên hoặc kích thước không khớp; không tạo ảnh trong các trường hợp đó.
- [x] Pi lưu PNG nguồn chưa vẽ hoặc khử méo cùng JSON trùng định danh trong gốc dữ liệu ngoài repository. Metadata cho biết mode, phiên camera, frame ID, thời điểm nguồn, kích thước ảnh và cấu hình phiên. Chỉ cặp PNG/JSON hoàn chỉnh được xem là mẫu hợp lệ.
- [x] Gửi lại cùng định danh và cùng nội dung trả đúng bản ghi đã lưu; dùng cùng định danh với nội dung khác bị từ chối. Lỗi lưu trữ được báo riêng và không dừng preview hoặc nhận diện marker.
- [x] Công cụ PC có entry point riêng khỏi dashboard chính, dùng lại kết nối và preview hiện có; hiển thị PI LINK, CAMERA LINK, khung ảnh trực tiếp và khung ảnh đã lưu. Ứng dụng không tính pose, không sửa mission hoặc dashboard chính ngoài phần tách mã hiển thị dùng chung cần thiết.
- [x] Người vận hành chọn được `calibration`, `validation` hoặc `pose_test`, có thể đổi mode trong một phiên; bấm Chụp bắt đầu đếm ngược ba giây cho đúng một ảnh và có thể hủy. Mất một trong hai link khi đang đếm ngược tự hủy lượt chụp.
- [x] PC lấy lại PNG theo ID từ Pi trước khi thay khung ảnh đã lưu. Khi chụp hoặc đọc lại thất bại, ảnh cũ vẫn hiện với nhãn lịch sử; không có nút Reset. PC tạo phiên mới khi mở ứng dụng hoặc khi phiên PiService hay chế độ/kích thước camera đổi.
- [x] Bài thử từ camera giả qua HTTP thật xác nhận PNG/JSON, đọc lại, xác thực, frame cũ, phiên đổi, ID lặp và lỗi lưu; bài thử Qt offscreen với HTTP giả xác nhận hai khung, ba mode, đếm ngược, link và lỗi. Bài thử giai đoạn 0 xác nhận JPEG và ID/góc ảnh trên dashboard không thoái lui.

## Comments

- 2026-12-25: Đã kiểm chứng trên Pi/camera thật: ảnh `calibration` lưu đủ cặp PNG/JSON, hủy đếm ngược không tạo ảnh, preview và ID ArUco giai đoạn 0 vẫn chạy.