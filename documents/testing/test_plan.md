# Kế hoạch kiểm thử

## Mức kiểm thử

1. Unit: PID, CRC, waypoint validation, geometry.
2. Module bench test: motor, encoder, ToF, UART, Wi-Fi, camera.
3. Integration: camera–Pi 4–STM32 và PC–Pi 4; nâng bánh khỏi sàn khi thử lệnh.
4. Low-speed field test: sân trống, E-stop trong tầm tay.
5. Acceptance: đúng cấu hình, kịch bản và biểu mẫu đã chốt.

## Dữ liệu bắt buộc mỗi lần chạy

- System version và Git commit.
- Tất cả file cấu hình hoặc checksum.
- Path ID, run ID, thời điểm bắt đầu/kết thúc.
- Pose mục tiêu/thực, tốc độ bánh, PWM, ToF, safety state.
- Kết quả: hoàn thành, va chạm, dừng lỗi, sai số cuối.

## Quy tắc đặt tên

```text
test_data/runs/YYYYMMDD_HHMMSS_<scenario>_runNN/
├── metadata.yaml
├── telemetry.csv
├── events.csv
└── notes.md
```

## Test an toàn trước khi đặt xe xuống sàn

- PWM mặc định bằng 0 sau reset.
- E-stop cắt lệnh motor.
- Mất heartbeat và pose timeout đều dừng motor.
- Mất nguồn Pi, camera rút, Wi-Fi PC–Pi ngắt và UART checksum sai đều không gây chuyển động ngoài ý muốn.
- Có giới hạn PWM/tốc độ thấp cho lần chạy đầu.
- Không có dây lỏng, pin nóng hoặc driver quá nhiệt.
