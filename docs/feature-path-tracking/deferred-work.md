# Những việc và quyết định để sau

Tài liệu này giữ lại các mục đã được nói rõ là **chưa cần trong phiên ArUco hiện tại**, hoặc chỉ có thể chốt sau phép đo/thảo luận khác. Nó không thay thế [spec ArUco](../../.scratch/path-tracking-aruco/spec.md), [ý tưởng path tracking](idea.md) hay [kế hoạch kiểm tra ArUco](aruco-test-stages.md). Khi mở lại một mục, đối chiếu quyết định mới với các tài liệu đó.

> **Cập nhật hướng camera trên cao nối PC.** Từ [ADR 0004](../adr/0004-overhead-camera-pc-computes-pose.md), PC (không phải Pi) tính Pose xe và gửi `POST /v1/pose`; các dòng bên dưới nói Pi tính pose là bối cảnh cũ. Các mục hoãn của hướng mới nằm ở [.scratch/overhead-camera-pc/deferred-work.md](../../.scratch/overhead-camera-pc/deferred-work.md); khi mở lại một mục, đối chiếu cả hai tài liệu.

## Chưa cần triển khai trong phiên ArUco

| Mục | Quyết định hiện tại | Mở lại khi |
| --- | --- | --- |
| Giao tiếp kết quả ArUco từ Pi sang PC | Pi là nguồn tính pose chính. Chưa cần chốt hoặc triển khai bản ghi kết quả mới nhất qua HTTP, cách PC polling hay Pi đẩy sự kiện. Vì vậy việc hiển thị/ghi log pose Pi trên dashboard PC chưa là tiêu chí hoàn thành của giai đoạn ArUco trên Pi. | Bắt đầu tích hợp dashboard hoặc mission cần nhận pose từ Pi. Khi đó xác định hợp đồng dữ liệu, tuổi phép đo và cách phân biệt frame sau khi camera khởi động lại. |
| PC nạp danh mục marker lên Pi | Giai đoạn thử ArUco dùng danh mục nạp cục bộ trên Pi. Hai cách nạp phải có cùng **cấu trúc dữ liệu logic**; endpoint và quy trình PC gửi trước mission chưa cần làm. | Tích hợp tạo/chọn mission và chuyển map sang Pi. |
| Dịch vụ tự động lưu ảnh/video trên Pi | Chưa cần. Vẫn giữ các ảnh hoặc đoạn clip đại diện và metadata trong quy trình thử nghiệm để điều tra frame nhận sai và phát lại PnP. Địa điểm/cách thu thập bộ ảnh thử được quyết định khi thực hiện phép thử; không coi log chỉ số tổng hợp là đủ. | Việc thu ảnh thủ công hoặc từ PC không đủ, đặc biệt khi PC mất kết nối hay khó tái hiện lỗi. |
| Hoàn thiện công cụ ArUco giai đoạn 0 sau lần thử một marker | Mục tiêu ngắn hiện tại chỉ là một marker trước camera và ID trên terminal. Đầu ra frame gốc độc lập với JPEG preview, thống kê FPS, nhiều marker/ID dự kiến và ảnh mẫu kèm metadata được giữ cho bước sau. | Lần thử đơn hoạt động và cần đo tốc độ, độ ổn định hoặc khảo sát nhiều marker trên sân. |
| EKF, IMU/encoder và Pure Pursuit | Chưa thuộc phiên tập trung vào ArUco. ArUco phải tạo phép đo có thời điểm và trạng thái rõ để dùng làm đầu vào cho EKF sau này. | Phép đo ArUco đã được kiểm chứng độc lập và bắt đầu giai đoạn hợp nhất cảm biến/điều khiển. |
| Tự chạy mission và điều khiển motor từ pose ArUco | Chưa triển khai. Điều kiện phải có pose hợp lệ trước mission đã được nêu, nhưng luồng ARM/START và bám đường thuộc giai đoạn tích hợp sau. | Tích hợp mission, điều khiển và cơ chế dừng an toàn. |
| Giai đoạn 2 chạy xe thật | Chỉ chuẩn bị cách ghi và đối chiếu dữ liệu. Người vận hành sẽ chạy tay tốc độ thấp sau khi giai đoạn 1 có pose kiểm chứng được và đường điều khiển tay sẵn sàng. | Có xe/camera lắp thật, mốc đo độc lập và điều kiện vận hành giai đoạn 2. |

