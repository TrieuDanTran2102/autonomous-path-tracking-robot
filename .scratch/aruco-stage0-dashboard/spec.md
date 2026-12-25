# Spec: Quan sát marker ArUco giai đoạn 0 trên dashboard PC

> **HOÃN.** Stage0 (hiện ID marker từ camera Pi lên dashboard) bị hoãn. Camera gắn trên Pi đã bị bỏ: camera cố định trên cao nối với PC và PC tính Pose xe ([ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md)); mã camera Pi bị xóa theo D25. Chỉ điều chỉnh lại stage0/stage1 khi bốn điều kiện trong [decisions.md](../overhead-camera-pc/decisions.md#điều-kiện-mở-lại-stage0stage1) đã được kiểm chứng. Nội dung bên dưới giữ nguyên làm lịch sử, **không dùng làm hướng dẫn hiện hành**.

Status: ready-for-agent

## Problem Statement

Pi đã nhận đúng ID `07` và `17` bằng phép thử terminal, nhưng người vận hành chưa xem được **Quan sát marker ArUco** trên dashboard. Dashboard hiện lấy ảnh Pi rồi chạy bộ tính **Pose xe** của mô hình camera cố định nhìn marker trên nóc xe. Mô hình đó không phù hợp với camera gắn trên xe nhìn marker dưới sàn và có thể tạo ra thông tin pose sai. Cấu hình camera mặc định của PiService còn ép chế độ ảnh từng thất bại trên camera thật, dù camera chạy được ở chế độ native.

Người vận hành cần nhìn thấy ID đang được Pi nhận diện, phân biệt rõ không thấy marker với ảnh cũ, lỗi quét hoặc lỗi HTTP. Pi phải tiếp tục quét khi PC không mở dashboard vì Pi là nơi xử lý chính; PC chỉ quan sát. Giai đoạn này chưa tính pose từ marker sàn và chưa điều khiển xe bằng ArUco.

## Solution

Khi camera Pi chạy, Pi tự quét những frame mới mà camera công bố, giữ một kết quả hoàn tất gần nhất và tiếp tục quét ngay cả khi không có PC kết nối. Một HTTP GET có Bearer token cho PC đọc kết quả đó dưới dạng JSON, gồm trạng thái, các ID và bốn góc pixel, thông tin frame, thời điểm nguồn và tuổi dữ liệu. GET không kích hoạt xử lý ảnh.

Khi mở `PI CAMERA`, dashboard lấy kết quả định kỳ và hiển thị **mẫu A — Dải gọn** ngay dưới preview: trạng thái cùng lời giải thích bên trái, các ID hai chữ số bên phải. Mỗi phản hồi thay toàn bộ danh sách ID. Dashboard không tính hoặc hiển thị **Pose xe** bằng pipeline PC cũ cho nguồn này; chế độ demo vẫn dùng pipeline cũ. JPEG preview và kết quả ArUco độc lập, nên lỗi riêng của endpoint ArUco không làm mất preview còn hoạt động.

## User Stories

1. Là người vận hành, tôi muốn mở `PI CAMERA` và thấy ID marker dưới ảnh, để kiểm tra nhận diện mà không đọc terminal Pi.
2. Là người vận hành, tôi muốn thấy `07` và `17` khi từng marker nằm trước camera, để đối chiếu với marker đã in.
3. Là người vận hành, tôi muốn thấy cả hai ID khi cả hai marker cùng nằm trong frame, để biết Pi không chỉ giữ một marker.
4. Là người vận hành, tôi muốn thấy hai mục riêng nếu hai marker vật lý trùng ID, để không mất một quan sát.
5. Là người vận hành, tôi muốn danh sách ID được thay ở mỗi phản hồi mới, để ID đã rời ảnh không còn hiển thị như đang thấy.
6. Là người vận hành, tôi muốn thấy `NO_MARKER` sau một frame đã quét nhưng không thấy marker, để phân biệt với việc chưa có kết quả.
7. Là người vận hành, tôi muốn thấy `WAITING_FOR_SCAN` trước kết quả quét đầu tiên, để không hiểu nhầm là camera đã kiểm tra và không thấy marker.
8. Là người vận hành, tôi muốn thấy `NO_FRESH_FRAME` và danh sách rỗng khi ảnh hoặc kết quả quá hạn, để không tin vào ID cũ.
9. Là người vận hành, tôi muốn thấy `SCAN_ERROR` và danh sách rỗng khi bộ quét lỗi, để biết lỗi nhận diện khác lỗi camera.
10. Là người vận hành, tôi muốn preview JPEG tiếp tục hiển thị nếu riêng endpoint ArUco gặp lỗi, để vẫn quan sát được camera.
11. Là người vận hành, tôi muốn lỗi xác thực, kết nối hoặc endpoint chưa hỗ trợ được báo ở vùng ArUco và xóa ID cũ, để không nhầm chúng với `NO_MARKER`.
12. Là người vận hành, tôi muốn đóng `PI CAMERA` thì dừng lấy dữ liệu ArUco và xóa ID trên dashboard, để trạng thái cũ không còn hiện diện.
13. Là người vận hành, tôi muốn nguồn `PI CAMERA` báo chưa có **Pose xe**, để không coi ID marker sàn là tọa độ xe.
14. Là người dùng demo, tôi muốn pipeline pose PC cũ tiếp tục hoạt động trong demo, để phép thử cũ không bị hỏng.
15. Là người vận hành, tôi muốn Pi tiếp tục quét khi dashboard đóng hoặc PC mất kết nối, để việc xử lý chính trên Pi không phụ thuộc giao diện quan sát.
16. Là người vận hành, tôi muốn Pi mở camera ở chế độ native mặc định đã chạy được, để thử tích hợp trên camera thật.
17. Là người vận hành, tôi muốn vẫn có thể cấu hình độ phân giải/FPS chủ động khi đã thử được chế độ đó, để phù hợp camera khác.
18. Là người phát triển, tôi muốn mỗi quan sát có ID nguyên, bốn góc pixel, kích thước frame và tên từ điển, để đối chiếu dữ liệu ảnh mà không suy diễn pose.
19. Là người phát triển, tôi muốn kết quả có `frame_id`, mã phiên PiService, thời điểm nguồn và tuổi dữ liệu, để phát hiện frame lặp, khởi động lại và kết quả hết hạn.
20. Là người phát triển, tôi muốn GET ArUco chỉ đọc kết quả có sẵn, để HTTP không quyết định việc quét camera có chạy hay không.
21. Là người phát triển, tôi muốn Pi chỉ xử lý mỗi frame được công bố tối đa một lần, bỏ frame cũ khi chậm và không tích hàng đợi, để bộ nhớ và độ trễ không tăng mãi.
22. Là người phát triển, tôi muốn lỗi quét được cô lập và Pi tiếp tục thử frame mới, để preview và dịch vụ vẫn hoạt động.
23. Là người thử nghiệm, tôi muốn thử luồng Pi–HTTP bằng frame giả và luồng PC–dashboard bằng phản hồi HTTP giả, để kiểm tra hành vi trước khi đến bàn thử thật.
24. Là người thử nghiệm, tôi muốn kiểm tra trên Pi và PC thật với ID `07`/`17`, mất marker, mất camera và khởi động lại Pi, để xác nhận hành vi quan sát cuối cùng.

## Implementation Decisions

- Raspberry Pi sở hữu camera và bộ quét **Quan sát marker ArUco**. Một camera feed dùng chung cho preview và nhận diện; không mở camera lần hai. Bộ quét tự chạy khi camera chạy, độc lập với PC và STM32.
- Giai đoạn đầu quét trên các frame BGR mà camera feed đang công bố cho preview, không tạo nhánh frame gốc tốc độ cao. Quét tối đa một frame tại một thời điểm, mỗi `frame_id` tối đa một lần, chỉ giữ kết quả mới nhất và bỏ frame bị vượt qua khi xử lý chậm. Nhịp thực phải đo trên Pi; khoảng 10 FPS preview hiện tại không phải mục tiêu hiệu năng được cam kết.
- PiService mặc định để camera chọn độ phân giải/FPS native; chỉ gọi cấu hình độ phân giải/FPS khi người vận hành đặt giá trị rõ ràng. Các ghi đè này phải được kiểm tra giá trị hợp lệ. HTTP và nhận diện hoạt động khi STM32 không nối.
- Bộ quét dùng `DICT_4X4_50` và trả mọi marker được nhận diện trong frame, ID từ `0` đến `49`, kể cả các quan sát trùng ID. Không lọc theo bộ ảnh in `0`–`19`. Mỗi quan sát chỉ chứa ID và bốn góc pixel; chưa suy ra **Pose xe** hoặc tọa độ **Bản đồ điều hướng**.
- Cung cấp `GET /v1/camera/aruco` trên HTTP server hiện có, yêu cầu Bearer token như các endpoint camera khác. HTTP 200 trả JSON với `Cache-Control: no-store`; lỗi xác thực/kết nối vẫn theo cơ chế HTTP hiện có. GET chỉ đọc trạng thái đã quét, không gọi OpenCV. Không thêm kết nối TCP đẩy sự kiện.
- JSON chứa `status`, `camera_session_id`, `frame_id`, `capture_time_ms`, `age_ms`, `dictionary`, `frame_width_px`, `frame_height_px` và `observations`. Mỗi phần tử `observations` chứa `id` là số nguyên và `corners_px` là bốn cặp tọa độ `[x, y]` của frame BGR được xử lý, theo thứ tự OpenCV trả về theo chiều kim đồng hồ. `camera_session_id` đổi khi PiService khởi động lại; `frame_id` tiếp tục tăng khi camera mở lại trong cùng PiService. Trường frame/thời điểm/kích thước có thể rỗng khi chưa từng có frame; dữ liệu chẩn đoán frame cũ không làm cho quan sát cũ trở nên tươi.
- `capture_time_ms` là thời điểm Pi đọc được frame, không được mô tả là thời điểm phơi sáng phần cứng khi camera không cung cấp nó. `age_ms` tính từ đồng hồ monotonic của Pi tại lúc trả HTTP. PC cộng toàn bộ thời gian GET vào tuổi kết quả và không so trực tiếp đồng hồ tường PC với Pi.
- Các trạng thái JSON là `DETECTED`, `NO_MARKER`, `WAITING_FOR_SCAN`, `NO_FRESH_FRAME`, `SCAN_ERROR`. `NO_MARKER` chỉ có sau một frame tươi đã quét và không có marker. Trước kết quả đầu tiên là `WAITING_FOR_SCAN`; frame hoặc kết quả quá 1.500 ms là `NO_FRESH_FRAME`. `SCAN_ERROR` của lượt quét mới nhất ưu tiên kết quả cũ, xóa quan sát và cho phép quét frame sau để phục hồi. Mọi trạng thái ngoài `DETECTED` có `observations` rỗng.
- PC chỉ poll kết quả ArUco khi `PI CAMERA` đang mở. Poll chạy ngoài luồng giao diện, không làm chậm UI hoặc preview JPEG. Preview và kết quả đi bằng hai GET riêng; không đòi cùng frame và không vẽ ID/góc lên ảnh. Lỗi/404 ở endpoint ArUco chỉ ảnh hưởng vùng kết quả ArUco.
- Dashboard dùng **mẫu A — Dải gọn** từ prototype Qt: một dải dưới preview, trạng thái và lời giải thích bên trái, ID hai chữ số bên phải. Khi không có ID, hiển thị trạng thái/giải thích, không giữ chip cũ. Bỏ các nút đổi biến thể và trạng thái giả lập của prototype khỏi dashboard thật.
- Khi là `PI CAMERA`, PC không chạy bộ tính pose ArUco dựa trên camera cố định trên cao, không vẽ overlay pose/marker của bộ đó và nhãn pose báo chưa có **Pose xe**. Demo vẫn chạy bộ tính pose cũ. Các thao tác calibration, nhấp tạo waypoint, CSV và mission giữ nguyên mã trong phạm vi này; người vận hành không dùng waypoint tạo từ ảnh Pi để chạy mission trong phép thử giai đoạn 0. Chưa thêm chặn tự động cho trường hợp đó.
- Không tự ghi lịch sử quan sát/ảnh xuống file. Chưa tính pose, độ tin cậy xác suất hay covariance; chưa quyết định hiệu năng, ngưỡng sai số hoặc bố trí marker cuối cùng.

## Testing Decisions

- Bài test tốt kiểm tra hành vi quan sát được qua HTTP và dashboard: trạng thái, ID và frame đúng, dữ liệu cũ bị xóa, lỗi được cô lập, preview/demo tiếp tục hoạt động. Không khóa test vào số lần gọi hàm private hay cấu trúc luồng nội bộ.
- Dùng điểm nạp frame giả hiện có của camera feed trên Pi rồi gọi endpoint HTTP thật với Bearer token. Kiểm tra `DETECTED`, `NO_MARKER`, `WAITING_FOR_SCAN`, `NO_FRESH_FRAME`, `SCAN_ERROR`, frame lặp, marker trùng ID, lỗi xác thực, camera mất frame và khôi phục. Tiền lệ là bài test HTTP camera bằng fake capture.
- Dùng phản hồi HTTP giả ở PC rồi kiểm tra dashboard Qt ngoài màn hình: dải A hiển thị ID `07`/`17`, thay danh sách khi trạng thái đổi, xóa ID khi lỗi/hết hạn/đóng camera, preview không mất khi endpoint ArUco lỗi, `PI CAMERA` không chạy pose PC, demo vẫn chạy. Tiền lệ là bài test Pi camera worker và dashboard Qt hiện có.
- Thử thủ công trên Pi và PC thật: mở `PI CAMERA`, đưa lần lượt marker `07`, `17`, cả hai, rồi bỏ hết; ngắt camera; khởi động lại Pi; xác nhận ID/trạng thái đúng và demo vẫn hoạt động. Đo nhịp quét và độ trễ thực tế trên Pi, nhưng không đặt ngưỡng đạt trước khi có số đo.

## Out of Scope

- Tính **Pose xe** từ marker sàn, đăng ký **Mốc ArUco** trong map, hiệu chuẩn nội/ngoại tại camera, EKF, Pure Pursuit và điều khiển STM32 từ ArUco.
- Thay đổi logic calibration, nhấp ảnh tạo waypoint, lưu/nạp CSV, gửi mission hoặc chặn mission dựa trên nguồn waypoint.
- Vẽ khung marker lên JPEG preview, đồng bộ chính xác frame JPEG với JSON, lịch sử kết quả hoặc log ảnh tự động.
- ToF, vật cản, tính lại đường, xác nhận sai số định vị/hiệu năng bằng ngưỡng số chưa đo trên Pi thật.

## Further Notes

- Spec này là phần tích hợp mới của giai đoạn 0; spec định vị ArUco trước đây vẫn mô tả các giai đoạn pose sau này. Hai spec không được hiểu là cùng một phạm vi triển khai.
- Mẫu A đã được chọn sau khi xem prototype có ba bố cục; prototype chỉ dùng dữ liệu giả lập. Bản tích hợp sản phẩm lấy cấu trúc dải gọn, không mang theo bộ điều khiển mẫu.
- Các quyết định theo glossary và hai ADR: camera gắn trên xe nhìn marker dưới sàn; Pi sở hữu phép đo ArUco/pose vận hành. Giai đoạn 0 mới công bố **Quan sát marker ArUco**.
- Bước kiểm chứng ưu tiên hai điểm nối hiện có: Pi frame giả → HTTP thật và PC phản hồi HTTP giả → Qt dashboard, rồi mới xác nhận trên phần cứng thật.
