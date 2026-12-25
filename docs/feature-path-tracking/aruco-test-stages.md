# Các giai đoạn kiểm tra ArUco

> Trạng thái: kế hoạch thử đang hoàn thiện. Các ngưỡng Hz, độ trễ, sai số và nhiễu sẽ được chốt sau phép đo trên phần cứng thật. “P1” trong trao đổi là Raspberry Pi 4 của dự án.

## Giai đoạn 0 — nhận dạng marker

- Camera nối với Raspberry Pi 4 và đặt ngoài xe. Chụp marker trực diện để kiểm tra camera, bộ phát hiện, từ điển ArUco và ID của từng marker.
- Ghi frame/timestamp, ID, bốn góc ảnh, lý do không nhận dạng và điều kiện sáng/khoảng cách.
- Đầu ra cần xem được: danh sách ID nhận dạng đúng và log các frame không nhận dạng. Chưa dùng kết quả để suy ra pose xe.
- Cổng hoàn thành là nhận dạng đúng các ID dự kiến và có ảnh/log để kiểm tra lại. Chưa đặt ngưỡng Hz hoặc tỷ lệ nhận dạng trước khi đo camera thật.

## Giai đoạn 1 — camera gắn trên xe, motor không chạy

- Gắn camera ở đầu xe, hướng chéo xuống sân; marker cố định trên sàn và có pose đã đo trong map. Kiểm tra nhận dạng ở góc nhìn thật thay vì góc trực diện của giai đoạn 0.
- Hiệu chuẩn camera và vị trí camera so với tâm xe. Đặt xe tại các vị trí/hướng đo độc lập; có thể đẩy xe bằng tay để kiểm tra các frame khi di chuyển. Tính pose ArUco trên Pi, chưa dùng EKF.
- Ghi pose, ID đã dùng, sai số chiếu lại, thời điểm chụp, trạng thái không thấy marker/marker không biết/pose không rõ nghiệm, cùng phiên bản map và hiệu chuẩn.
- Đầu ra cần xem được: sai số vị trí/hướng ở các điểm đo, tỷ lệ frame có phép đo hợp lệ và thời gian mất marker. Ngưỡng đạt sẽ quyết định từ dữ liệu đo.
- Dùng một cấu trúc danh mục marker cho cả file nạp cục bộ trên Pi khi thử và dữ liệu PC sẽ gửi trước mission. Bản thử phải lưu được phiên bản map và hiệu chuẩn đi cùng từng phép đo.
- Cổng hoàn thành là có pose tại các điểm đo độc lập, trạng thái lỗi được báo đúng và log đủ để phân tích. Cổng này xác nhận pipeline hoạt động; hiệu năng sẽ được đánh giá riêng sau khi có số đo thật.

## Giai đoạn 2 — xe chạy thật

- Xe chạy bằng **lệnh điều khiển tay ở tốc độ thấp**. ArUco chỉ đo và ghi log pose, chưa đóng vòng điều khiển xe. Đường điều khiển motor phải được kiểm chứng riêng trước khi chạy.
- Chỉ vào giai đoạn này khi giai đoạn 1 đã cho pose hợp lệ tại các vị trí/hướng đo độc lập và đường điều khiển tay đã sẵn sàng. Người vận hành cho biết đã kiểm tra xe dừng thực tế bằng STOP; kế hoạch ArUco không lặp lại phép thử này.
- Hiện không có camera thứ hai làm nguồn tham chiếu. Dừng xe tại nhiều mốc sân đã khảo sát, dùng phép đo vật lý độc lập để xác định vị trí tâm xe và hướng đầu xe, rồi so với pose ArUco cùng thời điểm. Kết luận sai số tọa độ/hướng chỉ áp dụng tại các điểm dừng này.
- Tách độ dao động pose khi xe đứng yên khỏi các chỉ số lúc xe đang lăn: tỷ lệ mất marker, nghiệm bị loại, sai số chiếu lại và độ trễ. Sự thay đổi pose khi xe đang lăn còn chứa chuyển động thật, không được tính toàn bộ là nhiễu.
- Khi mất marker trong lúc điều khiển tay, ArUco ghi trạng thái không có phép đo mới. Người vận hành dùng đường STOP hiện có khi cần; ArUco ở giai đoạn này không phát lệnh motor.
- Ghi timestamp của ảnh, pose ArUco, lệnh chuyển động và kết quả đo tại mốc.
- Đây là kế hoạch thử cho người vận hành thực hiện trên xe về sau. Trong phiên ArUco, chuẩn bị khả năng ghi log và hướng dẫn đo; chưa coi giai đoạn 2 đã hoàn thành khi chưa có dữ liệu chạy thật.

## Quy tắc chung đã thống nhất

- Camera ở đầu xe nhìn chéo xuống vùng sàn phía trước; marker tránh vệt bánh xe và được bố trí sau khi đo vùng nhìn thật.
- Một marker chỉ được dùng để tính pose nếu ID thuộc danh mục gắn với phiên bản map. Frame có nghiệm PnP không phân biệt được bằng các phép kiểm tra sẽ bị loại, kèm lý do.
- Không có marker thì không phát lại pose cũ như phép đo mới. Trước mission, nếu chưa có pose hợp lệ từ một marker đã biết, hệ thống giữ trạng thái chuẩn bị và báo nguyên nhân.
- Thử PnP một marker trước, sau đó so sánh PnP nhiều marker trên cùng bộ ảnh; chọn thuật toán cuối từ sai số, tỷ lệ pose hợp lệ và độ trễ đã đo.
- Lưu các ảnh hoặc đoạn video ngắn đại diện, đặc biệt frame nhận sai/mất marker, cùng timestamp, ID/góc ảnh, kết quả pose, cấu hình camera và phiên bản map/hiệu chuẩn. Giữ dữ liệu gốc để phát lại hai phương án PnP trên đúng cùng đầu vào, thay vì chỉ giữ chỉ số tổng hợp.
