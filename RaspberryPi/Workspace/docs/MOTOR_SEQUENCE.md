# Kiểm thử một lượt motor và STOP

## Chuẩn bị

Các lệnh dưới đây giả định repository trên Pi ở `~/GITHUB/src`. Nếu đặt ở
vị trí khác, thay đường dẫn trong lệnh `cd`. Chạy từng khối lệnh trong đúng
terminal được ghi; không chạy hai chế độ `--real-uart` cùng lúc.
Thời gian giữ hợp lệ là **1–5 giây**, mặc định 1 giây trong chế độ mô phỏng.

## Web bàn thử với UART giả

**Terminal 1 trên Pi** — khởi động web, không mở `/dev/serial0`:

```bash
cd ~/GITHUB/src
PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.motor_web
```

**Terminal 2 trên PC** — thay `IP_CUA_PI` bằng IP thực tế của Pi và giữ
terminal này mở:

```bash
ssh -N -L 8765:127.0.0.1:8765 pi@IP_CUA_PI
```

**Trình duyệt trên PC** — mở `http://127.0.0.1:8765`. Chọn lệnh, nhập thời gian
giữ 1–5 giây rồi bấm **Chạy một lượt**. Bấm **STOP ưu tiên** để hủy lượt đang
chạy. Nếu cổng 8765 trên PC bận, thay lệnh SSH ở Terminal 2 bằng:

```bash
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18765:127.0.0.1:8765 pi@IP_CUA_PI
```

Khi đó mở `http://127.0.0.1:18765` trên PC. Dừng web bằng Ctrl+C trong
Terminal 1; dừng đường hầm bằng Ctrl+C trong Terminal 2.

Mục **PWM từng bánh** lưu duty FL/FR/RL/RR (0.00–1.00) cho từng kiểu chạy. Bấm
**Set** chỉ lưu cấu hình; giá trị áp dụng từ lượt chạy kế tiếp. Web dùng UART giả
lưu ở `drive_sim.json`, web `--real-uart` dùng chung `drive.json` với
[drive.py](DRIVE.md). Mỗi lượt chạy motor cố định ghi một CSV.

## CLI bàn thử với UART giả

**Terminal trên Pi** — mỗi lệnh sau là một lượt
mô phỏng độc lập. Chạy một trong hai lệnh, không cần `main.py`:

```bash
cd ~/GITHUB/src
PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.motor_sequence_test
```

Hoặc chọn rõ lệnh, thời gian giữ và nơi lưu log:

```bash
cd ~/GITHUB/src
PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.motor_sequence_test --command front-left --hold 1 --log-dir /tmp/motor-logs
```

Chế độ này dùng serial trong bộ nhớ, không điều khiển phần cứng. Mỗi lượt xác
nhận heartbeat giả, gửi lệnh `START_FRONT_LEFT`, giữ trong thời gian đã chọn
rồi gửi STOP. Đường dẫn file log được in ở đầu lượt; nếu không dùng `--log-dir`,
file nằm trong `~/.local/state/robot-pi/motor_sequence/`.

## Web bàn thử với STM32 thật

Trước khi chạy, nâng bánh hoặc tách tải động cơ. Nếu `main.py` đang chạy ở
terminal khác, nhấn Ctrl+C tại terminal đó. Dừng mọi tiến trình khác đang dùng
`/dev/serial0`; `motor_web.py --real-uart` phải sở hữu
UART một mình. Đảm bảo các file `motor_web.py`, `motor_web.html`,
`motor_sequence_test.py` và toàn bộ `robot_pi/uart/` trên Pi
đã được cập nhật cùng phiên bản.

**Terminal 1 trên Pi**:

```bash
cd ~/GITHUB/src
PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.motor_web --real-uart
```

**Terminal 2 trên PC** — dùng lại lệnh SSH của mục web UART giả:

```bash
ssh -N -L 8765:127.0.0.1:8765 pi@IP_CUA_PI
```

**Trình duyệt trên PC** — mở `http://127.0.0.1:8765` và thao tác như mục web
UART giả. Dừng cả hai terminal bằng Ctrl+C sau khi thử.

## CLI bàn thử với STM32 thật

Trước khi chạy, nâng bánh hoặc tách tải động cơ. Nếu `main.py` đang chạy ở
terminal khác, nhấn Ctrl+C tại terminal đó; dừng mọi tiến trình khác đang
dùng `/dev/serial0`. **Terminal trên Pi**:

```bash
cd ~/GITHUB/src
PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.motor_sequence_test --real-uart --prepare --command front-left --hold 1
```

