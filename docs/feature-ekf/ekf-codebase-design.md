# Cấu trúc mã nguồn của Bộ lọc vị trí (EKF) trên Pi

Trạng thái: **đã triển khai và test bằng dữ liệu tổng hợp** (ticket 01 đến 05); **chưa chạy trên xe thật** và chưa commit tại thời điểm viết. Tài liệu này chỉ mô tả mã đang có để người viết Bộ bám đường và người bảo trì tìm đúng chỗ. Lý do chọn kiến trúc ở [ADR 0006](../adr/0006-ekf-on-pi-gz-as-input-wheel-speed-only.md), phạm vi và tiêu chí ở [spec](../../.scratch/ekf-pose-fusion/spec.md), các nguồn dữ liệu ở [ADR 0005](../adr/0005-imu-on-stm32-gz-over-uart3-ekf-on-pi.md) và [imu-gyro-codebase-design.md](../feature-imu-gyro/imu-gyro-codebase-design.md). Thuật ngữ theo [GLOSSARY.md](../../GLOSSARY.md): **Bộ lọc vị trí**, **Pose ước lượng**, **Pose xe**, **Tốc độ yaw (gz)**, **Tốc độ bánh**.

## Luồng dữ liệu

```text
PC --POST /v1/pose--> PoseIntake --samples_since(id)--------------------+
                                                                          |
STM32 --UART3--> UartProtocol --imu_samples_since(id)-------------------+--> EkfRunner (50 Hz)
                            +--read_motor_telemetry() (RL, RR m/s)-----+      |  gộp theo received_at
                                                                                 v
                                                                         PositionFilter (ekf_core)
                                                                          |        |           |
                                                       estimate() trong tiến trình |    EkfRecorder -> ekf_runs/<run>/ekf.jsonl
                                                       (Bộ bám đường sau này)      v
                                                                     GET /v1/pose/estimate
```

## Các file (`RaspberryPi/Workspace/robot_pi/ekf/`)

| File | Vai trò |
| --- | --- |
| `ekf_core.py` | `PositionFilter`: EKF `[x, y, θ, v]` bằng Python chuẩn. Không import `time`, `threading`, UART hay HTTP; thời gian do bên gọi cấp. |
| `ekf_config.py` | `EkfConfig` (nhiễu và ngưỡng), `load_ekf_config()` đọc `PI_EKF_<TÊN>`, `ekf_environment_names()` để `main.env` được phép đặt chúng. Giá trị sai thì `ValueError` và Pi từ chối khởi động. |
| `ekf_runner.py` | `EkfRunner`: mỗi 20 ms lấy sự kiện mới từ ba nguồn, sắp theo `received_at`, áp dụng lần lượt. Nguồn là các hàm (`pose_source`, `imu_source`, `wheel_source`), nên test không cần phần cứng. Lỗi của lọc hoặc bộ ghi chỉ được log. |
| `ekf_log.py` | `EkfRecorder`: log JSONL có giới hạn dung lượng; không bao giờ làm lọc lỗi. |
| `diagnostics/replay_ekf.py` | Phát lại log qua lõi lọc ngoại tuyến; `--set` đổi nhiễu, `--lag-scan` dò độ trễ pose. |

Các file ngoài package mà EKF dựa vào: `pose/pose_intake.py` (`samples_since`, `PoseSample`, `POSE_BUFFER_SIZE = 128`), `uart/uart_protocol.py` (`imu_samples_since`, `read_motor_telemetry`), `app/pi_service.py` (`EkfComponent`, thuộc tính `PiService.ekf`), `api/http_server.py` (`POSE_ESTIMATE_ROUTE`, `read_pose_estimate`), `app/main_config.py` (đăng ký khóa `PI_EKF_*`).

## Giao diện cho Bộ bám đường

```python
service.ekf.runner.estimate()        # Estimate | None, đọc trong tiến trình, không qua HTTP
# Estimate = (x_m, y_m, heading_rad, v_mps, usable, age_ms, camera_age_ms,
#             gyro_ok, wheel_ok, camera_ok)
service.ekf.runner.read_estimate()   # cùng dữ liệu dạng dict, là thứ route HTTP trả
```

`None` nghĩa là chưa có pose `VALID` nào. Bộ bám đường nên tin ước lượng chỉ khi `usable` đúng. Heading theo quy ước của **Pose xe**, nằm trong (−π, π], dương khi quay trái.

## Mô hình và quy tắc của lọc

