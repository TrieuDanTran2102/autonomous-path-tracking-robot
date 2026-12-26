# Bối cảnh nhanh cho agent mới

> Ảnh chụp ngữ cảnh ngày 2026-12-24, theo `feature/path-tracking` tại HEAD `16870e8ff2997e1f3592b2c57ce64dd6f36087ae`. **Cập nhật 2026-12-25 trên `feature/overhead-camera-pc`:** bảng "Trạng thái đã kiểm tra" và "Chọn nguồn" đã sửa theo nhánh này (camera nối PC, Pi chỉ nhận pose); các câu nhắc `16870e8` bên dưới là lịch sử của nhánh cũ. Đây là điểm bắt đầu để chọn đúng nguồn đọc, không thay thế việc kiểm tra HEAD và working tree ở phiên làm việc mới.

## Đọc lần đầu, theo thứ tự

1. Chạy `git status --short --branch`, `git log -1 --oneline` và `git show --stat --oneline HEAD`. Xác nhận đang ở nhánh bạn định làm (`feature/overhead-camera-pc` hoặc `feature/path-tracking`); nếu commit đã đổi, ưu tiên thay đổi mới hơn nội dung file này. Tại thời điểm kiểm tra cuối, working tree sạch và HEAD là `16870e8`.
2. Đọc [AGENTS.md](../AGENTS.md) và [SOURCE_MAP.md](../SOURCE_MAP.md). Source map là **mục lục chọn lát cắt**, không phải bằng chứng rằng code ở HEAD vẫn giống sơ đồ. Sơ đồ tổng quan, PC, Pi và giao tiếp ghim ở `52788c5`, sơ đồ STM32 ở `0364f44`; sơ đồ thu ảnh (hoãn, mã đã xóa) ghim ở `3a4856a`.
3. Đọc hai quyết định [camera trên xe](adr/0001-onboard-camera-floor-aruco.md) và [Pi sở hữu pose ArUco](adr/0002-pi-owns-aruco-pose.md), rồi [việc để sau](feature-path-tracking/deferred-work.md). Ba file ngắn này chốt hướng đi và giới hạn phạm vi rõ hơn các tài liệu kiến trúc cũ.
4. Nếu task thuộc ArUco giai đoạn 1, đọc [kế hoạch trước/sau khi gắn camera](feature-path-tracking/aruco-stage1-before-after-mount.md) và **chỉ issue liên quan** dưới `.scratch/aruco-stage1/issues/`. Với thu ảnh, bắt đầu từ [issue 01](../.scratch/aruco-stage1/issues/01-traceable-image-capture.md); mở [spec giai đoạn 1](../.scratch/aruco-stage1/spec.md) khi cần hợp đồng hoặc tiêu chí đầy đủ.
5. Chọn hàng đúng task trong `SOURCE_MAP.md`, sau đó mới mở vài file thực thi và test liên quan. Đối chiếu code tại HEAD trước khi sửa. Không đọc đệ quy toàn bộ `pc_software/`, `RaspberryPi/` hoặc `stm32_cube_test/` trong lượt đầu.

## Đồ án đang hướng tới đâu

Hệ gồm dashboard PC, Raspberry Pi 4 và STM32. PC là giao diện vận hành và gửi yêu cầu; Pi giữ camera, giao tiếp HTTP với PC và điều phối UART xuống STM32; STM32 điều khiển motor và giữ cơ chế dừng an toàn khi mất heartbeat. Luồng vận hành cũ, demo và các công cụ thử vẫn tồn tại, nên phải xác định **nguồn camera và mode** trước khi kết luận một phép đo pose có ý nghĩa gì.

Định hướng của nhánh này: camera gắn ở đầu xe, nhìn chéo xuống các marker ArUco **cố định trên sàn**. Pi sẽ dùng marker đã biết kích thước và pose trong map để tính pose tâm xe `(x, y, θ)`. Mô hình demo/PC cũ dùng camera cố định trên cao nhìn marker trên xe, nên không được xem là phép định vị vận hành mới. Giai đoạn hiện tại tập trung chứng minh quan sát ArUco và chuẩn bị dữ liệu ảnh có thể truy vết, trước khi tính pose xe, EKF hoặc tự bám đường.

Map dùng hệ tọa độ dự kiến: gốc góc trái dưới, `x` sang phải, `y` lên trên, vị trí theo mét và góc dương ngược chiều kim đồng hồ từ `+x`. Kích thước/vị trí marker, nội tại camera, phép lắp camera–tâm xe, tốc độ và ngưỡng sai số cần được đo trên phần cứng thật; không lấy số tham khảo trong sơ đồ làm tiêu chí nghiệm thu.

## Trạng thái đã kiểm tra ở HEAD

