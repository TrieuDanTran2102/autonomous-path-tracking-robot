# 05: Log chỉnh nhiễu và công cụ phát lại

**What to build:** Ghi lại đầu vào thô và ước lượng của Bộ lọc vị trí ra file ngoài cây mã nguồn, để chỉnh nhiễu và đo độ trễ pose ngoại tuyến mà không cần chạy lại xe. Thêm một công cụ phát lại log qua lõi lọc.

**Parent:** [spec.md](../spec.md)

**Blocked by:** [04](04-ekf-runner-http-route.md) — có vòng lọc và dữ liệu thật để ghi.

**Status:** ready-for-agent

- [x] Một bộ ghi JSONL theo mẫu `PoseStore`: có giới hạn dung lượng một lần chạy và số lần chạy giữ lại (hằng số tạm, chưa đo), mọi lỗi ghi file được nuốt và ghi log một lần theo chuyển trạng thái, **không bao giờ làm lọc lỗi hay chậm vòng 50 Hz**. Thư mục cạnh `pose_sessions/` dưới thư mục dữ liệu ArUco hiện có, ngoài repo.
- [x] Mỗi dòng có loại (`gyro`, `wheel`, `pose`, `estimate`), `received_at` (đồng hồ Pi) và đầu vào thô của loại đó: gz (rad/s), `RL` và `RR` (m/s), pose (`x_m`, `y_m`, `heading_rad`, `quality`, `camera_session_epoch`). Dòng `estimate` ghi ở 10 Hz: ước lượng, `sources`, `usable`, và σ của x, y, θ, v (chỉ trong log, không trên HTTP). Sự kiện khởi tạo lại và cổng loại pose ghi thành dòng riêng.
- [x] Công cụ phát lại (một script trong `robot_pi/diagnostics/`, theo mẫu `replay_aruco_pose.py`): đọc một file log, cấp các đầu vào theo `received_at` vào lõi lọc với một cấu hình nhiễu bên ngoài, và in tóm tắt (độ lệch giữa ước lượng và pose camera, số lần khởi tạo lại, số pose bị loại). Chạy không cần Pi hay phần cứng.
- [x] Test: giới hạn dung lượng, bộ ghi lỗi cố ý (opener hỏng) mà vòng lọc vẫn chạy, và phát lại một log tổng hợp ra đúng kết quả đã biết. Test của 04 vẫn qua.

## Ghi chú khi triển khai

- Giới hạn tạm: 50 MB mỗi lần chạy, giữ 5 lần chạy; thư mục `ekf_runs/run-<UTC>/ekf.jsonl` cạnh `pose_sessions/`.
- `--lag-scan` chỉ đo được độ trễ pose khi xe đổi tốc độ hoặc tốc độ quay. Ở vòng tròn đều hay đứng yên, độ trễ bị hấp thụ vào vị trí khởi tạo của lọc nên không thấy được (đã kiểm bằng test). Cột heading cho cực tiểu sắc, cột vị trí thì không.
