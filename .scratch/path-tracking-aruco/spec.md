# Spec: Định vị ArUco bằng camera gắn trên xe

Status: needs-info
Review: đang chốt kiến trúc mã nguồn và hợp đồng dữ liệu trước khi triển khai

> Phần chuẩn bị ArUco giai đoạn 1, gồm ứng dụng chụp ảnh riêng và Pi lưu PNG/JSON, đã được chốt trong [spec giai đoạn 1](../aruco-stage1/spec.md). Quyết định mới này thay thế chủ trương cũ chưa lưu ảnh tự động trên Pi; các quy ước pose và danh mục mốc ở đây vẫn là nguồn tham chiếu.

## Problem Statement

Người vận hành muốn xe biết **Pose xe** trong **Bản đồ điều hướng** để sau này bám **Đường tham chiếu**. Pipeline hiện tại truyền ảnh từ Raspberry Pi sang PC rồi tìm marker trên nóc xe bằng camera nhìn từ trên cao. Cấu hình đó không phù hợp với camera gắn ở đầu xe, nhìn chéo xuống các **Mốc ArUco** cố định trên sàn. Nếu chỉ nhận được ID hoặc tâm marker trong ảnh, hệ thống chưa biết pose tâm xe. Nếu marker bị che, bị dời hoặc phép đo đã cũ, việc coi pose cũ là hiện tại sẽ gây sai lệch cho điều khiển sau này.

Người vận hành cần kiểm chứng riêng phép đo ArUco trên Pi và camera thật trước khi đưa nó vào EKF hay thuật toán bám đường. Hiện chưa có số đo phần cứng để chốt Hz, độ trễ, sai số và các ngưỡng loại phép đo.

## Solution

Raspberry Pi 4 dùng camera gắn ở đầu xe và hướng chéo xuống sàn để nhận dạng các Mốc ArUco có ID, kích thước và pose đã khảo sát trong Bản đồ điều hướng. Pi tính phép đo Pose xe tại tâm hình chiếu thân xe trên sàn, kèm thời điểm nhận frame, ID marker đã dùng, trạng thái và dữ liệu chất lượng. Kết quả được xem và ghi lại trong quy trình thử trên Pi; PC sẽ nhận phép đo từ Pi ở giai đoạn tích hợp sau. Khi không thể tính pose đáng tin, Pi công bố trạng thái và nguyên nhân cùng `pose = null`; không phát lại pose cũ như phép đo mới.

Triển khai theo ba giai đoạn: (0) camera nối Pi nhưng chưa gắn xe, kiểm tra ID; (1) camera gắn xe, motor không chạy, kiểm tra pose tĩnh và khi đẩy xe bằng tay, chưa dùng EKF; (2) người vận hành cho xe chạy tay tốc độ thấp về sau, ArUco chỉ quan sát và ghi log. Thử PnP một marker trước; khi có ảnh thấy ít nhất hai marker, so với PnP nhiều marker trên đúng cùng dữ liệu. Ngưỡng hiệu năng và thuật toán cuối được chọn từ phép đo thật.

## User Stories