| Lát cắt | Trạng thái tại HEAD | Nguồn xem nhanh |
| --- | --- | --- |
| Pose xe từ camera nối PC | PC mở camera USB, tìm marker, tính Pose xe và gửi `POST /v1/pose` (không gửi ảnh); Pi nhận, kiểm tra và lưu theo phiên camera. Đã kiểm bằng test và bộ giả lập; chưa thử Wi-Fi/hiệu chuẩn sân thật. Camera Pi đã bị gỡ. | [Nhận pose trên Pi](../RaspberryPi/Workspace/docs/POSE_INTAKE.md), [ADR 0004](adr/0004-overhead-camera-pc-computes-pose.md) |
| Thu ảnh giai đoạn 1 | Đã xóa cùng camera Pi (quyết định D25). Sơ đồ thu ảnh chỉ còn giá trị lịch sử. Mã cũ ở tag `pre-prune-pi-camera`. | [Sơ đồ thu ảnh](../documents/diagrams/source_map/capture.architecture.json) |
| Hiệu chuẩn nội tại, PnP, pose tâm xe | Vẫn là bước thiết kế/kiểm chứng tiếp theo, hoãn đến khi bốn điều kiện mở lại trong `.scratch/overhead-camera-pc/decisions.md` đạt. Pi Workspace giữ các công cụ ngoại tuyến `vision/camera_intrinsics.py`, `camera_pose.py` và `marker_map.py` chỉ để tham chiếu. | [Thiết kế giai đoạn 1](feature-path-tracking/aruco-stage1-codebase-design.md), [kế hoạch thử](feature-path-tracking/aruco-test-stages.md) |
| Mission, path tracking, EKF, tránh vật cản | Mục tiêu về sau; không suy ra đã tích hợp chỉ vì có endpoint mission hoặc nút trên dashboard. | [Ý tưởng và quyết định dần](feature-path-tracking/idea.md), [việc để sau](feature-path-tracking/deferred-work.md) |

`HEAD` hiện tại `16870e8` chỉ ngừng theo dõi một ghi chú bench giai đoạn 0; xem thêm `git log -4 --stat` để thấy lát cắt tính năng và bản sửa gần nhất. Các checklist trong `.scratch` có thể vẫn để `ready-for-agent` hoặc ô chưa tick dù một phần đã được code ở HEAD triển khai. `.scratch/` và `GLOSSARY.md` bị ignore khỏi Git, vì vậy hãy dùng chúng như ghi chú làm việc cục bộ, không coi chúng là bằng chứng của HEAD.

## Chọn nguồn khi đào sâu

| Cần hiểu | Mở trước |
| --- | --- |
| Kiến trúc, phạm vi PC–Pi–STM32 | `SOURCE_MAP.md` và sơ đồ **JSON** tương ứng trong `documents/diagrams/source_map/`; chỉ mở HTML khi muốn xem tương tác trực quan. |
| Giao diện dashboard, PI LINK, POSE LINK, camera cục bộ | Hàng PC và giao tiếp trong `SOURCE_MAP.md`; tiếp đến `pc_software/src/autonomous_robot_pc/gui.py`, `camera/local_camera.py`, `camera/pose_processor.py`, `communication/pose_uplink.py`, `communication/http_client.py`. |
| Nhận pose và HTTP Pi | `RaspberryPi/Workspace/robot_pi/app/pi_service.py`, `pose/pose_intake.py`, `pose/pose_store.py`, `api/http_server.py`, rồi `test/test_pose_http.py`. |
| UART, motor, an toàn STM32 | Hàng Pi UART và STM32 trong `SOURCE_MAP.md`; mở `stm32_cube_test/App/` theo chính câu hỏi, không suy từ tài liệu ESP32 cũ. |
| Quyết định, ticket, test thực địa | `docs/adr/`, `docs/feature-path-tracking/`, `.scratch/<feature>/spec.md` và issue liên quan. Phân biệt **đã thiết kế**, **đã có code**, **đã thử trên phần cứng**. |

## Quy tắc ưu tiên khi nguồn mâu thuẫn

Với hành vi **đang có**, kiểm tra working tree và code/test của HEAD trước; dùng `git show` để hiểu thay đổi mới. Với **định hướng**, ưu tiên ADR và quyết định mới trong `docs/feature-path-tracking/` cùng spec/issue đúng feature; đối chiếu lại với HEAD vì spec có thể đi trước code. `SOURCE_MAP.md` giúp định vị file, không xác nhận trạng thái triển khai. `documents/architecture/` và README cũ có thể mô tả camera trên cao, ESP32 hoặc quyền sở hữu path tracking trước khi nhánh này đổi hướng; chỉ dùng chúng để truy vết lịch sử trừ khi task yêu cầu rõ.
