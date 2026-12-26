# Quy trình camera trên cao nối PC: ticket 01 → 06

Tài liệu này nối **thứ tự, đầu vào, đầu ra và việc người vận hành cần làm** cho sáu ticket của [spec.md](spec.md). Tại thời điểm viết, **chưa có ticket nào được triển khai**: mọi mô tả bên dưới là kế hoạch. Không có lệnh nào được bịa cho phần chưa có mã; lệnh thật sẽ được ghi vào ticket tương ứng khi nó hoàn tất. Quyết định gốc ở [decisions.md](decisions.md), các việc hoãn ở [deferred-work.md](deferred-work.md).

```text
01a ─→ 01b ─→ 01c (= ticket 01) ──→ 02 Pi lưu pose ──→ 03 PC gửi pose + bộ giả lập ──┐
                                                                      ├──→ 05 Chuyển hẳn ──→ 06 Tài liệu
04 PC dùng camera cục bộ ─────────────────────────────────────────────┘
```

Ticket 04 không phụ thuộc Pi nên làm song song với 01–03. Sau ticket 01–04 đạt, bốn điều kiện mở lại stage0/stage1 trong `decisions.md` đã có đủ cơ sở để đánh giá; việc mở lại là một quyết định riêng của bạn, không nằm trong sáu ticket.

Pose lưu trên Pi nằm dưới `~/.local/share/robot-pi/aruco/pose_sessions/` (hoặc `PI_ARUCO_DATA_DIR`), ngoài repo.

## Ticket 01 — Pi nhận pose theo phiên camera

[Ticket 01 (cha)](issues/01-pi-pose-intake.md), làm theo ba lát cắt: [01a](issues/01a-pi-pose-first-sample.md) → [01b](issues/01b-pi-pose-camera-session.md) → [01c](issues/01c-pi-pose-freshness.md). "Blocked by: 01" ở các ticket khác nghĩa là cả ba lát đã xong.

**Đầu vào:** `PiHttpServer` hiện có, token Bearer hiện có, hợp đồng gói pose D19.

**Đầu ra:** `POST /v1/pose`, `POST /v1/pose/end`, `GET /v1/pose` trên Pi; máy trạng thái phiên camera; hai ngưỡng nạp từ biến môi trường; tài liệu route trong `RaspberryPi/Workspace/docs/`; `.gitignore` không còn chặn test mới.

**Theo từng lát:**

- **01a:** nhận và kiểm tra một mẫu, đọc lại bằng `GET /v1/pose`, component `pose_intake`, bỏ ignore test. Pi giữ mẫu mới nhất bất kể phiên.
- **01b:** một phiên hoạt động, `camera_session_epoch`, `seq` trùng/cũ, `/v1/pose/end`.
- **01c:** hai ngưỡng thời gian, `usable`, tuổi pose, phiên hết hạn và quay lại cùng phiên.

**Bạn làm sau khi có mã:** đọc tài liệu route, xem danh sách trường có hợp lý không (hợp đồng là bản tạm, đây là lúc sửa tên trường rẻ nhất), và chạy bộ test Pi sau mỗi lát.

**Check trước khi sang ticket 02:** test của cả ba lát qua cùng nhau, các test Pi cũ vẫn qua, và bạn đồng ý với danh sách trường trong `GET /v1/pose`.

## Ticket 02 — Pi lưu pose theo phiên camera

[Ticket 02](issues/02-pi-pose-storage.md)

**Đầu vào:** ticket 01.

**Đầu ra:** `pose_sessions/<camera_session_id>/pose.jsonl` và `session.json`; cờ `storage_ok` trong `GET /v1/pose`.

**Bạn làm sau khi có mã:** xem nội dung hai file mẫu từ test có đủ thông tin bạn cần khi điều tra; xác nhận hai giới hạn tạm (50 MB, 20 phiên) hợp lý với thẻ nhớ Pi.

