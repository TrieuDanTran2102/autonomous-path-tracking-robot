# Spec: Bộ lọc vị trí (EKF) hợp nhất pose camera, gyro và tốc độ bánh trên Pi

Status: ready-for-human
Review: ticket 01 đến 05 đã triển khai ngày 2026-12-26 và qua test bằng dữ liệu tổng hợp (xem [workflow.md](workflow.md) và [ekf-codebase-design.md](../../docs/feature-ekf/ekf-codebase-design.md)); **chưa chạy trên xe thật**. Còn việc của người vận hành ở cuối tài liệu này. Các ngưỡng và giá trị nhiễu là **tạm, chưa đo** (ghi rõ ở từng chỗ).

Nguồn quyết định: [ADR 0006](../../docs/adr/0006-ekf-on-pi-gz-as-input-wheel-speed-only.md), [ADR 0005](../../docs/adr/0005-imu-on-stm32-gz-over-uart3-ekf-on-pi.md) (gz, bộ đệm IMU), [ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md) (pose từ PC), [ADR 0003](../../docs/adr/0003-pi-runs-path-tracker.md) (Bộ bám đường chạy trên Pi), [rear-wheel-speed-telemetry-decision](../../docs/feature-path-tracking/rear-wheel-speed-telemetry-decision.md). Thuật ngữ theo [GLOSSARY.md](../../GLOSSARY.md): **Bộ lọc vị trí**, **Pose ước lượng**, **Pose xe**, **Tốc độ yaw (gz)**, **Mẫu IMU**, **Tốc độ bánh**, **Tuổi pose**, **Phiên camera**.

## Problem Statement

Xe có ba nguồn định vị, và mỗi nguồn hỏng theo một cách riêng. **Pose xe** từ camera trên cao ([ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md)) là nguồn duy nhất cho vị trí tuyệt đối, nhưng đến chậm, đến rời rạc và mất khi che marker hay rớt Wi-Fi. **Tốc độ bánh** chỉ có hai bánh sau, khoảng 5 Hz, đã lọc, và sai khi bánh trượt (xe skid-steer 4WD). **Tốc độ yaw (gz)** ở 50 Hz thì mượt nhưng chỉ cho tốc độ quay, nên trôi theo thời gian. Hiện chưa ai hợp nhất ba nguồn này, nên Bộ bám đường sau này sẽ phải tự chọn một nguồn và chịu điểm yếu của nó, và phải nhảy khi camera mất.

## Solution

Một **Bộ lọc vị trí** (EKF) chạy trong tiến trình Pi, cạnh `PoseIntake` và `UartProtocol`. Nó dự đoán bằng gz và vận tốc, cập nhật bằng pose camera và tốc độ bánh, rồi giữ một **Pose ước lượng** liên tục kể cả khi camera mất trong thời gian ngắn. Lần này chỉ xây lõi lọc, đường nối dữ liệu vào, route quan sát `GET /v1/pose/estimate` và log để chỉnh nhiễu. Chưa nối vào dừng khẩn hay Bộ bám đường (chưa có). Thực hiện theo sáu lát cắt, xem [workflow.md](workflow.md).

## User Stories

1. Là người phát triển Bộ bám đường, tôi muốn đọc một **Pose ước lượng** liên tục, để không phải tự xử lý lúc camera mất hay pose nhảy.
2. Là người phát triển Bộ bám đường, tôi muốn biết `usable` và tuổi lần cập nhật camera gần nhất, để quyết định tin ước lượng hay dừng xe.
3. Là người vận hành, tôi muốn heading ước lượng không nhảy khi camera mất vài trăm mili giây, để quan sát xe quay mượt.
4. Là người vận hành, tôi muốn `GET /v1/pose/estimate` trả 204 khi chưa có ước lượng và thấy từng nguồn (gyro, bánh, camera) còn sống hay không, để biết vì sao ước lượng kém.
5. Là người chỉnh nhiễu, tôi muốn log JSONL chứa đầu vào thô (gz, tốc độ bánh, pose, kèm `received_at`) và ước lượng ở 10 Hz, để phát lại ngoại tuyến và chỉnh nhiễu mà không cần chạy lại xe.
6. Là người phát triển EKF, tôi muốn nhận mỗi pose camera đúng một lần, kèm thời gian nhận trên đồng hồ Pi, để cập nhật không trùng hay sót.
7. Là người vận hành, tôi muốn bộ lọc tự khởi tạo lại khi nó lệch khỏi camera quá lâu, để không bị khóa mãi ở trạng thái sai sau một lần mất camera dài.
8. Là người vận hành, tôi muốn MPU6050 vắng mặt hoặc đang hiệu chuẩn lại không làm Bộ lọc vị trí dừng, để xe vẫn có ước lượng (kém hơn) từ camera và bánh.
9. Là người kiểm tra không có xe, tôi muốn test lõi lọc bằng dữ liệu tổng hợp và đồng hồ giả, để không cần Pi hay phần cứng.