1. Là người vận hành, tôi muốn camera trên xe nhìn được marker cố định trên sàn, để có thể định vị xe trong lúc di chuyển.
2. Là người vận hành, tôi muốn biết camera đang nhận đúng ID nào, để kiểm tra việc bố trí marker trước khi tính pose.
3. Là người vận hành, tôi muốn thấy các frame không nhận được marker, để điều tra góc nhìn, ánh sáng và che khuất.
4. Là người hiệu chuẩn, tôi muốn gắn mỗi ID với pose và kích thước đã đo trong Bản đồ điều hướng, để đổi phép đo ảnh sang tọa độ sân.
5. Là người hiệu chuẩn, tôi muốn danh mục marker có phiên bản map, để phát hiện marker bị đặt nhầm hoặc bị dời.
6. Là người hiệu chuẩn, tôi muốn ghi thông số nội tại và biến dạng của camera ở độ phân giải sử dụng, để phép tính pose có cơ sở hình học.
7. Là người hiệu chuẩn, tôi muốn ghi phép biến đổi cứng giữa camera và tâm xe, để kết quả là Pose xe thay vì pose camera hay marker.
8. Là người vận hành, tôi muốn hệ thống báo hiệu chuẩn không còn phù hợp sau khi đổi góc/vị trí lắp hoặc độ phân giải camera, để không dùng phép đo sai.
9. Là người vận hành, tôi muốn đo vùng nhìn thực của camera trước khi chốt số lượng và khoảng cách marker, để bố trí marker có thể quan sát được.
10. Là người vận hành, tôi muốn marker được đặt tránh vệt bánh xe, để xe không che hoặc cán marker khi chạy.
11. Là người vận hành, tôi muốn xem Pose xe `(x, y, θ)` trong map với đơn vị rõ ràng, để so được với Đường tham chiếu về sau.
12. Là người vận hành, tôi muốn biết frame và thời điểm nguồn của mỗi pose, để phân biệt phép đo mới với dữ liệu cũ.
13. Là người vận hành, tôi muốn biết ID marker nào đã góp vào pose và sai số chiếu lại, để kiểm tra các frame đáng ngờ.
14. Là người vận hành, tôi muốn hệ thống báo rõ khi camera không có frame mới, để phân biệt lỗi camera với mất marker.
15. Là người vận hành, tôi muốn hệ thống báo rõ khi không thấy marker, để biết hiện không có phép đo ArUco mới.
16. Là người vận hành, tôi muốn marker lạ được ghi ID nhưng không được dùng tính pose, để phát hiện danh mục sai mà không tạo pose giả.
17. Là người vận hành, tôi muốn nghiệm PnP mơ hồ hoặc không hợp hình học bị loại kèm nguyên nhân, để điều khiển sau này không nhận pose tùy chọn.
18. Là người vận hành, tôi muốn biết tuổi của phép đo hợp lệ cuối khi pose hiện tại không hợp lệ, để đánh giá mức độ mất quan sát.
19. Là người vận hành, tôi muốn hệ thống ở bước chuẩn bị mission nếu chưa có pose hợp lệ từ marker đã biết, để không khởi hành từ vị trí chưa xác định.
20. Là người thử nghiệm, tôi muốn nạp danh mục marker trên Pi bằng file cục bộ, để thử giai đoạn 1 khi luồng mission chưa có.
21. Là người phát triển PC, tôi muốn dùng cùng cấu trúc dữ liệu danh mục marker cho file cục bộ và luồng PC gửi trước mission, để tái sử dụng kết quả thử.
22. Là người phát triển EKF, tôi muốn nhận phép đo ArUco có thời điểm nguồn, trạng thái và phiên bản hiệu chuẩn, để tích hợp nguồn định vị này về sau.
23. Là người thử nghiệm, tôi muốn lưu ảnh hoặc đoạn video ngắn đại diện cùng metadata, để điều tra frame nhận sai và chạy lại thuật toán.
24. Là người thử nghiệm, tôi muốn chạy PnP một marker và nhiều marker trên cùng bộ ảnh, để so sánh công bằng sai số, tỷ lệ hợp lệ và độ trễ.
25. Là người thử nghiệm, tôi muốn đo pose xe độc lập tại các điểm đứng yên, để đánh giá sai số ArUco mà không dùng chính ArUco làm chuẩn.
26. Là người thử nghiệm, tôi muốn tách độ dao động khi xe đứng yên khỏi chỉ số mất marker và độ trễ lúc xe lăn, để không gọi chuyển động thật là nhiễu.
27. Là người thử nghiệm, tôi muốn báo riêng việc pipeline hoạt động và việc đạt ngưỡng hiệu năng, để không xem thử nghiệm chức năng là chứng nhận độ chính xác.
28. Là người vận hành, tôi muốn thấy pose hoặc nguyên nhân không có pose trong kết quả thử ArUco trên Pi, để theo dõi phép đo trước khi tích hợp PC.
29. Là người vận hành, tôi muốn giai đoạn xe chạy thật chỉ ghi nhận ArUco khi điều khiển tay tốc độ thấp, để tách phép đo định vị khỏi lỗi của EKF và bám đường.
30. Là người thử nghiệm, tôi muốn có hướng dẫn đo và log cho giai đoạn chạy thật, để có thể thực hiện giai đoạn đó sau khi điều khiển tay đã sẵn sàng.

## Implementation Decisions

