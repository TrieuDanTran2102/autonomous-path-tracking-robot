# Bộ bám đường trên Pi

Bộ bám đường nhận mission (danh sách điểm), đọc **Pose xe** mà PC gửi qua `POST /v1/pose`, rồi mỗi 0,1 giây gửi phần trăm tốc độ hai bánh sau xuống STM32 bằng opcode `0x70`. Mở lại mục "Bộ bám đường" đã tạm hoãn trong [.scratch/overhead-camera-pc/deferred-work.md](../../../.scratch/overhead-camera-pc/deferred-work.md), theo [ADR 0003](../../../docs/adr/0003-pi-runs-path-tracker.md). Chưa có Bộ lập đường: Pi đi thẳng giữa các điểm đã vẽ.

**Chưa chạy trên xe.** Mọi con số mặc định dưới đây chưa được chỉnh trên xe thật; chỉ mới qua test và mô phỏng.

## Thuật toán: quay rồi đi

Quy ước góc giống camera PC: radian, 0 theo trục +x của sân, ngược chiều kim đồng hồ là dương. Quay trái thì bánh trái âm, bánh phải dương.

1. Tới gần điểm hơn `GOAL_TOLERANCE_M` thì chuyển sang điểm kế tiếp; hết điểm thì STOP, trạng thái `DONE`.
2. Lệch hướng lớn hơn `TURN_ENTER_DEG` (25°): **quay tại chỗ** với `TURN_PERCENT`.
3. Lệch dưới `TURN_EXIT_DEG` (10°): **đi thẳng** với `DRIVE_PERCENT`, sửa hướng tối đa ±`STEER_MAX_PERCENT`.
4. Giữa hai ngưỡng thì giữ chế độ đang chạy, để xe không rung qua lại.
5. Còn dưới `SLOW_RADIUS_M` (0,2 m) thì giảm tốc, nhưng không thấp hơn `MIN_PERCENT`.

Mã: [path_follower.py](../robot_pi/follower/path_follower.py) (logic thuần), [mission_runner.py](../robot_pi/follower/mission_runner.py) (luồng chạy).

## Bật và chạy

Trong `~/.config/robot-pi/main.env` trên Pi, thêm `PI_FOLLOWER_ENABLED=1` rồi khởi động lại `main.py`. Khi chưa bật, `START` trả `409 mission_start_unavailable` như trước.

Trên dashboard: **Send mission** → **START**. `START` chỉ được nhận khi Pi đã nhận một mission trong lần chạy này, pose `usable`, liên kết motor còn sống và chưa có mission nào đang chạy. Trước khi chạy, Pi làm STOP → SYNC → START với STM32 và chờ từng bước được xác nhận.

## Khi nào xe dừng

| `reason` | Nguyên nhân |
| --- | --- |
| `mission_complete` | Tới điểm cuối (`state: DONE`) |
| `operator_stop` | Bấm STOP. Bộ bám đường bị chặn **trước khi** STOP được gửi, nên không thể gửi thêm lệnh chạy |
| `pose_unusable` | Mất marker, pose cũ quá `PI_POSE_TIMEOUT_MS`, hoặc PC ngừng gửi |
| `camera_session_changed` | Camera trên PC được mở lại (quy tắc D4) |
| `motor_link_lost` | Mất ACK heartbeat từ STM32 |
| `uart_<lệnh>_<lỗi>` | STM32 từ chối hoặc không trả lời một lệnh |
| `no_progress` | Không lại gần điểm (hoặc không giảm góc lệch) trong `PROGRESS_WINDOW_S` |
| `moving_away_from_waypoint`, `turning_wrong_way` | Thường do chiều bánh sai: xem `LEFT_SIGN`, `RIGHT_SIGN`, `SWAP_SIDES` |
| `mission_timeout` | Quá `MISSION_TIMEOUT_S` |
| `pi_stopping`, `runner_exception` | Pi tắt, hoặc lỗi trong mã |

Sau khi dừng, Pi không tự chạy lại; phải bấm START lần nữa. Xem trạng thái bằng `GET /v1/mission/status`.

## Biến môi trường

Mọi trường của `FollowerConfig` đặt được bằng `PI_FOLLOWER_<TÊN_TRƯỜNG>`, ví dụ `PI_FOLLOWER_DRIVE_PERCENT=12`. Giá trị sai làm Pi từ chối khởi động. Danh sách thường dùng nằm trong [main.env.example](../config/main.env.example). Phần trăm là đơn vị của `0x70`: 100 % = 500 RPM.

## Kiểm tra

- `test/test_path_follower.py`: chiều quay, ngưỡng, chuyển điểm, các lý do dừng, cấu hình.
- `test/test_mission_runner.py`: mô phỏng khép kín với `PoseIntake` thật và STM32 giả: 1 điểm, chữ L, hình vuông, điểm phía sau; mất marker, PC ngừng gửi, đổi phiên camera, mất heartbeat, bấm STOP, UART im, xe kẹt. Mô hình xe (tốc độ theo %, bề rộng, trễ motor, bánh lệch, nhiễu pose) là **giả định của mô phỏng**, không phải số đo.