## Implementation Decisions

- **Phạm vi:** lõi lọc, đường nối dữ liệu, route quan sát, log chỉnh nhiễu. Không nối vào dừng khẩn hay Bộ bám đường. Bù độ trễ pose đã thêm sau khi đo (xem Further Notes).
- **Trạng thái và mô hình:** `[x, y, θ, v]` trong khung **Bản đồ điều hướng**. Dự đoán: `θ̇ = gz` (gz là đầu vào, giữ giá trị mẫu mới nhất giữa hai mẫu), `ẋ = v·cosθ`, `ẏ = v·sinθ`, `v` là bước ngẫu nhiên (vận tốc không đổi cộng nhiễu quá trình). Không có bias gyro trong trạng thái: STM32 đã trừ bias lúc khởi động và bias trôi chưa đo.
- **Cập nhật pose camera:** phép đo `[x, y, θ]`; hiệu góc chuẩn hóa về (−π, π]. Chỉ mẫu `status = VALID` được dùng. Qua cổng Mahalanobis 3 bậc tự do (ngưỡng khoảng 11,3, tạm). Nếu **5 mẫu VALID liên tiếp** bị cổng loại (tạm) thì khởi tạo lại ước lượng từ pose camera và ghi log.
- **Cập nhật tốc độ bánh:** phép đo của `v` là `(RL + RR) / 2` (m/s). Không suy ω từ hiệu hai bánh (gyro cho ω, bánh trượt khi quay, và `track_width_m` còn `null`). Nhiễu đo tăng khi `|gz|` lớn (trượt ngang).
- **Khởi tạo:** chưa có **Pose ước lượng** cho tới khi có pose `VALID` đầu tiên. Lúc đó x, y, θ lấy từ camera, `v = 0`, hiệp phương sai khởi tạo lấy từ nhiễu đo pose. Gyro và bánh một mình không tạo được vị trí tuyệt đối.
- **Nguồn bị thiếu (mỗi nguồn có cờ riêng):** gyro thiếu (không có mẫu trong 200 ms, vì MPU vắng, đang hiệu chuẩn lại hoặc bộ đệm bị xóa): `θ̇ = 0`, tăng mạnh nhiễu quá trình của θ, giữ θ (không nhảy) và chờ mẫu mới. Bánh thiếu (không có mẫu trong 1000 ms, cùng giới hạn tuổi của `TelemetryAssembler`): bỏ cập nhật `v`, giữ `v`, tăng nhiễu quá trình của `v`. Camera thiếu: chỉ dự đoán.
- **`usable`:** đúng khi đã khởi tạo và lần cập nhật camera được chấp nhận gần nhất cách đây không quá **1000 ms** (tạm, `PI_EKF_*`, xem cấu hình). Quá ngưỡng thì vẫn xuất ước lượng nhưng `usable = false`. Không dùng `pose_timeout_ms = 300` của `PoseIntake`, vì mục đích của bộ lọc là lấp khoảng trống camera.
- **Thời gian:** dùng thời điểm Pi nhận (`time.monotonic()`) cho cả ba nguồn; không dùng `capture_time_ms` của PC. Bản đầu không bù độ trễ camera; log độ trễ để đo trước. Đã đo (xem Further Notes) và bù từ 2026-12-27.
- **Nhịp và thứ tự:** vòng lọc chạy theo bộ đếm 50 Hz (20 ms), không theo mẫu IMU. Mỗi vòng lấy mọi sự kiện mới (gz, pose, tốc độ bánh), gộp và sắp theo `received_at`, dự đoán đến thời điểm của từng sự kiện trước khi áp dụng nó. Nếu vòng lọc trễ quá bộ đệm IMU (256 mẫu, khoảng 5 giây) thì ghi cảnh báo mất mẫu và tiếp tục.
- **Nối pose vào lọc:** `PoseIntake` hiện chỉ giữ mẫu mới nhất và không lộ `received_at`. Thêm một bộ đệm vòng (khoảng 128 mẫu) cho các mẫu `VALID` đã chấp nhận, mỗi mẫu có `sample_id` không bao giờ dùng lại, `received_at` (đồng hồ Pi), `camera_session_epoch`, pose và `quality`, cùng `samples_since(sample_id)` giống `UartProtocol.imu_samples_since`. Không đổi câu trả lời hiện có của `GET /v1/pose`.
- **Đổi Phiên camera không reset lọc:** một **Phiên camera** mới không có nghĩa là Mission mới và không có nghĩa là camera đã dịch chỗ (camera cố định trên cao). Cổng Mahalanobis và cơ chế khởi tạo lại sau 5 mẫu bị loại xử lý mọi dịch chuyển bất thường.
- **Mã:** package mới `RaspberryPi/Workspace/robot_pi/ekf/`, tên file gợi ý: lõi lọc thuần (predict/update, không I/O, không đồng hồ, test bằng dữ liệu tổng hợp), cấu hình (nhiễu và ngưỡng, đọc từ biến môi trường theo mẫu `pose_config.py`, giá trị sai làm Pi từ chối khởi động với lý do rõ), bộ gộp sự kiện và vòng lọc, bộ ghi log. **Python chuẩn, không numpy** và không thêm phụ thuộc: ma trận 4×4 đủ nhanh ở 50 Hz trên Pi 4. Một `Component` mới trong `pi_service.py` (như `PoseComponent`), lỗi của lọc không được làm Pi dừng và không đổi an toàn motor.
- **Giá trị nhiễu:** chỉ dùng số đã đo khi có (gz đứng yên khoảng ±0,002 rad/s, theo spec IMU), còn lại là giá trị tạm, đánh dấu "chưa chỉnh" trong cấu hình và trong tài liệu. Không tự gán covariance từ `quality`. Bổ sung khi triển khai: thêm `heading_drift_noise_rad_s` (0,03, tạm) vì nhiễu đứng yên một mình làm lọc quá tin gyro (bias 0,05 rad/s làm heading lệch tới 0,14 rad dù có camera 10 Hz).
- **HTTP:** `GET /v1/pose/estimate` cần token như các route khác, 204 khi chưa khởi tạo, và phải có trong `RaspberryPi/Workspace/docs/ENDPOINTS.md` (`test_endpoints_doc.py` bắt buộc). Trả `x_m`, `y_m`, `heading_rad`, `v_mps`, `usable`, `age_ms` (tuổi lần dự đoán gần nhất), `camera_age_ms` (tuổi lần cập nhật camera gần nhất) và `sources: {gyro, wheel, camera}`. **Không có σ trên HTTP** (phụ thuộc nhiễu chưa đo, dễ đọc nhầm thành độ tin cậy thật); σ chỉ nằm trong log. Trong tiến trình, Bộ bám đường sau này đọc thẳng đối tượng ước lượng, không qua HTTP.
- **Log chỉnh nhiễu:** JSONL có giới hạn dung lượng, mỗi lỗi ghi file được nuốt và ghi log một lần theo mẫu `PoseStore`, không bao giờ làm lọc lỗi. Chứa đầu vào thô (gz, tốc độ bánh, pose, kèm `received_at`) và ước lượng ở 10 Hz. Đặt ngoài cây mã nguồn, cạnh `pose_sessions/`.
- **Dấu:** gz dương khi xe quay trái. Nếu phần cứng cho thấy pose heading và gz ngược dấu, sửa bằng một hệ số dấu cấu hình trong Bộ lọc vị trí, không sửa firmware.

