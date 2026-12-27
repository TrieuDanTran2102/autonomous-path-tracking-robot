# Chạy xe từ Raspberry Pi

[drive.py](../drive.py) chạy một thao tác có thời hạn rồi gửi STOP, và ghi một file CSV cho mỗi lượt. Cần firmware STM32 có lệnh `SET_WHEEL_DUTY` (`0x74`); với firmware cũ, script báo lỗi và không cho xe chạy.

**Chưa thử trên xe thật.** Lần đầu, kê bánh khỏi mặt đất và chuẩn bị sẵn cách cắt nguồn motor. Dừng demo hình vuông trên STM32 trước, vì demo chặn lệnh chạy từ Pi.

## Lệnh

Chạy từ gốc repository trên Pi:

```bash
python3 RaspberryPi/Workspace/drive.py forward --duration 1
python3 RaspberryPi/Workspace/drive.py reverse --duration 1
python3 RaspberryPi/Workspace/drive.py rotate-left --duration 1
python3 RaspberryPi/Workspace/drive.py rotate-right --duration 1
python3 RaspberryPi/Workspace/drive.py stop
```

`--duration` nhận 0,2–10 giây, mặc định 1 giây. Hết thời gian, Ctrl+C, mất SSH, mất heartbeat hoặc STOP từ dashboard đều kết thúc bằng STOP. Đặt `--simulate` trước tên thao tác để chạy với STM32 giả trong bộ nhớ, không mở UART.

Lượt chạy và mission không chạy cùng lúc: script báo `mission_running` khi Bộ bám đường đang chạy, còn START nhận `drive_busy` khi script đang chạy. `stop` dừng cả hai.

Nếu `main.py` đang chạy, nó giữ `/dev/serial0` nên script gửi yêu cầu qua `http://127.0.0.1:8000/v1/drive`, dùng `PI_API_TOKEN` trong `main.env`. Nếu không, script tự mở UART. Web `motor_web --real-uart` cũng giữ UART riêng; tắt web trước khi dùng `drive.py`.

## PWM đã lưu

Mặc định 90% cho cả bốn bánh, khi tiến, lùi và xoay. File `~/.config/robot-pi/drive.json` được tạo ở lần chạy đầu và đọc lại trước mỗi lượt.

```bash
python3 RaspberryPi/Workspace/drive.py show-pwm
python3 RaspberryPi/Workspace/drive.py set-pwm forward --fl 96 --fr 100 --rl 96 --rr 100
python3 RaspberryPi/Workspace/drive.py set-pwm rotate-right --all 90
```

Cũng có thể chỉnh trên [web bàn thử](MOTOR_SEQUENCE.md). Duty gửi xuống STM32 chỉ có hiệu lực trong lượt đó; STOP trả STM32 về duty của console.

## CSV

Thư mục `~/.local/state/robot-pi/drive_runs/`, bản mô phỏng nằm trong `simulated/`. Script in đường dẫn khi kết thúc.

| Cột | Ý nghĩa |
| --- | --- |
| `time`, `elapsed_s` | Giờ địa phương và số giây từ lúc mở file |
| `event` | `command` (lệnh và kết quả ACK), `sample` (telemetry), `pwm_check`, `summary` |
| `command`, `result`, `error` | Tên lệnh; `executed` là đã nhận ACK đúng, `failed` và `unconfirmed` kèm mã lỗi |
| `target_pwm_*_pct` | **Giá trị đặt**, có dấu: dương là tiến, âm là lùi |
| `applied_pwm_*_pct` | PWM firmware báo đang xuất, sau ramp và `limit`; không phải số đo |
| `measured_mps_rl`, `measured_mps_rr` | **Số đo** tốc độ bánh (m/s) từ encoder sau (đã lọc trong firmware). FL/FR không có encoder |
| `telemetry_age_ms` | Tuổi của mẫu khi ghi |

Mẫu đến khoảng 200 ms một lần. Sau STOP, script ghi thêm 0,6 giây để thấy bánh sau giảm tốc. `pwm_check` so PWM đang xuất với giá trị đặt sau khi ramp xong: `match`, `mismatch` (thường do `limit` thấp), hoặc `not_checked` khi lượt chạy ngắn hơn khoảng 0,7 giây hay không có telemetry.

Firmware tính tốc độ từ 2142 count/vòng bánh và đường kính 65 mm. Đổi sang vòng/phút: `RPM = v × 60 / (π × 0,065)`.
