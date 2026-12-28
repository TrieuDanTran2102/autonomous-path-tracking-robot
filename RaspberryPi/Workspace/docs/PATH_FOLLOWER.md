# Bộ bám đường trên Pi

Bộ bám đường nhận mission (danh sách điểm), đọc **Pose xe** mà PC gửi qua `POST /v1/pose`, rồi mỗi 0,1 giây gửi phần trăm tốc độ hai bánh sau xuống STM32 bằng opcode `0x70`. Mở lại mục "Bộ bám đường" đã tạm hoãn trong [.scratch/overhead-camera-pc/deferred-work.md](../../../.scratch/overhead-camera-pc/deferred-work.md), theo [ADR 0003](../../../docs/adr/0003-pi-runs-path-tracker.md). Chưa có Bộ lập đường: Pi đi thẳng giữa các điểm đã vẽ.

**Chưa chạy bám đường trên xe.** Tốc độ mặc định lấy từ lần thử bàn ngày 26/12: dưới khoảng 20 % (100 RPM) bộ P của STM32 (Kp 0,008 lúc đó) không cho đủ PWM để bánh bắt đầu quay. Ngày 27/12 Kp mặc định đổi lên 0,02 vì với 0,008 xe không xoay tại chỗ được trên sàn; chỉnh thêm bằng ô Kp trên `motor_web`. Các số khác mới qua test và mô phỏng.

## Đầu vào và đầu ra

```
PC (camera + dashboard)            Raspberry Pi                      STM32
Mission: danh sách điểm ──────────► MissionRunner ── 0x70 (L %, R %) ──► motor
Pose: x, y, heading (~30 Hz) ─────► EKF 50 Hz ─► PathFollower (10 Hz)
                                       ▲      ◄── gyro gz 50 Hz, tốc độ bánh sau 5 Hz
START / STOP ─────────────────────►               ◄── ACK + heartbeat ──
```

| | Nội dung | Đơn vị |
| --- | --- | --- |
| Vào: mission | `POST /v1/mission`, `waypoints: [{x_m, y_m}, ...]`, đi lần lượt | mét, khung sân |
| Vào: pose | `POST /v1/pose` từ PC: `x_m`, `y_m`, `heading_rad` | mét, radian |
| Vào: gyro, bánh | MPU6050 và encoder trên STM32, gửi qua UART, EKF dùng | rad/s, m/s |
| Vào: lệnh | `START`, `STOP` qua `POST /v1/commands` | |
| Ra: tốc độ | `0x70` mỗi 0,1 s, rồi `0x71` bật điều tốc một lần | % của 500 RPM, -100..100 |
| Ra: trạng thái | `GET /v1/mission/status` | |

## Nguồn pose: EKF hoặc camera

`PI_FOLLOWER_POSE_SOURCE` chọn pose mà xe bám theo. Đổi xong phải khởi động lại `main.py`.

| Giá trị | Xe bám theo | Khi camera mất hình |
| --- | --- | --- |
| `ekf` (mặc định) | Pose ước lượng của EKF: camera, gyro và tốc độ bánh, có bù độ trễ camera 170 ms | Đi tiếp nếu **cả** gyro và tốc độ bánh còn mới, tối đa 1000 ms kể từ pose camera cuối (`PI_EKF_POSE_MAX_AGE_MS`). Thiếu một trong hai thì dừng sau 300 ms như `camera` |
| `camera` | Pose camera gốc | Dừng khi pose cũ quá 300 ms (`PI_POSE_TIMEOUT_MS`) |

`START` luôn đòi pose camera còn mới. Dấu của tốc độ bánh phải đúng: đẩy xe tiến thì `watch_ekf` phải báo `v` dương. Firmware từ 27/12 cho encoder dương khi tiến nên `PI_EKF_WHEEL_SIGN` mặc định là 1; firmware cũ hơn cần `-1`.

## Thuật toán: quay rồi đi

Quy ước góc giống camera PC: radian, 0 theo trục +x của sân, ngược chiều kim đồng hồ là dương. Quay trái thì bánh trái âm, bánh phải dương.

Mỗi chu kỳ 0,1 s, với pose `(x, y, θ)` và điểm đích hiện tại `(xt, yt)`:

```
d   = sqrt((xt - x)^2 + (yt - y)^2)           # khoảng cách tới điểm
e   = wrap(atan2(yt - y, xt - x) - θ)         # góc lệch, trong (-180°, 180°]
```

