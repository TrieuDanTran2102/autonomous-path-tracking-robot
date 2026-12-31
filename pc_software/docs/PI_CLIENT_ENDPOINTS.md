# PC gọi route nào trên Pi

`PiHttpClient` ([http_client.py](../src/autonomous_robot_pc/communication/http_client.py)) là nơi duy nhất PC gửi HTTP tới Pi, qua cổng 8000. Bảng dưới liệt kê mọi route nó gọi, hàm nào gọi và ai dùng hàm đó. Phía Pi (route, token, mã lỗi) nằm ở [ENDPOINTS.md](../../RaspberryPi/Workspace/docs/ENDPOINTS.md). Test [test_pi_client_endpoints_doc.py](../tests/test_pi_client_endpoints_doc.py) so bảng này với mã client và kiểm mỗi route PC gọi đều có trong bảng của Pi.

| Hàm của `PiHttpClient` | Method | Route | Ai gọi | Ghi chú |
| --- | --- | --- | --- | --- |
| `ping` | GET | `/v1/ping` | `connection_panel.py`: **Test connection** và ping định kỳ của PI LINK | Server không đòi token cho route này, nên chỉ cho biết mạng thông, **không** chứng tỏ token đúng. |
| `read_status` | GET | `/v1/status` | `gui.py` `_poll_motor_status`: MOTOR LINK | Có token. Chỉ đọc `motor_link`. |
| `read_motor_telemetry` | GET | `/v1/telemetry/motors` | `gui.py` `_poll_motor_telemetry` | 204 là chưa có mẫu. |
| `send_mission` | POST | `/v1/mission` | `gui.py` **Send mission** | Kèm `X-Mission-SHA256`. |
| `list_mission_runs` | GET | `/v1/mission/runs` | `mission_reports.sync_mission_reports`: lệnh `python -m autonomous_robot_pc.mission_reports` và bộ đồng bộ nền của `gui.py` | Danh sách lượt chạy đã có báo cáo trên Pi, mới nhất trước. |
| `read_mission_run`, `download_mission_file` | GET | `/v1/mission/runs/<run_id>` | `mission_reports.sync_mission_reports`, cho từng lượt chưa lưu | Không query: danh sách file kèm kích thước và SHA-256. Có `?file=<tên>`: tải một file (CSV, waypoint, SVG, JSON). File được kiểm kích thước và SHA-256 rồi mới đổi tên thư mục vào `mission_reports/<run_id>/`. |
| `send_command` | POST | `/v1/commands` | `gui.py` các nút ARM, START, STOP | Với Pi thật chỉ STOP được nhận. |
| `_wait_for_stop` | GET | `/v1/commands/<command_id>` | `send_command`, chỉ sau khi STOP được nhận | Hỏi lại kết quả STOP trong giới hạn thời gian ngắn. |
| `post_pose_raw` | POST | `/v1/pose` | `PoseSender` (qua `post_pose`), mỗi mẫu một request; `pose_simulator` gọi thẳng để tiêm lỗi | Hợp đồng tạm. `post_pose` đổi mẫu thành JSON rồi gọi hàm này. |
| `end_pose_session` | POST | `/v1/pose/end` | `PoseSender.close`, đúng một lần khi đóng camera; `pose_simulator` | Lỗi bị bỏ qua, không chặn việc đóng. |
| `read_pose` | GET | `/v1/pose` | **Chỉ** `pose_simulator` để đối chiếu; dashboard không gọi | |
| `echo` | POST | `/v1/echo` | Không có nơi nào trong dashboard (nút Send text đã bỏ); chỉ để chẩn đoán | Hàm duy nhất kiểm token mà không động tới dữ liệu. |

## `PoseSender` (dashboard gửi pose)

- Một `PoseSender` cho mỗi phiên camera, một request đang bay; mẫu chưa gửi bị thay bằng mẫu mới hơn. `PoseUplink` ([pose_uplink.py](../src/autonomous_robot_pc/communication/pose_uplink.py)) tạo và đóng chúng.
- Mỗi mẫu là một `POST /v1/pose`; khi đóng camera là một `POST /v1/pose/end`. Dashboard không `GET /v1/pose`.
- Client được tạo từ IP và token lúc mở camera. Sửa IP hoặc token khi camera đang mở thì dashboard đổi client của bộ gửi sau khoảng 0,4 giây, giữ nguyên phiên và `seq`.
- Lỗi và POSE LINK: 401 là `UNAUTHORIZED` (dừng; sửa token thì gửi tiếp); 409 `session_superseded` hoặc `stale_seq` là `SUPERSEDED` (dừng, chỉ người vận hành mở lại camera mới lấy lại phiên); timeout, không tới được Pi hoặc 5xx là `RETRYING` (chỉ giữ mẫu mới nhất, `seq` vẫn tăng); 400 là mẫu bị Pi chê, đếm rồi bỏ.

## Mã lỗi phía PC

`PiError.kind`: `unreachable`, `timeout`, `unauthorized` (401), `forbidden` (403), `bad_request` (400, 409, 413, 422), `server_error` (5xx), `bad_response`, `bad_config`. Riêng hai route pose, `session_superseded`, `session_ended`, `stale_seq` và `pose_rejected` được tách ra từ mã lỗi trong body.

## Route đã bỏ

`read_camera_frame`, `read_aruco_observations`, `capture_image`, `read_captured_image` và các route `/v1/camera/*` đã bị xóa cùng camera Pi (quyết định D25). Ảnh không bao giờ rời PC.