- Pi Workspace là chủ duy nhất của camera và Phép đo Pose xe bằng ArUco. Dịch vụ camera chỉ sở hữu việc chụp ảnh; thành phần nhận dạng/ước lượng pose và thành phần quản lý kết quả có trách nhiệm riêng trong vòng đời Pi. Về sau PC đọc, hiển thị và ghi log phép đo từ Pi; pipeline homography trên PC được giữ riêng cho chế độ cũ, không phải nguồn pose vận hành mới.
- Mã Pi tách trách nhiệm chụp frame, nhận dạng Mốc ArUco, biến đổi hình học thành Pose xe và quản lý vòng đời/trạng thái phép đo. Cơ chế giao tiếp PC–Pi chưa cần chốt trong phiên này; khi tích hợp, PC dùng hợp đồng dữ liệu chứ không import trực tiếp lớp Python nội bộ của Pi.
- Camera chỉ được mở một lần. Nhánh xử lý ArUco nhận frame ảnh gốc độc lập với nhịp mã hóa JPEG preview; bộ nhận dạng xử lý frame mới nhất và bỏ frame cũ nếu xử lý không kịp. Nơi đọc kết quả lấy phép đo đã tính, không chạy PnP đồng bộ khi đọc. Tốc độ thực và mức rơi frame phải được đo trên Pi trước khi đặt mục tiêu FPS.
- Camera gắn cố định ở đầu xe, nhìn chéo xuống vùng sàn phía trước. Mốc ArUco cố định trên sàn; nhiều ID duy nhất có pose đã đo trong map. Góc lắp, vùng nhìn, số lượng, kích thước và khoảng cách marker sẽ xác định sau khi xem ảnh camera thật.
- Hệ map có gốc ở góc trái dưới, `x` sang phải, `y` hướng lên ảnh map, `θ` dương ngược chiều kim đồng hồ từ `+x`; vị trí bằng mét, góc bằng radian. `(x, y)` chỉ tâm hình chiếu thân xe trên sàn, `θ` chỉ hướng đầu xe. Map nạp từ hệ khác cần phép đổi tọa độ rõ ràng.
- Danh mục marker có `schema_version` nguyên, `map_version` chuỗi, tên từ điển ArUco và danh sách marker. Mỗi marker có ID nguyên duy nhất, tâm `(x_m, y_m)`, `heading_rad` và chiều dài cạnh vật lý dương. Hướng marker là hướng từ góc trên trái đến góc trên phải của mẫu marker in, đo ngược chiều kim đồng hồ từ `+x` của map. Danh tính đầy đủ gồm từ điển ArUco và ID. Tạm dùng `DICT_4X4_50` đang có trong dự án cho giai đoạn đầu, nên chỉ chấp nhận ID nguyên từ `0` đến `49`; từ chối boolean, số thập phân, ID âm/ngoài từ điển và ID trùng trong danh mục. Phiên bản map là trường riêng, không ghép vào ID marker. Nội dung logic của danh mục dùng chung cho file cục bộ trên Pi và dữ liệu PC gửi trước mission; chưa chốt định dạng file hay endpoint nạp từ PC.
- Hiệu chuẩn chứa thông số nội tại, hệ số biến dạng, độ phân giải áp dụng và phép biến đổi cứng **3D** giữa camera và tâm xe; đầu ra sau cùng vẫn là Pose xe 2D trên sàn. Công cụ hiệu chuẩn offline dùng ảnh camera thật để tạo dữ liệu rồi Pi nạp và kiểm tra; giao diện homography của camera trên cao không tạo hiệu chuẩn này. Thay vị trí/góc camera, độ phân giải hoặc map/marker làm mất hiệu lực phần dữ liệu liên quan; hệ thống báo thiếu hoặc không khớp hiệu chuẩn thay vì đoán.
- Quan sát Mốc ArUco và Phép đo Pose xe bằng ArUco là hai cấu trúc riêng: quan sát chứa ID, bốn góc ảnh, frame và thời điểm; phép đo chứa pose hoặc `null`, trạng thái, lý do và dữ liệu chất lượng. Giai đoạn 0 công bố quan sát mà không cần hiệu chuẩn pose. Giai đoạn 1 tính pose bằng PnP một marker trước. Khi ảnh có ít nhất hai marker đã biết, chạy PnP nhiều marker trên bộ ảnh lưu để đối chiếu; giữ phương án một marker khi chỉ thấy một. Phương án cuối chọn theo kết quả đo, chưa chốt lâu dài.
- Biến đổi pose marker/camera thành Pose xe cần dùng đầy đủ góc marker, kích thước, nội tại camera và ngoại tại camera–xe. Không dùng homography cố định của camera trên cao cho camera di chuyển.
- Mỗi frame được xử lý tối đa một lần theo frame ID. Kết quả hợp lệ gồm `x_m`, `y_m`, `heading_rad`, ID frame, timestamp nguồn ghi ngay sau khi đọc frame, ID marker đã dùng, sai số chiếu lại, trạng thái, phiên bản map và hiệu chuẩn. Timestamp này không được mô tả như thời điểm phơi sáng của cảm biến khi camera không cung cấp thông tin đó.
- Kết quả không hợp lệ gồm `pose = null`, trạng thái/nguyên nhân, frame hoặc thời điểm quan sát liên quan và tuổi của phép đo hợp lệ cuối nếu có. Các trạng thái phải phân biệt tối thiểu camera không có frame mới, thiếu/không khớp hiệu chuẩn, không thấy marker, ID lạ, hình học hoặc nghiệm PnP không hợp lệ, và phép đo hợp lệ. Pose cũ chỉ được giữ làm lịch sử, không đóng gói thành phép đo mới.
- Kết quả thử trên Pi là phép đo **ArUco**, không tự nhận là pose đã hợp nhất bởi EKF. Chưa cần chốt hay triển khai API HTTP trả bản ghi kết quả mới nhất, polling hay luồng sự kiện đẩy tới PC; việc này được giữ trong [danh sách để sau](../../docs/feature-path-tracking/deferred-work.md).
- Quy trình thử ghi log mẫu quan sát, timestamp, ID/góc ảnh, pose hoặc nguyên nhân loại, sai số chiếu lại, thời gian xử lý, phiên bản map/hiệu chuẩn và cấu hình camera. Giai đoạn 1 lưu PNG nguồn cùng JSON metadata trên Pi theo [spec riêng](../aruco-stage1/spec.md) để phát lại frame lỗi.
- Không tự điền covariance hay độ tin cậy xác suất chưa đo. Có thể dành chỗ trong hợp đồng cho dữ liệu bất định để EKF dùng về sau, nhưng chỉ công bố giá trị đã suy ra từ phép đo thực.
- Kiểm tra `mission ready` về sau cần có phép đo hợp lệ từ marker thuộc đúng danh mục phiên bản map; nếu thiếu, hệ thống giữ trạng thái chuẩn bị và báo nguyên nhân. Vì khởi chạy mission hiện chưa hỗ trợ đầy đủ, spec này xác định điều kiện và dữ liệu cần cung cấp, không mở luồng tự chạy xe.
- ArUco không gửi lệnh motor. Giai đoạn 2 dùng điều khiển tay tốc độ thấp và đường STOP đã được người vận hành kiểm tra; việc vận hành xe thật thuộc kế hoạch đo sau giai đoạn 1.

