# Brainstorm: hai hướng triển khai path tracking

> Trạng thái: ý tưởng để thảo luận, chưa phải đặc tả triển khai hay quyết định kiến trúc. Phần đối chiếu tài liệu repo và sản phẩm tương tự nằm trong [research.md](research.md).

## Mục tiêu chung

Người dùng chọn đường đi trên dashboard, tạo một **mission**, và xe bám đường đến đích. Khi cảm biến phát hiện vật cản có thể nằm trên phần đường sắp đi, hệ thống phải đánh giá nguy cơ va chạm, dừng xe khi cần, rồi chỉ tiếp tục sau khi có đường đi hợp lệ. Cần ghi rõ map, đường người dùng vẽ, quỹ đạo xe đang bám và dữ liệu vật cản là các loại dữ liệu khác nhau.

## Ý tưởng 1 — Nạp map có sẵn, rồi vẽ đường

1. Người dùng nạp một map đã chuẩn bị trước. Dashboard hiển thị map đó; nguồn và định dạng map chưa xác định.
2. Người dùng vẽ đường trên map và tạo mission. Hệ thống chuyển đường vẽ thành quỹ đạo hoặc danh sách waypoint trong cùng hệ tọa độ với map và xe.
3. Theo phương án đang cân nhắc, Raspberry Pi chạy thuật toán path tracking để xe đi theo đường đã vẽ. Vai trò chính xác của Pi và STM32 trong vòng điều khiển chưa chốt.
4. STM32 gửi dữ liệu cảm biến vật cản. Hệ thống đối chiếu vật cản với đoạn quỹ đạo xe sắp đi và vùng chiếm chỗ của xe. Nếu có nguy cơ va chạm, xe dừng an toàn, tìm đường thay thế và chỉ tiếp tục khi đường mới đã được kiểm tra.

**Điểm hấp dẫn:** người dùng có thể tạo mission ngay khi đã có map; không cần một lượt chạy khảo sát trước.

**Điều cần làm rõ:** camera lấy pose để xe biết mình đang ở đâu trên map, cung cấp ảnh nền cho dashboard, quan sát vật cản, hay không tham gia mission? Nếu map đã có và không dùng camera để định vị/cập nhật map thì camera ít đóng góp cho ý tưởng này. Map nạp vào phải có kích thước, gốc tọa độ và phép căn chỉnh với pose; chỉ hiển thị một ảnh chưa đủ để kiểm tra va chạm trong tọa độ thực.

## Ý tưởng 2 — Khảo sát bằng camera trước, rồi mới vẽ đường

### Lượt 1: tạo map

1. Xe chạy khảo sát khu vực bằng camera. Cách điều khiển lượt khảo sát, vị trí camera và phương pháp dựng map chưa xác định.
2. Hệ thống lưu map thu được trên Raspberry Pi; định dạng lưu, mức chi tiết và cách cập nhật map chưa xác định.
3. Xe quay về vị trí khởi đầu. Cần xác định cách nhận biết đã về đúng vị trí và trạng thái an toàn nếu mất định vị hoặc không tìm được đường về.

### Lượt 2: thực hiện mission

1. Dashboard hiển thị map vừa tạo. Người dùng vẽ đường và tạo mission.
2. Xe bám đường và xử lý vật cản theo luồng ở Ý tưởng 1.

**Điểm hấp dẫn:** camera tham gia trực tiếp vào việc tạo dữ liệu môi trường cho mission; có thể giảm công chuẩn bị map thủ công nếu việc khảo sát hoạt động ổn định.

**Điều cần làm rõ:** camera hiện được mô tả là **cố định trên cao để nhìn marker ArUco trên xe**, khác với camera đặt trên xe để chủ động khảo sát. Cần quyết định camera nào, dữ liệu chiều sâu/vật cản nào, cách định vị trong lượt khảo sát, điều kiện hoàn tất map và cách xử lý vùng chưa quan sát. Lượt 1 không tự bảo đảm đã có map đủ tin cậy hoặc xe có thể tự quay về điểm đầu.

## Điểm giao với kiến trúc repo hiện tại

- [S6 Waypoint](../trello/S6-Waypoint.md) dự kiến PC vẽ/lưu waypoint CSV; **STM32** nhận waypoint và chạy Pure Pursuit. Việc chuyển path tracking lên Pi trong cả hai ý tưởng là một thay đổi kiến trúc cần quyết định rõ trước khi triển khai.
- [Kiến trúc hệ thống](../../documents/architecture/system_architecture.md) dùng camera trên cao/ArUco để lấy pose, Pi làm cầu nối và STM32 giữ quyền điều khiển motor, dừng an toàn. Vì vậy camera vẫn có vai trò định vị trong Ý tưởng 1 nếu giữ kiến trúc này. Ý tưởng 2 cần thêm năng lực tạo map, khác với pipeline ArUco hiện tại.
- [WBS](../../documents/project_management/wbs.md) đặt việc dừng bằng ToF trước tránh cục bộ và ghi rõ phạm vi cơ sở không dùng SLAM/LiDAR. Nếu Ý tưởng 2 cần camera SLAM hoặc tái lập đường toàn cục, phạm vi dự án phải được xem lại.

