# 02: Hiệu chuẩn nội tại camera bằng chessboard A4

**What to build:** Người hiệu chuẩn dùng bộ ảnh đã chụp để tạo nội tại camera trên Pi và biết kết quả có phù hợp với ảnh kiểm tra độc lập hay không. Ảnh gốc, ảnh bị loại và nguồn gốc của bản hiệu chuẩn đều có thể truy vết.

**Blocked by:** 01 — Thu ảnh ArUco có thể truy vết.

**Status:** ready-for-agent

- [ ] Quy trình dùng một bản chessboard đen trắng in trên A4. Cấu hình bảng ghi số góc trong và cạnh ô đo trên bản in thật; nếu thiếu hoặc không hợp lệ, lệnh không suy kích thước từ tên file hay ảnh mẫu.
- [ ] Lệnh offline trên Pi chỉ dùng ảnh thuộc mode `calibration` để tìm góc và tính ma trận camera, hệ số méo; ảnh `validation` chỉ dùng để đánh giá sau khi fit.
- [ ] Kết quả nội tại có phiên bản, kích thước/chế độ ảnh áp dụng, thông số bảng và nguồn phiên/ảnh. Nạp nội tại với chế độ ảnh không khớp phải bị từ chối có lý do.
- [ ] Báo cáo liệt kê ảnh đã dùng, ảnh không nhận được góc hoặc bị loại và kết quả trên tập validation. Ảnh gốc không bị xóa hoặc ghi đè; ảnh loại được đánh dấu để lần chạy sau bỏ qua.
- [ ] Lệnh không tạo hàng loạt ảnh khử méo. Công cụ chụp PC không nhập cấu hình bảng và không thực hiện tìm góc chessboard.
- [ ] Bài thử phát lại bộ ảnh có ảnh hợp lệ, ảnh không thấy góc và ảnh bị loại; xác nhận validation không tham gia fit, file nội tại tải lại được và báo cáo phản ánh đúng ảnh nguồn. Kiểm tra thêm với Pi và camera thật trước khi chốt bất kỳ ngưỡng sai số nào.