- **Dự đoán:** `θ̇ = gz` (đã nhân `gyro_sign`), `ẋ = v·cosθ`, `ẏ = v·sinθ`, `v` là bước ngẫu nhiên. Tích phân theo bước không quá 50 ms, dùng θ giữa bước.
- **gz được giữ** từ lúc nhận cho tới mẫu kế, nhưng tối đa `gyro_max_age_s` (200 ms). Quá hạn thì gz coi là thiếu: `θ̇ = 0`, nhiễu θ tăng lên `gyro_missing_noise_rad_s`, θ được giữ chứ không nhảy.
- **Tốc độ bánh** chỉ cập nhật `v` bằng `(RL + RR) / 2`. Nhiễu đo tăng `wheel_turn_noise_gain · |gz|` khi quay. Quá `wheel_max_age_s` (1 s) thì bánh thiếu: giữ `v`, nhiễu của `v` tăng lên `speed_missing_noise_mps_s`.
- **Pose camera** cập nhật `x, y, θ` (hiệu góc chuẩn hóa). Qua cổng Mahalanobis `gate_chi2`; `gate_reset_count` pose liên tiếp bị loại thì khởi tạo lại từ camera (`reinitializations` tăng).
- **Khởi tạo:** pose đầu tiên đặt x, y, θ, `v = 0`. Trước đó `estimate()` trả `None`; gz và bánh nhận trước đó chỉ được nhớ thời điểm.
- **`usable`** đúng khi lần cập nhật camera được chấp nhận gần nhất không quá `pose_max_age_ms`. Cờ `gyro_ok`, `wheel_ok`, `camera_ok` là tuổi từng nguồn so với giới hạn của nó.
- **Sự kiện đến muộn** hơn thời điểm của lọc được lõi áp tại thời điểm của lọc; để áp đúng chỗ, người gọi (`EkfRunner`) tua lại bằng `snapshot()` và `restore()`.

## Thời gian

Cả ba nguồn dùng thời điểm Pi nhận (`time.monotonic()`): `PoseSample.received_at`, `ImuSample.received_at`, và tốc độ bánh `= bây giờ − age_ms/1000` (độ phân giải 1 ms). `capture_time_ms` của PC không được dùng. Riêng pose camera được coi là xảy ra `pose_delay_ms` (mặc định 150, đã đo) trước lúc nhận. `EkfRunner` giữ nhật ký các sự kiện đã áp kèm trạng thái ngay trước từng sự kiện (`PositionFilter.snapshot()` và `restore()`); khi pose đến, nó quay lại trước thời điểm của pose, áp pose, rồi phát lại gz và tốc độ bánh sau đó. Nhật ký dài bằng độ trễ cộng 0,5 giây.

## Cấu hình và các giá trị tạm

Mọi giá trị dưới đây có thể đặt bằng biến môi trường `PI_EKF_<TÊN VIẾT HOA>`, hoặc trong `~/.config/robot-pi/main.env`. **Chỉ `gyro_noise_rad_s` đã đo**; các giá trị còn lại là điểm khởi đầu, chưa chỉnh trên xe.

| Tên | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `gyro_sign` | 1 | Đổi sang −1 nếu heading của pose và gz ngược chiều nhau. |
| `pose_delay_ms` | 150 (đã đo) | Pose camera cũ hơn gz và bánh bấy nhiêu mili giây khi đến Pi (0 đến 1000; 0 tắt bù). Đo lại bằng `replay_ekf --lag-scan` khi đổi camera, độ phơi sáng hay PC. |
| `wheel_sign` | −1 (tạm thời) | Telemetry RL, RR hiện **âm** khi xe tiến (STM32 chưa sửa), nên EKF nhân −1. Đặt 1 khi encoder đọc dương lúc tiến. |
| `gyro_noise_rad_s` | 0,002 (đã đo) | Độ lệch chuẩn gz lúc đứng yên. |
| `heading_drift_noise_rad_s` | 0,03 | Phần trôi bias, sai số hệ số và rung mà nhiễu đứng yên không thấy. Nếu bỏ, lọc quá tin gyro và camera không kéo kịp heading (đã thấy trong test: lệch 0,14 rad với bias 0,05 rad/s). |
| `gyro_missing_noise_rad_s`, `gyro_max_age_s` | 1,0; 0,2 | Nhiễu θ khi không có gz; tuổi tối đa của một mẫu gz. |
| `position_process_noise_m_s` | 0,02 | Nhiễu quá trình của x, y. |
| `speed_process_noise_mps_s`, `speed_missing_noise_mps_s` | 0,2; 1,0 | Nhiễu quá trình của `v` khi có và khi không có tốc độ bánh. |
| `pose_xy_noise_m`, `pose_heading_noise_rad` | 0,02; 0,05 | Nhiễu đo pose camera (camera chưa cung cấp covariance). |
| `wheel_speed_noise_mps`, `wheel_turn_noise_gain` | 0,03; 0,1 | Nhiễu đo tốc độ bánh và phần tăng thêm khi quay. |
| `initial_speed_sigma_mps`, `wheel_max_age_s` | 0,3; 1,0 | Độ bất định của `v` lúc khởi tạo; tuổi tối đa mẫu bánh. |
| `gate_chi2`, `gate_reset_count` | 11,34; 5 | Cổng loại pose lạ (khoảng 99% với 3 bậc tự do) và số pose liên tiếp bị loại trước khi khởi tạo lại. |
| `pose_max_age_ms` | 1000 | Hạn tuổi lần cập nhật camera để `usable`. |

