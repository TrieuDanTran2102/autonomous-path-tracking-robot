# Spec: Gyro MPU6050 (gz) từ STM32 lên Pi làm đầu vào cho EKF

Status: ready-for-human
Review: bước 1 và 2 đã triển khai và chạy được trên phần cứng (gz lên USART1 và `GET /v1/telemetry/imu` trên Pi); còn việc người vận hành tự kiểm tra, xem "Việc còn lại" ở cuối. EKF chưa thuộc spec này.

Nguồn quyết định: [ADR 0005](../../docs/adr/0005-imu-on-stm32-gz-over-uart3-ekf-on-pi.md), [deferred-work](../../docs/feature-imu-gyro/deferred-work.md). Thuật ngữ theo [GLOSSARY.md](../../GLOSSARY.md): **Tốc độ yaw (gz)**, **Bias gyro**, **Mẫu IMU**, **Pose xe**.

## Problem Statement

Xe cần biết nó đang quay nhanh thế nào để EKF hợp nhất với odometry bánh và **Pose xe** từ camera trên cao ([ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md)). Pose camera đến chậm và có thể mất; odometry bánh sai khi bánh trượt. Chưa có nguồn tốc độ quay độc lập nào chạy trên xe. Nhánh `feature/mpu6050-heading` của đồng đội đã có driver MPU6050 nhưng gắn liền với lệnh quay theo góc, đổi cả cấu hình clock sang HSI/USB, và không đưa dữ liệu lên Pi.

## Solution

Nối MPU6050 vào STM32 (I2C1, PB8 SCL, PB9 SDA, địa chỉ 0x68). STM32 đọc riêng gz ở 50 Hz, trừ **Bias gyro** đo lúc khởi động, in lên USART1 để kiểm tra, rồi gửi lên Pi qua UART3 bằng hai mã status mới. Pi giữ một bộ đệm **Mẫu IMU** trong tiến trình cho EKF và mở route `GET /v1/telemetry/imu` để quan sát. Thực hiện theo ba bước, mỗi bước một commit: (1) STM32 và USART1, (2) UART3 và Pi, (3) tài liệu và phần cứng.

## User Stories

1. Là người vận hành, tôi muốn thấy gz trên USART1 bằng lệnh `imu`, để kiểm tra cảm biến và dây trước khi tin dữ liệu.
2. Là người vận hành, tôi muốn `imu on` in gz 5 lần mỗi giây và `enc off` tắt log encoder, để đọc được gz trong lúc xoay xe bằng tay.
3. Là người vận hành, tôi muốn xe quay trái cho gz dương, để dấu khớp với hệ tọa độ của **Pose xe**.
4. Là người vận hành, tôi muốn MPU6050 vắng mặt chỉ cảnh báo, để xe vẫn chạy được khi cảm biến hỏng hoặc chưa cắm.
5. Là người vận hành, tôi muốn dòng `imu` báo mã lỗi I2C và `WHO_AM_I` khi không thấy MPU, để phân biệt lỗi dây với module khác chip.
6. Là người vận hành, tôi muốn biết phải để xe đứng yên 2 giây sau khi bật, để **Bias gyro** đo đúng.
7. Là người phát triển EKF, tôi muốn lấy các **Mẫu IMU** mới hơn một `sample_id` đã biết từ bộ đệm trong tiến trình, để không bỏ sót hay đọc trùng mẫu.
8. Là người phát triển EKF, tôi muốn biết khi STM32 hiệu chuẩn lại hoặc mất MPU (bộ đệm bị xóa), để không trộn mẫu cũ với **Bias gyro** mới.
9. Là người kiểm tra trên Pi, tôi muốn `GET /v1/telemetry/imu` trả mẫu mới nhất kèm tuổi, để so với USART1; và 204 khi không có mẫu đáng tin.
10. Là người kiểm tra không có xe, tôi muốn simulator có lệnh `gyro normal|zero|missing|off`, để thử HTTP và EKF mà không cần STM32.

## Implementation Decisions

