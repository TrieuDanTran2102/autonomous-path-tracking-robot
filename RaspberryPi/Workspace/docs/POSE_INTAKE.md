# Nhận Pose xe từ PC

Pi nhận **Pose xe** do PC tính từ camera trên cao, giữ mẫu mới nhất trong bộ nhớ và cho đọc lại. Thiết kế nằm ở [ADR 0004](../../../docs/adr/0004-overhead-camera-pc-computes-pose.md) và [spec](../../../.scratch/overhead-camera-pc/spec.md).

> **Hợp đồng này là bản tạm** (D19 trong `decisions.md`): tên trường có thể đổi khi triển khai các ticket sau. Các ngưỡng thời gian là giá trị chưa đo.

## Tình trạng triển khai

- **Đã có (ticket 01a):** `POST /v1/pose`, `GET /v1/pose`, kiểm tra mẫu, tuổi mẫu theo đồng hồ Pi.
- **Chưa có:** quy tắc một phiên camera, `seq`, `/v1/pose/end` (01b); ngưỡng thời gian và `usable` (01c); ghi file (ticket 02).
- **Hành vi tạm của 01a:** Pi giữ mẫu hợp lệ mới nhất **bất kể** `camera_session_id` và `seq`.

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
| 200 | — | Mẫu hợp lệ: `{"accepted": true}`. |
| 400 | `invalid_json` | Body không phải JSON. |
| 400 | `non_finite` | Có `NaN`, `Infinity` hoặc số tràn thành vô cực. |
| 400 | `unsupported_schema` | `schema_version` là số nguyên khác 1. |
| 400 | `invalid_schema` | Thiếu trường, sai kiểu, `status` lạ, `VALID` mà `pose` null, id phiên sai định dạng. |
| 401 | `unauthorized` | Thiếu hoặc sai token. |
| 413 | `too_large` | Body quá 4096 byte. |
| 503 | `pose_unavailable` | Pi chưa gắn bộ nhận pose. |

Mẫu bị từ chối **không** thay mẫu đang giữ.

## `GET /v1/pose`

Trả 200 với `Cache-Control: no-store`:

```json
{
  "state": "ACTIVE",
  "camera_session_id": "cam-1",
  "latest": {"seq": 1, "status": "VALID", "quality": 0.9,
             "pose": {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5}},
  "sample_age_ms": 250
}
```

Trước mẫu đầu tiên: `state = NO_SESSION`, `latest` và `sample_age_ms` là `null`. `sample_age_ms` là thời gian từ lúc Pi nhận mẫu mới nhất, đo bằng đồng hồ monotonic của Pi.
