# Kiểm tra dashboard qua LAN bằng STM32 giả lập

Đồng bộ `test/simulate_stm32.py` và toàn bộ package `robot_pi/`
trong Workspace sang Pi. Chế độ vận hành thật vẫn khởi
động bằng `main.py` và dùng kho mission riêng.

Từ gốc repo trên Pi, nhập token trong Bash rồi chạy simulator.

```bash
PI_API_TOKEN=abc123 PYTHONPATH=RaspberryPi/Workspace python3 -m RaspberryPi.Workspace.test.simulate_stm32
```

Simulator dùng cổng TCP 8000 và khởi động với ACK tắt. Nếu cổng đang được
sử dụng, simulator báo lỗi và thoát. Chọn thời điểm thử khi cổng đã trống.
Trong terminal của simulator, nhập `on` để phát ACK, `off` để ngừng phát và
để ACK cuối tự hết hạn sau 500 ms, hoặc `quit` để thoát. Ctrl+C cũng đóng
simulator.

Telemetry khởi động ở trạng thái chưa có mẫu. Trong terminal, nhập
`speed normal` để phát mẫu có dấu cho hai bánh sau, `speed zero` để RL bằng 0,
`speed missing` để RL là `null`, hoặc `speed random` để tạo tốc độ bánh ngẫu nhiên
độc lập cho hai bánh sau trong khoảng −0,5 đến +0,5 m/s mỗi 100 ms. Nhập `speed off`
để ngừng tạo mẫu. Khi ngừng
tạo mẫu, tuổi mẫu cuối vẫn tăng và dashboard xóa tốc độ quá hạn. Heartbeat
được điều khiển riêng bằng `on` và `off`.

Tốc độ yaw (gyro) cũng khởi động ở trạng thái chưa có mẫu. Nhập `gyro normal` để
phát 0,1 rad/s, `gyro zero` để phát 0, `gyro missing` để mô phỏng MPU vắng mặt
(không có mẫu, `/v1/telemetry/imu` trả 204), hoặc `gyro off` để ngừng phát. Giống
Pi thật, mẫu cũ hơn 200 ms không được trả về nên sau `gyro off` route trả 204.

Từ một terminal khác có đặt cùng `PI_API_TOKEN`, thay IP ví dụ bằng IP LAN
của Pi.

```bash
PI_IP=192.168.1.15
curl -i "http://$PI_IP:8000/v1/ping"
curl -i -H "Authorization: Bearer $PI_API_TOKEN" "http://$PI_IP:8000/v1/status"
curl -i -H 'Authorization: Bearer wrong-token' "http://$PI_IP:8000/v1/status"
```

Ping trả 200 khi simulator đang chạy, kể cả khi ACK tắt. Status với token
đúng trả 200. Trước ACK đầu tiên, `motor_link` có `online: false` và
`heartbeat_ack_age_ms: null`. Sau `on`, `online` chuyển sang `true`. Sau
`off` và khi ACK hết hạn, `online` chuyển sang `false` và tuổi ACK vẫn là
một số. Token sai trả 401.

Trên PC, chạy dashboard ở chế độ thường, nhập IP LAN của Pi và token rồi bấm
**Test connection**. Kiểm tra **PI LINK** lên **CONNECTED**. Nhập `on`,
`off`, rồi `on` trên Pi để kiểm tra **MOTOR LINK** lên, xuống rồi phục hồi
trong khi **PI LINK** vẫn xanh. Cuối cùng nhập `quit` và chờ các lần ping
thất bại liên tiếp để kiểm tra **PI LINK** xuống và **MOTOR LINK** được reset.

## Thử mission, command và telemetry

1. Sau **Test connection**, tạo ít nhất hai waypoint với tốc độ dương và bấm
   **Send mission**. Gửi lại cùng waypoint để kiểm tra Pi trả cùng SHA-256.
2. Nhập `on`, chờ **MOTOR LINK** xanh và bấm **ARM**, **START**, **STOP** theo
   thứ tự. Dashboard hiển thị nhãn Simulated và HTTP 202.
   Bấm **START** sau **STOP** mà chưa **ARM** để kiểm tra HTTP 409.
3. Thử `speed normal`, `speed zero`, `speed missing`, `speed random`, `speed off` rồi `speed normal`.
   Kiểm tra hai ô tốc độ (m/s) của bánh sau, giá trị 0, giá trị thiếu, mẫu quá hạn và phục hồi.
   PI LINK và MOTOR LINK vẫn kết nối trong khi telemetry dừng.
4. Thử `gyro normal`, `gyro zero`, `gyro missing`, `gyro off` bằng
   `GET /v1/telemetry/imu` (dashboard chưa hiển thị gyro).

