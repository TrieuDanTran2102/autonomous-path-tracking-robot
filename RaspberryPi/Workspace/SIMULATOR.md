# Kiểm tra dashboard qua LAN bằng STM32 giả lập

Đồng bộ `simulate_stm32.py`, `heartbeat_state.py`, `http_server.py` và
`mission_store.py` trong Workspace sang Pi. Chế độ vận hành thật vẫn khởi
động bằng `main.py` và dùng kho mission riêng.

Từ gốc repo trên Pi, nhập token trong Bash rồi chạy simulator.

```bash
PI_API_TOKEN=abc123 python3 RaspberryPi/Workspace/simulate_stm32.py
```

Simulator dùng cổng TCP 8000 và khởi động với ACK tắt. Nếu cổng đang được
sử dụng, simulator báo lỗi và thoát. Chọn thời điểm thử khi cổng đã trống.
Trong terminal của simulator, nhập `on` để phát ACK, `off` để ngừng phát và
để ACK cuối tự hết hạn sau 500 ms, hoặc `quit` để thoát. Ctrl+C cũng đóng
simulator.

Telemetry khởi động ở trạng thái chưa có mẫu. Trong terminal, nhập
`rpm normal` để phát mẫu có dấu cho cả bốn bánh, `rpm zero` để FL bằng 0,
`rpm missing` để FL là `null`, hoặc `rpm random` để tạo RPM ngẫu nhiên
độc lập cho bốn bánh trong khoảng −50 đến +50 rpm mỗi 100 ms. Nhập `rpm off`
để ngừng tạo mẫu. Khi ngừng
tạo mẫu, tuổi mẫu cuối vẫn tăng và dashboard xóa RPM quá hạn. Heartbeat
được điều khiển riêng bằng `on` và `off`.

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
3. Thử `rpm normal`, `rpm zero`, `rpm missing`, `rpm random`, `rpm off` rồi `rpm normal`.
   Kiểm tra bốn ô RPM, giá trị 0, giá trị thiếu, mẫu quá hạn và phục hồi.
   PI LINK và MOTOR LINK vẫn kết nối trong khi telemetry dừng.

| Endpoint | Thành công | Lỗi hoặc kết quả bổ sung |
| --- | --- | --- |
| `POST /v1/mission` | 200, `{"accepted":true,"sha256":"..."}`. Header `X-Mission-SHA256` phải khớp SHA-256 của đúng byte body. | 400 cho hash hoặc waypoint sai, 413 khi body vượt 256 KiB, 500 khi lưu lỗi. |
| `POST /v1/commands` | 202, `{"accepted":true,"simulated":true}` khi backend chấp nhận JSON `{"command":"ARM"}` (hoặc `START`, `STOP`). | 400 cho lệnh sai, 409 khi ACK quá hạn hoặc START chưa ARM, 503 khi thiếu backend. Simulator vẫn chấp nhận STOP khi ACK quá hạn. |
| `GET /v1/telemetry/motors` | 200 với `sample_id`, `age_ms` và `wheel_rpm` gồm FL, FR, RL, RR. | 204 với body rỗng khi chưa có mẫu. Đọc lại giữ nguyên ID và tuổi tiếp tục tăng. |

Cả ba route yêu cầu Bearer token và trả 401 khi token thiếu hoặc sai. HTTP
202 chỉ xác nhận yêu cầu được Pi chấp nhận. RPM lấy từ cấu hình mô phỏng
độc lập với các lệnh. Chế độ thật trả 204 khi chưa có mẫu RPM từ STM32.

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
chỉ xác nhận Pi tiếp nhận. Nếu UART đang đóng, trả 503 `uart_unavailable`.

Đọc `GET /v1/commands/<id>` với cùng token để lấy `command_id`, `command`,
`seq`, `state`, `frame_ack` và `error`. Pi giữ tối đa 256 kết quả trong bộ
nhớ của tiến trình.

| `state` | Bằng chứng |
| --- | --- |
| `queued` | Pi xếp STOP vào ô ưu tiên hoặc đang ghi frame. |
| `sent` | Driver UART ghi đủ 8 byte. |
| `frame_received` | STM32 trả ACK_UART `0x10` đúng sequence. |
| `executed` | STM32 trả ACK_MOTOR `0x20` đúng sequence. |
| `unconfirmed` | Hết cửa sổ 750 ms mà chưa đủ bằng chứng. `frame_ack` giữ lại bằng chứng ACK_UART nếu có. |
| `failed` | Pi không ghi được đủ frame, hoặc STOP hết hạn khi còn chờ UART. |

Pi gửi opcode `0x02`, data 0, sequence 1–255. Phiên UART chỉ xác nhận
sequence chưa từng cấp trong phiên đó. Nếu sequence quay vòng, Pi vẫn
chuyển STOP xuống STM32 nhưng kết quả là `unconfirmed` với
`sequence_reused` vì ACK trên dây không có ID phiên hoặc opcode lệnh gốc.
Kết quả hết hạn không đổi khi nhận ACK đến muộn. Cơ chế đối chiếu này có
phạm vi một phiên UART. Firmware hiện không có mã phiên để phân biệt ACK
cũ sau khi cả tiến trình Pi khởi động lại. Pi không tự thử gửi lại.
STM32 có nhánh STOP riêng trước hàng đợi motor. Nhánh này cắt đầu ra ngay,
trả ACK_MOTOR và yêu cầu task motor bỏ lệnh cũ. Độ trễ và đầu ra vật lý cần
được đo trên bàn thử.

## Checklist bàn thử STOP

Chỉ triển khai hoặc phát lệnh khi người vận hành yêu cầu. Nâng toàn bộ bánh
hoặc tách tải động cơ và chuẩn bị ngắt nguồn motor.

- [ ] Quan sát ping và status. Upload cùng mission hai lần, kiểm tra hash và một file lưu. Xác nhận upload không gây frame lệnh UART.
- [ ] Gửi STOP qua dashboard. Capture frame `0x02` và đối chiếu cùng sequence trong GET, ACK_UART và ACK_MOTOR. Đo nSLEEP/PWM. Lặp khi hàng đợi motor STM32 đầy trong cấu hình bàn thử, rồi xác nhận lệnh chạy cũ không được thực thi sau STOP.
- [ ] Chặn đường ACK từ STM32 đến Pi. Gửi STOP qua API Pi trên bàn thử khi MOTOR LINK đã xuống. Kiểm tra kết quả `unconfirmed` và nút STOP trên dashboard bị vô hiệu hóa. Khôi phục ACK heartbeat, xác nhận không có STOP phát lại, START hoặc chuyển động tự khởi động.
- [ ] Gửi START và ARM, kiểm tra 409 và không có opcode điều khiển tương ứng trên UART. Kiểm tra telemetry thật trả 204.