1. **Tới điểm:** `d < GOAL_TOLERANCE_M` (0,08 m) thì chuyển sang điểm kế tiếp; hết điểm thì STOP, trạng thái `DONE`.
2. **Chọn chế độ, có trễ (hysteresis):**
   - đang DRIVE mà `|e| > TURN_ENTER_DEG` (25°) thì chuyển TURN;
   - đang TURN mà `|e|` nhỏ hơn ngưỡng thoát thì kết thúc quay (ngưỡng thoát: bước 2a bên dưới);
   - giữa 10° và 25° thì giữ chế độ cũ, để xe không giật qua lại.

   **2a. Thoát quay sớm một góc trôi, học theo từng lần quay.** Sau lệnh dừng quay, xe còn xoay thêm do đường dốc PWM của firmware (PWM đang ±100 % và giảm 3,0/giây). Góc trôi đo trên 51 lần quay ngày 28/12 gần như cố định, khoảng 21–29°, không tỉ lệ với tốc độ xoay (ω từ 32 đến 137°/giây). Vì vậy bộ bám đường kết thúc quay khi
   ```
   |e| < max(TURN_EXIT_DEG, C[chiều quay])
   ```
   với điều kiện xe đã thật sự xoay về phía đích (`ω_về_đích ≥ TURN_COAST_RATE_DEG_S`, 10°/giây); chưa xoay thì vẫn dùng ngưỡng 10°, để một lệnh quay ngắn không bị cắt khi bánh chưa lăn. `C` bắt đầu từ `TURN_COAST_DEG` (25°), riêng cho từng chiều.

   Sau mỗi lần quay (khi SETTLE kết thúc), Pi đo góc đã trôi thật `coast = heading_sau − heading_lúc_thoát` và cập nhật
   ```
   C ← clamp(C + TURN_COAST_GAIN * clamp(coast − |e_lúc_thoát|, ±20°), 0, TURN_COAST_MAX_DEG)
   ```
   Trôi quá đích (`coast > |e|`) thì lần sau thoát sớm hơn; dừng thiếu thì thoát muộn hơn. `C` được học lại từ giá trị mặc định mỗi lần chạy nhiệm vụ. Lần quay kết thúc bằng ngưỡng 10° (xe quay chậm) không dùng để học. `TURN_COAST_DEG=0` tắt cả thoát sớm lẫn học; `TURN_COAST_GAIN=0` giữ `C` cố định.

   **2b. Chế độ SETTLE (dừng rồi đo lại).** Hết quay thì gửi `L=R=0` ít nhất `TURN_SETTLE_S` (0,4 s) và cho tới khi `|ω| ≤ SETTLE_RATE_DEG_S` (8°/giây), tối đa `TURN_SETTLE_MAX_S` (1 s). Sau đó đo lại `e` từ pose mới: còn `|e| > TURN_ACCEPT_DEG` (25°, không vượt `TURN_ENTER_DEG`) thì quay lại (TURN), ngược lại thì DRIVE và để lái (steering) bù phần lệch còn lại. Không dùng 10° ở bước này vì một lần quay bang-bang chỉ dừng được trong khoảng ±30° quanh hướng đích, ngưỡng 10° làm xe quay qua lại mãi (run 164223: 23 lần quay, 27 s, không lần nào DRIVE). Trong SETTLE không tính "không tiến triển". `TURN_SETTLE_S=0` tắt bước này. Với `TURN_BRAKE=1` (mặc định), bước này gửi `BRAKE` (`0x62`) một lần thay cho `L=R=0`: phanh điện cả bốn bánh, không chờ PWM giảm dần (đo trên giá 28/12: bánh lăn thêm 42° thay vì 153° của `ramp stop`). `BRAKE` tắt điều tốc nên lần chạy kế tiếp gửi `0x70` rồi `0x71` lại; `TURN_BRAKE=0` về cách cũ. CSV ghi `mode=SETTLE`, và cột `turns` của báo cáo chỉ đếm số lần vào TURN.
3. **TURN, quay tại chỗ:**
   ```
   k = clamp(|e| / 45°, 0.5, 1)
   v = max(MIN_PERCENT, round(TURN_PERCENT * k))
   e > 0 (điểm ở bên trái):  L = -v, R = +v
   e < 0 (điểm ở bên phải):  L = +v, R = -v
   ```