| Endpoint | Thành công | Lỗi hoặc kết quả bổ sung |
| --- | --- | --- |
| `POST /v1/mission` | 200, `{"accepted":true,"sha256":"..."}`. Header `X-Mission-SHA256` phải khớp SHA-256 của đúng byte body. | 400 cho hash hoặc waypoint sai, 413 khi body vượt 256 KiB, 500 khi lưu lỗi. |
| `POST /v1/commands` | 202, `{"accepted":true,"simulated":true}` khi backend chấp nhận JSON `{"command":"ARM"}` (hoặc `START`, `STOP`). | 400 cho lệnh sai, 409 khi ACK quá hạn hoặc START chưa ARM, 503 khi thiếu backend. Simulator vẫn chấp nhận STOP khi ACK quá hạn. |
| `GET /v1/telemetry/motors` | 200 với `sample_id`, `age_ms` và `wheel_speed_mps` (m/s) cho RL, RR; FL, FR là `null`. | 204 với body rỗng khi chưa có mẫu. Đọc lại giữ nguyên ID và tuổi tiếp tục tăng. |
| `GET /v1/telemetry/imu` | 200 với `sample_id`, `age_ms`, `state` (luôn 2) và `yaw_rate_rad_s` (rad/s). | 204 khi chưa có mẫu, sau `gyro missing`, hoặc khi mẫu cũ hơn 200 ms. |

Cả bốn route yêu cầu Bearer token và trả 401 khi token thiếu hoặc sai. HTTP
202 chỉ xác nhận yêu cầu được Pi chấp nhận. Tốc độ bánh lấy từ cấu hình mô phỏng
độc lập với các lệnh. Chế độ thật trả 204 khi chưa có cặp tốc độ hợp lệ, mẫu quá hạn
hoặc MOTOR LINK ngắt; Pi xóa mẫu cũ khi link ngắt. STM32 chụp hai RPM đã lọc mỗi 200 ms, đổi sang vận tốc tiếp tuyến của bánh
(`rpm × π × đường kính bánh / 60`) và gửi hai frame
8 byte cùng sample sequence: `0x40` cho RL, `0x41` cho RR; `data` là `int16`
mm/s có dấu, Pi chia 1000 để ra m/s. Firmware và Pi phải cùng phiên bản: frame vẫn hợp lệ nếu lệch phiên bản nhưng số sẽ sai. Pi chỉ công bố khi nhận đủ cặp, trả FL/FR là `null`.

Mission simulator lưu tại
`~/.autonomous-path-tracking-robot/simulator/missions/<sha256>.json`.
Có thể đặt `PI_SIM_MISSION_DIR` để chỉ định thư mục thử nghiệm khác. Entry
point thật lưu dưới `~/.autonomous-path-tracking-robot/robot/missions/`.
Tải mission chỉ lưu waypoint. START của simulator chỉ đổi trạng thái nội bộ.

## Mission và điều kiện chạy thật

PC gửi waypoint đã hiệu chuẩn theo mét. `MissionStore` kiểm tra waypoint và
hash của byte body trước khi lưu theo SHA-256, nên gửi lại cùng body chỉ
giữ một file. Upload không chọn mission. Workspace hiện chưa có cách chọn
mission để chạy hoặc luồng điều phối quỹ đạo thật. Hợp đồng upload hiện tại
không yêu cầu map. Yêu cầu map khi chạy và schema map chưa được chốt.
Kiến trúc đích lấy pose từ camera USB trên Pi. Workspace chưa có nguồn pose
được nối với bộ điều phối. Pipeline camera PC và mã thử nghiệm ngoài
Workspace chưa xác nhận đường pose thật cho entry point này.

Backend thật trả HTTP 409 với `mission_start_unavailable` cho START vì chưa
xác minh được đường chạy, cách chọn mission, pose, yêu cầu map và setpoint.
Lệnh UART `0x01` chỉ phục hồi watchdog STM32. ARM trả HTTP 409 với
`arm_unsupported`. Hai yêu cầu này không tạo frame UART. Heartbeat hồi
phục không phát START hay phát lại lệnh cũ.

## STOP thật qua HTTP và USART3

Dùng Bearer token và `POST /v1/commands` với `{"command":"STOP"}`.
Khi nhận STOP, Pi khóa luồng phát lệnh chuyển động, bỏ các frame còn chờ
trong hàng đợi thường và dành một ô ưu tiên cho STOP. Một frame đã được
UART chọn có thể hoàn tất trước STOP. Các yêu cầu STOP đồng thời dùng chung
ID đang chờ. HTTP 202 trả `{"accepted":true,"command_id":"<id>"}` và
chỉ xác nhận Pi tiếp nhận. HTTP 503 dùng `command_backend_unavailable` khi router chưa có backend, hoặc `uart_unavailable` khi backend thật không mở được UART hay cổng đã đóng. Ping/status tiếp tục trả lời khi UART không mở được.