## Testing Decisions

- Lõi lọc: dữ liệu tổng hợp với đồng hồ và mô phỏng xe giả, kiểm hành vi quan sát được: heading liên tục khi mất camera, hội tụ về pose camera, cổng loại phép đo lạ, khởi tạo lại sau 5 mẫu bị loại, nguồn thiếu giữ θ và `v` đúng quy tắc, `usable` đổi đúng tại 1000 ms, chuẩn hóa góc qua ±π, sắp xếp sự kiện theo `received_at`. Không test chi tiết nội bộ của ma trận.
- Bộ đệm `samples_since` của `PoseIntake`: sót/trùng, vòng đầy, `sample_id` không dùng lại, không đổi `GET /v1/pose`.
- Route: có/không token, 204 khi chưa khởi tạo, các trường, `test_endpoints_doc.py`.
- Log: giới hạn dung lượng, lỗi ghi file không làm lọc lỗi.
- Phần cứng (người vận hành làm, test host không thay được): (1) quay trái bằng tay thì `heading_rad` từ pose và `yaw_rate_rad_s` từ gz cùng tăng, gồm xác nhận hệ tọa độ sàn (`pixel_to_world`) là hệ phải; (2) đẩy xe tiến thì `RL + RR` dương; (3) trên xe có motor chạy, gz và tốc độ bánh đủ sạch để lọc ổn định; (4) đo độ trễ pose thực để quyết định có bù trễ không.

