# Endpoint của Pi

Bảng này liệt kê mọi route mà [http_server.py](../robot_pi/api/http_server.py) nhận. Pi dùng HTTP/1.0 trên cổng 8000, mỗi request một kết nối, và trả JSON trừ khi ghi khác. Token là `Authorization: Bearer <PI_API_TOKEN>`; sai hoặc thiếu token trả `401 unauthorized`. Test [test_endpoints_doc.py](../test/test_endpoints_doc.py) so bảng với mã: thêm hoặc bỏ route trong `http_server.py` mà không sửa bảng này thì test đỏ.

**Trạng thái:** `in use` là đường dashboard đang dùng; `provisional` là hợp đồng tạm, tên trường có thể đổi sau khi chạy với camera thật; `debug` chỉ để kiểm tra kết nối.

| Method | Route | Cần token | Lỗi chính | Trạng thái | Ghi chú |
| --- | --- | --- | --- | --- | --- |
| GET | `/v1/ping` | no | | in use | `{"ok": true, "pi_time_ms": ...}`. Chỉ kiểm tra mạng; **không** kiểm tra token. |
| GET | `/v1/status` | yes | 401 | in use | `{"motor_link": {"online", "heartbeat_ack_age_ms"}}`. Chỉ còn `motor_link`; `camera_link` đã bị gỡ. |
| GET | `/v1/telemetry/motors` | yes | 401 | in use | 200 kèm `sample_id`, `age_ms` và `wheel_speed_mps` (m/s; RL, RR là số thực, FL, FR là `null`) khi ACK heartbeat còn mới; 204 khi chưa có mẫu. |
| GET | `/v1/telemetry/imu` | yes | 401 | provisional | 200 kèm `sample_id`, `age_ms`, `state` (2 = sẵn sàng) và `yaw_rate_rad_s` (rad/s, dương = xe quay trái) khi ACK heartbeat còn mới; 204 khi chưa có mẫu, MPU vắng/đang hiệu chuẩn hoặc mẫu cuối cũ hơn 200 ms. Thời gian lấy mẫu là lúc Pi nhận khung (STM32 không gửi timestamp). Dành cho EKF; dashboard chưa dùng. |
| POST | `/v1/mission` | yes | 400 `hash_mismatch`, `invalid_json`, `at_least_two_waypoints_required`, `invalid_waypoint_index`, `invalid_waypoint_coordinates`, `invalid_target_speed`; 413 `too_large` (256 KiB); 500 `mission_storage_failed`; 503 `mission_store_unavailable` | in use | Cần header `X-Mission-SHA256`. Mission được lưu, chưa tự chạy. |
| POST | `/v1/commands` | yes | 400 `invalid_json`, `invalid_command`; 409 `mission_start_unavailable` (START khi `PI_FOLLOWER_ENABLED=0`), `no_mission`, `pose_unusable`, `ekf_unavailable`, `ekf_stalled`, `motor_link_offline`, `mission_running`, `drive_busy` (START), `arm_unsupported` (ARM), hoặc lỗi từ UART khi STOP; 503 `uart_unavailable`, `command_backend_unavailable` | in use | Lệnh `ARM`, `START`, `STOP`. `STOP` được nhận (202, kèm `command_id`) và luôn dừng Bộ bám đường trước. `START` chạy mission vừa nhận khi `PI_FOLLOWER_ENABLED=1` (202, `mission_state: STARTING`); theo dõi bằng `GET /v1/mission/status`. `ARM` chưa có backend. |
| GET | `/v1/mission/status` | yes | 401; 503 `mission_runner_unavailable` | provisional | Trạng thái Bộ bám đường: `state` (`IDLE`, `STARTING`, `RUNNING`, `DONE`, `STOPPED`), `reason`, `waypoint_index`, `mode`, `last_command`, `stop_confirmed`, `mission_ready`, `enabled`, `pose_source` (`ekf` hoặc `camera`), `camera_age_ms`. Xem [PATH_FOLLOWER.md](PATH_FOLLOWER.md). |
| GET | `/v1/mission/runs` | yes | 401; 503 `mission_runs_unavailable` | provisional | `{"runs": [run_id, ...]}`: tối đa 50 lượt đã kết thúc và đã có báo cáo, mới nhất trước. Một lượt chỉ xuất hiện sau khi mọi file của nó đã ghi xong. Xem [PATH_FOLLOWER.md](PATH_FOLLOWER.md). |
| GET | `/v1/mission/runs/<run_id>` | yes | 401; 404 `run_not_found`, `run_file_not_found`, `not_found`; 503 `mission_runs_unavailable` | provisional | Không có query: `{"run_id", "files": [{"name", "size", "sha256"}]}`. Có `?file=<tên>`: trả nguyên byte của file đó (`<run_id>.csv`, `<run_id>_waypoints.csv`, `<run_id>.svg`, `<run_id>_report.json`); tên khác bị 404. |
| GET | `/v1/commands/<command_id>` | yes | 401; 404 `command_result_not_found` | in use | Kết quả của lệnh `STOP` đã nhận. |
| POST | `/v1/pose` | yes | 400 `invalid_json`, `non_finite`, `invalid_schema`, `unsupported_schema`; 409 `session_superseded`, `session_ended`, `stale_seq`; 413 `too_large`; 503 `pose_unavailable` | provisional | Một mẫu Pose xe. `seq` trùng thì 200 kèm `"duplicate": true`. Chi tiết: [POSE_INTAKE.md](POSE_INTAKE.md). |
| POST | `/v1/pose/end` | yes | 400 `invalid_json`, `invalid_schema`; 409 `session_superseded`; 413 `too_large`; 503 `pose_unavailable` | provisional | PC đóng camera: phiên chuyển sang `ENDED`. |
| GET | `/v1/pose` | yes | 401; 503 `pose_unavailable` | provisional | Trạng thái phiên và mẫu mới nhất, kèm `usable`. Danh sách trường đã được duyệt (2026-12-25); ngưỡng thời gian là giá trị chưa đo. |
| POST | `/v1/drive` | yes | 400 `invalid_json`, `invalid_body`, `invalid_action`, thời gian ngoài 0,2–10 giây; 403 `local_only`; 409 `drive_busy`, `mission_running`; 500 `drive_log_failed`; 503 `uart_unavailable` | in use | Chỉ nhận từ chính Pi (loopback), dùng bởi [drive.py](DRIVE.md). Body `{"action", "duration_s"}`; `action` là `forward`, `reverse`, `rotate-left`, `rotate-right`, `stop`. Trả 202 kèm `run_id`. |
| GET | `/v1/drive` | yes | 401; 403 `local_only`; 503 `uart_unavailable` | in use | `{"run_id", "state", "result"}` của lượt chạy gần nhất. |
| GET | `/v1/pose/estimate` | yes | 401 | provisional | Pose ước lượng của Bộ lọc vị trí (EKF hợp nhất pose camera, gz và tốc độ bánh). 200 kèm `x_m`, `y_m`, `heading_rad`, `v_mps`, `usable`, `age_ms` (tuổi lần dự đoán gần nhất), `camera_age_ms` (tuổi lần cập nhật camera gần nhất) và `sources` (`gyro`, `wheel`, `camera`: còn mới hay không). 204 khi chưa có pose `VALID` đầu tiên. `usable` đúng khi lần cập nhật camera cuối không quá 1000 ms; **khác** `usable` của `GET /v1/pose`, vốn đòi mẫu mới trong 300 ms. Các ngưỡng và nhiễu là giá trị tạm, chưa đo. Không trả σ. |
| POST | `/v1/echo` | yes | 400 `bad_request` | debug | Trả lại trường `text`; dùng để kiểm tra token. |

