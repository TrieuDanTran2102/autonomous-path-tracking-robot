# Nhận Pose xe từ PC

Pi nhận **Pose xe** do PC tính từ camera trên cao, giữ mẫu mới nhất trong bộ nhớ và cho đọc lại. Thiết kế nằm ở [ADR 0004](../../../docs/adr/0004-overhead-camera-pc-computes-pose.md) và [spec](../../../.scratch/overhead-camera-pc/spec.md).

> **Gói `POST /v1/pose` là bản tạm** (D19 trong `decisions.md`): tên trường có thể đổi khi chạy với camera thật. Danh sách trường của `GET /v1/pose` đã được duyệt nguyên trạng (2026-12-25). Các ngưỡng thời gian là giá trị chưa đo.

## Tình trạng triển khai

- **Đã có (01a):** `POST /v1/pose`, `GET /v1/pose`, kiểm tra mẫu, tuổi mẫu theo đồng hồ Pi.
- **Đã có (01b):** một **Phiên camera** hoạt động, `seq`, `POST /v1/pose/end`, `camera_session_epoch`.
- **Đã có (01c):** hai ngưỡng thời gian, `usable`, tuổi pose, phiên `EXPIRED` và quay lại cùng phiên.
- **Đã có (02):** ghi mỗi mẫu được chấp nhận ra file theo phiên camera, kèm cờ `storage_ok` (xem [Ghi file theo phiên](#ghi-file-theo-phiên)).

Mọi route cần `Authorization: Bearer <PI_API_TOKEN>`. Pi dùng HTTP/1.0, mỗi request một kết nối.

## `POST /v1/pose`

Body JSON không quá 4096 byte:

| Trường | Kiểu | Ghi chú |
| --- | --- | --- |
| `schema_version` | số nguyên | Phải bằng `1`. |
| `camera_session_id` | chuỗi | 1–64 ký tự trong `A-Z a-z 0-9 _ -` (sau này dùng làm tên thư mục). |
| `seq` | số nguyên ≥ 1 | PC bắt đầu từ 1 và tăng 1 cho mỗi mẫu. |
| `capture_time_ms` | số nguyên | Đồng hồ PC, chỉ để tham khảo; Pi không dùng để tính tuổi. |
| `status` | chuỗi | `VALID`, `MARKER_MISSING`, `OUTLIER_REJECTED`, `POSE_LOST`, `UNCALIBRATED`, `INVALID_GEOMETRY`, `CAMERA_OFFLINE`. |
| `pose` | đối tượng hoặc `null` | `{x_m, y_m, heading_rad}` trong khung Bản đồ điều hướng (m, rad). Bắt buộc khi `status = VALID`. |
| `quality` | số | Chỉ để hiển thị; Pi không dùng làm ngưỡng. |

`heading_rad` được chuẩn hóa về (−π, π] khi lưu. Trường lạ bị bỏ qua.

| Mã | `error` | Khi nào |
| --- | --- | --- |
| 200 | — | Mẫu hợp lệ: `{"accepted": true}`. Cùng `seq` với mẫu cuối: `{"accepted": true, "duplicate": true}` và Pi bỏ qua, không đổi gì. |
| 400 | `invalid_json` | Body không phải JSON. |
| 400 | `non_finite` | Có `NaN`, `Infinity` hoặc số tràn thành vô cực. |
| 400 | `unsupported_schema` | `schema_version` là số nguyên khác 1. |
| 400 | `invalid_schema` | Thiếu trường, sai kiểu, `status` lạ, `VALID` mà `pose` null, id phiên sai định dạng. |
| 401 | `unauthorized` | Thiếu hoặc sai token. |
| 409 | `session_superseded` | `camera_session_id` đã bị một phiên khác thay thế. |
| 409 | `session_ended` | Phiên đã kết thúc bằng `/v1/pose/end`. |
| 409 | `stale_seq` | `seq` nhỏ hơn `seq` mẫu cuối của phiên. |
| 413 | `too_large` | Body quá 4096 byte. |
| 503 | `pose_unavailable` | Pi chưa gắn bộ nhận pose. |

Mẫu bị từ chối **không** thay mẫu đang giữ và không làm mới tuổi mẫu.

### Quy tắc phiên camera

- Pi chỉ giữ **một** phiên hoạt động. Mẫu đầu tiên của một `camera_session_id` mà Pi chưa biết thay phiên hiện tại và tăng `camera_session_epoch` (kể cả khi phiên hiện tại đã `ENDED`). Một phiên có thể bắt đầu ở `seq` bất kỳ ≥ 1.
- Pi nhớ 64 phiên bị thay gần nhất để từ chối gói đến muộn của chúng. Pi khởi động lại thì quên danh sách này và không có phiên nào.
- Trong phiên hoạt động: `seq` bằng `seq` cuối thì bỏ qua (200); nhỏ hơn thì 409; lớn hơn thì nhận, kể cả khi có khoảng trống.
- Phiên `ENDED` không tự hoạt động lại; chỉ một `camera_session_id` mới mới mở phiên mới.

## `POST /v1/pose/end`

PC gọi khi đóng camera. Body: `{"camera_session_id": "..."}` (cùng định dạng id như trên, cùng giới hạn 4096 byte).

| Mã | `error` | Khi nào |
| --- | --- | --- |
| 200 | — | `{"ended": true}`: phiên hoạt động chuyển sang `ENDED`. Kết thúc lại phiên đã `ENDED` cũng trả 200 và không đổi gì. |
| 400 | `invalid_json`, `non_finite`, `invalid_schema` | Như `POST /v1/pose`. |
| 401 | `unauthorized` | Thiếu hoặc sai token. |
| 409 | `session_superseded` | `camera_session_id` không phải phiên hiện tại (đã bị thay, chưa từng thấy, hoặc Pi chưa có phiên nào). |
| 503 | `pose_unavailable` | Pi chưa gắn bộ nhận pose. |

Mẫu cuối của phiên vẫn được giữ sau khi kết thúc.

## `GET /v1/pose`

Trả 200 với `Cache-Control: no-store`:

```json
{
  "state": "ACTIVE",
  "camera_session_id": "cam-1",
  "camera_session_epoch": 1,
  "session_changed_at": 1700000000000,
  "latest": {"seq": 1, "status": "VALID", "quality": 0.9,
             "pose": {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5}},
  "sample_age_ms": 250,
  "pose_age_ms": 250,
  "usable": true,
  "storage_ok": true
}
```

- `state`: `NO_SESSION`, `ACTIVE`, `EXPIRED` hoặc `ENDED`.
- `camera_session_epoch`: số lần phiên hoạt động đổi kể từ lúc Pi khởi động (0 khi chưa có phiên). Bộ bám đường hay mission sau này so sánh giá trị này để biết phiên đã đổi.
- `session_changed_at`: lúc phiên hoạt động đổi lần cuối, theo giờ hệ thống của Pi (mili giây Unix); `null` khi chưa có phiên.
- Trước mẫu đầu tiên: `latest` và `sample_age_ms` là `null`.
- `sample_age_ms`: thời gian từ lúc Pi nhận mẫu mới nhất, đo bằng đồng hồ monotonic của Pi.
- `pose_age_ms`: thời gian từ lúc Pi nhận mẫu `VALID` gần nhất **trong phiên hiện tại**; `null` nếu phiên chưa có mẫu `VALID`. Một mẫu `MARKER_MISSING` không làm số này về 0.
- `usable`: chỉ đúng khi `state = ACTIVE`, mẫu mới nhất là `VALID` có pose **và** `sample_age_ms` ≤ `pose_timeout_ms`. Mẫu `MARKER_MISSING`, `POSE_LOST`, `CAMERA_OFFLINE`… làm nó sai ngay, dù trước đó có pose `VALID` còn nằm trong bộ nhớ. Phiên `ENDED` hay `EXPIRED` không bao giờ usable. Người dùng pose nên dựa vào `usable` thay vì tự suy từ `latest`.
- `storage_ok`: `false` khi Pi không ghi được file pose (đầy ổ, quyền, thư mục dữ liệu sai, phiên chạm giới hạn dung lượng). Chỉ là cảnh báo cho người vận hành: Pi vẫn nhận và phục vụ pose, nên `usable` không phụ thuộc vào nó.

### Hết hạn và quay lại

- Phiên `ACTIVE` mà mẫu mới nhất cũ hơn `pose_session_expiry_ms` được báo `EXPIRED` (`state` luôn tính khi đọc; luồng ghi file chỉ dùng để ghi lý do kết thúc `EXPIRED` vào `session.json`, xem bên dưới).
- Cùng `camera_session_id` gửi lại thì về `ACTIVE`, **không** tăng `camera_session_epoch`; các quy tắc `seq` vẫn áp dụng. `camera_session_id` khác thì thay phiên như bình thường.
- Gói trùng `seq` bị bỏ qua nên không làm mới phiên. Phiên `ENDED` không hết hạn.

### Ngưỡng thời gian (giá trị tạm, chưa đo)

| Biến môi trường (`main.env`) | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `PI_POSE_TIMEOUT_MS` | 300 | Mẫu mới nhất phải trẻ hơn hoặc bằng giá trị này thì `usable`. Ghi trong `config/safety.yaml` là `pose_timeout_ms`. |
| `PI_POSE_SESSION_EXPIRY_MS` | 2000 | Phiên im lặng quá giá trị này thì `EXPIRED`. Ghi trong `config/safety.yaml` là `pose_session_expiry_ms`. |

Giá trị không phải số nguyên dương làm `main.py` thoát với `Pi configuration error: …` và tên biến. Code Pi trong `Workspace/` không đọc YAML, nên `safety.yaml` chỉ ghi giá trị chuẩn và một test kiểm tra mặc định khớp với nó.

## Ghi file theo phiên

Mỗi mẫu được chấp nhận được ghi cục bộ, **ngoài cây mã nguồn**, để điều tra hoặc phát lại sau này. Thư mục gốc là `PI_ARUCO_DATA_DIR` (mặc định `~/.local/share/robot-pi/aruco/`), tách khỏi `sessions/` của ảnh chụp:

```text
<data_root>/pose_sessions/<camera_session_id>/pose.jsonl
<data_root>/pose_sessions/<camera_session_id>/session.json
```

`pose.jsonl` có một dòng cho mỗi mẫu được chấp nhận, kể cả `POSE_LOST` và `CAMERA_OFFLINE`: `seq`, `status`, `pose`, `quality`, `capture_time_ms` (đồng hồ PC) và `received_at_ms` (đồng hồ Pi, Unix mili giây). Mẫu trùng `seq` và mẫu bị từ chối không có dòng.

`session.json` ghi `camera_session_id`, `started_at_ms`, `ended_at_ms`, `end_reason`, bộ đếm `samples` theo từng `status` (mọi mẫu được chấp nhận, kể cả khi file đã đầy), bộ đếm `rejected` theo từng mã lỗi và cờ `truncated`.

| `end_reason` | Khi nào |
| --- | --- |
| `END` | PC gọi `POST /v1/pose/end`. |
| `SUPERSEDED` | Một `camera_session_id` mới thay phiên này. |
| `EXPIRED` | Phiên im lặng quá `pose_session_expiry_ms`. Thời điểm ghi là lúc Pi phát hiện (luồng nền kiểm tra mỗi giây), không phải lúc mẫu cuối đến. Cùng id gửi lại thì `end_reason` và `ended_at_ms` về `null`. |
| `PI_STOPPED` | Pi dừng bình thường. |

Bộ đếm `rejected` tính cho phiên mà Pi đang giữ lúc mẫu bị từ chối, nên gói đến muộn của phiên cũ (`session_superseded`) nằm trong `session.json` của phiên **mới**. Chưa có phiên nào thì không có gì để đếm. Các gói bị chặn ngay ở tầng HTTP (`invalid_json`, `non_finite` do `NaN` hoặc `Infinity`, `too_large`) cũng được đếm theo cùng quy tắc, cả với `/v1/pose/end`.

- **Flush:** ghi đệm, luồng nền flush và cập nhật `session.json` khoảng mỗi giây; Pi dừng bình thường thì flush nốt. Pi bị tắt đột ngột chỉ mất phần chưa flush.
- **Giới hạn (giá trị tạm, chưa đo):** 50 MB mỗi phiên (`MAX_SESSION_BYTES`) và giữ 20 phiên (`MAX_SESSIONS_KEPT`), cả hai trong `robot_pi/pose/pose_store.py`. Chạm 50 MB thì ngừng ghi mẫu của phiên, đặt `truncated` và `storage_ok: false`. Khi một phiên mới bắt đầu, Pi xóa phiên cũ nhất vượt quá 20; chỉ xóa thư mục có `session.json` do chính nó ghi.
- **Lỗi ghi file:** Pi vẫn chấp nhận pose; `storage_ok: false`; một cảnh báo log cho mỗi lần chuyển trạng thái (không phải mỗi mẫu); ghi lại được thì `storage_ok` về `true`. `PI_ARUCO_DATA_DIR` không phải đường dẫn tuyệt đối cũng chỉ là lỗi lưu trữ, không làm Pi từ chối khởi động.
- **Pi khởi động lại giữa phiên:** cùng `camera_session_id` gửi tiếp thì Pi ghi nối vào `pose.jsonl` cũ (dung lượng cũ vẫn tính vào 50 MB) nhưng `session.json` đếm lại từ đầu cho lần chạy này.