Đọc `GET /v1/commands/<id>` với cùng token để lấy `command_id`, `command`,
`seq`, `state`, `frame_ack` và `error`. Pi giữ tối đa 256 kết quả trong bộ
nhớ của tiến trình.

| `state` | Bằng chứng |
| --- | --- |
| `queued` | Pi xếp STOP vào ô ưu tiên hoặc đang ghi frame. |
| `sent` | Driver UART ghi đủ 8 byte. |
| `frame_received` | STM32 trả ACK_UART `0x10` khớp sequence và tag. |
| `executed` | STM32 trả ACK_MOTOR `0x20` khớp sequence và tag. |
| `unconfirmed` | Hết cửa sổ 750 ms mà chưa đủ bằng chứng. `frame_ack` giữ lại bằng chứng ACK_UART nếu có. |
| `failed` | Pi ghi thiếu frame, STOP hết hạn khi còn chờ UART hoặc STM32 trả lỗi dừng. |

Pi gửi STOP `0x02` với sequence 1–255 và tag 16 bit khác 0 trong data.
Firmware mới trả lại sequence và tag trong ACK/lỗi. Pi dò cả hai trường
và mã phản hồi, kể cả khi sequence quay từ 255 về 1. Khi Pi khởi động lại,
sequence và tag khởi đầu ngẫu nhiên. Giao thức hữu hạn vẫn có khả năng
trùng cặp nếu một phản hồi tồn đọng đúng hai giá trị đó. Pi bỏ ACK tới sau
khi lệnh kết thúc và không tự gửi lại. Dùng cùng phiên bản firmware và Pi.

STOP vượt qua hàng đợi motor ngay cả khi sequence bị từ chối. Pi chỉ báo
`executed` sau ACK_MOTOR khớp, được phát sau khi firmware cắt và taskMotor
dọn lệnh cũ thành công. Kết quả này không thay thế số đo bánh hoặc PWM.

## Công cụ bàn thử nội bộ

Khi được phép thử trên bàn, dùng entry point Pi với `--bench-console` và
cùng cấu hình token của dịch vụ. Chạy duy nhất một tiến trình mở UART.

```bash
python3 RaspberryPi/Workspace/main.py --bench-console
```

- `stop` gửi STOP và in kết quả theo ID/sequence.
- `sync` gửi `0x06` với tag của STOP thành công gần nhất. Phải có `0x18`.
- `recover` gửi `0x01` để thoát FAILSAFE sau SYNC. Phải có `0x1A`.
- `front-left` gửi lệnh cố định hiện có `0x43` cho bánh trước trái. Cần SYNC
  thành công và heartbeat mới. Gõ `stop` để kết thúc thử.
- `quit` hoặc EOF kết thúc tiến trình. Dừng thử bằng STOP trước khi thoát.

Công cụ dùng cùng instance UART với HTTP và heartbeat. START mission và ARM
trên HTTP thật vẫn bị khóa. Hai opcode cũ 0x03/0x04 còn trong enum cho test
hồi quy giả lập, không dùng trong công cụ bàn thử.

## Checklist bàn thử STOP

Chỉ triển khai hoặc phát lệnh khi người vận hành yêu cầu. Nâng toàn bộ bánh
hoặc tách tải động cơ và chuẩn bị ngắt nguồn motor.

- [ ] Quan sát ping và status. Upload cùng mission hai lần, kiểm tra hash và một file lưu. Xác nhận upload không gây frame lệnh UART.
- [ ] Gửi STOP trước qua dashboard hoặc API. Capture frame `0x02` và đối chiếu cùng sequence trong GET, ACK_UART và ACK_MOTOR. Đo nSLEEP/PWM. Lặp khi hàng đợi motor STM32 đầy trong cấu hình bàn thử, rồi xác nhận lệnh chạy cũ không được thực thi sau STOP.
- [ ] Chặn đường ACK từ STM32 đến Pi. Gửi STOP qua API Pi trên bàn thử khi MOTOR LINK đã xuống. Kiểm tra kết quả `unconfirmed` và nút STOP trên dashboard bị vô hiệu hóa. Khôi phục ACK heartbeat, xác nhận không có STOP phát lại, START hoặc chuyển động tự khởi động.
- [ ] Sau STOP thành công, nhập `sync`, `recover` nếu có FAILSAFE, rồi `front-left` và `stop`. Quan sát chỉ bánh trước trái có lệnh chạy và xác minh ngõ ra dừng sau STOP.
- [ ] Khởi động lại Pi. Xác minh heartbeat lên mà không có chuyển động. Dùng STOP mới, SYNC và RECOVER tường minh trước khi gửi lại lệnh cố định.
- [ ] Gửi START và ARM, kiểm tra 409 và không có opcode điều khiển tương ứng trên UART. Kiểm tra telemetry thật trả 204 khi chưa có cặp tốc độ hợp lệ.
