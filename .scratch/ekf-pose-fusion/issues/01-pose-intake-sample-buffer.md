# 01: Pi lộ từng pose camera cho EKF

**What to build:** `PoseIntake` hiện chỉ giữ mẫu mới nhất và không lộ thời gian nhận, nên Bộ lọc vị trí không đọc được mỗi pose đúng một lần. Thêm một bộ đệm vòng cho các mẫu `VALID` đã chấp nhận và một hàm đọc "từ sau mẫu X", đúng như `UartProtocol.imu_samples_since` đã làm cho gz. Câu trả lời của `GET /v1/pose` không đổi.

**Parent:** [spec.md](../spec.md)

**Blocked by:** không (đây là lát cắt đầu).

**Status:** ready-for-agent

- [x] `PoseIntake` giữ một bộ đệm vòng giới hạn (khoảng 128 mẫu, một hằng số rõ tên) cho các mẫu `status = VALID` mà `submit` chấp nhận. Mẫu trùng `seq`, `seq` cũ, phiên bị thay hoặc đã kết thúc (bị từ chối) không vào bộ đệm.
- [x] Mỗi mục có `sample_id` tăng một cho mỗi mẫu nhận được và **không bao giờ dùng lại**, cả khi đổi **Phiên camera** hay khi bộ đệm đầy; `received_at` là `time.monotonic()` của Pi (đồng hồ tiêm vào được trong test, như `clock` hiện có); `camera_session_epoch`; pose (`x_m`, `y_m`, `heading_rad`); `quality`.
- [x] Hàm công khai `samples_since(sample_id)` trả danh sách mẫu mới hơn `sample_id`, cũ tới mới, an toàn khi gọi từ luồng khác (dùng khóa hiện có). Khoảng trống `sample_id` cho biết bộ đệm đã đầy.
- [x] Không đổi gì trong câu trả lời của `GET /v1/pose`, `snapshot()`, bộ ghi `PoseStore`, hay các ngưỡng `pose_timeout_ms`/`session_expiry_ms`.
- [x] Test thuần với đồng hồ giả: đọc từ `sample_id` đã biết không sót không trùng, bộ đệm đầy thì mất mẫu cũ nhất và `sample_id` vẫn tăng, mẫu bị từ chối không vào bộ đệm, mẫu `MARKER_MISSING`, `POSE_LOST` và các `status` không phải `VALID` không vào bộ đệm, đổi phiên không làm `sample_id` quay lại. Test của `PoseIntake` và `test_pose_http.py` hiện có vẫn qua.