## Chờ phép đo thật trước khi chốt

| Mục | Điều đã thống nhất | Dữ liệu cần có |
| --- | --- | --- |
| Góc lắp, vùng nhìn, số lượng/kích thước/khoảng cách marker | Camera ở đầu xe nhìn chéo xuống sàn; marker tránh vệt bánh. Chưa đặt số lượng hoặc khoảng cách bằng giả định. | Ảnh từ camera đã lắp, độ phân giải/focus thực tế, phạm vi sân camera quan sát được. |
| Tốc độ và chất lượng phép đo | `15–30 Hz`, `~100 ms` trên sơ đồ chỉ là tham khảo. Chưa đặt ngưỡng FPS, độ trễ, sai số vị trí/hướng, tỷ lệ pose hợp lệ, tuổi tối đa hay ngưỡng loại nghiệm. | Log trên Raspberry Pi 4 và camera thật tại các điểm đo độc lập, cả khi đứng yên và di chuyển. |
| Độ bất định cho EKF | Chưa tự gán covariance hoặc xác suất tin cậy từ điểm `quality` hiện có. | Phép đo nhiễu và sai số ArUco trên phần cứng thật, phân tách theo điều kiện quan sát. |
| Thuật toán pose dùng lâu dài | Thử PnP một marker trước; so PnP nhiều marker trên cùng bộ ảnh khi thấy từ hai marker. Homography từng frame và phương án tia–mặt sàn là đối chứng nếu cần. | Sai số, tỷ lệ hợp lệ, độ trễ và frame nhận sai của từng phương án trên cùng dữ liệu. |
| Định dạng file danh mục marker và hiệu chuẩn | Cấu trúc logic của danh mục marker đã chốt; chưa cần chốt JSON/YAML hay cách đóng gói file hiệu chuẩn. | Bắt đầu công cụ tạo/nạp dữ liệu thật và cần hợp đồng file ổn định. |

## Để sau trong feature path tracking rộng hơn

| Mục | Quyết định hoặc câu hỏi được giữ lại | Mở lại khi |
| --- | --- | --- |
| Ý tưởng 2: xe tự khảo sát map rồi quay về đầu | Là nhánh sau Ý tưởng 1. Chưa chốt cách camera tạo map và tiêu chí map đủ dùng. | Bắt đầu nghiên cứu bài toán dựng map từ cảm biến gắn xe. |
| Biểu diễn và định dạng Bản đồ điều hướng | Map phải phân biệt vùng đi được/vùng cấm; chưa chốt file format, lưới hay hình học. Nếu dùng lưới, kích thước ô và cách xử lý đường chéo còn mở. | Có kích thước xe, sai số định vị thực đo và yêu cầu planner cụ thể. |
| Vật cản ToF thật | Chưa tích hợp ToF. Vật cản có hình dạng không biết trước, đến liên tục từ ToF; Bộ lập đường sẽ tính lại liên tục. Hợp đồng "đa giác/hình tròn kèm `ttl`" từng bàn **không còn là hướng đã chốt**. Phiên đầu của Bộ lập đường **không** triển khai tránh vật cản (xem mục "Bộ lập đường: để sau" bên dưới). | Có dữ liệu cảm biến, góc đo, timestamp, pose xe và phạm vi phanh an toàn. Câu hỏi mở: biểu diễn (điểm hay lưới chiếm chỗ), tần số, timestamp, cách quy về hệ map, xử lý nhiễu. |
| Đích bị chặn hoặc không có đường thay thế | Điểm kết thúc là bắt buộc nếu đi được; chính sách dừng/báo lỗi khi đích bị chặn chưa chốt. | Thiết kế trạng thái mission và quy tắc an toàn của planner. |
| Hai chỉ số so đường | Tỷ lệ giữ Đường tham chiếu và mức tăng chiều dài Đường thay thế sẽ làm sau các chức năng cơ bản; công thức và ngưỡng chấp nhận chưa chốt. Vệt chạy thực tế là phép đo khác, cần telemetry. | Đã có đường tham chiếu, đường thay thế và sau đó là telemetry chạy thật. |
| Kiểm chứng sai số pose liên tục lúc xe đang lăn | Hiện không có camera tham chiếu thứ hai. Các điểm xe dừng cho sai số tại điểm dừng; không chứng minh sai số liên tục khi đang lăn. | Có nguồn ground truth độc lập phù hợp hoặc một phương pháp đo khác đã được kiểm chứng. |

