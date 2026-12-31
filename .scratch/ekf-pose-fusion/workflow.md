# Quy trình Bộ lọc vị trí (EKF): ticket 01 → 06

Tài liệu này nối **thứ tự, đầu vào, đầu ra và việc người vận hành cần làm** cho sáu ticket của [spec.md](spec.md). **Trạng thái (2026-12-26):** ticket 01 đến 05 đã triển khai và qua test bằng dữ liệu tổng hợp; ticket 06 đã viết tài liệu (còn tạo lại sơ đồ Archify sau khi commit). **Chưa có phép thử nào trên xe thật**; các việc đó nằm ở mục "Việc còn lại cho người vận hành" cuối spec. Quyết định gốc ở [ADR 0006](../../docs/adr/0006-ekf-on-pi-gz-as-input-wheel-speed-only.md).

```text
01 Pose intake lộ từng mẫu ──────────────┐
                                         ├──→ 04 Vòng lọc + route ──→ 05 Log + phát lại ──→ 06 Tài liệu
02 Lõi lọc (gz + camera) ──→ 03 Lõi: bánh,│
   nguồn thiếu, cổng, phục hồi ───────────┘
```

Ticket 01 và 02 độc lập, làm song song được. Ticket 03 cần 02. Ticket 04 cần 01 và 03.

Lệnh test (từ thư mục gốc, `PYTHONPATH` gồm thư mục gốc và `RaspberryPi/Workspace`):

```bash
python -m pytest RaspberryPi/Workspace/test/test_pose_intake.py RaspberryPi/Workspace/test/test_ekf_core.py \
  RaspberryPi/Workspace/test/test_ekf_sources.py RaspberryPi/Workspace/test/test_ekf_config.py \
  RaspberryPi/Workspace/test/test_ekf_runner.py RaspberryPi/Workspace/test/test_ekf_log.py \
  RaspberryPi/Workspace/test/test_endpoints_doc.py RaspberryPi/Workspace/test/test_pi_lifecycle.py
```

Phát lại log: `python -m robot_pi.diagnostics.replay_ekf <ekf.jsonl> [--set tên=giá_trị] [--lag-scan]`. Route: `GET /v1/pose/estimate`.

## Ticket 01: Pi lộ từng pose camera cho EKF

[Ticket 01](issues/01-pose-intake-sample-buffer.md)

**Đầu vào:** `PoseIntake` hiện có ([pose_intake.py](../../RaspberryPi/Workspace/robot_pi/pose/pose_intake.py)).

**Đầu ra:** bộ đệm vòng các mẫu `VALID` với `sample_id` không dùng lại, `received_at`, `camera_session_epoch`; hàm `samples_since`. `GET /v1/pose` không đổi.

**Bạn làm sau khi có mã:** đọc giao diện `samples_since` có đủ cho Bộ bám đường sau này không, và xác nhận 128 mẫu là cỡ tạm hợp lý (khoảng 4 giây ở 30 Hz).

**Check trước khi sang ticket 04:** test mới qua, `test_pose_http.py` và test `PoseIntake` hiện có vẫn qua.

## Ticket 02: Lõi lọc dự đoán bằng gz, cập nhật bằng pose

[Ticket 02](issues/02-ekf-core-gyro-camera.md)

**Đầu vào:** mô hình trong spec; mẫu cấu hình theo `pose_config.py`.

**Đầu ra:** `robot_pi/ekf/` với lõi thuần Python chuẩn (không numpy), cấu hình nhiễu và hệ số dấu gz, test bằng mô phỏng xe giả.

**Bạn làm sau khi có mã:** xem danh sách giá trị nhiễu mặc định; đây là chỗ rẻ nhất để đổi tên hay mặc định. Chưa cần phần cứng.

**Check trước khi sang ticket 03:** test lõi qua; heading liên tục khi mất camera trong mô phỏng.

## Ticket 03: Tốc độ bánh, nguồn thiếu, cổng loại, tự phục hồi

[Ticket 03](issues/03-ekf-wheel-speed-sources-recovery.md)

**Đầu vào:** ticket 02.

**Đầu ra:** cập nhật `v` từ `(RL + RR) / 2`, cờ và quy tắc cho từng nguồn thiếu, cổng Mahalanobis, khởi tạo lại sau 5 pose bị loại, `usable` theo 1000 ms.

**Bạn làm sau khi có mã:** xác nhận ba ngưỡng tạm (1000 ms, 11,3, 5 mẫu) là điểm khởi đầu chấp nhận được.

**Check trước khi sang ticket 04:** test lõi qua, kể cả các tình huống nguồn thiếu và phục hồi.

## Ticket 04: Vòng lọc trong pi_service và route

[Ticket 04](issues/04-ekf-runner-http-route.md)

**Đầu vào:** ticket 01 và 03; `UartProtocol.imu_samples_since`, `TelemetryAssembler` hiện có.

**Đầu ra:** component vòng lọc 50 Hz; `GET /v1/pose/estimate`; mục trong `ENDPOINTS.md`.

**Bạn làm sau khi có mã:** khi có Pi thật, gửi pose bằng bộ giả lập PC (`pose_simulator`) và xem route trả ước lượng; ghi lại tình huống bạn thử. Lệnh cụ thể ghi vào ticket khi mã tồn tại.

**Check trước khi sang ticket 05:** test với nguồn và đồng hồ giả qua, `test_endpoints_doc.py` qua, các test Pi cũ vẫn qua.

## Ticket 05: Log chỉnh nhiễu và công cụ phát lại

[Ticket 05](issues/05-ekf-tuning-log-replay.md)

**Đầu vào:** ticket 04.

**Đầu ra:** log JSONL có giới hạn dung lượng ngoài cây mã, công cụ phát lại trong `robot_pi/diagnostics/`.

**Bạn làm sau khi có mã:** chạy xe thật với log bật, phát lại log, đọc tóm tắt để chỉnh nhiễu và đo độ trễ pose. Số đo này quyết định có cần bù trễ hay không.

**Check trước khi sang ticket 06:** test log và phát lại qua, vòng lọc vẫn chạy khi ghi file lỗi.

## Ticket 06: Tài liệu và nghiệm thu phần cứng

[Ticket 06](issues/06-ekf-docs-hardware-acceptance.md)

**Đầu vào:** mã đã hoàn tất của ticket 01 đến 05, đã commit.

**Đầu ra:** `docs/feature-ekf/ekf-codebase-design.md`, `SOURCE_MAP.md` và sơ đồ Archify cập nhật, mục "Việc còn lại" trong `spec.md`.

**Bạn làm sau khi có mã:** thực hiện danh sách phần cứng: dấu gz so với heading, `RL + RR` dương khi tiến, độ sạch của gz và tốc độ bánh khi motor chạy, đo độ trễ pose, thay các ngưỡng tạm bằng số đo.

**Hoàn tất khi:** tài liệu và sơ đồ chỉ chứa dẫn chứng đã xác minh trên mã đã commit.
