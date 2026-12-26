# Kiểm tra ArUco giai đoạn 0 trên Pi và dashboard thật

Trạng thái: chưa chạy trên phần cứng trong phiên viết mã. Ghi kết quả thực đo vào bảng dưới đây; không suy tốc độ nhận dạng từ cấu hình FPS camera.

## Chuẩn bị

1. Trên Pi, đặt `PI_API_TOKEN`, cắm camera và chạy `python3 RaspberryPi/Workspace/main.py`. Không chạy `camera_probe` hoặc `aruco_probe` đồng thời vì chúng cũng mở camera.
2. Trên PC, chạy dashboard, nhập IP/token Pi, bấm **Test connection** rồi **Open PI CAMERA**. STM32 không cần nối cho phép thử này.
3. Dải gọn dưới ảnh phải hiện trạng thái ArUco; các dòng pose của `PI CAMERA` báo chưa có **Pose xe**.

## Kịch bản quan sát

| Thao tác | Kết quả cần thấy | Kết quả thực tế |
| --- | --- | --- |
| Đưa riêng marker 07 | `DETECTED`, ID `07` | Đã xác nhận |
| Đưa riêng marker 17 | `DETECTED`, ID `17` | Đã xác nhận |
| Đưa cả hai vào ảnh | `DETECTED`, ID `07` và `17` | Đã xác nhận |
| Bỏ cả hai khỏi ảnh | `NO_MARKER`, không còn ID | Đã xác nhận |
| Ngắt camera, đợi quá ngưỡng tuổi dữ liệu | `NO_FRESH_FRAME`, không còn ID | Đã xác nhận |
| Cắm lại camera | Kết quả mới xuất hiện mà không cần khởi động lại PC | Đã xác nhận |
| Khởi động lại PiService | ID cũ bị xóa; mã phiên mới; kết quả mới xuất hiện | Đã xác nhận |
| Làm endpoint ArUco không dùng được nhưng JPEG còn chạy | Dải báo lỗi, preview vẫn hiển thị | Đã xác nhận |
| Chạy demo PC | Pipeline pose demo cũ vẫn hoạt động | Đã xác nhận |

## Kiểm tra PiService khởi động lại

`camera_session_id` nằm trong JSON của `GET /v1/camera/aruco`; dashboard hiện chưa hiển thị mã này. `main.py` tự đọc `~/.config/robot-pi/main.env`, nhưng terminal chạy `curl` không tự nạp file đó. Kiểm tra biến môi trường mà không in token; nếu còn trống, nhập token một lần bằng `read` (ký tự nhập không hiện trên màn hình):

```bash
if [ -n "${PI_API_TOKEN:-}" ]; then echo 'PI_API_TOKEN đã có'; else echo 'PI_API_TOKEN chưa có'; fi
if [ -z "${PI_API_TOKEN:-}" ]; then read -r -s -p 'PI_API_TOKEN: ' PI_API_TOKEN; echo; export PI_API_TOKEN; fi
curl -sS -H "Authorization: Bearer $PI_API_TOKEN" \
  http://127.0.0.1:8000/v1/camera/aruco \
  -w '\nHTTP %{http_code}\n'
```

Chỉ đọc `camera_session_id` khi mã HTTP là `200`; nếu là `401`, token trong terminal chưa khớp với service. Ghi mã trước khi khởi động lại. Dừng `main.py` bằng Ctrl+C rồi chạy lại, giữ dashboard PC mở. Chạy lại lệnh GET: `camera_session_id` phải khác. Khi endpoint tạm không trả lời hoặc trả trạng thái chưa có kết quả mới, dashboard phải xóa ID cũ; khi quét xong, danh sách ID mới thay thế nó. Nếu restart và quét diễn ra quá nhanh, trạng thái rỗng có thể không kịp hiện trên giao diện; đối chiếu mã phiên và phản hồi JSON trước/sau để xác nhận. `frame_id` có thể bắt đầu lại từ 1, nên không dùng riêng số này để nhận biết phiên mới. Không ghi token vào checklist hoặc gửi token trong ảnh chụp terminal.

