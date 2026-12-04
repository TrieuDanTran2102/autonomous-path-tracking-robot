# Kiểm thử một lượt motor và STOP

Từ gốc repo, chạy mô phỏng bằng Python:

```bash
python3 RaspberryPi/Workspace/motor_sequence_test.py
python3 RaspberryPi/Workspace/motor_sequence_test.py --command front-left --hold 0.25 --log-dir /tmp/motor-logs
```

Mô phỏng bắt đầu với một phiên giả đã đồng bộ. Trình thử xác nhận heartbeat,
gửi một lệnh bánh trước trái, giữ theo thời gian đã chọn rồi yêu cầu STOP.
Thời gian giữ mặc định là 0,25 giây và giới hạn là 1 giây. Simulator dùng
parser UART thật với serial trong bộ nhớ.

Đường dẫn log được in khi bắt đầu. Mặc định mỗi lượt tạo một file
`RaspberryPi/Workspace/logs/motor_sequence_<timestamp>_<id>.log`. Đối chiếu
`UART queued`, `UART written`, `UART matched` hoặc `UART ignored` theo
sequence, tag và command ID. Độ trễ ghi trong các dòng ACK và kết quả tính
từ lúc xếp hàng. Hai lệnh đều cần `ACK_MOTOR` đúng sequence và tag.
`ACK_UART` chỉ xác nhận frame hợp lệ. Ctrl+C yêu cầu kết thúc lượt và,
nếu lệnh motor đã được xếp hàng, chờ kết quả của đúng một STOP ưu tiên.
`Summary outcome=complete` tương ứng mã thoát 0. Xác nhận STOP của
firmware chỉ là kết quả xử lý lệnh. Bài thử không đo bánh đứng yên.

## Kiểm tra điều kiện trên Pi

Trước khi thử, nâng bánh hoặc tách tải động cơ và dừng `main.py` cùng
các tiến trình đang dùng `/dev/serial0` bằng tay. Trên Linux, `main.py` và
trình thử lấy cùng khóa độc quyền qua `UartProtocol`. Tiến trình ngoài repo
cũng cần được dừng nếu truy cập UART mà không dùng khóa đó.

```bash
python3 RaspberryPi/Workspace/motor_sequence_test.py --real-uart --prepare --command front-left --hold 0.25
```

Chế độ này dùng pyserial và firmware hiện tại có lệnh bánh trước trái
`0x43`. Firmware khóa chuyển động cho đến khi xác nhận STOP và SYNC hợp lệ.
`--prepare` yêu cầu ba bước tường minh trong cùng phiên UART. Script đợi
ACK_MOTOR cho STOP, ACK_SYNC cho SYNC và ACK_LINK_RECOVERED cho CMD_START.
CMD_START chỉ phục hồi watchdog. Nếu một bước lỗi hoặc hết hạn, script
dừng trước khi gửi lệnh chạy. Khi bỏ `--prepare`, phiên UART thật mới
dừng sau khi kiểm tra heartbeat vì chưa có xác nhận quyền chạy.

## Chạy bộ kiểm thử UART giả

```bash
cd RaspberryPi/Workspace
python3 -m unittest test_motor_sequence -v
```