## Log chỉnh nhiễu và phát lại

`EkfRecorder` ghi vào `<thư mục dữ liệu ArUco>/ekf_runs/run-<UTC>/ekf.jsonl` (cạnh `pose_sessions/`, mặc định `~/.local/share/robot-pi/aruco/`). Dòng đầu là cấu hình đang dùng; sau đó là đầu vào thô `gyro`, `wheel`, `pose` (kèm `outcome`), dòng `event` khi pose bị loại hoặc lọc khởi động lại, và `estimate` ở 10 Hz kèm σ của x, y, θ, v (σ chỉ nằm trong log, không trên HTTP). Giới hạn tạm: 50 MB mỗi lần chạy (khoảng 2 giờ ở nhịp sự kiện dự kiến), giữ 5 lần chạy gần nhất. Quá giới hạn thì ngừng ghi lần chạy đó và cảnh báo một lần. Lỗi đĩa: một cảnh báo, thử mở lại sau 5 giây, lọc không bị ảnh hưởng.

```bash
# từ thư mục gốc, PYTHONPATH gồm thư mục gốc và RaspberryPi/Workspace
python -m robot_pi.diagnostics.replay_ekf <ekf.jsonl>
python -m robot_pi.diagnostics.replay_ekf <ekf.jsonl> --set pose_xy_noise_m=0.03
python -m robot_pi.diagnostics.replay_ekf <ekf.jsonl> --lag-scan
```

Log ghi pose tại lúc nhận; `replay_ekf` tự dịch nó sớm đi `pose_delay_ms` của cấu hình (`--set pose_delay_ms=0` để phát lại không bù). `--lag-scan` phát lại với pose camera dịch sớm 0 đến 300 ms và cho độ trễ tuyệt đối cần đặt vào `pose_delay_ms`; phần dư heading nhỏ nhất chỉ ra độ trễ pose (phần dư vị trí bị lẫn vào tốc độ bánh nên kém sắc). Độ trễ chỉ đo được khi xe đổi tốc độ hoặc đổi tốc độ quay; xe đứng yên hay chạy vòng tròn đều thì không có thông tin.

## Vì sao chia như vậy

- **Lõi lọc không biết đồng hồ hay I/O:** test bằng đồng hồ giả, phát lại log thật qua đúng lõi đang chạy trên Pi.
- **Nguồn là hàm, không phải đối tượng:** `EkfRunner` không import `UartProtocol` hay `PoseIntake`, nên test không cần UART hay HTTP.
- **Gộp sự kiện theo thời điểm xảy ra:** ba nguồn có nhịp khác nhau (50, khoảng 7 đến 20 và 5 Hz) và vòng lọc có thể trễ một nhịp; thứ tự theo thời điểm (nhận, riêng pose lùi một độ trễ) giữ tính nhân quả.
- **`PoseIntake` có bộ đệm riêng:** `snapshot()` chỉ có mẫu mới nhất và tuổi, không đủ cho lọc đọc mỗi mẫu một lần.
- **Bộ ghi và lọc tách nhau:** lỗi ghi file không được làm chậm hay dừng vòng 50 Hz.

## Kiểm chứng

Từ thư mục gốc, `PYTHONPATH` gồm thư mục gốc và `RaspberryPi/Workspace`:

```bash
python -m pytest RaspberryPi/Workspace/test/test_ekf_core.py RaspberryPi/Workspace/test/test_ekf_sources.py \
  RaspberryPi/Workspace/test/test_ekf_config.py RaspberryPi/Workspace/test/test_ekf_runner.py \
  RaspberryPi/Workspace/test/test_ekf_log.py RaspberryPi/Workspace/test/test_pose_intake.py \
  RaspberryPi/Workspace/test/test_endpoints_doc.py RaspberryPi/Workspace/test/test_pi_lifecycle.py
```

Trên robot: `curl -s -H "Authorization: Bearer <token>" http://localhost:8000/v1/pose/estimate` (204 cho tới khi PC gửi pose `VALID` đầu tiên).

## Chưa có trong mã này

Nối ước lượng vào dừng khẩn hoặc Bộ bám đường; bias gyro trong trạng thái; σ trên HTTP; hiển thị ước lượng trên dashboard PC; ω từ hiệu hai bánh. Xem bảng "Out of Scope" trong [spec](../../.scratch/ekf-pose-fusion/spec.md).

Chưa kiểm chứng trên phần cứng: dấu gz so với heading của pose (và hệ tọa độ sàn là hệ phải), dấu `RL + RR` khi tiến, độ sạch của gz và tốc độ bánh khi motor chạy, mọi giá trị nhiễu và ngưỡng ở bảng trên. Danh sách việc cho người vận hành ở cuối [spec](../../.scratch/ekf-pose-fusion/spec.md).
