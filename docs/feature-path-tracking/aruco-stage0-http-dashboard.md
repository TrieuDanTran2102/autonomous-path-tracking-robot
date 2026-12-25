# Brainstorm: quan sát ArUco giai đoạn 0 trên dashboard

Trạng thái: đã chốt phạm vi qua phỏng vấn thiết kế. Tài liệu này ghi các quyết định cho phần tích hợp PC–Pi; chưa phải spec triển khai.

## Mục tiêu

Pi nhận diện marker bằng camera đang nối với Pi và công bố **Quan sát marker ArUco** cho dashboard PC. Dashboard cho người vận hành thấy các ID đang được nhận diện dưới khu vực camera. Kết quả này chưa phải **Pose xe**.

## Quyết định đã chốt

- PC chủ động lấy kết quả mới nhất bằng HTTP GET có Bearer token trên kết nối TCP/HTTP hiện có; Pi không mở kênh TCP đẩy sự kiện mới.
- Một kết quả gắn với frame đã chụp, gồm mọi quan sát `DICT_4X4_50` trong frame: ID, bốn góc pixel, thông tin frame và thời điểm chụp. Không lọc theo 20 ảnh mẫu đã in. Hai marker vật lý trùng ID tạo hai quan sát và dashboard hiển thị cả hai.
- Dashboard thay toàn bộ danh sách ID ở mỗi lần lấy kết quả. Frame mới không thấy marker thì hiển thị `NO_MARKER`; mất frame, kết quả hết hạn và lỗi kết nối là các trạng thái riêng, không giữ ID cũ như đang hiện diện.
- Kết quả hiển thị dưới khu vực camera khi `PI CAMERA` đang mở; đóng camera thì dừng lấy kết quả và xóa danh sách. Bốn góc đi trong dữ liệu nhưng chưa vẽ khung trên preview.
- Khi nguồn là `PI CAMERA`, PC không dùng bộ tính pose ArUco cũ dành cho camera nhìn từ trên cao và không hiển thị pose xe suy ra từ ảnh đó. Chế độ demo cũ tiếp tục hoạt động. Các nhãn pose ở nguồn `PI CAMERA` báo chưa có **Pose xe**.
- PiService ưu tiên mở camera ở chế độ mặc định đã chạy được trên Pi thay vì ép 1280×720/15 FPS với camera hiện tại. Một `CameraFeed` sở hữu camera và dùng chung cho preview và nhận diện.
- Bước đầu nhận diện trên frame mới nhất mà `CameraFeed` đang công bố cho preview; chưa tách luồng frame gốc tốc độ cao. Chưa tự lưu lịch sử quan sát xuống file.
- Preview JPEG và kết quả nhận diện được lấy bằng hai GET riêng. Giai đoạn 0 chấp nhận chúng lệch vài frame; không vẽ khung/ID lên preview để ngầm khẳng định hai kết quả cùng một frame. `frame_id` vẫn có trong kết quả để đối chiếu khi cần.
- Bốn góc là tọa độ pixel của frame mà Pi xử lý, theo [thứ tự chiều kim đồng hồ OpenCV trả về](https://docs.opencv.org/4.8.0/javadoc/org/opencv/objdetect/ArucoDetector.html); kết quả còn mang kích thước ảnh và tên từ điển. UI hiện ID, không hiện bốn góc.
- Kết quả mang thời điểm chụp `capture_time_ms` của Pi và `age_ms` tại thời điểm trả HTTP. PC quyết định độ mới từ tuổi dữ liệu, không so trực tiếp đồng hồ PC với Pi.
- Có mã phiên camera để phân biệt `frame_id` sau khi `PiService` khởi động lại với frame cũ. Pi xử lý mỗi frame được công bố tối đa một lần, chỉ giữ kết quả mới nhất và được bỏ frame cũ khi chậm.
- Endpoint trả JSON với trạng thái rõ như `DETECTED`, `NO_MARKER`, `NO_FRESH_FRAME`; danh sách quan sát rỗng khi không có kết quả tươi. Lỗi HTTP xác thực/kết nối vẫn khác trạng thái quan sát. Nếu riêng endpoint ArUco lỗi hoặc Pi cũ chưa hỗ trợ, PC xóa ID, báo lỗi trong khu vực ArUco và giữ preview JPEG nếu nó còn hoạt động.
- Giai đoạn 0 dùng giới hạn tuổi 1.500 ms hiện có của `CameraFeed` làm ngưỡng tạm thời. PC tính cả thời gian GET vào tuổi kết quả; ngưỡng sẽ được xem lại theo phép đo Pi thật.
- Mã phiên camera chỉ đổi khi `PiService` khởi động lại, không đổi khi camera mở lại trong cùng tiến trình. Frame ID cần tiếp tục tăng trong cùng phiên. Lỗi bộ quét mới nhất ưu tiên trạng thái `SCAN_ERROR` và xóa ID ngay, kể cả khi còn kết quả cũ chưa quá 1.500 ms; preview và PiService vẫn chạy. Pi tiếp tục quét các frame mới để phục hồi mà không cần GET. Trước kết quả quét đầu tiên hiển thị `WAITING_FOR_SCAN`, không gọi là `NO_MARKER`.
- ID trong JSON là số nguyên; dashboard hiển thị hai chữ số, ví dụ `07` và `17`.
- Phiên tích hợp này không sửa mã mission, lưu CSV hoặc thao tác nhấp tạo waypoint. Các hành vi hiện có được giữ nguyên; người vận hành không dùng waypoint tạo từ ảnh Pi để chạy mission trong phép thử giai đoạn 0. Hệ thống chưa tự chặn trường hợp đó.
- Các thay đổi về lưu hiệu chuẩn Pi cũng được hoãn. Phiên này không sửa các nút/cơ chế hiệu chuẩn hiện tại; lựa chọn trước đó về hiệu chuẩn thử chỉ trong phiên không còn là yêu cầu triển khai của lượt này.
- Khi camera Pi chạy, bộ quét ArUco tự xử lý các frame mới mà `CameraFeed` công bố, kể cả khi PC không mở dashboard. Xử lý chính nằm ở Pi và sẽ phục vụ luồng Pi–STM32 về sau; dashboard PC chỉ để quan sát. Trước mắt dùng cùng nhịp frame preview và đo hiệu năng thực tế trên Pi sau khi tích hợp. Quyết định này thay thế mô hình GET kích hoạt quét ở Q38–Q43.
- Pi quét tối đa một frame tại một thời điểm; nếu xử lý chậm thì bỏ qua frame cũ, không tích hàng đợi. Mỗi `frame_id` được quét tối đa một lần.
- HTTP GET ArUco chỉ đọc kết quả quét hoàn tất gần nhất, không kích hoạt quét. Chưa có kết quả thì `WAITING_FOR_SCAN`; frame hoặc kết quả quá ngưỡng tuổi thì `NO_FRESH_FRAME` và ID rỗng; lỗi quét mới nhất thì `SCAN_ERROR` và ID rỗng ngay, kể cả khi còn kết quả cũ chưa quá 1.500 ms.
- `PiService` dùng chế độ camera native theo mặc định; chỉ yêu cầu độ phân giải/FPS khi người vận hành chủ động cấu hình một chế độ đã thử thành công. Thử dashboard không cần STM32; token HTTP vẫn bắt buộc, motor và mission không tham gia nhận diện.
- Kịch bản chấp nhận trên Pi và PC thật: mở `PI CAMERA`, lần lượt thấy ID `07` và `17`, thấy cả hai nếu cùng nằm trong ảnh, bỏ marker thì `NO_MARKER`, ngắt camera thì xóa ID và báo thiếu frame, khởi động lại Pi thì không giữ ID cũ; demo cũ vẫn chạy.
- Người dùng đã chọn **mẫu A — Dải gọn** trong [prototype Qt](../../pc_software/src/autonomous_robot_pc/aruco_dashboard_prototype.py): một dải kết quả ngay dưới preview, trạng thái và lời giải thích ở bên trái, các ID hai chữ số ở bên phải. Prototype dùng dữ liệu giả lập để so ba bố cục; chỉ bố cục A là quyết định cho dashboard thật. Các nút đổi bố cục/trạng thái mẫu không đi vào sản phẩm.

## Giới hạn và bước tiếp theo

- `CameraFeed` hiện công bố frame theo nhịp preview mặc định 10 FPS; phép thử `camera_probe` trên Pi từng đo chế độ camera mặc định 320×240, 23,4 FPS. Đây là hai phép đo/giới hạn khác nhau; chưa đo nhịp nhận diện trong PiService sau tích hợp.
- Camera gắn trên xe không có một phép đổi pixel → tọa độ sân cố định khi xe di chuyển. Vì các thao tác waypoint/mission hiện có không được sửa trong phiên này, phép thử ID trên dashboard không chứng minh được tọa độ waypoint từ ảnh Pi có thể dùng để vận hành.
- Phạm vi giai đoạn 0 đã được xác nhận: chưa tính **Pose xe**, chưa dùng kết quả để điều khiển STM32, chưa sửa calibration, waypoint, CSV hoặc mission. Quyết định cùng lựa chọn mẫu A đã được chuyển thành [spec tích hợp](../../.scratch/aruco-stage0-dashboard/spec.md) và hai ticket [01](../../.scratch/aruco-stage0-dashboard/issues/01-live-aruco-ids-on-dashboard.md), [02](../../.scratch/aruco-stage0-dashboard/issues/02-aruco-status-and-recovery.md).
- Sau khi các nhánh quyết định này được chốt, cập nhật spec/ticket cho tích hợp. Spec ArUco trước đó đã để luồng PC–Pi ngoài phạm vi của giai đoạn thử Pi độc lập.