**Check trước khi sang ticket 03:** test lưu trữ qua, kể cả bộ ghi cố ý lỗi mà pose vẫn được chấp nhận.

## Ticket 03 — PC gửi pose và bộ giả lập nghiệm thu

[Ticket 03](issues/03-pc-pose-sender-simulator.md)

**Đầu vào:** ticket 01 và 02, `PiHttpClient` hiện có.

**Đầu ra:** `PoseSender`; các hàm `post_pose`, `end_pose_session`, `read_pose`; bộ giả lập `pose_simulator` kèm kịch bản JSON; báo cáo độ trễ của một lần chạy.

**Bạn làm sau khi có mã:** chạy bộ kịch bản nghiệm thu trong pytest. Sau đó, khi có Pi thật, chạy bộ giả lập từ PC tới Pi qua Wi-Fi và ghi độ trễ trung vị, p95; số này quyết định có cần bật HTTP/1.1 keep-alive hay không (đang hoãn).

**Check trước khi sang ticket 05:** toàn bộ kịch bản nghiệm thu qua trên `PiHttpServer` trong tiến trình. Đây chính là điều kiện "Pi nhận pose từ PC bằng giả lập, lưu theo phiên, xử lý mất kết nối" trong `decisions.md`.

## Ticket 04 — PC dùng camera cục bộ trong dashboard

[Ticket 04](issues/04-pc-local-camera.md)

**Đầu vào:** camera USB nối PC; nguồn `DEMO` có sẵn; `PoseEstimator`, `FloorCalibration` và `PoseFilter` hiện có.

**Đầu ra:** nguồn `LOCAL CAMERA` trong dashboard với preview, `LocalCameraWorker`, vòng đời phiên camera (mở là phiên mới, tự mở lại khi mất), phát hiện ArUco và pose chạy ngoài luồng GUI.

**Bạn làm sau khi có mã:** gắn camera trên cao hoặc camera thử, mở `LOCAL CAMERA`, xem preview, rút rồi cắm lại camera và xem dashboard báo `LOST` rồi vào phiên mới mà không đơ.

**Check trước khi sang ticket 05:** test tự động qua và bạn đã thử với camera thật. Đây là điều kiện "camera mới kết nối được với PC và preview chạy" trong `decisions.md`.

## Ticket 05 — Chuyển hẳn sang đường pose mới

[Ticket 05](issues/05-switch-to-pose-path.md)

**Đầu vào:** ticket 03 và 04.

**Đầu ra:** dashboard gửi pose về Pi và hiện POSE LINK; giao diện không còn `PI CAMERA`/Camera link; module camera Pi bên PC đóng băng; Pi tắt camera mặc định bằng `PI_CAMERA_ENABLED`.

**Bạn làm sau khi có mã:** chạy với Pi, camera USB và Wi-Fi thật theo các bước trong ticket: mở camera, che marker xe, rút camera, tắt dashboard đột ngột, mở dashboard thứ hai. Ghi độ trễ thật.

**Check trước khi sang ticket 06:** bài thử `DEMO` → Pi trong tiến trình qua, và các tình huống chạy thật đã được bạn xác nhận hoặc ghi lại là chưa thử.

## Ticket 06 — Đồng bộ tài liệu

[Ticket 06](issues/06-sync-documentation.md)

**Đầu vào:** mã đã hoàn tất của ticket 01–05, đã commit.

**Đầu ra:** `SOURCE_MAP.md`, các sơ đồ Archify, `config/README.md`, đánh dấu stage0/1 là hoãn, bảng đối chiếu bốn điều kiện mở lại stage0/1.

**Bạn làm sau khi có mã:** đọc bảng đối chiếu bốn điều kiện và quyết định có mở lại stage0/stage1 hay làm tiếp phương pháp hiệu chuẩn (đang trong `deferred-work.md`).

**Hoàn tất khi:** sơ đồ và `SOURCE_MAP.md` chỉ chứa dẫn chứng đã xác minh trên mã đã commit.