## Câu hỏi để chốt sau khi brainstorm

1. **Map là gì?** Ảnh sân có hiệu chuẩn, bản đồ ô lưới thể hiện vật cản, hay loại khác? Nguồn map, độ phân giải, gốc tọa độ, phiên bản và nơi lưu là gì?
2. **Camera ở đâu và làm gì?** Cố định trên cao để lấy pose/ảnh nền, đặt trên xe để khảo sát, hay dùng cả hai? Cách xử lý khi mất marker hoặc ảnh không đủ tin cậy?
3. **Ai lập đường, ai bám đường?** Pi lập đường/đổi đường còn STM32 chạy Pure Pursuit, hay Pi tính lệnh bám đường liên tục? Dù chọn cách nào, quyền dừng an toàn ở STM32 cần được xác định rõ.
4. **Dữ liệu vật cản đủ đến đâu?** ToF cho khoảng cách theo hướng đo; cần biết góc đo, timestamp, độ tin cậy, kích thước xe và khoảng dừng để đánh giá va chạm trên quỹ đạo. Khi không đủ dữ liệu để tìm đường mới, xe xử lý thế nào?
5. **Mission được coi là hoàn thành khi nào?** Cách kiểm tra đường vẽ hợp lệ, điều kiện bắt đầu, cập nhật quỹ đạo trong lúc chạy, đến đích, và phục hồi sau STOP/FAULT?
6. **Nếu chọn Ý tưởng 2:** lượt khảo sát chạy theo quy tắc nào, khi nào map được coi là đủ dùng, và điều kiện nào cho phép xe quay về điểm đầu?

## Kết quả phỏng vấn thiết kế (đang tiếp tục)

- **Phạm vi:** chọn Ý tưởng 1 cho đợt này; Ý tưởng 2 được xem xét sau. Sân phẳng, có ranh giới và hệ tọa độ mét cố định trong một mission. Nếu sân hoặc camera thay đổi, mission phải gắn với phiên bản map/hiệu chuẩn mới.
- **Map:** phải phân biệt vùng được đi và vùng cấm, ngoài ảnh hiển thị. Định dạng lưu chưa chốt.
- **Vật cản:** đợt này client thử nghiệm hoặc simulator gửi vật cản đã định vị trong hệ tọa độ map. Chưa tích hợp cảm biến ToF. Mốc đầu xác định nguy cơ va chạm; mốc sau tạo đường thay thế. Kết quả được trả qua API, chưa phát lệnh điều khiển motor.
- **Đường đi:** cho phép đường thay thế lệch khỏi đường tham chiếu. Trước mắt đo tỷ lệ giữ đường giữa hai đường dự kiến; khi có telemetry sẽ đo thêm vệt chạy thực tế. Công thức và ngưỡng chấp nhận chưa chốt.
- **Định vị:** dùng ArUco trong đợt này. Thiết kế đã chuyển sang camera gắn trên xe quan sát các marker cố định trên sàn để xác định pose khi thấy marker; chi tiết bố trí và hiệu chuẩn cần chốt.

### Bổ sung sau vòng 3

- Đường thay thế phải bắt đầu từ **pose hiện tại** của xe và nối với phần mission chưa hoàn thành, không tính lại từ điểm xuất phát.
- Điểm bắt đầu và waypoint cuối cùng là các điểm bắt buộc. Nếu đích bị chặn, hệ thống cần một trạng thái dừng được định nghĩa riêng; chính sách này chưa chốt.
- Chỉ số giữ đường gốc và tỷ lệ tăng chiều dài đường vòng sẽ được tính **sau khi các chức năng cơ bản hoạt động**.
- Endpoint vật cản và thuật toán kiểm tra va chạm/tính lại đường đặt trong `RaspberryPi/Workspace/robot_pi`.
- Marker **cố định trên sàn** là mốc có tọa độ trong map; camera gắn trên xe quan sát marker để suy ra pose xe. Quyết định này thay thế giả định camera trên cao/marker trên nóc xe của pipeline hiện tại.
- Kiểu map chưa chốt. Cần so sánh ô lưới với biểu diễn hình học khác, bao gồm khả năng vẽ và chạy theo đường chéo; kích thước ô chưa thể chọn khi chưa có kích thước xe và sai số định vị thực đo.

### Phiên tập trung vào ArUco