## Out of Scope

| Mục | Quyết định hiện tại | Mở lại khi |
| --- | --- | --- |
| Nối ước lượng vào dừng khẩn hoặc Bộ bám đường | Chưa làm; chưa có Bộ bám đường. | Bộ bám đường được triển khai ([ADR 0003](../../docs/adr/0003-pi-runs-path-tracker.md)). |
| ~~Bù độ trễ pose~~ | **Đã làm 2026-12-27**: `pose_delay_ms = 150`, giữ lịch sử, quay lại, áp pose, phát lại. | Đo lại bằng `--lag-scan` khi đổi camera, độ phơi sáng hoặc PC. |
| Bias gyro trong trạng thái lọc | Không có; bias do STM32 đo lúc khởi động. | Đo thấy bias trôi đáng kể (xem [deferred-work](../../docs/feature-imu-gyro/deferred-work.md)). |
| σ (độ bất định) trên HTTP | Chỉ ghi trong log. | Nhiễu đã đo và có người dùng cần độ tin cậy thật. |
| Timestamp STM32 trên dây | Pi gán lúc nhận. | Đo thấy sai số đồng bộ gyro, bánh, pose là nguồn lỗi chính. |
| ω từ hiệu tốc độ hai bánh | Không dùng. | Cần ω khi gyro hỏng, và đã đo `track_width_m` cùng độ trượt. |
| Hiển thị ước lượng trên dashboard PC | Chưa làm; xem bằng route Pi. | Cần xem trực quan. |
| numpy hoặc thư viện lọc ngoài | Không dùng. | Trạng thái lớn hơn nhiều so với 4 hoặc cần tốc độ hơn. |

## Further Notes

- **Độ trễ pose đã đo (2026-12-27):** ba lượt quay tay cho đáy `rms_heading` ở 150 ms, pose bị loại giảm 60 đến 80%; bù ở mặc định `pose_delay_ms = 150`. Chưa có số đo phần cứng nào về nhiễu pose, nhiễu tốc độ bánh hay bias trôi. Mọi giá trị trong cấu hình ngoài gz đứng yên và độ trễ pose là tạm.
- Chưa kiểm chứng: hệ tọa độ sàn của PC (`pixel_to_world`) là hệ phải, nên `heading_rad = atan2(dy, dx)` tăng khi quay ngược chiều kim đồng hồ. Mã `aruco_localizer.py` dùng quy ước đó cho offset "left", nhưng không chứng minh được chiều trục y.
- Chưa kiểm chứng: `RaspberryPi/Workspace/venv` mà mình thấy chỉ có flask, click, werkzeug, itsdangerous (không có numpy). Pi thật có thể khác, nhưng không còn quan trọng vì đã chọn Python chuẩn.
- Chưa kiểm chứng: độ trễ do bộ lọc của encoder lên tốc độ bánh (đã lọc, khoảng 5 Hz); có thể lệch pha so với gz và pose.
- Bộ đệm IMU bị xóa mỗi lần STM32 hiệu chuẩn lại, nên bộ lọc phải chịu mất gz đột ngột (user story 8).

## Việc còn lại cho người vận hành

Test host chỉ chứng minh logic trên dữ liệu tổng hợp; các bước dưới đây cần xe, Pi, camera và PC thật. Mỗi bước nêu **việc làm**, **lệnh**, **kết quả đạt** và **việc ghi lại**. Chưa có ngưỡng đạt/không đạt nào được chốt bằng số đo; chỗ nào chỉ là gợi ý thì ghi rõ. Ghi kết quả vào bảng cuối mục này.

An toàn: với mọi bước có motor (bước 4), kê bánh lên giá trước, giữ tay sẵn trên lệnh `p off`, chạy từng lượt ngắn (không quá 3 đến 5 giây) và dọn sạch vùng xe chạy. Chưa có Bộ bám đường nên không có gì tự điều khiển xe: motor chỉ chạy khi bạn gõ lệnh trên USART1.

### Chuẩn bị chung

**1. Pi, terminal 1** (từ thư mục gốc repo; token nằm trong `~/.config/robot-pi/main.env`). Để terminal này chạy suốt phiên thử:

```bash
python3 RaspberryPi/Workspace/main.py
```

Chỉ một tiến trình được mở UART, nên **không** chạy `motor_web.py`, `motor_sequence_test` hay `simulate_stm32` cùng lúc.

