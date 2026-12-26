# 06: Đồng bộ tài liệu và checklist nghiệm thu phần cứng

**What to build:** Ghi lại mã đã chạy để người sau (kể cả người viết Bộ bám đường) tìm đúng chỗ, và đưa ra checklist phần cứng mà test host không thay được.

**Parent:** [spec.md](../spec.md)

**Blocked by:** [05](05-ekf-tuning-log-replay.md) — mã của 01 đến 05 đã hoàn tất và đã commit.

**Status:** ready-for-agent

- [x] Tài liệu thiết kế mã `docs/feature-ekf/ekf-codebase-design.md` mô tả mã đang có (không mô tả kế hoạch): luồng dữ liệu ba nguồn vào lõi, giao diện cho Bộ bám đường đọc **Pose ước lượng** trong tiến trình, bảng cấu hình và giá trị tạm, các quy tắc nguồn thiếu, vì sao chia như vậy; theo cấu trúc của [imu-gyro-codebase-design.md](../../../docs/feature-imu-gyro/imu-gyro-codebase-design.md). Chỉ dẫn chứng đã xác minh trên mã đã commit.
- [ ] `SOURCE_MAP.md` (đã thêm hàng và ghi chú; **chưa** tạo lại sơ đồ Archify vì mã chưa commit, xem ghi chú dưới): thêm hàng "Bộ lọc vị trí (EKF)" trỏ tới `robot_pi/ekf/`, `robot_pi/pose/pose_intake.py` và `robot_pi/app/pi_service.py`, và cập nhật các sơ đồ Archify (Pi, tổng quan, giao tiếp) và JSON liên quan; ghi lại commit mới khi dẫn chứng đã xác minh.
- [x] `GLOSSARY.md` đã có **Bộ lọc vị trí**, **Pose ước lượng**, **Tốc độ bánh** (không thêm chi tiết cài đặt). `docs/feature-imu-gyro/deferred-work.md`: cập nhật hàng "Thiết kế EKF" sang "đã triển khai, xem spec".
- [x] Danh sách các việc còn lại cho người vận hành, thành mục "Việc còn lại" cuối `spec.md` (người làm, không phải agent): (1) quay trái bằng tay thì `heading_rad` từ pose và `yaw_rate_rad_s` từ gz cùng tăng, và xác nhận hệ tọa độ sàn là hệ phải; (2) đẩy xe tiến thì `RL + RR` dương; (3) trên xe có motor chạy, gz và tốc độ bánh đủ sạch để lọc ổn định; (4) chạy xe với log bật, rồi phát lại để đo độ trễ pose và chỉnh nhiễu; (5) đo lại và thay các ngưỡng tạm (1000 ms, 11,3, 5 mẫu).
- [x] Không bịa số đo: mọi giá trị nhiễu và ngưỡng vẫn ghi "tạm, chưa đo" cho tới khi có số đo thật.

## Ghi chú khi triển khai

- Còn một việc cho lần sau: tạo lại các sơ đồ Archify (Pi, tổng quan, giao tiếp) và JSON, ghim commit mới, sau khi mã EKF được commit. `SOURCE_MAP.md` đã ghi rõ rằng sơ đồ hiện chưa vẽ EKF.
- Việc cho người vận hành nằm cuối [spec.md](../spec.md).
