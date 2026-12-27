# Cấu trúc mã nguồn của gyro MPU6050 (gz): STM32 → Pi → EKF

Trạng thái: **đã triển khai** (bước 1 và 2) và chạy được trên một board STM32F407 riêng cùng Pi. Chưa thử trên xe thật. Tài liệu này chỉ mô tả mã đang có để người viết EKF và người bảo trì tìm đúng chỗ; lý do chọn kiến trúc nằm ở [ADR 0005](../adr/0005-imu-on-stm32-gz-over-uart3-ekf-on-pi.md), phạm vi và tiêu chí ở [spec](../../.scratch/imu-gyro/spec.md), phần để sau ở [deferred-work.md](deferred-work.md). Thuật ngữ theo [GLOSSARY.md](../../GLOSSARY.md).

## Luồng dữ liệu

```text
MPU6050 --I2C1 (PB8/PB9), 50 Hz--> mpu6050.c --mrad/s--> imu_telemetry.c
                                        |                      |
                                  USART1: lệnh imu       status_post_imu_gz / _state
                                                               |
                                              status.c (1 slot gz + 1 slot trạng thái)
                                                               |
                                             taskWireStatus --USART3 115200--> Pi
                                                                                |
                         uart_protocol.py (_rx_task) --> uart_imu.py: ImuTelemetry
                                                                |             |
                                         imu_samples_since(id)  |             |  read()
                                                  (EKF, trong tiến trình)     v
                                                                  GET /v1/telemetry/imu
```

Mỗi khung là 8 byte `AA, id, 02, data(2, little-endian), seq, CRC8, 55`. Gz ở 50 Hz là 400 byte/s. Cộng cặp bánh 5 Hz (80), trạng thái 1 Hz (8) và ACK heartbeat 10 Hz (80) thì tổng khoảng 570 byte/s, chừng 5% của 11,5 kB/s (115200 baud, 8N1).

## Phía STM32 (`stm32_cube_test/App`)

| File | Vai trò |
| --- | --- |
| `Src/mpu6050.c`, `Inc/mpu6050.h` | Driver và máy trạng thái hiệu chuẩn. Gốc từ nhánh `feature/mpu6050-heading` (commit f5c619b), đã viết lại: chỉ gz, 50 Hz, mrad/s, thử lại khi mất cảm biến. |
| `Src/imu_telemetry.c`, `Inc/imu_telemetry.h` | Quyết định khi nào gửi trạng thái và gz. Không biết gì về UART hay RTOS. |
| `Src/status.c`, `Inc/status.h` | Mã `TELEMETRY_IMU_GZ_MRAD_S = 0x42`, `TELEMETRY_IMU_STATE = 0x43`; hai slot "mẫu mới thay mẫu cũ" và thứ tự gửi trong `taskWireStatus`. |
| `Src/app_main.c` | `mpu6050_init()` trong `app_init()`; `mpu6050_update()` rồi `imu_telemetry_step()` trong `app_step()`. |
| `Src/motor_console.c` | Lệnh USART1 `imu`, `imu on`, `imu off`, `enc on`, `enc off`. |
| `Src/system_error.c` | `SYSTEM_ERROR_IMU_INIT` khi không thấy cảm biến. |

### mpu6050: giao diện

```c
void mpu6050_init(void);              // dò 0x68 rồi 0x69; thất bại chỉ cảnh báo
void mpu6050_update(void);            // gọi mỗi app_step(); tự giới hạn 20 ms/mẫu
mpu6050_state_t mpu6050_state(void);  // ABSENT=0, CALIBRATING=1, READY=2
int      mpu6050_ready(void);         // READY và mẫu cuối còn mới (<= 60 ms)
int16_t  mpu6050_gz_mrad_s(void);     // đã trừ bias, bão hòa int16
uint32_t mpu6050_sample_count(void);  // tăng một cho mỗi mẫu đã hiệu chuẩn
```

`mpu6050_sample_count()` là cách để bên gọi biết có mẫu mới hay chưa mà không cần ngắt hay callback. Bộ đếm không bao giờ về 0. Hiệu chuẩn lấy 100 mẫu liên tiếp khi motor tắt và |gz| < 5 dps; mất mẫu, motor bật hoặc chuyển động thì làm lại. Sau khi sẵn sàng, bias được giữ qua các lần mất mẫu ngắn.

### imu_telemetry: quy tắc gửi

- Trạng thái: gửi khi đổi, và lặp mỗi 1 giây. Lần gọi đầu luôn gửi.
- Gz: gửi đúng một khung cho mỗi mẫu mới, chỉ khi trạng thái là READY và mẫu còn mới. `seq` chạy 1..255, bỏ 0.

### status.c: vì sao dùng slot thay vì hàng đợi

Hàng đợi `statusQueue` (32 phần tử) dành cho ACK và lỗi, phải luôn đi trước để không làm chậm heartbeat. Gz 50 Hz đi vào hàng đợi đó có thể làm đầy nó khi Pi chậm. Vì vậy gz và trạng thái mỗi loại có **một** slot; mẫu mới ghi đè mẫu chưa gửi (đếm trong `imu_gz_replaced`). `taskWireStatus` gửi theo thứ tự: ACK/lỗi, cặp bánh `0x40/0x41`, trạng thái `0x43`, rồi gz `0x42`. Trạng thái đi trước gz để Pi biết về hiệu chuẩn lại trước khi nhận mẫu mới. Không thêm task, queue hay heap.

## Phía Pi (`RaspberryPi/Workspace`)

