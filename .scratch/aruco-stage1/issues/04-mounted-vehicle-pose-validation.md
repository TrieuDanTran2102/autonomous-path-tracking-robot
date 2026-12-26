# 04: Đo Pose xe sau khi gắn camera

**What to build:** Sau khi camera được gắn cố định ở đầu xe, người thử nghiệm đo phép lắp camera–tâm xe và khảo sát mốc trên sân để Pi đổi pose camera thành **Pose xe**. Kết quả được kiểm chứng tại các điểm dừng đo độc lập và khi đẩy xe bằng tay với motor tắt.

**Blocked by:** 03 — Đo pose camera từ Mốc ArUco.

**Status:** ready-for-agent

- [ ] Phép lắp 3D camera–tâm xe được ghi thành dữ liệu có phiên bản, trục/hướng rõ ràng và số đo từ cách lắp thật. Nó tách khỏi nội tại camera; thay vị trí hoặc góc lắp làm mất hiệu lực bản phép lắp cũ mà không ghi đè nội tại.
- [ ] Pi chỉ công bố Pose xe 2D tại tâm hình chiếu thân xe trên sàn và hướng đầu xe khi pose camera, danh mục map, nội tại và phép lắp phù hợp; nếu thiếu hoặc sai phiên bản thì xuất `pose = null` cùng nguyên nhân.
- [ ] Phép đổi hình học được kiểm chứng bằng dữ liệu có kết quả dự kiến trước khi dùng số đo thật. Kết quả vẫn giữ frame/thời điểm, marker đã dùng, phiên bản map/nội tại/phép lắp và thông tin chất lượng.
- [ ] Sau khi gắn camera, người vận hành đo vùng nhìn, phần thân xe che ảnh, cạnh/vị trí/hướng marker và phép lắp thật; từ ảnh và phép đo đó mới chọn số lượng, kích thước, khoảng cách marker và ngưỡng loại phép đo.
- [ ] Ở nhiều điểm xe đứng yên có pose đo độc lập, báo sai số vị trí/hướng và giữ ảnh/log của cả trường hợp hợp lệ lẫn bị loại. Khi đẩy xe bằng tay với motor tắt, ghi sự liên tục, mất và nhận lại marker; không diễn giải chuyển động thật là nhiễu tọa độ liên tục.
- [ ] Báo cáo kết luận riêng việc pipeline hoạt động và việc đạt sai số/hiệu năng trên Pi thật. Không dùng EKF, điều khiển motor, mission hoặc pose demo PC để chứng minh giai đoạn 1.
- [ ] Tiêu chí phần cứng chỉ có thể hoàn tất khi camera đã gắn và người vận hành cung cấp số đo thực tế; không điền giá trị phép lắp hoặc ngưỡng bằng phỏng đoán.