`--real-uart` dùng `/dev/serial0`; `--prepare` yêu cầu và chờ xác nhận STOP →
SYNC → CMD_START trước lệnh bánh trước trái `0x43`. CMD_START chỉ phục hồi
watchdog, không phải START mission. Nếu thiếu xác nhận hoặc heartbeat mất,
script không gửi lệnh chạy. Khi bỏ `--prepare`, một phiên UART thật mới sẽ
dừng sau bước kiểm tra heartbeat vì chưa xác minh quyền chạy. Nếu lệnh motor
đã được xếp hàng, Ctrl+C yêu cầu STOP ưu tiên; xác nhận STOP không phải phép
đo bánh đứng yên.

## Chạy test phần mềm

**Terminal trên Pi**:

```bash
cd ~/GITHUB/src
PYTHONPATH=RaspberryPi/Workspace python3 -m unittest RaspberryPi.Workspace.test.test_motor_sequence -v
```

Test dùng UART giả; không mở cổng serial thật. Đối chiếu log `UART queued`,
`UART written`, `UART matched` hoặc `UART ignored` theo sequence, tag và
command ID. `ACK_UART` chỉ xác nhận frame hợp lệ; lệnh motor và STOP cần
`ACK_MOTOR` khớp. `Summary outcome=complete` tương ứng mã thoát 0.

## Mục tiêu tốc độ hai bánh sau qua USART3

Opcode `0x70` dùng đúng frame 8 byte hiện có. `data_lo` là phần trăm bánh sau
trái, `data_hi` là phần trăm bánh sau phải; mỗi byte là số nguyên có dấu
two's complement trong khoảng `-100..100`. Ví dụ `(-30, 100)` đóng thành
`data=0x64E2`; `(0, 0)` giữ nguyên `data=0`, không đổi thành thời gian xử lý.
Pi dùng `pack_rear_speed_percent()` và `UartProtocol.request_rear_speed_percent()`.
Trong `taskMotor`, firmware đổi từng phần trăm sang RPM theo
`SPEED_CONTROLLER_MAX_TARGET_RPM` (hiện là 500 RPM) rồi gọi
`robot_set_rear_speed_targets()`. `0x71` bật bộ điều tốc qua
`request_rear_speed_control(True)`; `0x72` tắt qua `False`.

`0x73 SET_SPEED_KP` đặt Kp của bộ P cho **cả hai bên**: `data` = Kp × 10000, từ 1 đến 500
(0,0001..0,0500), ví dụ `200` = 0,02. Pi dùng `pack_speed_kp()` và
`UartProtocol.request_speed_kp()`; cũng phải sau STOP → SYNC → START. Lệnh gửi được cả lúc
đang chạy: nó không đụng tới mục tiêu tốc độ, cũng không nạp hay tắt watchdog 500 ms của `0x70`.
Ngoài khoảng trả `ERR_MOTOR_SPEED_RANGE`. Kp giữ tới khi STM32 reset, sau đó về mặc định
`SPEED_CONTROLLER_DEFAULT_KP` (0,02). Trên `motor_web` là ô **Kp** và nút **Gửi Kp**.

Phiên UART thật phải hoàn tất STOP → SYNC → CMD_START và xác nhận từng bước
trước khi đặt mục tiêu rồi bật điều tốc. Sau STOP hoặc tắt điều tốc, phải đặt
mục tiêu mới trước lần bật tiếp theo. `ACK_UART` chỉ xác nhận frame hợp lệ;
chỉ `ACK_MOTOR` đúng sequence và đúng data mới xác nhận API firmware trả OK.
`ERR_MOTOR_SPEED_RANGE` báo phần trăm ngoài khoảng.
`ERR_MOTOR_SPEED_NOT_READY` báo chưa có mục tiêu mới hoặc bộ điều tốc chưa sẵn sàng.
Payload của `0x70` dùng cả hai byte nên không có nonce độc lập; Pi ghép ACK
bằng sequence và payload,
không được coi ACK đến muộn sau khi sequence quay vòng là bằng chứng tuyệt đối.
Khi điều tốc đang bật qua `0x71`, firmware cắt motor nếu quá 500 ms
(`REAR_SPEED_TARGET_TIMEOUT_MS`, [rear_speed_watchdog.c](../../../stm32_cube_test/App/Src/rear_speed_watchdog.c))
không có `0x70` nào được thực thi; Pi phải STOP → SYNC → START lại mới chạy tiếp.
Heartbeat vẫn đến khi bộ bám đường trên Pi bị treo, nên watchdog liên kết 400 ms không thay được
watchdog này. `motor_bench` gửi lại mục tiêu mỗi 0,2 s trong lúc giữ tốc độ; Bộ bám đường gửi mỗi 0,1 s.
Bộ STM32 giả lập `simulate_stm32.py` chưa mô phỏng watchdog này.
Chức năng này chưa được thử trên robot thật và chưa được mở trên dashboard.
Các lệnh CLI và web ở trên hiện chỉ chạy lệnh motor cố định; chưa có ô hoặc
lệnh dòng lệnh để đặt phần trăm tốc độ qua opcode `0x70`.
