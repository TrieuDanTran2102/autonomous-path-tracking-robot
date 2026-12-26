# Những việc để sau: gyro MPU6050 (gz)

Tài liệu này giữ các mục đã được thống nhất là **chưa làm trong đợt gz hiện tại**. Phạm vi hiện tại: MPU6050 nối STM32 (I2C1, PB8/PB9), đọc gz ở 50 Hz, in lên USART1, rồi gửi lên Pi qua UART3 làm nguồn cho EKF. Khi mở lại một mục, đối chiếu với mã và với [rear-wheel-speed-telemetry-decision.md](../feature-path-tracking/rear-wheel-speed-telemetry-decision.md), vì hai luồng telemetry dùng chung hạ tầng frame UART.

| Mục | Quyết định hiện tại | Mở lại khi |
| --- | --- | --- |
| Hiển thị gz trên dashboard PC | Chưa làm. Kiểm chứng bằng log USART1, route `GET /v1/telemetry/imu` trên Pi và log Pi. Dashboard PC chưa có ô hiển thị gz. | Cần xem gz trực quan, hoặc route Pi đã ổn định và muốn đưa dữ liệu lên dashboard. |
| Báo trạng thái "đang hiệu chuẩn, đợi 2 giây" trên dashboard PC | Chưa làm. Sau khởi động, gz chỉ có sau khi hiệu chuẩn bias xong (xe đứng yên, motor tắt, khoảng 2 giây). Trong lúc đó Pi nhận trạng thái IMU = 1 và không có mẫu gz. Dashboard chưa hiển thị trạng thái này nên người vận hành chưa thấy lý do thiếu dữ liệu. Trước mắt xem trạng thái ở log USART1 và route Pi. | Làm cùng hiển thị gz trên dashboard PC, hoặc khi người vận hành hay bật motor sớm và cần biết vì sao chưa có gz. |
| Timestamp của STM32 trên dây | Frame chỉ có 16 bit dữ liệu nên không mang thời gian. Pi gán thời gian lúc nhận và dùng `seq` để phát hiện mất mẫu. Sai số do Pi nhận trễ (vài ms so với chu kỳ 20 ms) được chấp nhận ở giai đoạn đầu. | Thiết kế EKF, khi cần đồng bộ thời gian giữa gyro, encoder và pose ArUco. |
| Phát gz liên tục khi chưa hiệu chuẩn, và hiệu chuẩn theo encoder | Đã chọn hướng A: chỉ phát gz sau khi hiệu chuẩn xong, và hiệu chuẩn cần motor tắt. Không phát gz thô, không dùng điều kiện "encoder bằng 0". | Cần dữ liệu ngay cả khi bật motor sớm, hoặc cần tự cập nhật bias mỗi khi xe dừng (EKF). |
| Hiệu chuẩn lại bias gyro từ Pi | Chỉ hiệu chuẩn tự động lúc khởi động (khoảng 2 giây, motor tắt, xe đứng yên). Chưa có lệnh hiệu chuẩn lại từ Pi. | Đo thấy bias trôi đáng kể trong một lần chạy dài. |
| Thêm trục gia tốc (`ax`, `ay`) | Chỉ gửi gz. Khi thêm, nhớ module đang lắp xoay 180° quanh Z (hàng chân pin về đầu xe): `a_tiến = -ax`, `a_trái = -ay`; đối chiếu mũi tên X/Y in trên mạch trước. | EKF cần gia tốc để ước lượng vận tốc hoặc bù trượt bánh. |
| Chân INT và lấy mẫu theo ngắt | Chưa kéo chân INT. Đọc bằng polling trong `app_step()`. | Nhịp lấy mẫu không ổn định, hoặc cần tăng tần số lên cao hơn 50 Hz. |
| Lệnh `rotate` và `route square` | Chỉ đã copy driver `mpu6050.c/.h` từ nhánh `feature/mpu6050-heading`. Hai lệnh quay theo góc vẫn nằm trên nhánh đó. | Cần quay theo góc đo bằng gyro trên nhánh chính. |
| Thiết kế EKF | Chưa thuộc đợt này. EKF chạy trên Pi và đọc trực tiếp bộ đệm mẫu IMU trong tiến trình, không đi qua HTTP. | Có nguồn pose ArUco, odometry bánh và gz đủ để bắt đầu hợp nhất cảm biến. |
