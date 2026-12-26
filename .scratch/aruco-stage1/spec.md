# Spec: Chuẩn bị và kiểm chứng ArUco giai đoạn 1

> **HOÃN.** Stage1 (thu ảnh, nội tại camera, pose camera từ mốc) bị hoãn. Camera gắn trên Pi đã bị bỏ: camera cố định trên cao nối với PC và PC tính Pose xe ([ADR 0004](../../docs/adr/0004-overhead-camera-pc-computes-pose.md)); mã camera Pi bị xóa theo D25. Chỉ điều chỉnh lại stage0/stage1 khi bốn điều kiện trong [decisions.md](../overhead-camera-pc/decisions.md#điều-kiện-mở-lại-stage0stage1) đã được kiểm chứng. Nội dung bên dưới giữ nguyên làm lịch sử, **không dùng làm hướng dẫn hiện hành**.

Status: ready-for-agent

## Problem Statement

Người vận hành đã kiểm tra được **Quan sát marker ArUco** ở giai đoạn 0: Pi nhận ID và bốn góc ảnh, PC xem kết quả qua dashboard. Để tiến tới **Phép đo Pose xe bằng ArUco**, đội dự án còn thiếu bộ ảnh có thể truy vết, nội tại camera, **danh mục Mốc ArUco** với kích thước và pose đã đo, cùng phép lắp camera–tâm xe. Camera và Pi hiện chưa gắn lên xe. Nếu chờ lắp xong mới xây toàn bộ luồng chụp, hiệu chuẩn và tính pose, việc thử nghiệm giai đoạn 1 sẽ bị dồn vào lúc tích hợp phần cứng.

Người vận hành cần xem ảnh thật trước khi chụp, biết ảnh nào đã lưu trên Pi, tách ảnh hiệu chuẩn khỏi ảnh kiểm tra và ảnh thử pose. Kết quả thử trên giá đỡ chỉ chứng minh pose **camera** so với mốc thử; chưa thể gọi là Pose xe. Các con số về FPS, sai số, vùng nhìn và ngưỡng loại phép đo chưa được chốt vì chưa đo trên camera và cách lắp thật.

## Solution

Tiếp tục dùng một camera do PiService sở hữu. Tạo ứng dụng PC riêng để xem preview, chọn loại ảnh, đếm ngược và yêu cầu Pi lưu đúng một frame nguồn thành cặp PNG/JSON; PC đọc lại chính ảnh đã lưu để xác nhận. Dữ liệu được chia theo phiên, loại ảnh và cấu hình camera, đặt ngoài repository trên Pi.

Trước khi gắn camera lên xe, dùng một chessboard đen trắng in trên A4 để hiệu chuẩn **nội tại camera** bằng lệnh offline trên Pi, kiểm tra bằng tập ảnh độc lập. Dùng bộ nhận diện `DICT_4X4_50` hiện có, danh mục marker đã đo và PnP để tính **pose camera** từ ảnh thử, rồi so với giá đỡ được đo độc lập. Cùng pipeline có thể xử lý frame trực tiếp và ghi kết quả thử trên Pi; quan sát ID/góc ảnh giai đoạn 0 tiếp tục hoạt động.

Sau khi gắn camera cố định ở đầu xe, nhìn chéo xuống sân, đo riêng phép biến đổi camera–tâm xe, khảo sát marker và vùng nhìn thật. Khi ấy Pi mới đổi pose camera sang **Pose xe** tại tâm hình chiếu thân xe trên sàn. Giai đoạn 1 kiểm chứng pose khi xe đứng yên và khi đẩy xe bằng tay với motor tắt, chưa dùng EKF hay điều khiển xe theo pose.

## User Stories

1. Là người vận hành, tôi muốn mở công cụ chụp ảnh PC riêng khỏi dashboard chính, để thu dữ liệu mà không làm màn hình vận hành thêm phức tạp.
2. Là người vận hành, tôi muốn dùng lại kết nối Pi và preview đang có, để nhìn đúng camera mà PiService đang sử dụng.
3. Là người vận hành, tôi muốn thấy **PI LINK** và **CAMERA LINK** riêng, để biết lỗi kết nối khác với camera không có frame tươi.
4. Là người vận hành, tôi muốn chỉ bấm được Chụp khi Pi và camera sẵn sàng, để tránh yêu cầu lưu ảnh vô nghĩa.
5. Là người vận hành, tôi muốn xem preview ở khung thứ nhất và ảnh đã lưu ở khung thứ hai, để phân biệt hình trực tiếp với kết quả chụp.
6. Là người vận hành, tôi muốn chọn `calibration`, `validation` hoặc `pose_test` trước mỗi lần chụp, để ảnh được phân loại ngay khi lưu.
7. Là người vận hành, tôi muốn đổi loại ảnh trong cùng phiên, để thu đủ bộ dữ liệu mà không cần mở lại ứng dụng.
8. Là người vận hành, tôi muốn đếm ngược ba giây rồi chụp một ảnh, để có thời gian đặt chessboard hoặc marker.
9. Là người vận hành, tôi muốn hủy lượt đếm ngược, để bỏ lần chụp chưa phù hợp.
10. Là người vận hành, tôi muốn lượt đếm ngược tự hủy khi PI LINK hoặc CAMERA LINK mất, để Pi không nhận yêu cầu sau khi điều kiện chụp đã đổi.
11. Là người vận hành, tôi muốn Pi từ chối frame không có hoặc đã hết hạn, để không đưa ảnh cũ vào bộ dữ liệu.
12. Là người vận hành, tôi muốn Pi trả ID ảnh, frame ID và thời điểm nguồn, để biết chính xác ảnh nào đã được lưu.
13. Là người vận hành, tôi muốn khung ảnh đã chụp hiển thị lại PNG lấy theo ID từ Pi, để xác nhận file thật đã lưu chứ không nhầm với preview.
14. Là người vận hành, tôi muốn giữ ảnh đã lưu gần nhất cho tới khi ảnh mới lưu và đọc lại thành công, để lần chụp lỗi không xóa bằng chứng trước đó.
15. Là người vận hành, tôi muốn ảnh cũ được ghi rõ là ảnh lịch sử khi camera ngắt, để không hiểu nó là frame trực tiếp.
16. Là người vận hành, tôi muốn mỗi lần mở công cụ tạo một phiên ảnh mới, để các lượt thu dữ liệu không ghi đè nhau.
17. Là người vận hành, tôi muốn phiên ảnh mới khi PiService khởi động lại hoặc chế độ/kích thước frame đổi, để không trộn ảnh từ hai điều kiện camera.
18. Là người thử nghiệm, tôi muốn PNG nguồn không bị vẽ marker, khử méo hoặc nén JPEG trước khi lưu, để có thể chạy lại phép hiệu chuẩn và PnP.
19. Là người thử nghiệm, tôi muốn mỗi PNG có JSON cùng ID và một bản ghi cấu hình chung của phiên, để truy vết frame mà không lặp mọi thông tin ở một file chỉ mục lớn.
20. Là người thử nghiệm, tôi muốn lưu ảnh hiệu chuẩn, ảnh kiểm tra và ảnh thử pose trong ba tập riêng, để tập kiểm tra không tham gia phép fit.
21. Là người hiệu chuẩn, tôi muốn in một chessboard đen trắng trên A4 và đo cạnh ô thực tế, để phép hiệu chuẩn có thang đo vật lý đúng.
22. Là người hiệu chuẩn, tôi muốn ghi số góc trong và cạnh ô đo được vào cấu hình bảng trước khi chạy lệnh, để không suy kích thước từ file in hay tên ảnh.
23. Là người hiệu chuẩn, tôi muốn thử nhiều góc và vị trí bảng trong vùng nhìn, để dữ liệu nội tại thể hiện quang học camera đang dùng.
24. Là người hiệu chuẩn, tôi muốn lệnh Pi offline báo ảnh không tìm được góc chessboard, để biết ảnh nào không thể dùng.
25. Là người hiệu chuẩn, tôi muốn file nội tại có ma trận camera, hệ số méo, kích thước ảnh, phiên bản và nguồn ảnh, để Pi nạp đúng hiệu chuẩn cho chế độ camera.
26. Là người hiệu chuẩn, tôi muốn báo cáo liệt kê ảnh dùng, ảnh loại và kết quả trên tập `validation`, để tách việc tính nội tại khỏi việc kiểm tra nó.
27. Là người thử nghiệm, tôi muốn giữ ảnh gốc bị mờ hoặc bị loại và ghi lý do loại, để điều tra sau mà không làm mất dữ liệu.
28. Là người thử nghiệm, tôi muốn file PNG marker chỉ là mẫu in, còn kích thước in thật và pose trên sân nằm trong danh mục riêng, để không nhầm ảnh mẫu với phép đo hình học.
29. Là người thử nghiệm, tôi muốn danh mục marker JSON có ID, cạnh thực, pose, hướng và phiên bản map, để Pi biết phép đổi từ marker sang Bản đồ điều hướng.
30. Là người thử nghiệm, tôi muốn danh mục từ chối ID ngoài `DICT_4X4_50`, ID trùng hoặc kích thước không hợp lệ, để không tính pose từ dữ liệu mốc sai.
31. Là người thử nghiệm, tôi muốn dùng cùng cấu trúc danh mục cho file cục bộ bây giờ và dữ liệu PC nạp về sau, để kết quả thử có thể tái sử dụng.
32. Là người thử nghiệm, tôi muốn chụp marker bằng camera đặt nghiêng trên giá đỡ cứng và đo pose giá đỡ độc lập, để kiểm tra pose camera trước khi gắn xe.
33. Là người thử nghiệm, tôi muốn PnP một marker dùng bốn góc ảnh, kích thước marker và nội tại camera, để đánh giá phép đo ban đầu trên dữ liệu thật.
34. Là người thử nghiệm, tôi muốn kết quả pose camera ghi ID/frame/thời điểm, phiên bản map và nội tại, sai số chiếu lại và lý do loại, để phát lại frame đáng ngờ.
35. Là người thử nghiệm, tôi muốn pose không hợp lệ được biểu diễn bằng `pose = null` cùng nguyên nhân, để phép đo cũ không giả làm phép đo mới.
36. Là người thử nghiệm, tôi muốn ảnh không thấy marker, marker lạ, marker bị che hoặc nghiệm PnP mơ hồ được xử lý rõ ràng, để đo tỷ lệ quan sát hợp lệ.
37. Là người thử nghiệm, tôi muốn cùng pipeline xử lý ảnh đã lưu và frame trực tiếp trên Pi, để so kết quả offline với phép đo lúc camera chạy.
38. Là người thử nghiệm, tôi muốn ArUco tiếp tục công bố Quan sát marker ArUco dù bước PnP lỗi, để chức năng giai đoạn 0 không bị phụ thuộc vào pose.
39. Là người thử nghiệm, tôi muốn đo tốc độ xử lý, tuổi dữ liệu và frame bị bỏ trên Pi thật, để đặt mục tiêu hiệu năng từ số đo thay vì FPS preview.
40. Là người lắp đặt, tôi muốn đo phép lắp 3D từ camera tới tâm xe sau khi cố định camera, để đổi pose camera thành Pose xe đúng điểm tham chiếu.
41. Là người lắp đặt, tôi muốn giữ phiên bản nội tại camera và phép lắp tách nhau, để đổi góc lắp không âm thầm ghi đè nội tại.
42. Là người lắp đặt, tôi muốn xem vùng nhìn và phần thân xe che ảnh sau khi gắn, để chọn số lượng, kích thước và khoảng cách marker dựa trên thực tế.
43. Là người lắp đặt, tôi muốn khảo sát ID, kích thước, tâm và hướng marker trên sân, để danh mục mốc phản ánh đúng Bản đồ điều hướng đang dùng.
44. Là người thử nghiệm, tôi muốn so Pose xe tại các điểm dừng có pose đo độc lập, để đánh giá sai số tọa độ ArUco mà không dùng chính ArUco làm chuẩn.
45. Là người thử nghiệm, tôi muốn đẩy xe bằng tay với motor tắt và ghi mất/nhận lại marker, để đánh giá tính liên tục của phép đo mà chưa lẫn lỗi điều khiển.
46. Là người thử nghiệm, tôi muốn báo riêng chức năng chạy được và mức sai số/hiệu năng đạt được, để không kết luận chất lượng chỉ từ việc nhận được pose.

## Implementation Decisions

- Pi Workspace là chủ duy nhất của camera, lưu ảnh, hiệu chuẩn và Phép đo Pose xe bằng ArUco. Ứng dụng PC riêng chỉ xem preview, yêu cầu lưu và đọc lại ảnh; không tính pose. Dashboard chính giữ luồng giai đoạn 0 và luồng demo cũ.
- Mở rộng camera hiện có để công bố frame BGR mới nhất theo mỗi lần đọc thành công, với frame ID và timestamp ghi ngay sau khi đọc; preview JPEG chạy ở nhịp riêng. Timestamp này không được gọi là thời điểm phơi sáng cảm biến. Một camera phục vụ preview, capture và nhận dạng ArUco; không mở camera thứ hai.
- Bộ quét `DICT_4X4_50` hiện có dùng frame BGR, mỗi frame ID được quét tối đa một lần và frame cũ có thể bị bỏ khi xử lý chậm. Quan sát ID/bốn góc công bố trước phần tính pose; lỗi PnP không làm mất hợp đồng quan sát hiện có. Chế độ camera mặc định là native, cấu hình ghi đè chỉ dùng khi đã thử được trên thiết bị.
- Ứng dụng PC có entry point riêng, hai khung ảnh, ba mode, đếm ngược/hủy và trạng thái link. Dùng lại HTTP client, worker kết nối và preview; tách phần hiển thị camera dùng chung khi cần. Việc đọc HTTP/PNG không chặn luồng giao diện.
- PI LINK dùng phép kiểm tra kết nối hiện có. CAMERA LINK và quyền Chụp dựa vào phản hồi trạng thái có Bearer token và frame tươi; ping thành công đơn lẻ không chứng minh token đúng. Công cụ chỉ gửi lệnh chụp sau khi hết đếm ngược và tự hủy nếu link mất.
- HTTP chụp ảnh dùng Bearer token hiện có: `POST /v1/camera/captures`. PC tạo `session_id` mới khi mở công cụ và `capture_id` UUID cho mỗi lần chụp, gửi mode, mã phiên camera và kích thước mong đợi. Pi kiểm tra frame BGR tươi, phiên và cấu hình trước khi lưu PNG/JSON; không nhận đường dẫn file do PC cung cấp. Lặp đúng yêu cầu với cùng ID trả bản ghi cũ; dùng cùng ID với nội dung khác bị từ chối. Điều này cho phép thử lại sau khi phản hồi HTTP thất lạc.
- `GET /v1/status` bổ sung mã phiên camera và kích thước/chế độ ảnh mà không đổi nghĩa các trường cũ. `GET /v1/camera/captures/{session_id}/{capture_id}/image` có Bearer token và trả đúng PNG đã lưu. Khung ảnh thứ hai chỉ thay khi cả lệnh lưu và lệnh đọc lại thành công; lỗi đọc lại không xóa file trên Pi.
- Pi dùng gốc dữ liệu riêng ngoài repository, có thể cấu hình; không dùng ảnh ghi đè của camera probe làm bộ dữ liệu. Mỗi phiên có metadata chung và ba thư mục `calibration`, `validation`, `pose_test`; mỗi ảnh có PNG và JSON cùng ID. Metadata gồm schema version, mode, mã phiên camera, frame ID, thời điểm nguồn, kích thước, cấu hình liên quan và trạng thái chọn/loại. Cặp ảnh/JSON chưa hoàn chỉnh không được xem là mẫu hợp lệ. Lỗi lưu trữ không dừng preview hay ArUco.
- Mã phiên bộ ảnh khác mã phiên camera. Phiên ảnh mới được tạo khi mở công cụ, và được luân chuyển nếu mã phiên PiService hoặc chế độ/kích thước camera đổi. Ảnh đã lưu ở phiên cũ vẫn còn trên Pi; giao diện chỉ tự thay ảnh lịch sử khi ảnh mới được xác nhận.
- Dùng một bản chessboard A4 vật lý; số góc trong và cạnh ô đo thật được ghi trong cấu hình bảng riêng trước khi tính hiệu chuẩn. Công cụ PC không nhập cấu hình bảng và không thực hiện phát hiện góc. Lệnh offline trên Pi dùng ảnh `calibration` để fit, ảnh `validation` để đánh giá; xuất nội tại có phiên bản và báo cáo ảnh dùng/loại. Ảnh gốc được giữ, ảnh loại được đánh dấu; không tạo hàng loạt ảnh khử méo.
- Danh mục Mốc ArUco dùng JSON có `schema_version`, `map_version`, tên từ điển và các marker ID duy nhất từ 0 đến 49. Mỗi marker có tâm `(x_m, y_m)`, `heading_rad` và cạnh vật lý dương. Hệ map có gốc góc trái dưới, `x` sang phải, `y` lên trên, góc dương ngược chiều kim đồng hồ từ `+x`; marker heading hướng từ góc trên trái tới góc trên phải của bản in. File mẫu marker không chứa kích thước thật hoặc pose sân. Bản danh mục thực nằm ngoài mã nguồn; file cục bộ và payload PC tương lai dùng cùng cấu trúc logic.
- Nội tại camera, danh mục mốc và phép lắp camera–tâm xe được phiên bản hóa và kiểm tra độc lập. Trước khi gắn xe, PnP một marker cho pose camera so với map thử; lưu nghiệm ứng viên, sai số chiếu lại và lý do loại khi mơ hồ. Sau khi gắn, dùng phép lắp 3D đã đo để tạo Pose xe 2D tại tâm hình chiếu thân xe, hướng đầu xe. Chưa gán pose camera trên giá đỡ là Pose xe.
- Kết quả pose có pose hoặc `null`, trạng thái/nguyên nhân, marker đã dùng, frame/timestamp, phiên bản map/nội tại/phép lắp khi áp dụng và thời gian xử lý. Các lỗi như không thấy marker, ID lạ, thiếu hoặc sai phiên bản hiệu chuẩn, frame cũ và PnP không hợp lệ phải phân biệt được. Pose cũ chỉ là lịch sử, không công bố như phép đo mới. Không tự sinh covariance chưa đo được.
- Pi có lệnh offline cho hiệu chuẩn và phát lại ảnh `pose_test`; đồng thời có log kết quả pose trực tiếp để đo trên phần cứng. Số đo giá đỡ/xe độc lập có thể bổ sung vào metadata sau khi chụp; chỉ ảnh đủ ground truth mới tham gia tính sai số. Công cụ PC không nhập tọa độ đối chiếu.
- Các ngưỡng chấp nhận, FPS, tuổi phép đo, số lượng và khoảng cách marker được quyết định sau khi đo trên Pi, camera và vị trí lắp thật. Kích thước 640 × 480 đã thấy ở lần thử trước là số đo, không phải cấu hình áp đặt. Ngưỡng frame tươi hiện có có thể dùng tạm cho chụp, rồi kiểm tra lại bằng dữ liệu đo.

## Testing Decisions

- Test quan sát hành vi ở ranh giới HTTP, giao diện PC và lệnh offline; không ràng buộc vào hàm private hay số lượng module nội bộ. Giữ các phép thử giai đoạn 0 như điều kiện hồi quy: preview JPEG và quan sát ID/góc ảnh tiếp tục hoạt động khi thêm nhánh frame BGR, capture và PnP.
- **Điểm nối Pi:** dùng nguồn camera giả sẵn có cấp frame vào PiService, gọi HTTP thật với Bearer token, kiểm tra cặp PNG/JSON, metadata/frame ID, đọc lại đúng PNG, từ chối frame cũ, đổi phiên, trùng `capture_id`, lỗi lưu trữ và không ảnh hưởng preview/quan sát ArUco. Bài thử camera/HTTP hiện có là mẫu để mở rộng.
- **Điểm nối PC:** dùng transport HTTP giả và Qt offscreen để kiểm tra PI LINK/CAMERA LINK, ba mode, đếm ngược/hủy, hai khung ảnh, ảnh lịch sử, lỗi chụp/đọc lại và việc UI còn đáp ứng. Bài thử preview/dashboard PC hiện có là mẫu để mở rộng.
- **Điểm nối offline:** phát lại ảnh chessboard và `pose_test` đã lưu qua lệnh Pi. Xác nhận tập validation không tham gia fit, ảnh không nhận góc/ảnh bị loại được báo rõ; danh mục marker sai bị từ chối; pose camera một marker hoặc `null` với lý do được ghi kèm phiên bản và frame. So sai số chỉ trên ảnh có số đo độc lập.
- Kiểm tra trên Pi và camera thật sau các test tự động: ảnh A4 ở nhiều góc/vị trí; marker giữa/rìa ảnh, gần/xa, bị che và không có marker; đo thời gian quét, PnP, tuổi phép đo và frame bị bỏ. Sau khi gắn, đo phép lắp, vùng nhìn và Pose xe tại điểm dừng có ground truth; đẩy xe bằng tay, motor tắt, để kiểm tra mất/nhận lại marker. Báo kết quả chức năng riêng với kết quả hiệu năng và sai số; không đặt ngưỡng số trước khi có dữ liệu.

## Out of Scope

- Điều khiển motor, mission, STOP, STM32, EKF, Pure Pursuit và tự chạy xe theo Pose xe.
- Đưa pose Pi lên dashboard chính hoặc thêm endpoint pose cho PC; công cụ PC mới chỉ thu ảnh. Luồng demo pose cũ của PC không được dùng làm pose của camera gắn xe.
- Chụp lặp tự động, lọc ảnh gần trùng, video, giao diện nhập tọa độ hay công cụ PC tính chessboard/PnP.
- PC gửi danh mục marker cho Pi trước mission; giai đoạn đầu nạp file cục bộ, nhưng giữ cùng cấu trúc logic cho tích hợp sau.
- Chốt thuật toán nhiều marker, covariance, ngưỡng sai số/FPS/độ trễ, kích thước ô A4, số lượng/khoảng cách marker trước khi có ảnh và số đo thật. Có thể phát lại ảnh nhiều marker để so sánh sau, nhưng PnP một marker là mốc ban đầu.
- Kết luận sai số tọa độ liên tục khi xe đang lăn nếu chưa có ground truth độc lập theo thời gian.

## Further Notes

- Spec này triển khai các quyết định trong [kế hoạch trước/sau khi gắn camera](../../docs/feature-path-tracking/aruco-stage1-before-after-mount.md) và [thiết kế mã nguồn](../../docs/feature-path-tracking/aruco-stage1-codebase-design.md). Thuật ngữ tuân theo [GLOSSARY](../../GLOSSARY.md), [ADR camera trên xe](../../docs/adr/0001-onboard-camera-floor-aruco.md) và [ADR Pi sở hữu pose](../../docs/adr/0002-pi-owns-aruco-pose.md).
- Spec ArUco rộng hơn trước đây ghi chưa cần dịch vụ Pi tự lưu ảnh. Quyết định mới của người dùng về nút Chụp và dữ liệu PNG/JSON thay thế đúng phần đó cho giai đoạn 1; các quyết định còn lại về quy ước map và pose tiếp tục áp dụng.
- Ba điểm nối kiểm thử Pi, PC và lệnh offline đã được người dùng xác nhận trước khi công bố spec. Chưa triển khai mã nguồn trong lượt này.
- Khi triển khai làm đổi entry point, HTTP hoặc quan hệ gọi, cập nhật `SOURCE_MAP.md` và sơ đồ tương ứng sau khi kiểm tra mã thực tế.
