# Ticket 03 — Đo pose camera từ Mốc ArUco

Ticket này dùng ảnh `pose_test` đã lưu hoặc camera Pi đang chạy để tính **pose camera 3D trong map thử**. Đây chưa phải pose tâm xe. HTTP `/v1/camera/aruco` và dashboard vẫn chỉ công bố ID/bốn góc pixel; ticket này không thêm endpoint pose.

## Đầu vào cần chuẩn bị

1. Dùng ticket 01 chụp `pose_test` với marker giữa/rìa ảnh, gần/xa, che khuất và không có marker. Ghi lại `session_id`. PNG/JSON gốc nằm trong `<data_root>/sessions/<session_id>/pose_test/`.
2. Dùng ticket 02 tạo `intrinsics/<calibration_version>/intrinsics.json` từ **cùng camera và chế độ ảnh**. Đọc `report.md` của bản hiệu chuẩn trước khi dùng.
3. Cố định marker trên mặt phẳng thử; đo **cạnh thực của bản in** bằng mét, tâm và hướng trong map thử. Ghi `<data_root>/marker_map.json` theo mẫu dưới đây. Các số `0.10`, `1.0`, `2.0` chỉ minh họa, phải thay bằng số đo. Marker PNG để in không có các số đo này.

```json
{
  "schema_version": 1,
  "map_version": "test-floor-1",
  "dictionary": "DICT_4X4_50",
  "coordinate_frame": {
    "origin": "bottom_left",
    "x_axis": "right",
    "y_axis": "up",
    "z_axis": "up",
    "length_unit": "m",
    "angle_unit": "rad",
    "heading_reference": "marker_top_left_to_top_right"
  },
  "markers": [
    {
      "id": 7,
      "side_length_m": 0.10,
      "center": {"x_m": 1.0, "y_m": 2.0},
      "heading_rad": 0.0
    }
  ]
}
```

Gốc map ở góc trái dưới sân thử; `x` sang phải, `y` và `z` hướng lên. `heading_rad` là góc ngược chiều kim đồng hồ từ `+x` tới cạnh từ **góc trên trái sang góc trên phải** của marker khi nhìn mặt in. ID phải duy nhất trong 0–49, cạnh dương; chưa biết kích thước hoặc pose thì chưa đăng ký mốc. File cục bộ và payload PC sau này dùng cùng schema JSON.

## Phát lại ảnh đã chụp

Chạy tại gốc repo trên Pi:

```bash
PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.replay_aruco_pose \
  --session-id <session_uuid> \
  --intrinsics /duong/dan/intrinsics.json \
  --marker-map /duong/dan/marker_map.json
```

Lệnh lấy `<data_root>` từ `PI_ARUCO_DATA_DIR` hoặc `~/.local/share/robot-pi/aruco/`. Có thể truyền `--data-root /duong/dan/tuyet/doi`. Mỗi lần chạy tạo `<data_root>/pose_runs/<run_uuid>/results.jsonl` và `report.md`, không ghi đè ảnh nguồn hoặc kết quả cũ. `--run-id <uuid>` cho phép đặt trước mã lần chạy.

Mỗi dòng JSON là một frame: `POSE_OK` kèm `pose`, hoặc `POSE_UNAVAILABLE` với `pose: null` và `reason`. `position_m` là tọa độ camera `(x_m, y_m, z_m)`; `rotation_map_camera` là ma trận 3×3 đổi vector từ trục camera sang trục map. Bản ghi có frame ID, timestamp của frame nguồn, phiên bản map/nội tại, marker đã dùng, các nghiệm PnP, RMS chiếu lại (pixel), thời gian quét/PnP. Thiếu file, file sai và nội tại không khớp chế độ ảnh có mã lỗi riêng; `configuration_error_detail` ghi thêm nguyên nhân đọc/kiểm tra. Khi có nhiều mốc trong ảnh, bước này chọn **một** mốc đã đăng ký có diện tích ảnh lớn nhất. Kết quả chưa có ngưỡng sai số đạt/không đạt.

Nếu có số đo **độc lập** của vị trí và hướng camera trên giá đỡ, có thể bổ sung `ground_truth_camera_pose` vào JSON cạnh ảnh như `pose.position_m` và `pose.rotation_map_camera`. Chỉ bản ghi có số đo 3D đầy đủ và hợp lệ mới có `ground_truth_error` gồm sai số vị trí (m) và góc (rad). Ảnh chưa khảo sát độc lập vẫn dùng thử pipeline nhưng không tham gia tính sai số.

## Ghi kết quả trực tiếp trên Pi

PiService chỉ ghi pose khi cấu hình **cả hai** biến trước khi khởi động:

```bash
export PI_ARUCO_POSE_INTRINSICS=/duong/dan/intrinsics.json
export PI_ARUCO_MARKER_MAP=/duong/dan/marker_map.json
python3 RaspberryPi/Workspace/main.py
```

Luồng ArUco hiện có quét frame mới nhất, công bố ID/góc ảnh trước, rồi tính và ghi pose vào `<data_root>/pose_runs/live_<camera_session_id>.jsonl`. Một frame chỉ quét một lần; khi Pi xử lý chậm, frame trung gian có thể bị bỏ. Bản ghi trực tiếp có `age_ms`, `frames_skipped_since_previous`, `scan_time_ms` và `total_processing_time_ms`. Không cần PC GET để Pi quét hoặc ghi. Nếu PnP, nội tại, danh mục hay file log lỗi, quan sát ID/góc ảnh giai đoạn 0 vẫn hoạt động. Khi chưa đặt đủ hai biến, PiService chỉ chạy luồng quan sát hiện có.

Trên Pi thật, kiểm tra lần lượt marker hợp lệ, ID chưa đăng ký, mất/che marker và camera mất frame. So frame/timestamp giữa quan sát và log; đo độ trễ, tỷ lệ pose hợp lệ và số frame bị bỏ. Với hai nghiệm IPPE hợp lệ, bản thử này chỉ chọn nghiệm tốt nhất nếu RMS của nghiệm còn lại **ít nhất gấp đôi**; nếu không, ghi `PNP_AMBIGUOUS` với `pose: null`. Đây là quy tắc chọn nghiệm tạm thời để thử, không phải ngưỡng khẳng định độ chính xác; phải xem lại sau phép đo trên Pi và giá đỡ. Không dùng pose cũ thay thế. Muốn đánh giá sai số, đo pose giá đỡ bằng phương pháp độc lập. Chỉ chuyển sang ticket 04 sau khi kiểm chứng pose camera trên giá đỡ; lúc này vẫn chưa có pose tâm xe.