| File | Vai trò |
| --- | --- |
| `robot_pi/uart/uart_frame.py` | `Status.TELEMETRY_IMU_GZ_MRAD_S`, `Status.TELEMETRY_IMU_STATE`. |
| `robot_pi/uart/uart_imu.py` | `ImuTelemetry`: giải mã, đếm mất mẫu, bộ đệm 256 mẫu, `read()`, `samples_since()`, `clear()`. |
| `robot_pi/uart/uart_protocol.py` | `_rx_task` chuyển `0x42`/`0x43` sang `ImuTelemetry` (không qua hàng đợi status chung). Các hàm công khai bên dưới. |
| `robot_pi/api/http_server.py` | Route `GET /v1/telemetry/imu`. |
| `robot_pi/app/pi_service.py` | Nối route với `UartProtocol`, chỉ trả khi heartbeat còn mới; xóa bộ đệm khi heartbeat offline. |
| `test/simulate_stm32.py` | Lệnh `gyro normal|zero|missing|off`. |

### Giao diện cho EKF

```python
uart.imu_samples_since(last_id)   # list[ImuSample], cũ -> mới, sample_id > last_id
# ImuSample = (sample_id, received_at, yaw_rate_rad_s)   # received_at: time.monotonic()
uart.read_imu_telemetry()         # mẫu mới nhất (dict) hoặc None; dùng cho HTTP
```

EKF giữ `last_id` của riêng nó và gọi `imu_samples_since(last_id)` mỗi vòng. `sample_id` tăng một cho mỗi mẫu nhận được và **không dùng lại** kể cả sau khi bộ đệm bị xóa, nên không đọc trùng hay bỏ sót một cách âm thầm. Bộ đệm chứa 256 mẫu, khoảng 5 giây ở 50 Hz; EKF bị đứng lâu hơn đó sẽ mất mẫu cũ nhất (có thể nhận ra qua khoảng trống `sample_id`).

### Quy tắc của `ImuTelemetry`

- `seq` trùng với mẫu trước: bỏ. `seq == 0`: bỏ. Mất mẫu = `(seq - seq_trước - 1) mod 255`, cộng vào `lost`.
- Trạng thái 0 hoặc 1: xóa bộ đệm và quên `seq` cũ (STM32 khởi động lại hoặc hiệu chuẩn lại), không đếm là mất mẫu. Giá trị trạng thái lạ bị bỏ.
- Nhận gz thì coi như trạng thái 2, vì STM32 chỉ gửi gz khi sẵn sàng.
- Đơn vị: nhận `int16` mrad/s, lưu rad/s (chia 1000).
- `read()` trả `None` nếu chưa có mẫu hoặc mẫu cũ hơn 200 ms; HTTP khi đó trả 204.

## Thời gian

STM32 không gửi timestamp. `received_at` là lúc Pi giải mã khung, nên trễ so với lúc đo thực: tối đa một chu kỳ poll của `taskWireStatus` (5 ms), thời gian truyền khung (khoảng 0,7 ms ở 115200 baud) và độ trễ của luồng nhận trên Pi. Đo thực tế qua HTTP cho `age_ms` khoảng 2–5 ms. Sai số này chấp nhận được ở giai đoạn đầu; khi EKF cần đồng bộ gyro với pose ArUco, mở lại việc timestamp ở [deferred-work.md](deferred-work.md).

## Vì sao chia như vậy

- **`mpu6050` không biết UART, `imu_telemetry` không biết I2C:** driver test được bằng I2C giả, bộ gửi test được bằng driver giả. Hai test này không cần RTOS.
- **`status.c` giữ ngoại lệ "mẫu mới thay mẫu cũ":** cùng cách telemetry bánh đã dùng, nên hành vi khi Pi chậm giống nhau và dễ hiểu.
- **EKF đọc bộ đệm trong tiến trình, không qua HTTP:** tránh độ trễ và serialize JSON ở 50 Hz; HTTP chỉ để người xem.
- **Một `ImuTelemetry` riêng, không nhét vào `TelemetryAssembler`:** bánh sau là cặp khung cùng `seq` được ghép lại; gz là dòng mẫu độc lập với bộ đệm và quy tắc reset khác.

## Kiểm chứng

STM32 (từ `stm32_cube_test`, cần GCC; lệnh đầy đủ ở [Test/README.md](../../stm32_cube_test/Test/README.md)): `mpu6050_test`, `imu_telemetry_test`, `imu_wire_test`, `motor_console_open_loop_test`; build firmware bằng `make -j8`.

Pi (từ thư mục gốc, `PYTHONPATH` gồm thư mục gốc và `RaspberryPi/Workspace`):

```bash
python -m pytest RaspberryPi/Workspace/test/test_imu_telemetry.py RaspberryPi/Workspace/test/test_simulate_stm32.py RaspberryPi/Workspace/test/test_endpoints_doc.py
```

Trên robot: gõ `imu` trên USART1 (`state=2` là sẵn sàng); trên Pi `curl -s -H "Authorization: Bearer <token>" http://localhost:8000/v1/telemetry/imu`. Đo tốc độ mẫu bằng hai lần gọi cách nhau 10 giây, hiệu `sample_id` khoảng 500.

## Chưa có trong mã này

EKF; hiển thị gz và trạng thái hiệu chuẩn trên dashboard PC; timestamp STM32; hiệu chuẩn lại bias từ Pi; `ax/ay`; chân INT; `rotate` và `route square`. Xem [deferred-work.md](deferred-work.md). Hai điểm chưa kiểm chứng: xoay 360° và hành vi khi gắn lên xe có motor chạy (rung).