## Testing Decisions

- **Điểm nối kiểm thử đề xuất:** dùng đầu vào frame của dịch vụ camera hiện có trên Pi và quan sát kết quả qua giao diện kết quả/log thử nghiệm trên Pi. Bơm frame giả hoặc ảnh ghi lại vào cùng luồng xử lý để kiểm tra từ ảnh đầu vào đến phép đo xuất ra; chưa cần đi qua PC–Pi API. Đây là một điểm nối mức cao, không buộc bài test vào hàm nội bộ của PnP.
- Bài test tốt kiểm tra kết quả người dùng/hệ thống nhận được: pose trong hệ map, timestamp/ID đúng frame, trạng thái và `pose = null` khi không thể đo, phiên bản map/hiệu chuẩn, và không phát lại pose cũ. Không kiểm tra số lần gọi hoặc cấu trúc private của thuật toán.
- Kiểm tra luồng camera với tốc độ xử lý chậm hơn tốc độ chụp: preview vẫn hoạt động, ArUco bỏ frame cũ, không xử lý lặp frame ID và báo đúng ID của frame đã xử lý. Đo FPS và số frame bị bỏ trên Pi thật, không suy từ cấu hình camera.
- Kiểm tra danh mục marker bằng cùng bộ dữ liệu qua đường nạp cục bộ; khi luồng PC nạp được thêm về sau, chạy cùng bộ trường hợp hợp lệ và lỗi qua đường đó. Bao gồm ID trùng, kích thước không hợp lệ, phiên bản map sai và hiệu chuẩn không khớp.
- Dùng ảnh có marker đã biết, ảnh không marker, marker lạ, marker che/hỏng và hình học khó để kiểm tra trạng thái. Dùng các pose/mốc sân đo độc lập để kiểm tra tọa độ và hướng; một ảnh giả lập tự sinh chỉ kiểm tra phép đổi hình học, không thay thế dữ liệu camera thật.
- Phát lại cùng ảnh để so PnP một marker với nhiều marker; báo sai số tại điểm đo, tỷ lệ frame hợp lệ, số lần mất marker, sai số chiếu lại và độ trễ từ lúc Pi nhận frame tới lúc xuất kết quả. Không đặt ngưỡng số cho đến khi đo Pi và camera thật.
- Giai đoạn 0 đạt cổng chức năng khi nhận đúng các ID dự kiến và giữ được ảnh/log để kiểm tra. Giai đoạn 1 đạt cổng chức năng khi tính được pose ở các điểm đo độc lập, báo đúng trạng thái lỗi và có báo cáo số đo. Cổng chức năng không chứng minh đã đạt hiệu năng.
- Giai đoạn 2 do người vận hành thực hiện sau khi pose giai đoạn 1 và đường điều khiển tay đã sẵn sàng. So pose với phép đo độc lập tại các điểm xe đã dừng; khi xe đang lăn chỉ báo tính sẵn có của marker, nghiệm bị loại, sai số chiếu lại và độ trễ. Không có camera tham chiếu thứ hai nên không kết luận sai số tọa độ liên tục khi xe lăn. Không lặp phép thử STOP đã được người vận hành xác nhận.
- Tiền lệ kiểm thử trong repo là bài test HTTP camera của Pi dùng nguồn capture giả và bài test vòng đời Pi với thành phần giả. Ưu tiên mở rộng điểm nạp frame giả và kiểm tra kết quả Pi thay vì dựng phần cứng giả ở từng hàm xử lý ảnh; bài test PC–Pi sẽ thêm khi tích hợp PC.

