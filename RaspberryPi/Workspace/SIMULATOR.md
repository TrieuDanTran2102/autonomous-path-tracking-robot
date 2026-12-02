# Kiểm tra dashboard qua LAN bằng STM32 giả lập

Đồng bộ ba file trong Workspace sang Pi để chạy mô phỏng: `simulate_stm32.py`,
`heartbeat_state.py` và `http_server.py` (bản có `PiHttpServer`). Nếu đồng bộ
`uart_protocol.py` cho chế độ vận hành thật, đồng bộ `heartbeat_state.py` cùng
lúc. Chế độ vận hành thật vẫn khởi động bằng `main.py`.

Từ gốc repo trên Pi, nhập token trong Bash rồi chạy simulator.

```bash
read -rs -p 'PI_API_TOKEN: ' PI_API_TOKEN
echo
export PI_API_TOKEN
python3 RaspberryPi/Workspace/simulate_stm32.py
```

Simulator dùng cổng TCP 8000 và khởi động với ACK tắt. Nếu cổng đang được
sử dụng, simulator báo lỗi và thoát. Chọn thời điểm thử khi cổng đã trống.
Trong terminal của simulator, nhập `on` để phát ACK, `off` để ngừng phát và
để ACK cuối tự hết hạn sau 500 ms, hoặc `quit` để thoát. Ctrl+C cũng đóng
simulator.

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