**2. PC:** mở dashboard, bấm **Open CAMERA**, gắn **Marker xe** (ID 2, `DICT_4X4_50`) lên xe, hiệu chuẩn sàn như trong [README của pc_software](../../pc_software/README.md). Dashboard gửi pose về Pi.

**3. STM32:** cấp nguồn, để xe **đứng yên và motor tắt khoảng 2 giây** cho tới khi trạng thái IMU là 2 (xem bước 1: `gz` báo `state=2`). Mở một terminal nối USART1 của STM32 (dùng cho bước 4).

**4. Pi, terminal 2: lệnh quan sát** (chỉ đọc, không điều khiển gì). Chạy từ thư mục gốc repo, với cùng token như `main.py`:

```bash
export PI_API_TOKEN=<token trong ~/.config/robot-pi/main.env>
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.watch_ekf
```

Lệnh in lại sau mỗi 0,3 giây bốn dòng (Ctrl+C để dừng), `--once` chỉ in một lần:

```text
16:13:10
camera:   state=ACTIVE usable=True heading=0.510 age=20ms
gz:       yaw_rate=+0.310 rad/s state=2 age=4ms
wheels:   RL=+0.210 RR=+0.190 m/s
estimate: x=1.000 y=2.000 heading=0.500 v=0.200 usable=True age=3ms camera_age=40ms gyro=True wheel=False camera=True
```

Bốn dòng là: heading pose camera (`GET /v1/pose`), gz (`GET /v1/telemetry/imu`, rad/s, dương là quay trái), tốc độ hai bánh sau (`GET /v1/telemetry/motors`, m/s) và **Pose ước lượng** (`GET /v1/pose/estimate`). Một dòng không có dữ liệu thì lệnh nói rõ lý do thay vì báo lỗi Python:

| Dòng báo | Nghĩa là | Việc làm |
| --- | --- | --- |
| `204 (no sample yet)` | Chưa có mẫu (gz và bánh còn cần ACK heartbeat còn mới; estimate cần pose `VALID` đầu tiên). | Chờ, hoặc kiểm tra STM32 / PC đang gửi pose. |
| `401 unauthorized` | `PI_API_TOKEN` không phải token của Pi này. | Lấy đúng token trong `~/.config/robot-pi/main.env` của Pi (cùng file `main.py` đọc). |
| `404 not found` | Bản `robot_pi/` trên Pi cũ, chưa có route đó. | Chép `robot_pi/` hiện tại lên Pi rồi chạy lại `main.py`. |
| `cannot reach localhost:8000` | `main.py` chưa chạy, hoặc sai `--host`/`--port`. | Chạy `main.py` ở terminal 1. Từ máy khác dùng `--host <IP của Pi>`. |

Kiểm tra STM32 có nối không bằng `curl -s -H "Authorization: Bearer $PI_API_TOKEN" http://localhost:8000/v1/status` (`motor_link.online` phải là `true`).

### Bước 0: kiểm tra đường PC → Pi → EKF (không cần xe, không cần camera)

*Việc làm:* Pi chạy `main.py` (STM32 có hay không đều được). Ở **Pi, terminal 2** chạy `watch_ekf --once` (lệnh ở mục Chuẩn bị chung, thêm `--once`): dòng `estimate:` phải là `204`. Rồi từ **PC (PowerShell)** phát pose giả:

```powershell
$env:PI_API_TOKEN = "<token trong main.env của Pi>"
cd pc_software
.venv\Scripts\python.exe -m autonomous_robot_pc.pose_simulator `
    --scenario pose_scenarios\normal_30hz.json --host <IP của Pi>
