# 03: Đo pose camera từ Mốc ArUco

**What to build:** Người thử nghiệm nạp danh mục Mốc ArUco đã đo, phát lại ảnh `pose_test` hoặc dùng camera Pi trực tiếp để nhận pose **camera** trong Bản đồ điều hướng thử nghiệm. Kết quả không hợp lệ được ghi rõ lý do và không giả làm Pose xe.

**Blocked by:** 01 — Thu ảnh ArUco có thể truy vết; 02 — Hiệu chuẩn nội tại camera bằng chessboard A4.

**Status:** ready-for-agent

- [ ] Danh mục marker dùng cấu trúc JSON có phiên bản schema/map, từ điển `DICT_4X4_50`, ID nguyên duy nhất trong 0–49, cạnh vật lý dương, tâm và hướng đã khảo sát. ID trùng, ngoài từ điển hoặc giá trị hình học sai bị từ chối; PNG marker in không được coi là số đo kích thước hay pose.
- [ ] Cùng bộ kiểm tra danh mục dùng được cho file cục bộ bây giờ và payload PC về sau. Hệ tọa độ map, đơn vị mét/radian và hướng marker theo spec được ghi rõ trong dữ liệu và tài liệu vận hành.
- [ ] Phát lại ảnh `pose_test` chạy bộ nhận diện đang có rồi PnP một marker với nội tại và danh mục phù hợp; đầu ra là pose camera, marker đã dùng, frame/thời điểm, phiên bản dữ liệu, sai số chiếu lại và thời gian xử lý.
- [ ] Khi không thấy marker, gặp ID lạ, thiếu/sai nội tại hoặc danh mục, frame hết hạn, nghiệm PnP mơ hồ hay hình học không hợp lệ, kết quả có `pose = null` và lý do cụ thể. Pose trước đó chỉ được giữ làm lịch sử.
- [ ] Cùng phép tính được dùng trên frame trực tiếp của Pi, xử lý frame mới nhất và có thể bỏ frame cũ nếu chậm. Quan sát ID/bốn góc của giai đoạn 0 tiếp tục được công bố độc lập trước PnP; không thêm endpoint pose cho dashboard PC.
- [ ] Kết quả offline và trực tiếp được ghi với cùng dạng bản ghi để phát lại. Ảnh chưa có số đo giá đỡ độc lập có thể xem pose nhưng không được tính sai số; ảnh đủ số đo mới tham gia so sánh.
- [ ] Bài thử phát lại kiểm tra marker hợp lệ, marker lạ, mất/che marker, nội tại sai và nghiệm không hợp lệ; bài thử camera giả xác nhận quan sát giai đoạn 0 vẫn có dù PnP lỗi. Trên Pi thật, đo thời gian, tuổi dữ liệu và frame bị bỏ trước khi chọn ngưỡng hiệu năng.

## Comments

- 2026-12-24: Đã viết pipeline pose camera offline/trực tiếp và test không dùng phần cứng trong các commit `33a336c`, `efe1a6d`, `16c0f12`. Toàn bộ 75 test Pi Workspace qua trong WSL. Vẫn cần nội tại, danh mục mốc đo thật và kiểm chứng trên Pi/camera thật trước khi nghiệm thu và chuyển ticket 04. Xem `RaspberryPi/Workspace/docs/ARUCO_CAMERA_POSE.md` để chạy thử.