4. **DRIVE, đi tới và sửa hướng (điều khiển P theo góc):**
   ```
   k     = clamp(d / SLOW_RADIUS_M, 0.5, 1)              # gần điểm (< 0,2 m) thì chậm lại
   base  = max(MIN_PERCENT, round(DRIVE_PERCENT * k))
   steer = clamp(round(STEER_GAIN * e), -STEER_MAX_PERCENT, +STEER_MAX_PERCENT)
   L = base - steer,  R = base + steer
   ```
   Điểm lệch sang trái (`e > 0`) thì bánh phải nhanh hơn, xe cong về trái.
5. **Giới hạn và đi dây:** kẹp `L`, `R` trong ±`MAX_PERCENT`, nhân `LEFT_SIGN`, `RIGHT_SIGN`, đổi chỗ nếu `SWAP_SIDES=1`.

Ví dụ với mặc định (MIN 20, DRIVE 25, TURN 25, MAX 30, STEER_GAIN 12, STEER_MAX 4):

| Tình huống | Chế độ | L | R |
| --- | --- | --- | --- |
| Điểm ở sau lưng, bên trái (`e = 120°`) | TURN | -25 | 25 |
| Lệch phải 30° (`e = -30°`) | TURN, `k = 0,67` | 20 | -20 |
| Còn 0,5 m, lệch trái 5° | DRIVE | 24 | 26 |
| Còn 0,1 m, thẳng hướng | DRIVE, `k = 0,5` | 20 | 20 |

### Kiểm tra tiến độ

Ở mỗi chế độ, Pi nhớ giá trị tốt nhất (khoảng cách khi DRIVE, `|e|` khi TURN):

- Không cải thiện thêm `MIN_PROGRESS_M` (2 cm) hoặc `MIN_TURN_PROGRESS_DEG` (4°) trong `PROGRESS_WINDOW_S` (4 s) thì dừng, báo `no_progress` (xe kẹt, bánh không đủ lực).
- Xa hơn mức tốt nhất 0,15 m thì báo `moving_away_from_waypoint`; góc lệch tăng thêm 45° thì báo `turning_wrong_way`. Hai lỗi này thường do chiều bánh sai.
- Gần đích, hướng tới đích đổi rất nhanh theo vị trí xe, nên: (a) `turning_wrong_way` không được báo khi cách đích dưới `WRONG_WAY_MIN_DISTANCE_M` (0,2 m); (b) một waypoint không phải điểm cuối cũng tính là đã tới khi xe từng vào trong `CAPTURE_RADIUS_M` (0,12 m) rồi xa dần thêm 2 cm (xe lướt qua, run 28/12 đi qua ở 0,09 m với mốc 0,08 m); điểm cuối vẫn cần `GOAL_TOLERANCE_M`; (c) tới waypoint khi bánh còn chạy mà waypoint kế cần quay (`|e| > TURN_ACCEPT_DEG`) thì dừng (SETTLE) trước rồi mới quay, còn nếu chỉ lệch nhẹ thì tiếp tục DRIVE và lái. Xe đứng yên lúc bắt đầu (waypoint đầu ở ngay xe) không phải chờ.

### Luồng chạy (`MissionRunner`)

1. `START`: kiểm tra đã có mission, pose `usable`, liên kết motor sống. Trả `STARTING`.
2. Chuẩn bị: STOP → SYNC → START với STM32, chờ xác nhận từng bước.
3. Mỗi 0,1 s: đọc pose, chạy `PathFollower.step`, gửi `0x70` và chờ xác nhận; lần đầu gửi thêm `0x71` bật điều tốc. Firmware tự cắt motor nếu quá 500 ms không nhận `0x70` mới.
4. Dừng (tới đích, lỗi, mất pose, STOP): gửi STOP, ghi lý do vào `GET /v1/mission/status`.

**Bánh phía trong khúc cua** chạy `base - steer`: còn 21 % khi ở xa điểm (25 - 4), và chỉ 16 % khi gần điểm (20 - 4), tức thấp hơn `MIN_PERCENT`. Bánh đang quay thường vẫn giữ được; nếu thấy bánh trong khựng lại thì giảm `PI_FOLLOWER_STEER_MAX_PERCENT` xuống 2 hoặc tăng `DRIVE_PERCENT`.

Mã: [path_follower.py](../robot_pi/follower/path_follower.py) (logic thuần), [mission_runner.py](../robot_pi/follower/mission_runner.py) (luồng chạy).

