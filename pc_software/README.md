# PC software

Ứng dụng Python chạy trên máy tính, xử lý camera đặt trên cao và quản lý quỹ đạo.

## Chức năng

- Hiệu chuẩn camera và phép biến đổi pixel → tọa độ sân thử.
- Nhận ArUco gắn trên xe, xuất pose `(x, y, heading, timestamp)`.
- Vẽ, kiểm tra, lưu và nạp waypoint dạng CSV.
- Dự kiến gửi pose/waypoint/lệnh ARM–START–STOP tới Raspberry Pi 4 qua Wi-Fi; giao thức và tích hợp chưa được kiểm chứng.
- Nhận telemetry, hiển thị trạng thái và lưu log định lượng.

## Cài đặt

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -e .[dev]
```

## Chạy bộ khung

```bash
python -m autonomous_robot_pc.main --config ../config
pytest
```

Các module camera/network hiện là skeleton. Hoàn thiện lần lượt theo WBS, bắt đầu bằng hiệu chuẩn và pose offline trước khi phát lệnh cho xe.