Mọi route `POST` còn có thể trả `400 invalid_content_length`, `400 incomplete_body` và `408 body_timeout`. Body vượt 4096 byte (mission: 256 KiB) trả `413 too_large`. Route lạ trả `404 not_found`.

## Route đã bỏ

Các route camera Pi `/v1/camera/frame`, `/v1/camera/aruco`, `/v1/camera/captures` và `/v1/camera/captures/<session>/<capture>/image` **không còn** (quyết định D25: camera nối với PC, Pi chỉ nhận pose). Gọi chúng nhận `404 not_found`. Mã cũ nằm ở tag git `pre-prune-pi-camera`.

## Liên kết

- [POSE_INTAKE.md](POSE_INTAKE.md): hợp đồng `POST /v1/pose`, `POST /v1/pose/end`, `GET /v1/pose`, phiên camera, ngưỡng thời gian, ghi file.
- [SIMULATOR.md](SIMULATOR.md): kiểm tra `mission`, `commands` và `telemetry` với STM32 giả lập.
- [POSE_SIMULATOR.md](../../../pc_software/docs/POSE_SIMULATOR.md): bộ giả lập PC phát pose giả (có lỗi chủ ý) tới Pi.
- [ARUCO_CAMERA_POSE.md](ARUCO_CAMERA_POSE.md): công cụ ngoại tuyến đọc ảnh đã lưu từ trước, không liên quan route nào ở trên.
- [pc_software/docs/PI_CLIENT_ENDPOINTS.md](../../../pc_software/docs/PI_CLIENT_ENDPOINTS.md): phía PC gọi route nào, bằng hàm nào.