## Bật và chạy

Bộ bám đường **bật sẵn**, không cần thêm gì vào `~/.config/robot-pi/main.env`. Muốn tắt (để `START` trả `409 mission_start_unavailable` như trước), thêm `PI_FOLLOWER_ENABLED=0` rồi khởi động lại `main.py`.

Trên dashboard: **Send mission** → **START**. `START` chỉ được nhận khi Pi đã nhận một mission trong lần chạy này, pose `usable`, liên kết motor còn sống và chưa có mission nào đang chạy. Trước khi chạy, Pi làm STOP → SYNC → START với STM32 và chờ từng bước được xác nhận.

## Khi nào xe dừng

| `reason` | Nguyên nhân |
| --- | --- |
| `mission_complete` | Tới điểm cuối (`state: DONE`) |
| `operator_stop` | Bấm STOP. Bộ bám đường bị chặn **trước khi** STOP được gửi, nên không thể gửi thêm lệnh chạy |
| `pose_unusable` | Mất marker hoặc PC ngừng gửi quá thời gian cho phép (xem "Nguồn pose"), hoặc PC kết thúc phiên camera |
| `ekf_stalled` | Luồng EKF trên Pi không cập nhật quá 200 ms |
| `ekf_unavailable` | Chọn nguồn `ekf` nhưng EKF không chạy (chỉ gặp lúc START) |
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
- `test/test_mission_runner.py`: mô phỏng khép kín với `PoseIntake` thật và STM32 giả: 1 điểm, chữ L, hình vuông, điểm phía sau; mất marker, PC ngừng gửi, đổi phiên camera, mất heartbeat, bấm STOP, UART im, xe kẹt. Phần EKF dùng `EkfRunner` thật với camera trễ 170 ms: hình vuông, mất camera 0,6 giây, mất lâu, mất gyro hoặc bánh, EKF treo. Mô hình xe (tốc độ theo %, bề rộng, trễ motor, bánh lệch, nhiễu pose) là **giả định của mô phỏng**, không phải số đo.

- `test/sim_path_follower.py`: chạy thử thuật toán trên PC với xe ảo, không cần Pi, STM32 hay camera. Ghi CSV và hình SVG (đường đặt và đường xe đi), in sai số ngang và sai số điểm cuối. Ví dụ, từ gốc repo:
  `.venv\Scripts\python.exe RaspberryPi\Workspace\test\sim_path_follower.py --path square --size 1.0`
  Thêm `--noise-cm 1 --noise-deg 2` (nhiễu camera), `--deadband-pct 18` (lệnh nhỏ không làm bánh quay), `--speed-scale 0.6` (pin yếu), hoặc `--points "0,0;1,0;1,1"`. Xe ảo: 100 % = 500 RPM, bánh 65 mm, bề rộng 0,152 m nhân `--skid` 1,5; đây là giả định, không phải số đo.

## Log mỗi lần chạy

Mỗi mission sau `START` ghi hai file vào `~/.local/state/robot-pi/mission_runs/` trên Pi:

- `run_<ngày>_<giờ>_<sha8>.csv`: mỗi chu kỳ 0,1 s một dòng gồm `t_s`, pose (`x_m`, `y_m`, `heading_deg`, `quality`), chế độ, điểm đích, khoảng cách, góc lệch, lệnh `left_pct`, `right_pct`, rồi pose camera gốc (`camera_x_m`, `camera_y_m`, `camera_heading_deg`), `camera_age_ms`, `gyro_ok`, `wheel_ok`, rồi mẫu telemetry bánh sau mới nhất của STM32: `wheel_sample` (số thứ tự mẫu), `wheel_age_ms`, `rl_mps`, `rr_mps` (tốc độ đo, m/s, dương là tiến) và `pwm_fl_pct`, `pwm_fr_pct`, `pwm_rl_pct`, `pwm_rr_pct` (PWM firmware đang áp), cuối cùng `coast_deg` (góc thoát quay sớm `C` đang học cho chiều lệch hiện tại, ô trống khi tắt). Telemetry đến 5 Hz nên một mẫu lặp qua vài dòng; `wheel_sample` đổi là mẫu mới. Ô trống nghĩa là không có mẫu còn mới (cũ hơn 1 s), hoặc firmware cũ không báo PWM. `x_m`, `y_m`, `heading_deg` là pose xe đã bám theo. Dòng cuối `# end,<trạng thái>,<lý do>`.
- `run_..._waypoints.csv`: điểm xuất phát (pose lúc START) và các điểm của mission.