- **Phần cứng:** MPU6050 (GY-521) trên I2C1, PB8 SCL, PB9 SDA, 3,3 V, GND chung, AD0 nối GND (0x68), INT để trống (polling). Module nằm phẳng, trục Z hướng lên; gz dương khi xe quay trái. Chiều lắp hiện tại: hàng chân pin quay về đầu xe, tụ màu vàng quay về đuôi xe, tức module xoay 180° quanh Z so với hướng chuẩn (+X module chỉ về đuôi, +Y chỉ sang phải, suy ra từ ảnh và cần đối chiếu mũi tên in trên mạch). Hướng X/Y không ảnh hưởng gz; nếu dùng `ax/ay` thì `a_tiến = -ax`, `a_trái = -ay`. Giữ clock HSE hiện tại, **không** lấy cấu hình HSI/USB của nhánh đồng đội. Chỉ sao chép `mpu6050.c/.h` từ `origin/feature/mpu6050-heading` (commit f5c619b).
- **Lấy mẫu:** 50 Hz, chỉ gz, ±500 dps (65,5 LSB/dps), DLPF 21 Hz. Đơn vị mrad/s, `int16` bão hòa. Chạy trong `app_step()` (`taskMotor`), không thêm task hay mutex.
- **Bias gyro:** trung bình 100 mẫu (khoảng 2 giây), chỉ khi motor tắt (`motor_control_is_enabled()==0`) và |gz| < 5 dps. Hướng A: **không có gz trước khi hiệu chuẩn xong**; mỗi lần khởi động xe phải đứng yên 2 giây. Hiệu chuẩn bắt đầu lại nếu có khoảng trống mẫu, motor bật hoặc xe chuyển động. Đã sẵn sàng thì giữ bias, chịu được mất mẫu ngắn, không tích phân yaw qua khoảng trống quá 60 ms.
- **MPU vắng:** không phải lỗi chí tử. Một cảnh báo, `SYSTEM_ERROR_IMU_INIT`. Lúc khởi động thử 0x68 rồi 0x69, sau đó chỉ thử lại 0x68 mỗi 2 giây (mỗi lần thử chặn tối đa vài ms). Quá 8 lần đọc lỗi liên tiếp thì lùi 2 giây.
- **USART1:** `imu`, `imu on` (5 Hz), `imu off`; `enc off`/`enc on` tắt/bật dòng `encoder rear` (mặc định bật vì `software_read_encoder` đọc dòng đó).
- **Dây UART3:** mã `0x42` gz (`int16` mrad/s, `seq` riêng 1..255, 0 để dành, chỉ gửi khi sẵn sàng) và `0x43` trạng thái IMU (0 vắng, 1 đang hiệu chuẩn, 2 sẵn sàng; gửi khi đổi và mỗi 1 giây; `seq` = 0). Chọn mã liền nhau sau `0x40/0x41` để không nhảy cóc.
- **Gửi trên STM32:** `status.c` giữ một slot gz và một slot trạng thái, "mẫu mới thay mẫu chưa gửi". `taskWireStatus` gửi theo thứ tự ACK, cặp bánh, trạng thái, gz. Không thêm task, queue hay heap (heap FreeRTOS chỉ 15360 byte).
- **Không timestamp STM32 trên dây.** Pi gán `time.monotonic()` lúc nhận; `seq` để đếm mất mẫu (mô-đun 255); `seq` trùng thì bỏ.
- **Pi:** `ImuTelemetry` (`robot_pi/uart/uart_imu.py`) giữ tối đa 256 mẫu `(sample_id, received_at, yaw_rate_rad_s)`. Trạng thái 0 hoặc 1 xóa bộ đệm và quên `seq` cũ; `sample_id` không dùng lại. API cho EKF: `UartProtocol.imu_samples_since(sample_id)`; không đi qua HTTP.
- **HTTP:** `GET /v1/telemetry/imu` → `{sample_id, age_ms, state, yaw_rate_rad_s}` (rad/s). Cần token và heartbeat còn mới (như route motors); 204 khi chưa có mẫu hoặc mẫu cũ hơn 200 ms; bộ đệm bị xóa khi heartbeat offline.
- **Simulator:** `gyro normal|zero|missing|off` (`missing` = MPU vắng, không có mẫu).

## Testing Decisions

- STM32 (host, GCC với HAL giả, đã kiểm tra bằng cách chèn lỗi cố ý): `Test/mpu6050_test.c` (cấu hình thanh ghi, hiệu chuẩn 100 mẫu, mrad/s, nhịp 50 Hz, khởi động lại hiệu chuẩn, mất MPU/đọc muộn, ID chip sai, 0x69, mất mẫu, đếm mẫu, dòng chẩn đoán), `Test/imu_telemetry_test.c` (khi nào gửi trạng thái và gz, `seq` 1..255), `Test/imu_wire_test.c` (thứ tự trên dây, mẫu mới thay mẫu cũ, `seq` 0 bị từ chối), thêm kiểm tra lệnh `imu`/`enc` trong `motor_console_open_loop_test.c`. Chỉ test hành vi quan sát được ở giao diện, không test chi tiết nội bộ.
- Pi: `test_imu_telemetry.py` (giải mã có dấu, hết hạn 200 ms, trùng và mất mẫu, vòng `seq`, reset khi trạng thái 0/1, bộ đệm giới hạn, định tuyến từ dây, route HTTP có/không token) và mục gyro trong `test_simulate_stm32.py`. `test_endpoints_doc.py` buộc route phải có trong `ENDPOINTS.md`.
- Phần cứng (người vận hành làm, test host không thay được): dấu gz, xoay 360°, độ ồn khi đứng yên, tốc độ mẫu thật.

## Out of Scope

Danh sách đầy đủ và điều kiện mở lại ở [deferred-work](../../docs/feature-imu-gyro/deferred-work.md): hiển thị gz và "đang hiệu chuẩn" trên dashboard PC, timestamp STM32, hiệu chuẩn lại bias từ Pi, `ax/ay`, chân INT, lệnh `rotate`/`route square` của đồng đội, và **thiết kế EKF** (chạy trên Pi, đọc bộ đệm trong tiến trình).

## Further Notes

- Số đo đã có: đứng yên trên USART1 gz dao động khoảng ±5 mrad/s, bias khoảng −1,1°/s; qua Pi `yaw_rate_rad_s` khoảng ±0,002 rad/s, `age_ms` 2–5 ms, `state` 2.
- Việc còn lại cho người vận hành: (1) xoay đúng 360° bằng tay khi motor tắt, `yaw_x10` từ `imu` phải chênh 3600 ± 30; (2) đo tốc độ mẫu: hai lần gọi `/v1/telemetry/imu` cách đúng 10 giây, hiệu `sample_id` khoảng 500; (3) xác nhận dấu gz trên Pi (quay trái, `yaw_rate_rad_s` dương); (4) lặp lại trên xe thật khi MPU đã gắn lên xe (đến nay mới thử trên một board STM32F407 riêng không có motor), và ghi lại tâm, hướng lắp.
- Chưa có số đo: bias trôi trong lần chạy dài, ảnh hưởng của rung động motor lên gz khi xe chạy.