## Thử lỗi riêng endpoint ArUco khi JPEG vẫn chạy

Không dùng cách rút camera hoặc đổi token: cả preview JPEG và ArUco đều phụ thuộc camera và cùng Bearer token. Hiện chưa có công tắc tắt riêng endpoint. Để thử thủ công, tạm cho route ArUco trả 404 trên Pi, rồi khôi phục ngay sau phép thử:

1. Dừng `main.py`. Từ gốc repository trên Pi, sao lưu `RaspberryPi/Workspace/robot_pi/api/http_server.py` vào một file tạm.
2. Trong file đó, đổi **chỉ** dòng `elif self.path == "/v1/camera/aruco":` thành `elif self.path == "/v1/camera/aruco-disabled":`.
3. Chạy lại `main.py`, mở hoặc giữ `PI CAMERA` trên PC. Sau khi preview có ảnh mới, GET `/v1/camera/frame` phải trả 200, còn GET `/v1/camera/aruco` trả 404. Dải ArUco phải báo `HTTP_ERROR` và xóa ID, trong khi JPEG preview vẫn cập nhật.
4. Dừng `main.py`, khôi phục nguyên file từ bản sao lưu và chạy lại. Xác nhận endpoint ArUco trở lại HTTP 200 và dải nhận ID mới.

Việc khởi động lại service sẽ làm preview gián đoạn tạm thời; chỉ đánh giá tính độc lập của hai endpoint **sau khi** camera đã cấp frame trở lại. Bài test PC dùng phản hồi HTTP giả đã kiểm tra cùng hành vi 404 mà không cần đổi mã đang chạy trên Pi.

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
frames, ages, states, sizes = set(), [], {}, set()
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
        sizes.add((result['frame_width_px'], result['frame_height_px']))
    time.sleep(0.1)
elapsed = time.monotonic() - start
print('unique_frames:', len(frames))
print('elapsed_s:', round(elapsed, 2))
print('frame_sizes_px:', sorted(sizes))
print('observed_hz:', round(len(frames) / elapsed, 2))
print('age_ms_median:', statistics.median(ages) if ages else None)
print('age_ms_max:', max(ages) if ages else None)
print('status_counts:', states)
PY
```

Điền **Số frame khác nhau / 10 s** bằng `unique_frames` và ghi `elapsed_s` nếu khác 10 giây đáng kể. Đây là số kết quả quét có `frame_id` khác nhau mà các GET bắt gặp, không phải tổng số frame camera đã đọc. `observed_hz = unique_frames / elapsed_s` chỉ là tốc độ quan sát được qua GET 10 Hz; không thay cho FPS camera.

Điền **Camera và chế độ ảnh thực tế** bằng thiết bị Pi đang dùng (`PI_CAMERA_DEVICE`, mặc định `0`), chế độ `native` nếu không đặt `PI_CAMERA_WIDTH/HEIGHT/FPS` hoặc các giá trị đã ghi đè, và kích thước frame từ `frame_sizes_px`. Có thể kiểm tra các biến đã export bằng `env | grep '^PI_CAMERA_'`; nếu `PI_CAMERA_DEVICE` nằm trong `~/.config/robot-pi/main.env`, chỉ đọc dòng đó, không in token. Ví dụ: `USB camera /dev/video0; native; frame 320×240`. Nếu muốn đo **FPS đọc trực tiếp từ camera**, dừng `main.py` rồi chạy `camera_probe` riêng; phép đo đó khác `observed_hz` của service.

| Camera và chế độ ảnh thực tế | Số frame khác nhau / 10 s | `observed_hz` | `age_ms` trung vị / lớn nhất | Ghi chú |
| --- | ---: | ---: | ---: | --- |
| Jieli USB Composite Device (video-index0); native; frame 640×480; preview 10 Hz | 78 | 7.77 | 99/158 | Điền sau khi thử Pi và camera thật |