## Bộ lập đường: để sau

Phiên đầu của Bộ lập đường chỉ nạp Bản đồ điều hướng (đa giác, file cục bộ trên Pi có phiên bản), kiểm tra và làm mịn Đường tham chiếu qua `POST /v1/mission`, trả Đường đang bám qua `GET /v1/mission/plan`, và **khai báo** module Tính đường thay thế (trả `NOT_IMPLEMENTED`, chưa có endpoint gọi tới). Các quyết định dưới đây đã chốt nhưng chưa triển khai.

| Mục | Quyết định đã chốt | Mở lại khi |
| --- | --- | --- |
| Kiểm tra Nguy cơ va chạm | Quét vùng chiếm chỗ của xe cộng khoảng đệm dọc phần **chưa đi** của đường từ Pose xe hiện tại. Khoảng đệm là tham số cấu hình; khoảng phanh an toàn chờ dữ liệu thật. | Có hợp đồng vật cản ToF. |
| Tiến độ trên đường | Tính bằng độ dài cung `s`. Lớp phiên mission giữ `s`; lõi thuật toán thuần nhận `s` làm gợi ý, tìm trong cửa sổ quanh `s`, chỉ tiến không lùi. Mission mới hoặc Đường thay thế bắt đầu từ `s = 0`. Mất `s` và có nhiều ứng viên → `PROGRESS_AMBIGUOUS`. Kích thước cửa sổ chờ nhiễu pose thật. Khi có Bộ bám đường, chủ sở hữu tiến độ có thể chuyển sang đó. | Làm kiểm tra Nguy cơ va chạm hoặc Bộ bám đường. |
| `PATH_SELF_PROXIMITY` | Đường tự cắt hoặc quay lại gần chính nó vẫn được phép, nhưng có cảnh báo; khi có cảnh báo, `PROGRESS_AMBIGUOUS` là lỗi thật. Ngưỡng "gần" là tham số cấu hình. | Làm tiến độ trên đường. |
| Tính Đường thay thế | Đi từ Pose xe hiện tại, vòng qua vật cản, nối lại Đường tham chiếu tại điểm đầu tiên sau đoạn bị chặn mà đi tới được. Không có điểm nối hoặc đích bị chặn → `BLOCKED` kèm lý do (`GOAL_BLOCKED`, `NO_PATH`, `START_BLOCKED`...); không tự đổi đích. Điều kiện hợp lệ: bắt đầu tại pose, kết thúc tại điểm cuối, không giao vật cản/vùng cấm kể cả khoảng đệm, nằm trong vùng đi được, nối lại ở điểm chưa đi. | Có hợp đồng vật cản và Nguy cơ va chạm hoạt động. |
| Đề xuất và chấp nhận Đường thay thế | Bộ lập đường chỉ **đề xuất**; Đường đang bám giữ nguyên cho đến khi có thao tác chấp nhận kèm phiên bản. Vật cản biến mất không tự đưa xe về Đường tham chiếu. | Mở các endpoint pose/plan/accept. |
| Endpoint đã định hình nhưng chưa mở | ~~`POST /v1/mission/pose`~~ (đã bị thay bằng `POST /v1/pose`, nhận Pose xe từ PC; xem [ENDPOINTS.md](../../RaspberryPi/Workspace/docs/ENDPOINTS.md)), `POST /v1/mission/plan/accept`; endpoint vật cản chờ hợp đồng ToF. Dùng tiền tố `/v1/` và token hiện có. | Cùng các mục trên. |

Bộ bám đường (Pi chạy, gửi `(v, ω)` định kỳ, STM32 giữ watchdog) đã ghi ở [ADR 0003](../adr/0003-pi-runs-path-tracker.md); chưa triển khai trong phiên này.

## Không cần lặp trong kế hoạch ArUco hiện tại

- Người vận hành đã xác nhận xe dừng thật bằng STOP. Kế hoạch ArUco không yêu cầu chạy lại riêng phép thử STOP; nếu phần cứng hoặc đường điều khiển thay đổi, đánh giá lại điều kiện này.