`GET /v1/mission/status` trả đường dẫn trong `log_file`. Lỗi ghi file không làm dừng xe; khi đó `log_file` là `null` và log Pi báo `Mission log disabled`.

Vẽ đường đặt so với đường xe đi và in sai số (trên Pi, hoặc copy hai file về PC):

```bash
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.plot_mission_run --latest
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.plot_mission_run <run_X.csv>
```

Hình `run_X.svg` nằm cạnh file CSV; mở bằng trình duyệt.

### Báo cáo cuối lượt chạy và gửi sang PC

Khi một lượt kết thúc (xong, lỗi hay bị dừng tay), Pi tự vẽ hình như lệnh trên và ghi thêm `run_<id>_report.json`. Lượt lỗi ngay ở bước chuẩn bị (chưa có tick nào) vẫn có file JSON này, chỉ không có CSV, hình và `metrics`. File JSON gồm `state`, `reason`, `stop_confirmed`, `mission_sha256`, `pose_source`, `waypoints`, `start_pose`, `started_at_ms`, `ended_at_ms`, `end_line`, `recorder_fault`, `plot`, và `metrics` là các số `plot_mission_run` in ra (`duration_s`, `ticks`, `turns`, `cte_max_m`, `cte_mean_m`, `end_error_m`). `GET /v1/mission/status` có thêm `run_id` và `ended_at_ms`. Mã: `follower/run_report.py`.

Pi **không** gọi lên PC. PC hỏi `GET /v1/mission/runs` (50 lượt mới nhất đã có báo cáo), rồi tải từng lượt chưa có về `mission_reports/<run_id>/` ở gốc repo: dashboard làm việc này ngầm mỗi 5 giây khi PI LINK đang CONNECTED, hoặc chạy tay `python -m autonomous_robot_pc.mission_reports --host <ip> --token <token> [--watch 5]`. Một lượt chỉ hiện sau khi cả bốn file đã ghi xong, và PC chỉ giữ thư mục sau khi kích thước và SHA-256 từng file khớp. Pi chưa xóa lượt cũ; thư mục `mission_runs/` lớn dần.

## Thử trên xe, theo thứ tự

Chưa đạt bước nào thì dừng ở đó. Luôn có người cầm sẵn công tắc nguồn motor.

1. **Nạp firmware mới** (có watchdog `0x70` 500 ms): build bằng `make -j4` trong `stm32_cube_test`, rồi nạp `build/stm32_cube_test.elf`.
2. **Kê bánh khỏi mặt đất.** Trên Pi, từ gốc repo, chạy bàn thử web:
   `PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.motor_web --real-uart`
   - Đặt tốc độ `RL=10, RR=10`, bật điều tốc: cả hai bên phải **quay tiến**. Bên nào quay lùi thì đặt `PI_FOLLOWER_LEFT_SIGN=-1` hoặc `PI_FOLLOWER_RIGHT_SIGN=-1`; nếu lệnh trái làm bên phải quay thì đặt `PI_FOLLOWER_SWAP_SIDES=1`.
   - Mặc định đã là `MIN_PERCENT=20`, `DRIVE_PERCENT=25`, `TURN_PERCENT=25`, `MAX_PERCENT=30` (đo 26/12). Chỉ đổi nếu xe khác đi.
   - Tắt `motor_web` (Ctrl+C) trước khi chạy `main.py`, vì hai chương trình không dùng chung UART được.
3. **Vẫn kê bánh**, chạy `python3 RaspberryPi/Workspace/main.py`. Trên dashboard: mở camera, **Send mission** với 1 điểm, bấm **START**.
   - Xoay xe bằng tay: chiều bánh phải đổi theo hướng tới điểm.
   - Che marker: bánh dừng trong khoảng 1 giây (với `camera` là 0,3 giây), `GET /v1/mission/status` báo `pose_unusable`.
   - Bấm STOP giữa chừng: bánh dừng, báo `operator_stop`.
   - Tắt Wi-Fi của laptop: bánh dừng (`pose_unusable`).
4. **Hạ xe xuống sân**: 1 điểm → chữ L → hình vuông. Ghi sai số điểm cuối, chỉnh `DRIVE_PERCENT`, `TURN_PERCENT` và `GOAL_TOLERANCE_M`.