- Raspberry Pi là nơi cần tạo pose **tâm xe** `(x, y, θ)` trong hệ tọa độ map từ quan sát ArUco, kèm thời điểm chụp, ID marker và trạng thái hợp lệ/mất marker. Đây là hợp đồng đầu ra mong muốn, chưa phải chức năng đã có trong `RaspberryPi/Workspace/robot_pi`.
- ArUco phải có thể hiệu chỉnh pose mỗi khi camera trên xe nhìn thấy một marker đã biết vị trí trong map. EKF, IMU/encoder và Pure Pursuit thuộc giai đoạn tích hợp sau; phiên này tập trung vào pipeline ArUco và hợp đồng đầu ra cho EKF.
- Các số `15–30 Hz` và độ trễ khoảng `100 ms` trên sơ đồ là **tham khảo**. Ngưỡng đạt sẽ được quyết định sau khi đo trên Raspberry Pi và camera thật.
- Camera đặt ở đầu xe, hướng chéo xuống sàn; góc lắp và vùng nhìn sẽ được kiểm tra bằng ảnh từ camera thật. Cần nhiều marker dọc khu vực xe chạy, mỗi ID có pose `(x, y, θ)` đã đo trong map; số lượng/khoảng cách sẽ chọn sau khi đo vùng nhìn.
- Khi không nhìn thấy marker, pipeline ArUco phải báo không có phép đo hợp lệ và tuổi của phép đo cuối; không phát lại pose cũ như phép đo mới. Trước khi bắt đầu mission, phải có ít nhất một marker đã biết trên map và một pose hợp lệ, nếu chưa có thì giữ trạng thái chuẩn bị và nêu nguyên nhân.
- Cách tính pose từ marker trên ảnh vẫn mở. Bốn phương án, độ khó, lợi và hại được đối chiếu trong [aruco-pose-options.md](aruco-pose-options.md); phép hiệu chuẩn tương ứng sẽ được quyết định cùng phương án.
- Thứ tự thử đã chốt: PnP từ một marker trước, rồi so sánh PnP nhiều marker trên cùng bộ ảnh khi nhìn thấy từ hai marker. Chọn thuật toán cuối sau khi đo sai số vị trí/hướng, tỷ lệ pose hợp lệ và độ trễ trên Pi. Camera cần thấy sàn phía trước; dashboard dùng map đã nạp để hiển thị toàn sân.
- Danh mục ID và pose marker đi cùng phiên bản map, được chuyển cho Pi trước mission. Các đoạn không có marker được ghi nhận bằng trạng thái không có phép đo mới và tuổi của phép đo cuối.
- Pose `(x, y)` là tâm hình chiếu thân xe trên sàn; `θ` là hướng đầu xe. Hệ tọa độ sân giữ gốc ở góc trái dưới, `x` sang phải, `y` lên trên ảnh map, góc dương ngược chiều kim đồng hồ từ `+x`; đơn vị mét và radian. Map nhập từ hệ tọa độ khác phải có phép đổi tọa độ xác định.
- Hiệu chuẩn sau khi camera được lắp cố định, ở độ phân giải chạy thật: thông số camera/ống kính, vị trí và hướng camera so với tâm xe, kích thước marker, pose từng marker trong map. Thay góc lắp/độ phân giải phải đánh giá và làm lại phần hiệu chuẩn liên quan.
- `RaspberryPi/Workspace/robot_pi` là nguồn pose ArUco chính; dashboard PC nhận pose để hiển thị và ghi log. Mỗi phép đo cần lưu ID các marker đã dùng, sai số chiếu lại và thời điểm chụp. Trường độ bất định của `(x, y, θ)` chỉ điền khi đã đo nhiễu trên phần cứng, không tự gán từ thang `quality` hiện tại.
- Kiểm tra ArUco theo ba giai đoạn đã đề xuất: nhận dạng ID khi camera đặt ngoài xe; camera gắn trên xe, motor không chạy, kiểm tra góc nhìn chéo và pose; rồi xe chạy thật để đo sai số/nhiễu. Chi tiết và câu hỏi mở nằm trong [aruco-test-stages.md](aruco-test-stages.md).
- Marker đặt tránh vệt bánh và trong vùng camera thấy trước khi xe đi qua. Marker không thuộc danh mục map hoặc nghiệm PnP không phân biệt được đều không tạo pose hợp lệ; hệ thống ghi lý do.
- Giai đoạn 0 dùng cùng camera nối Raspberry Pi 4 nhưng đặt ngoài xe. Giai đoạn 2 chạy thật bằng lệnh điều khiển tay tốc độ thấp; ArUco chỉ ghi pose. Chỉ chuyển sang giai đoạn 2 sau khi giai đoạn 1 có pose hợp lệ tại điểm đo độc lập và đường điều khiển motor đã kiểm chứng STOP, giới hạn thời gian, dừng khi mất liên lạc.
- Hiện không có camera tham chiếu thứ hai, nên kế hoạch thử chưa có phép đo độc lập liên tục về tọa độ khi xe đang lăn.
- Trong giai đoạn 2, xe dừng tại các mốc đã khảo sát để đo độc lập vị trí tâm xe và hướng đầu xe; độ dao động pose khi xe đứng yên được báo riêng với tỷ lệ mất marker, nghiệm bị loại, sai số chiếu lại và độ trễ lúc xe chạy. ArUco chỉ ghi log khi mất marker và không điều khiển motor. Người vận hành cho biết đã kiểm tra xe dừng thực tế bằng STOP, nên kế hoạch ArUco không lặp lại phép thử này.
