# Bộ giả lập Pose xe

Bộ giả lập phát **Pose xe** giả về Pi, có lỗi chủ ý, để nghiệm thu phía Pi (ticket 01 và 02) mà không cần camera. Nó dùng lại `PoseSender` và `PiHttpClient` của PC, nên cũng kiểm tra luôn đường gửi thật. Hợp đồng gói pose là bản tạm, xem [POSE_INTAKE.md](../../RaspberryPi/Workspace/docs/POSE_INTAKE.md).

## Chạy với Pi thật

```powershell
$env:PI_API_TOKEN = "<token trong main.env của Pi>"
cd pc_software
.venv\Scripts\python.exe -m autonomous_robot_pc.pose_simulator `
    --scenario pose_scenarios\normal_30hz.json --host <IP của Pi>
```

| Tham số | Ý nghĩa |
| --- | --- |
| `--scenario FILE` | Bắt buộc, lặp lại được để chạy nhiều kịch bản liên tiếp. |
| `--host`, `--port` | Pi, cổng mặc định 8000. |
| `--token` | Mặc định lấy từ biến môi trường `PI_API_TOKEN`. |
| `--data-root DIR` | Gốc dữ liệu ArUco của Pi nếu đọc được từ máy chạy lệnh (ví dụ chạy trên chính Pi). Có thì phần `files` của kịch bản được kiểm; không có thì phần đó được bỏ qua và ghi chú trong báo cáo. |
| `--report FILE` | Ghi báo cáo JSON. |
| `--fixed-ids` | Giữ nguyên `camera_session_id` ghi trong kịch bản (`sim-a`, `sim-b`). Mặc định bộ giả lập thêm hậu tố ngẫu nhiên (`sim-a-3f2a1c`) vào mọi id mỗi lần chạy, vì Pi nhớ phiên đã `ENDED` hoặc bị thay: chạy lại cùng id sẽ bị 409. Với hậu tố, chạy lại hay chạy nhiều kịch bản trong một lệnh không cần khởi động lại Pi. |

Trong `expect`, `fields` và `body_text` của kịch bản, `$A`, `$B`... là `camera_session_id` thật của phiên đó, nên kịch bản không phụ thuộc vào hậu tố.

Mã thoát: `0` mọi kịch bản qua, `1` có bước sai, `2` kịch bản hoặc tham số sai.

Bộ giả lập không điều khiển được mạng hay tiến trình của Pi. Kịch bản `network_loss` (khai báo `"requires": ["set_network"]`) và `pi_restart` (`["restart_pi"]`) vì vậy chỉ chạy trong test tự động; với Pi thật chúng được báo `SKIP` nguyên kịch bản và không làm hỏng mã thoát. Muốn thử hai trường hợp đó trên Pi thật, người vận hành rút mạng hoặc khởi động lại Pi bằng tay rồi đối chiếu `GET /v1/pose`.

Bộ giả lập kết thúc bằng cách đóng mọi `PoseSender`, nên gọi `/v1/pose/end` cho các phiên đã mở. Kịch bản chạy bằng giờ thật (`wait` ngủ thật), vài kịch bản mất khoảng 5 giây.

## Số đo

Báo cáo in và ghi `latency` (số mẫu, trung vị, p95, tối đa) và `dropped` (mẫu bị bỏ vì có mẫu mới hơn đến trong lúc request trước còn bay). Độ trễ là **thời gian một lần POST từ lúc gửi đến lúc nhận phản hồi**, không phải một chiều, vì đồng hồ PC và Pi không đồng bộ. Các kịch bản gửi từng mẫu một (chờ xong mới gửi mẫu kế) nên `dropped` luôn là 0; số đo tốc độ gửi thật qua Wi-Fi là việc của người vận hành.

## Kịch bản

File JSON trong [pose_scenarios/](../pose_scenarios/). Mỗi kịch bản gồm `name`, `description`, `sessions` (tên → `camera_session_id`) và `steps`:

| `do` | Tham số | Việc làm |
| --- | --- | --- |
| `open` | `session` | Mở `PoseSender` cho phiên đó. |
| `send` | `session`, `count`, `rate_hz`, `motion`, `status` | Gửi `count` mẫu qua `PoseSender`. |
| `post` | `session`, `seq`, `status`, `fields`, `pad_bytes`, `body_text`, `token`, `expect` | Gửi một gói thô để tiêm lỗi. `seq` là số hoặc `last`, `last+N`, `last-N` so với `seq` mới nhất của `PoseSender` cùng phiên. `expect` mặc định `{"ok": true}`; các khóa có thể dùng: `ok`, `error` (mã `error` của Pi), `kind` (`PiError.kind`), `duplicate`. |
| `end` | `session`, `expect` | Gọi `/v1/pose/end` trực tiếp, không qua `PoseSender`. |
| `close` | `session` | Đóng `PoseSender` (gọi end một lần). |
| `wait` | `seconds` | Cho thời gian trôi. |
| `network` | `up` | Mất hoặc có mạng (chỉ trong test tự động; kịch bản phải khai báo `requires`). |
| `restart_pi` | | Pi khởi động lại (như trên). |
| `expect` | `pose`, `sender`, `files` | `pose`: so với `GET /v1/pose`, khóa dạng `latest.seq`, giá trị có thể là `{"min": …, "max": …}` hoặc `{"delta": n}` (giá trị lúc bắt đầu kịch bản cộng n; dùng cho `camera_session_epoch` vì Pi không nhất thiết vừa khởi động). `sender`: trạng thái POSE LINK của từng phiên. `files`: `lines` và các trường của `session.json`. |

`motion` là `stationary` (`x_m`, `y_m`, `heading_rad`), `line` (thêm `speed_mps`) hoặc `circle` (`cx_m`, `cy_m`, `radius_m`, `speed_mps`, `angle0_rad`).

| Kịch bản | Kiểm tra |
| --- | --- |
| `normal_30hz` | 60 mẫu VALID ở 30 Hz: usable, ghi đủ file. |
| `marker_missing_and_pose_lost` | `MARKER_MISSING` và `POSE_LOST` làm `usable` sai ngay; mọi mẫu được ghi. |
| `seq_faults` | `seq` trùng (200, bỏ qua), cũ và đảo thứ tự (409), nhảy tới (nhận). |
| `session_replaced` | Phiên mới thay phiên cũ, gói đến muộn của phiên cũ bị 409, phiên cũ không tự giành lại. |
| `end_of_session` | `/v1/pose/end`, 409 `session_ended` sau đó, phiên mới vẫn mở được. |
| `silence_expires` | Hết `usable` sau 300 ms, `EXPIRED` sau 2 s, quay lại cùng phiên không tăng epoch. |
| `network_loss` | POSE LINK `RETRYING` rồi `SENDING`, cùng phiên, `seq` có khoảng trống. |
| `pi_restart` | Pi mất phiên, PC gửi tiếp cùng id thì phiên mở lại, file ghi nối. |
| `bad_token` | 401 và Pi không mở phiên nào (epoch không đổi). |
| `malformed_bodies` | Body quá lớn, JSON hỏng, `NaN`, `Infinity`, `1e999`, schema lạ, status lạ. |

Các kịch bản thời gian (`wait`, hết hạn) nhắm vào ngưỡng mặc định `pose_timeout_ms` = 300 và `pose_session_expiry_ms` = 2000. Nếu Pi đổi hai ngưỡng này, sửa lại các số trong kịch bản.

## Test tự động

`tests/test_pose_simulator.py` chạy từng file kịch bản với `PiHttpServer`, `PoseIntake` và `PoseStore` thật của Pi trong tiến trình, cổng ngẫu nhiên, thư mục dữ liệu tạm và đồng hồ giả (`wait` chỉ làm đồng hồ giả nhảy, không ngủ thật). Không cần Pi, camera hay mạng. Xem `pc_software/tests/` và chạy `pytest tests/test_pose_simulator.py`.