```

Trong lúc nó chạy (khoảng 2 giây, 60 mẫu ở 30 Hz theo vòng tròn bán kính 0,5 m quanh (2, 1)), để `watch_ekf` chạy liên tục ở Pi. Khoảng 1,5 giây sau khi simulator kết thúc, nhìn lại dòng `estimate:`.

*Đạt khi:* trước simulator dòng `estimate:` là `204`. Trong lúc chạy: `usable=True`, `camera=True`, và `x`, `y`, `heading` nằm gần pose đang được gửi (`heading` khớp dòng `camera:`). Nếu không có STM32 thì `gyro=False wheel=False` (đúng, không phải lỗi). Sau 1,5 giây không còn pose mới: `usable=False`, `camera=False`, `camera_age` lớn hơn 1000 ms, nhưng `est` vẫn trả vị trí (không phải `204`).

*Ghi lại:* đạt hay không; nếu không, dán dòng `estimate:` sai.

### Bước 1: dấu của gz so với heading của pose (motor tắt)

*Việc làm:* chạy `watch_ekf`. Chờ `gz` báo `state=2` (khoảng 2 giây sau khi cấp nguồn STM32, xe đứng yên). Xe nằm trong tầm camera, `camera:` có `heading` số. Dùng tay quay xe sang **trái** (ngược chiều kim đồng hồ khi nhìn từ trên xuống) khoảng 90 độ, chậm trong 3 đến 5 giây, rồi giữ yên.

*Đạt khi:* trong lúc quay trái, `gz` có `yaw_rate` **dương**, `camera:` `heading` **tăng** (qua ±3,14 thì nhảy sang dấu âm là bình thường), và `estimate:` `heading` tăng theo, không đảo chiều. Đứng yên: `yaw_rate` quanh 0 (đã đo ±0,002 rad/s trên bàn thử).

*Nếu sai dấu* (`gz` dương nhưng `camera:` `heading` giảm): hoặc gz, hoặc hệ tọa độ sàn của PC (`pixel_to_world`) là hệ trái. Cách chữa ở phía Pi là thêm `PI_EKF_GYRO_SIGN=-1` vào `~/.config/robot-pi/main.env`, khởi động lại `main.py`, rồi **làm lại bước này**. Ghi lại rằng đã phải đổi dấu: khi Bộ bám đường được viết, dấu hệ tọa độ sàn cũng ảnh hưởng đến nó.

*Ghi lại:* `PI_EKF_GYRO_SIGN` đang dùng, và đạt hay không.

### Bước 2: dấu của tốc độ bánh (motor tắt): làm TRƯỚC bước 3 và 4

> **Cập nhật 27/12:** firmware đã đảo dấu encoder, `wheel_sign` mặc định là **1**. Đẩy tiến thì `RL`, `RR` phải **cùng dương**, đẩy lùi cùng âm, `v` vẫn dương khi tiến. Phần dưới và bảng "Nếu sai" mô tả firmware cũ (cần `PI_EKF_WHEEL_SIGN=-1`).

**Quyết định tạm thời (người vận hành, không sửa firmware STM32):** khi xe đi tiến, telemetry của **cả hai** bánh sau (`RL`, `RR`) đều **âm**. Pi coi đó là quy ước hiện hành: `wheel_sign` mặc định **−1**, nên EKF tính `v = −(RL + RR) / 2`. Khi dây encoder hoặc firmware được sửa để tiến ra dương, đặt `PI_EKF_WHEEL_SIGN=1` trong `main.env`; không cần đổi mã.

Lý do vẫn phải kiểm: EKF dựa vào việc hai bánh **cùng dấu** khi xe đi thẳng. Nếu một bánh âm một bánh dương thì `RL + RR` ≈ 0, `v` ≈ 0 trong khi xe đang chạy, và phép đo `v` kéo ước lượng đứng lại, chống lại camera. Một thành viên nhóm đã báo hai bánh trái dấu khi đi thẳng, trong khi phép đo gần nhất của người vận hành cho thấy cùng âm; bước này chốt lại bằng số đo.

*Việc làm:* motor **tắt**. Chạy `watch_ekf`. Dùng tay đẩy xe **tiến** (hướng đầu xe, theo hướng Marker xe) khoảng 0,5 m, chậm và thẳng, rồi dừng; sau đó đẩy **lùi** cùng đoạn. Ghi dấu của `RL` và `RR` trong lúc đẩy.

*Đạt khi:* đẩy tiến thì `RL` và `RR` **cùng âm** và cùng cỡ; đẩy lùi thì cả hai dương; `estimate:` `v` **dương** khi tiến (đây là chỗ kiểm `wheel_sign = −1` đã hoạt động). Telemetry bánh là 5 Hz và đã lọc nên số trễ nhẹ so với tay đẩy, đó là bình thường.

*Nếu sai:*

| `RL`, `RR` khi đẩy tiến | Việc làm |
| --- | --- |
| cùng âm | Đúng quy ước tạm thời; không làm gì. |
| cùng dương | Đặt `PI_EKF_WHEEL_SIGN=1`. |
| **trái dấu** | Có một bánh sai dấu thật; EKF không bù được. Phải sửa ở firmware (`encoder_set_inverted` trong `stm32_cube_test/App/Src/app_main.c`) hoặc đổi dây encoder, hoặc dừng dùng tốc độ bánh trong EKF (đặt `PI_EKF_WHEEL_SPEED_NOISE_MPS` rất lớn). |

*Lưu ý quan trọng:*
- **Quay tại chỗ làm RL và RR trái dấu một cách đúng.** Khi một bánh tiến và một bánh lùi thì xe quay. Chỉ coi là lỗi nếu hai bánh trái dấu khi xe đi **thẳng** theo hướng đầu xe.
- **Quy ước âm này chỉ có ở Pi.** Firmware STM32 vẫn coi RPM âm là "lùi". Vòng điều khiển tốc độ P của STM32 (`p on`) dùng đúng dấu RPM của từng bánh làm phản hồi. Nếu tiến đang là âm trong khi mục tiêu tiến là dương thì sai số bị đảo dấu và phản hồi thành **dương**: PWM có thể chạy thẳng tới giới hạn (`limit`). Vì vậy bước 4 chỉ làm với `limit` thấp, bánh kê trên giá, và sẵn sàng `p off` / `stop`.

*Ghi lại:* dấu của `RL` và `RR` khi tiến, và dấu của `v` trong `estimate:`.

### Bước 3: camera mất rồi trở lại (motor tắt)

*Việc làm:* chạy `watch_ekf`, xe nằm trong tầm camera. Bắt đầu quay xe chậm bằng tay sang trái liên tục, rồi trong lúc đang quay, **che Marker xe** (hoặc rút camera) khoảng 2 đến 3 giây, rồi bỏ che ra.

*Đạt khi:* khi che: `camera:` báo không dùng được; `estimate:` có `camera=False`, `camera_age` tăng, và `usable` đổi sang `False` sau khoảng 1 giây (`pose_max_age_ms`). Trong suốt thời gian đó `heading` ước lượng **vẫn tiếp tục tăng mượt** theo gz, không đứng yên, không nhảy. Khi bỏ che: `usable` trở về `True` trong vài trăm mili giây và `heading` không giật mạnh (quan sát bằng mắt; chưa có ngưỡng số).

*Ghi lại:* `usable` đổi sau bao lâu, và có giật khi camera quay lại hay không.

### Bước 4: motor chạy (có log)

**Chỉ làm khi bước 2 đã đạt**, và nhớ cảnh báo về `p on` với dấu RPM âm ở bước 2 (bắt đầu bằng 4a, `limit` thấp). Thực hiện ở **terminal USART1** của STM32; lệnh có trong [stm32_cube_test/App/README.md](../../stm32_cube_test/App/README.md) (mục điều khiển tốc độ P). Hai nhóm: kê bánh lên giá (4a), rồi xe trên sàn trong tầm camera (4b). Giữ `main.py` chạy (nó giữ heartbeat với STM32 và ghi log EKF).

```text
enc off                  tắt dòng log encoder để đọc được các dòng khác
limit 30                 kẹp PWM ở 30% cho lần thử đầu
p target 60 60           bánh trái và phải cùng 60 vòng/phút (khoảng 0,2 m/s với bánh 0,065 m)
p on                     bật điều khiển tốc độ; PWM tăng từ 0 qua ramp
p off                    DỪNG ngay (dùng khi cần dừng)
stop                     dừng ngay, phòng khi cần
```

**4a, bánh trên giá, xe không chạy được:** `p target 60 60`, `p on`, chạy `watch_ekf` khoảng 10 giây, rồi `p off`.
*Đạt khi:* `wheels:` `RL`, `RR` quanh +0,2 m/s và gần nhau; `gz` vẫn quanh 0, không rung. Rung do motor làm gz nhiễu hơn lúc đứng yên (±0,002) là kết quả cần biết: ghi biên độ gz (lớn nhất trừ nhỏ nhất) trong 10 giây. Chưa có ngưỡng; nếu dao động lớn hơn nhiều so với lúc đứng yên, `heading_drift_noise_rad_s` và `gyro_noise_rad_s` có thể phải tăng (bước 6). Ở bước này dòng `estimate:` sẽ bất thường vì bánh báo chạy mà camera thấy xe đứng yên: đó là bình thường, bỏ qua `estimate:`.

**4b, xe trên sàn, trong tầm camera, vùng trống 2 m phía trước:** chạy một lượt ngắn:

```text
p target 60 60           tiến khoảng 2 đến 3 giây, rồi p off
p target -40 40          quay trái tại chỗ 2 đến 3 giây, rồi p off   (nếu xe quay phải, đảo dấu hai số)
```

*Đạt khi:* trong lúc chạy `usable=True` suốt, `gyro=True wheel=True camera=True`, `v` ước lượng sát trung bình `RL` và `RR`, `heading` không rung, và vị trí `x`, `y` chạy theo xe không giật. Ghi lại dòng `estimate:` lúc dừng so với vị trí thật của xe nếu đo được.

Lượt này (và lượt ở 4a) đồng thời được ghi vào log EKF cho bước 5. Chạy thêm một lượt khác tốc độ (ví dụ `p target 30 30` rồi `p target 80 80`) giúp bước 5 đo được độ trễ.

### Bước 5: đo độ trễ pose và chỉnh nhiễu từ log

*Việc làm (Pi, từ thư mục gốc repo):*

```bash
ls -t "${PI_ARUCO_DATA_DIR:-$HOME/.local/share/robot-pi/aruco}/ekf_runs" | head      # lần chạy mới nhất ở đầu
LOG="${PI_ARUCO_DATA_DIR:-$HOME/.local/share/robot-pi/aruco}/ekf_runs/run-<UTC>/ekf.jsonl"
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.replay_ekf "$LOG"
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.replay_ekf "$LOG" --lag-scan
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.replay_ekf "$LOG" --set pose_xy_noise_m=0.03 --set heading_drift_noise_rad_s=0.05
```

Có thể chép file log về PC và chạy cùng lệnh ở đó (cần `PYTHONPATH=RaspberryPi/Workspace` từ thư mục gốc repo).

*Đọc kết quả:* `poses_rejected` và `restarts` nên là 0 hoặc rất nhỏ trong một lượt chạy bình thường (mỗi pose bị loại là một lần cổng nghi ngờ). `rms_xy_m` và `rms_heading_rad` là độ lệch giữa ước lượng và pose camera ngay trước khi nhận pose đó. `--lag-scan` in bảng theo độ trễ giả định; cột `rms_heading_rad` nhỏ nhất chỉ ra **độ trễ pose** (dòng cuối `best pose delay by heading`). Chỉ có nghĩa khi trong lượt chạy xe có đổi tốc độ hoặc tốc độ quay (bước 4b); đứng yên hay vòng tròn đều thì không đo được. `--set` thử giá trị nhiễu khác trên cùng log mà không phải chạy lại xe.

*Ghi lại:* độ trễ tốt nhất (ms), `rms_*`, `poses_rejected`, `restarts` và tên file log. **Bạn quyết định** có cần bù độ trễ pose hay không (mục Out of Scope); Mặc định `pose_delay_ms = 150` đã bù độ trễ. Log mới ghi pose tại lúc nhận và `replay_ekf` tự dịch nó theo cấu hình, nên `--lag-scan` luôn cho độ trễ tuyệt đối cần đặt vào `PI_EKF_POSE_DELAY_MS`; muốn xem lúc không bù, thêm `--set pose_delay_ms=0`.

### Bước 6: thay giá trị tạm bằng số đo

Thử giá trị mới bằng `--set` ở bước 5 trước; khi hài lòng thì đặt thật trong `~/.config/robot-pi/main.env` (mỗi giá trị một dòng `PI_EKF_<TÊN>=<giá trị>`), rồi khởi động lại `main.py`:

```text
PI_EKF_GYRO_SIGN=-1
PI_EKF_POSE_XY_NOISE_M=0.03
PI_EKF_HEADING_DRIFT_NOISE_RAD_S=0.05
PI_EKF_POSE_MAX_AGE_MS=1000
PI_EKF_POSE_DELAY_MS=170
PI_EKF_GATE_CHI2=11.34
PI_EKF_GATE_RESET_COUNT=5
```

Mọi tên và mặc định ở bảng cấu hình trong [ekf-codebase-design.md](../../docs/feature-ekf/ekf-codebase-design.md). Giá trị sai (không phải số dương) làm Pi từ chối khởi động và nói rõ biến nào sai. Sau khi đổi, lặp bước 3 và 4b để xác nhận. Cập nhật mặc định trong `ekf_config.py`, bảng ở tài liệu thiết kế và bỏ nhãn "tạm" ở giá trị nào đã có số đo.

### Bảng ghi kết quả

| Bước | Ngày | Người làm | Đạt? | Ghi chú (số đo, dòng `estimate:` sai, file log) |
| --- | --- | --- | --- | --- |
| 0. PC → Pi → EKF | | | Đạt | |
| 1. Dấu gz so với heading (`PI_EKF_GYRO_SIGN`=1) | | | Đạt | |
| 2. Dấu tốc độ bánh (RL, RR khi tiến, trước/sau khi sửa = ?) | | | | |
| 3. Camera mất rồi trở lại | | | | |
| 4a. Motor chạy, bánh trên giá (biên độ gz = ?) | | | | |
| 4b. Xe chạy trên sàn | | | | |
| 5. Độ trễ pose = ? ms; `rms_xy_m`, `rms_heading_rad` = ? | | | | |
| 6. Giá trị đã đổi | | | | |
