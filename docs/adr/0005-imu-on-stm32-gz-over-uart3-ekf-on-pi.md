# IMU nối STM32, gz qua UART3, EKF chạy trên Pi, chưa gửi timestamp

MPU6050 cần đọc ổn định ở 50 Hz và STM32 đã có sẵn I2C1 cùng vòng `app_step()` 10 ms, nên nhóm nối MPU6050 vào **STM32** (I2C1, PB8 SCL, PB9 SDA, địa chỉ 0x68 với AD0 nối GND), không nối vào Pi. STM32 chỉ đọc **Tốc độ yaw (gz)**, trừ **Bias gyro** đo lúc khởi động, rồi gửi lên Pi qua UART3 cùng giao thức frame 8 byte hiện có. EKF chạy trên Pi, trong cùng tiến trình với Bộ bám đường ([ADR 0003](0003-pi-runs-path-tracker.md)), vì **Pose xe** từ PC ([ADR 0004](0004-overhead-camera-pc-computes-pose.md)) và odometry bánh cũng về Pi. EKF đọc **Mẫu IMU** trực tiếp từ bộ đệm trong tiến trình (`UartProtocol.imu_samples_since()`), không đi qua HTTP. Route `GET /v1/telemetry/imu` chỉ để quan sát và kiểm tra.

Quyết định này **có thể thay đổi**: phần EKF chưa được thiết kế, và các điểm bên dưới chọn đơn giản nhất đủ cho giai đoạn đầu.

## Considered Options

- **MPU6050 nối Pi qua I2C**: bỏ được một đoạn UART, nhưng Linux không đảm bảo chu kỳ 20 ms, và việc đọc gyro sẽ phụ thuộc vào tải của Pi (camera không còn trên Pi, nhưng HTTP, Bộ lập đường và Bộ bám đường vẫn chạy).
- **Gửi thêm timestamp STM32 trên dây**: frame hiện chỉ có 16 bit dữ liệu, nên cần đổi định dạng frame hoặc dùng thêm frame phụ. Hoãn: Pi gán thời gian lúc nhận, `seq` riêng để phát hiện mất mẫu.
- **Phát gz ngay khi chưa hiệu chuẩn, hoặc hiệu chuẩn theo encoder**: có dữ liệu sớm hơn nhưng phải tin điều kiện "xe đứng yên" suy ra từ encoder. Chọn hướng ngược lại: chỉ phát gz sau khi hiệu chuẩn xong, và hiệu chuẩn chỉ khi motor tắt.
- **Một frame mang cả gz lẫn trạng thái**: không đủ chỗ trong 16 bit. Dùng hai mã: `0x42` gz, `0x43` trạng thái.

## Consequences

- **Quy tắc vận hành:** sau mỗi lần cấp nguồn hoặc reset STM32, xe phải **đứng yên và motor tắt khoảng 2 giây** cho tới khi trạng thái IMU thành "sẵn sàng". Quay hoặc đẩy xe trong lúc đó làm hiệu chuẩn bắt đầu lại; bật motor trong lúc đó cũng vậy. Khi đã sẵn sàng thì bật motor không làm mất dữ liệu.
- Trạng thái IMU: 0 vắng mặt, 1 đang hiệu chuẩn, 2 sẵn sàng. MPU6050 vắng mặt chỉ cảnh báo một lần (`SYSTEM_ERROR_IMU_INIT`), xe vẫn chạy; STM32 thử lại mỗi 2 giây. Pi trả 204 cho `/v1/telemetry/imu` khi không có mẫu hợp lệ trong 200 ms.
- Mã `0x42` (gz, `int16` mrad/s, `seq` riêng 1..255, 0 để dành) và `0x43` (trạng thái, gửi khi đổi và mỗi 1 giây) cùng không gian `0x4_` với telemetry bánh `0x40/0x41`. STM32 giữ chỗ cho **một** mẫu gz và **một** trạng thái chưa gửi; mẫu mới thay mẫu cũ chưa gửi, nên đường ACK và telemetry bánh không bị chặn.
- Pi gán thời gian lúc nhận nên mỗi **Mẫu IMU** trễ khoảng độ trễ UART (mili giây) cộng nhiễu. Khi thiết kế EKF mà cần đồng bộ gyro, encoder và pose ArUco chính xác hơn, mở lại việc timestamp (xem [deferred-work](../feature-imu-gyro/deferred-work.md)).
- Khi Pi nhận trạng thái IMU 0 hoặc 1 (STM32 khởi động lại, mất MPU hoặc hiệu chuẩn lại), Pi xóa bộ đệm mẫu và quên `seq` cũ, nên `seq` bắt đầu lại từ 1 không bị đếm là mất mẫu. `sample_id` của Pi không bao giờ dùng lại, để EKF dùng `imu_samples_since(id)` an toàn.
- Dashboard PC chưa hiển thị gz hay trạng thái hiệu chuẩn; xem trên log USART1 (`imu`, `imu on`) và route Pi.
- Spec và các quyết định chi tiết: [.scratch/imu-gyro/spec.md](../../.scratch/imu-gyro/spec.md).
