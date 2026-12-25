# Quy trình ArUco giai đoạn 1: ticket 01 → 04

> **HOÃN.** Quy trình stage1 này bị hoãn. Camera gắn trên Pi đã bị bỏ: camera cố định trên cao nối với PC và PC tính Pose xe ([ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md)); mã camera Pi bị xóa theo D25. Chỉ điều chỉnh lại stage0/stage1 khi bốn điều kiện trong [decisions.md](../overhead-camera-pc/decisions.md#điều-kiện-mở-lại-stage0stage1) đã được kiểm chứng. Nội dung bên dưới giữ nguyên làm lịch sử, **không dùng làm hướng dẫn hiện hành**.

Tài liệu này nối **đầu vào, đầu ra và việc người vận hành cần làm** cho bốn
ticket. [Ticket 01](issues/01-traceable-image-capture.md)
và [ticket 02](issues/02-a4-camera-intrinsics.md)
đã có mã và test không dùng phần cứng; chúng vẫn cần kiểm tra bằng Pi, camera và
bản in thật. [Ticket 03](issues/03-aruco-camera-pose.md) đã có mã và test không dùng
phần cứng; vẫn cần kiểm tra với số đo mốc và camera thật. [Ticket 04](issues/04-mounted-vehicle-pose-validation.md)
chưa triển khai. Lệnh ticket 03 được mô tả trong
[ARUCO_CAMERA_POSE.md](../../RaspberryPi/Workspace/docs/ARUCO_CAMERA_POSE.md).
Mã ticket 03 ở các commit `33a336c`, `efe1a6d`, `16c0f12`; 75 bài test Pi
Workspace đã qua trong WSL. Kết quả này chưa thay thế phép đo trên Pi thật.

```text
01: camera → PNG gốc + JSON theo phiên/mode
                ↓
02: ảnh calibration + validation + kích thước ô A4 đo thật
    → intrinsics.json + report.md
                ↓
03: nội tại + danh mục marker đã đo + ảnh pose_test
    → pose camera trong map thử, hoặc pose = null + lý do
                ↓
04: pose camera + phép lắp camera–tâm xe đo thật
    → pose xe (x, y, θ) trong map, hoặc pose = null + lý do
```

Gốc dữ liệu mặc định trên Pi là `~/.local/share/robot-pi/aruco/`. Nếu dùng
`PI_ARUCO_DATA_DIR`, mọi đường dẫn `<data_root>` bên dưới trỏ tới giá trị đó.
Ảnh PNG marker để in **không** chứa kích thước vật lý hoặc pose trên sân.

## Ticket 01 — Thu ảnh có thể truy vết

**Đầu vào:** Pi và camera USB hoạt động, PiService dùng đúng thiết bị/chế độ
camera, PC kết nối được Pi bằng IP và Bearer token. Vật cần chụp có thể là
chessboard A4 hoặc marker ArUco.

**Đầu ra:** `<data_root>/sessions/<session_id>/session.json` và các cặp
`<capture_id>.png`/`<capture_id>.json` trong `calibration/`, `validation/` hoặc
`pose_test/`. PNG là frame nguồn chưa khử méo hoặc vẽ marker; JSON ghi mode,
camera session, frame ID, thời điểm chụp và kích thước ảnh. PC đọc lại PNG đã
lưu để hiện ở khung bên phải.

**Người vận hành làm sau khi có mã:**

1. Trên Pi, cấu hình `PI_API_TOKEN`, `PI_CAMERA_DEVICE` và chạy từ gốc repo:

   ```bash
   python3 RaspberryPi/Workspace/main.py
   ```

2. Trên PC, cài `python -m pip install -e ./pc_software`, rồi chạy
   `python -m autonomous_robot_pc.capture_main`. Nhập IP/token, bấm **Test
   connection**, đợi **CAMERA LINK: LIVE** và xem preview.
3. Chọn đúng mode trước mỗi lần bấm **Chụp sau 3 giây**. Kiểm tra ảnh đọc lại
   hiện ở khung phải. Thử **Hủy** trong lúc đếm ngược: không có ảnh mới.
4. Trên Pi, kiểm tra mỗi ảnh có đủ cặp PNG/JSON trong đúng mode và ghi lại
   `session_id` để dùng cho ticket 02–03. Kiểm tra preview và nhận diện ID ArUco
   giai đoạn 0 vẫn chạy.

**Chuyển sang ticket 02 khi:** đã có ảnh bàn cờ thật ở nhiều vị trí/góc nhìn
trong `calibration` và **ảnh khác** trong `validation`, cùng một chế độ camera.
Chạy được công cụ chụp chưa chứng minh chất lượng ảnh đủ để hiệu chuẩn.

## Ticket 02 — Hiệu chuẩn nội tại camera bằng chessboard A4

**Đầu vào:** Các cặp PNG/JSON của ticket 01, một bàn cờ đen trắng in trên A4,
số góc trong theo hai chiều và cạnh ô **đo trên bản in thật** (mm). Ghi chúng
vào `<data_root>/chessboard.json`; xem mẫu và giải thích trong
[CAMERA.md](../../RaspberryPi/Workspace/docs/CAMERA.md).
Mọi phiên được gộp để fit phải dùng cùng chế độ/kích thước ảnh.

**Đầu ra:** `<data_root>/intrinsics/<calibration_version>/intrinsics.json`
chứa ma trận camera, hệ số méo, chế độ ảnh, phiên bản và nguồn ảnh đã dùng;
`report.md` ghi ảnh dùng/loại và kết quả đánh giá trên `validation`. Nếu fit
không thành công, chỉ có báo cáo lỗi, **không có** `intrinsics.json`. PNG gốc
không bị ghi đè; ảnh không nhận đủ góc được đánh dấu `selected: false` trong
JSON cạnh ảnh để lần sau bỏ qua.

**Người vận hành làm sau khi có mã:**

1. In bàn cờ ở tỷ lệ 100%, đếm góc trong, đo cạnh ô và điền
   `chessboard.json`. Không lấy cạnh ô từ tên hoặc pixel của ảnh mẫu.
2. Dùng `session_id` của ticket 01 để chạy lệnh offline từ gốc repo trên Pi:

   ```bash
   PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.calibrate_camera \
     --session-id <session_uuid>
   ```

   Nếu gốc dữ liệu tùy chỉnh chỉ nằm trong file cấu hình PiService, truyền
   thêm `--data-root <đường_dẫn_tuyệt_đối>` hoặc export `PI_ARUCO_DATA_DIR`
   trong terminal chạy lệnh. Lặp `--session-id` để gộp các phiên tương thích.
3. Đọc `report.md`: xác nhận ảnh `calibration` được dùng để fit, ảnh
   `validation` chỉ được đánh giá, ảnh bị loại có lý do. Nếu thiếu góc hoặc
   chất lượng ảnh kém, chụp thêm ảnh mới rồi tạo **phiên bản hiệu chuẩn mới**.
4. Giữ lại UUID phiên bản hiệu chuẩn và đối chiếu chế độ ảnh trong
   `intrinsics.json` với ảnh sẽ dùng cho ticket 03. Nếu đổi độ phân giải,
   tiêu cự hoặc ống kính, hiệu chuẩn lại trước khi dùng.

**Chuyển sang ticket 03 khi:** có `intrinsics.json` từ camera/chế độ ảnh thật
và đã xem báo cáo validation. Hiện chưa đặt ngưỡng RMS đạt/không đạt; phải đo
trên Pi và bản in thật. Ticket 02 xuất thông số để hiệu chỉnh méo hoặc đưa
vào PnP, không xuất hàng loạt ảnh khử méo.

## Ticket 03 — Đo pose camera từ Mốc ArUco

**Đầu vào:** nội tại hợp chế độ từ ticket 02; ảnh `pose_test` PNG/JSON
hoặc frame trực tiếp từ ticket 01; danh mục mốc `DICT_4X4_50` có phiên bản map,
ID duy nhất 0–49, cạnh vật lý, tâm và hướng **đã đo** trong hệ map thử. Cần
đo độc lập vị trí/hướng của giá đỡ camera nếu muốn đánh giá sai số pose.

**Đầu ra:** bản ghi **pose camera** trong map thử hoặc `pose = null`
kèm nguyên nhân; marker dùng, frame/thời điểm, phiên bản nội tại/map, sai số
chiếu lại và thời gian xử lý. Kết quả offline và trực tiếp dùng cùng dạng bản
ghi. Đây chưa phải pose tâm xe.

**Người vận hành làm:**

1. Cố định marker làm mốc thử, đo cạnh bản in và pose của nó trong map; lập
   danh mục mốc. Chỉ biết ID hoặc dùng kích thước file PNG là chưa đủ.
2. Dùng công cụ ticket 01 chụp `pose_test`: marker giữa/rìa ảnh, gần/xa, bị
   che và trường hợp không có marker. Ghi số đo giá đỡ độc lập nếu sẽ so sai số.
3. Chạy lệnh phát lại trên Pi từ gốc repo:

   ```bash
   PYTHONPATH=RaspberryPi/Workspace python3 -m robot_pi.diagnostics.replay_aruco_pose \
     --session-id <session_uuid> \
     --intrinsics /duong/dan/intrinsics.json \
     --marker-map /duong/dan/marker_map.json
   ```

   Đọc `<data_root>/pose_runs/<run_uuid>/results.jsonl` và `report.md`.
   Để ghi trực tiếp, export `PI_ARUCO_POSE_INTRINSICS` và `PI_ARUCO_MARKER_MAP`
   trỏ tới hai file trên rồi chạy PiService; kết quả ở
   `<data_root>/pose_runs/live_<camera_session_id>.jsonl`.
   Xem trường hợp có pose và `pose = null`, kiểm tra log/ảnh theo
   frame và phiên bản. Chỉ tính sai số cho ảnh có phép đo độc lập; đo tốc độ
   và frame bị bỏ trên Pi thật trước khi chọn ngưỡng.

**Chuyển sang ticket 04 khi:** pose camera đã được kiểm chứng trên giá đỡ với
marker và phép đo độc lập. Quan sát ID/góc ảnh giai đoạn 0 phải vẫn hoạt động
khi PnP lỗi.

## Ticket 04 — Đo Pose xe sau khi gắn camera

**Đầu vào dự kiến:** pose camera và danh mục mốc từ ticket 03; camera đã gắn
cố định trên xe; phép lắp 3D camera–tâm xe **đo từ xe thật**, có phiên bản và
trục/hướng rõ; mốc trên sân và các pose xe tại điểm dừng được đo độc lập.

**Đầu ra dự kiến:** **Pose xe** `(x, y, θ)` tại tâm hình chiếu thân xe trên sàn
trong hệ map, hoặc `pose = null` kèm lý do. Kết quả giữ phiên bản map/nội
tại/phép lắp, frame/thời điểm, marker và thông tin chất lượng. Có báo cáo riêng
về việc pipeline chạy được và sai số/hiệu năng đo được trên xe thật.

**Người vận hành sẽ làm sau khi có mã và gắn camera:**

1. Đo vị trí/hướng camera so với tâm xe để tạo bản phép lắp; không phỏng đoán
   từ ảnh. Nếu dời camera, đo lại phép lắp. Không ghi đè nội tại chỉ vì đổi
   góc lắp; nếu đổi độ phân giải, tiêu cự hoặc ống kính thì kiểm tra lại nội
   tại.
2. Khảo sát vùng nhìn thật, phần thân xe che ảnh, kích thước/vị trí/hướng
   marker trên sân. Từ số đo đó mới chọn số lượng và khoảng cách mốc.
3. Đặt xe ở nhiều điểm dừng có pose đo độc lập; thu ảnh/log để so `(x, y, θ)`
   và ghi cả phép đo hợp lệ lẫn bị loại. Sau đó đẩy xe bằng tay với **motor
   tắt** để xem mất/nhận lại marker.
4. Đọc báo cáo, phân biệt “có xuất pose” với “đạt sai số/hiệu năng”. Chưa dùng
   EKF, mission hoặc điều khiển motor để nghiệm thu ticket này.

**Hoàn tất ticket 04 khi:** phép lắp và pose xe được kiểm chứng bằng số đo thật
tại các điểm dừng. Kết quả ArUco vẫn có thể mất khi không thấy mốc; việc duy
trì ước lượng liên tục bằng encoder/IMU và EKF thuộc bước tích hợp sau.
