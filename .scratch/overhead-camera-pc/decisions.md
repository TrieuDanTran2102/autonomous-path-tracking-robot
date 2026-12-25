# Camera trên cao nối với PC: các quyết định

Ghi ngày 2026-12-25, nhánh `feature/overhead-camera-pc` (tách từ `904be93` của `feature/path-tracking`). Đây là bản ghi quyết định sau buổi thảo luận, chưa phải spec. Spec và issues sẽ được viết ở bước P0 dựa trên file này.

## Hướng mới

Camera không gắn trên Pi nữa. Camera được lắp cố định trên cao, nối trực tiếp với PC. Marker gắn trên xe (**Marker xe**) và các marker cố định trên sân cùng nằm trong ảnh. PC chạy thuật toán ArUco để tính **Pose xe** rồi gửi về Pi. Pi không gửi ảnh lên PC nữa.

Pi vẫn chịu trách nhiệm **Bộ lập đường** và **Bộ bám đường** (ADR 0003 giữ nguyên). STM32 vẫn là nơi duy nhất cấp PWM.

## Quyết định

| # | Chủ đề | Quyết định |
| --- | --- | --- |
| D1 | Nguồn ảnh của dashboard | PC tự chạy mã lấy ảnh từ camera cục bộ và hiện preview. Bỏ cơ chế Camera link và mọi cơ chế liên quan camera gắn trên Pi khỏi dashboard. |
| D2 | Đường truyền pose PC→Pi | Dùng lại hạ tầng HTTP hiện có (tiền tố `/v1/`, Bearer token), vì chỉ gửi pose, không gửi ảnh. Chưa đo thì chưa đổi sang UDP/TCP. |
| D3 | Session | Mỗi lần mở camera là một `session_id` mới. Pose được lưu theo `session_id`. Phải có xử lý mất kết nối (PC↔Pi, camera, mất marker xe). |
| D4 | Session mới khi mission đang RUNNING | Session mới nghĩa là camera hoặc PC vừa reset. Pi dừng xe và chờ người vận hành xác nhận, không tự chạy tiếp. Cơ chế đồng bộ để không phải chạy lại từ đầu sẽ bàn sau (xem danh sách tạm hoãn). |
| D5 | Bản đồ marker sân | Pi giữ một bản sao tọa độ marker. Giai đoạn này người dùng nhập tay. Mỗi gói pose kèm `map_id` hoặc hash; Pi **từ chối pose khi hash lệch** để không cho xe chạy với tọa độ sai. |
| D6 | Code camera trên Pi và stage0/stage1 | Giữ nguyên làm nguồn tham khảo, không xóa. Tắt mặc định bằng cờ cấu hình để Pi không khởi động camera khi chạy bình thường. Tạm hoãn mọi việc phát triển thêm. |
| D7 | Quy trình | Mọi chỉnh sửa nằm trên nhánh `feature/overhead-camera-pc`, không sửa trực tiếp `feature/path-tracking`. Các file agent (`AGENTS.md`, `GLOSSARY.md`, `docs/`, `.scratch/`) không còn bị `.gitignore` chặn. |

## Điều kiện mở lại stage0/stage1

Chỉ điều chỉnh stage0 và stage1 sau khi cả bốn điều kiện sau đã được kiểm chứng:

1. Camera mới kết nối được với PC và preview chạy trên dashboard.
2. Pi nhận được pose từ PC, kiểm thử bằng bộ giả lập PC.
3. Pose được lưu theo `session_id` (mỗi lần mở camera là session mới).
4. Các trường hợp mất kết nối được xử lý: mất mạng PC↔Pi, PC dừng, camera rút ra, camera không thấy marker xe, session cũ gửi muộn.

## Danh sách tạm hoãn

- **Đồng bộ sau session mới giữa mission.** D4 chỉ dừng xe và chờ xác nhận. Cách tiếp tục mission mà không chạy lại từ đầu cần thảo luận riêng.
- **Cơ chế PC gửi bản đồ marker sang Pi.** Hiện nhập tay (D5).
- **Pose pipeline của PC.** Chưa quyết định dùng lại `aruco_localizer.py`, `pose_filter.py`, `pose_stream.py` hay viết lại. Hoàn thiện sau khi dashboard mới đi vào hoạt động; người dùng sẽ yêu cầu.
- **Stage0 và stage1.** Xem điều kiện ở trên. Khi mở lại cần xác định lại phạm vi: hiệu chuẩn nội tại vẫn cần cho camera mới, nhưng chạy trên PC.

## Đề xuất chưa chốt (từ thảo luận)

Các mục này chưa được duyệt; chỉ ghi để P0 xét lại.

- Gói pose: `session_id`, `seq`, `t_capture`, `status` (`tracking` hoặc `lost`), `x`, `y`, `θ`, chỉ số chất lượng, `map_id`. Gửi `lost` rõ ràng để Pi phân biệt "camera không thấy xe" với "PC im lặng".
- Pi tính tuổi pose theo thời điểm Pi nhận, không so thẳng timestamp của PC. Quá hạn thì Bộ bám đường gửi `v=0`. Giá trị timeout chốt sau khi đo.
- Pi chỉ giữ một session đang hoạt động; `seq` reset theo session; gói cũ hoặc đảo thứ tự bị bỏ. PC gửi `session_end` khi đóng camera.
- Cấu hình PC cần độ cao marker xe so với sàn và độ lệch marker so với tâm hình chiếu thân xe.
- Camera: thread riêng, luôn lấy khung mới nhất, tự mở lại khi mất, khóa exposure.
- Pi lưu pose nhận được vào `sessions/<session_id>/` dạng JSONL.

## Hệ quả với tài liệu

- ADR 0001 (camera trên xe) và ADR 0002 (Pi sở hữu pose ArUco) bị thay thế bởi một ADR mới. ADR 0003 giữ nguyên.
- `GLOSSARY.md`: thêm **Marker xe**, **Session**, **Pose bị mất**; sửa nghĩa **Mốc ArUco** thành marker sân dùng để xác định quan hệ camera với mặt sàn.
- `SOURCE_MAP.md` và các sơ đồ Archify (overview, pc, pi, interfaces, capture) cần cập nhật khi mã thay đổi.

## Lộ trình

- **P0 – Tài liệu:** ADR mới, glossary, spec, issues cho tính năng này.
- **P1 – Pi nhận pose:** endpoint, session, timeout, log, kèm bộ giả lập PC phát pose có lỗi chủ ý.
- **P2 – PC mở camera:** preview, vòng đời session, xử lý mất kết nối, dashboard bỏ nguồn Pi camera.
- **P3 – PC tính pose thật:** marker sân và marker xe, gửi về Pi; so với vị trí đo tay.
- **P4 – Mở lại stage0/stage1** theo phạm vi mới, và quyết định pose pipeline PC.
