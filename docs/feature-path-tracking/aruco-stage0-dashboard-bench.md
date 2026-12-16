# Kiểm tra ArUco giai đoạn 0 trên Pi và dashboard thật

Trạng thái: chưa chạy trên phần cứng trong phiên viết mã. Ghi kết quả thực đo vào bảng dưới đây; không suy tốc độ nhận dạng từ cấu hình FPS camera.

## Chuẩn bị

1. Trên Pi, đặt `PI_API_TOKEN`, cắm camera và chạy `python3 RaspberryPi/Workspace/main.py`. Không chạy `camera_probe` hoặc `aruco_probe` đồng thời vì chúng cũng mở camera.
2. Trên PC, chạy dashboard, nhập IP/token Pi, bấm **Test connection** rồi **Open PI CAMERA**. STM32 không cần nối cho phép thử này.
3. Dải gọn dưới ảnh phải hiện trạng thái ArUco; các dòng pose của `PI CAMERA` báo chưa có **Pose xe**.

## Kịch bản quan sát

| Thao tác | Kết quả cần thấy | Kết quả thực tế |
| --- | --- | --- |
| Đưa riêng marker 07 | `DETECTED`, ID `07` | Chưa đo |
| Đưa riêng marker 17 | `DETECTED`, ID `17` | Chưa đo |
| Đưa cả hai vào ảnh | `DETECTED`, ID `07` và `17` | Chưa đo |
| Bỏ cả hai khỏi ảnh | `NO_MARKER`, không còn ID | Chưa đo |
| Ngắt camera, đợi quá ngưỡng tuổi dữ liệu | `NO_FRESH_FRAME`, không còn ID | Chưa đo |
| Cắm lại camera | Kết quả mới xuất hiện mà không cần khởi động lại PC | Chưa đo |
| Khởi động lại PiService | ID cũ bị xóa; mã phiên mới; kết quả mới xuất hiện | Chưa đo |
| Làm endpoint ArUco không dùng được nhưng JPEG còn chạy | Dải báo lỗi, preview vẫn hiển thị | Chưa đo |
| Chạy demo PC | Pipeline pose demo cũ vẫn hoạt động | Chưa đo |

## Ghi nhịp quan sát và tuổi dữ liệu

Trên Pi, trong terminal có biến `PI_API_TOKEN`, chạy đoạn sau khi service đã mở camera. Công cụ dùng HTTP GET để đọc kết quả; GET không kích hoạt quét. `observed_hz` là cận dưới theo số `frame_id` khác nhau mà lần đọc 10 Hz bắt gặp, còn `age_ms` là tuổi frame tại lúc Pi trả HTTP, không phải riêng thời gian chạy OpenCV.

```bash
python3 - <<'PY'
import json
import os
import statistics
import time
import urllib.request

url = 'http://127.0.0.1:8000/v1/camera/aruco'
token = os.environ['PI_API_TOKEN']
frames, ages, states = set(), [], {}
start = time.monotonic()
while time.monotonic() - start < 10:
    request = urllib.request.Request(url, headers={'Authorization': f'Bearer {token}'})
    with urllib.request.urlopen(request, timeout=2) as response:
        result = json.load(response)
    status = result['status']
    states[status] = states.get(status, 0) + 1
    if status in ('DETECTED', 'NO_MARKER'):
        frames.add((result['camera_session_id'], result['frame_id']))
        ages.append(result['age_ms'])
    time.sleep(0.1)
elapsed = time.monotonic() - start
print('observed_hz:', round(len(frames) / elapsed, 2))
print('age_ms_median:', statistics.median(ages) if ages else None)
print('age_ms_max:', max(ages) if ages else None)
print('status_counts:', states)
PY
```

| Camera và chế độ ảnh thực tế | Số frame khác nhau / 10 s | `observed_hz` | `age_ms` trung vị / lớn nhất | Ghi chú |
| --- | ---: | ---: | ---: | --- |
| Chưa đo | — | — | — | Điền sau khi thử Pi và camera thật |