## Out of Scope

- EKF, hợp nhất IMU/encoder, Pure Pursuit, điều khiển xe tự bám Đường tham chiếu và kiểm tra độ chính xác của các phần đó.
- ToF, endpoint vật cản, phát hiện va chạm, tính Đường thay thế, bản đồ tự khảo sát bằng camera và xử lý Vệt chạy thực tế.
- Tự chạy mission, kích hoạt motor từ ArUco và sửa logic STOP. Điều kiện có pose trước mission chỉ được ghi thành hợp đồng cho giai đoạn tích hợp sau.
- Endpoint/luồng sự kiện kết quả ArUco cho PC, cơ chế PC nạp danh mục marker và hiển thị/ghi log pose Pi trên dashboard trong phiên ArUco này.
- Chốt Hz, độ trễ, độ chính xác, covariance, ngưỡng tuổi pose và khoảng cách marker bằng con số khi chưa có phép đo phần cứng.
- Kết luận sai số pose liên tục của xe đang lăn khi chưa có nguồn ground truth độc lập.

## Further Notes

- Spec này tổng hợp quyết định đã trao đổi và tuân theo [ADR về camera trên xe](../../docs/adr/0001-onboard-camera-floor-aruco.md) cùng [ADR về quyền sở hữu pose trên Pi](../../docs/adr/0002-pi-owns-aruco-pose.md). Thuật ngữ dùng theo [glossary](../../GLOSSARY.md).
- [Các phương án pose](../../docs/feature-path-tracking/aruco-pose-options.md) giải thích lợi/hại của PnP một/nhiều marker và phương án dự phòng. [Kế hoạch ba giai đoạn](../../docs/feature-path-tracking/aruco-test-stages.md) chứa chi tiết phép đo phần cứng.
- Hình kiến trúc nêu `15–30 Hz`, `~100 ms` và `100 Hz` chỉ là số tham khảo. Phiên ArUco đo trên Pi/camera thật trước khi chốt khả năng đáp ứng.
- Điểm nối kiểm thử ở trên là đề xuất cần người dùng đối chiếu cùng toàn bộ spec trước khi bắt đầu hiện thực.
- Các mục người dùng đã hoãn và điều kiện mở lại được ghi tại [deferred-work.md](../../docs/feature-path-tracking/deferred-work.md).
- [Thiết kế mã nguồn giai đoạn 0](../../docs/feature-path-tracking/aruco-stage0-codebase-design.md) là đề xuất để kiểm tra seam frame gốc → Quan sát Mốc ArUco trước khi chia ticket triển khai.
- [Lát cắt tối thiểu giai đoạn 0](../../docs/feature-path-tracking/aruco-stage0-minimum-design.md) thu phạm vi ticket đầu tiên về phép thử một marker trước camera và ID in trên terminal Pi; thiết kế frame gốc ở trên sẽ hoàn thiện sau.
