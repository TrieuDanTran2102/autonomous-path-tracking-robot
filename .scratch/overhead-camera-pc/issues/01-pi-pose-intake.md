# 01: Pi nhận pose theo phiên camera (ticket cha)

**What to build:** Một PC hoặc bộ giả lập gửi mẫu **Pose xe** tới Pi qua HTTP có token, và Pi trả lại qua `GET /v1/pose` mẫu mới nhất, **Tuổi pose**, trạng thái **Phiên camera** cùng việc pose có dùng được hay không. Pi chỉ giữ một phiên hoạt động, từ chối gói phiên cũ và gói `seq` cũ, và nhận ra PC im lặng. Dữ liệu chỉ nằm trong bộ nhớ; ghi file là ticket 02.

Ticket này đã được tách thành ba lát cắt dọc. **Làm theo thứ tự 01a → 01b → 01c, không làm trực tiếp ticket cha.** Mọi ticket khác ghi "Blocked by: 01" nghĩa là cả ba lát đã xong.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

## Các lát cắt

| Lát | Ticket | Chặn bởi | Giao ra |
| --- | --- | --- | --- |
| 1 | [01a](01a-pi-pose-first-sample.md) | — | `POST`/`GET /v1/pose`, kiểm tra và từ chối mẫu sai, `PoseIntake`, component `pose_intake`, bỏ ignore test, tài liệu route |
| 2 | [01b](01b-pi-pose-camera-session.md) | 01a | Một phiên hoạt động, `camera_session_epoch`, `seq` trùng/cũ, `/v1/pose/end`, các mã 409 |
| 3 | [01c](01c-pi-pose-freshness.md) | 01b | Hai ngưỡng thời gian, `usable`, tuổi pose, phiên hết hạn và quay lại cùng phiên |

## Hoàn tất khi

- [ ] 01a, 01b và 01c đều hoàn tất và test của cả ba qua cùng nhau.
- [ ] Các test Pi hiện có vẫn qua.
- [ ] Bạn đã xem danh sách trường trong `GET /v1/pose` (hợp đồng D19 là bản tạm) và đồng ý hoặc đã yêu cầu đổi tên trường trước khi ticket 02 và 03 dựa vào chúng.
