# Đặc tả dự thảo: ArUco với camera gắn trên xe

Trạng thái: bản nháp tổng hợp buổi phỏng vấn thiết kế; chưa chốt ngưỡng hiệu năng hoặc thuật toán pose cuối.

## Mục tiêu và ranh giới

Raspberry Pi 4 nhận ảnh từ camera gắn ở đầu xe, hướng chéo xuống sân, phát hiện các [mốc ArUco](../../GLOSSARY.md) cố định trên sàn và tạo phép đo [pose xe](../../GLOSSARY.md) `(x, y, θ)` trong hệ tọa độ map. ArUco là nguồn phép đo độc lập sẽ được EKF dùng sau này. Phiên ArUco triển khai nhận dạng, ước lượng pose, trạng thái, API/hiển thị và ghi log; EKF, IMU/encoder, Pure Pursuit, tự chạy mission, ToF và xử lý vật cản không nằm trong phạm vi này.

Xe có thể chạy thật ở giai đoạn thử 2 bằng lệnh điều khiển tay tốc độ thấp, nhưng ArUco chỉ ghi phép đo và không phát lệnh motor. Người vận hành đã xác nhận STOP làm xe dừng; kế hoạch ArUco không lặp phép thử này. Công cụ điều khiển tay và vận hành phần cứng là điều kiện riêng của giai đoạn thử 2.

## Cấu hình vật lý và tọa độ

- Camera trên xe nhìn sàn phía trước; góc lắp và vùng nhìn được đo từ ảnh thật. Nhiều marker sàn có ID duy nhất, được đặt để camera thấy trước khi xe đi qua và tránh vệt bánh xe.
- Map dùng gốc góc trái dưới sân, `x` sang phải, `y` hướng lên ảnh, `θ` dương ngược chiều kim đồng hồ từ `+x`; tọa độ mét, góc radian. `(x, y)` là tâm hình chiếu thân xe trên sàn; `θ` là hướng đầu xe.
- Danh mục marker gồm ID, pose `(x, y, θ)` đã đo trong map và kích thước vật lý, gắn với phiên bản map. Map nhập ở hệ khác phải có phép đổi tọa độ rõ ràng. Marker bị dời phải được đo và cập nhật phiên bản.
- Sau khi camera gắn cố định, cần đo thông số nội tại/biến dạng tại độ phân giải chạy thật và phép biến đổi cứng camera → tâm xe. Thay vị trí/góc camera hoặc độ phân giải làm mất hiệu lực phần hiệu chuẩn liên quan.

## Xử lý ảnh và pose trên Pi

- `RaspberryPi/Workspace/robot_pi` sở hữu camera và phép đo ArUco; PC dashboard nhận pose để hiển thị và ghi log. Vòng nhận dạng dùng các frame từ một chủ camera hiện có, không mở USB camera lần thứ hai.
- Giai đoạn 0 phát hiện ID và bốn góc marker trên Pi khi camera đặt ngoài xe, chụp gần trực diện. Không tính pose xe.
- Giai đoạn 1 dùng camera gắn trên xe. Thử PnP từ một marker trước; khi ảnh có từ hai marker, chạy phương án PnP nhiều marker trên cùng dữ liệu để so sánh. Chọn phương án cuối theo sai số/tỷ lệ hợp lệ/độ trễ đã đo, không theo các con số tham khảo trên sơ đồ.
- Với mỗi frame, chỉ dùng marker có ID trong danh mục đúng phiên bản. Bỏ phép đo nếu không có marker, thiếu hiệu chuẩn, hình học sai, nghiệm PnP không phân biệt được hoặc phép đo không vượt qua kiểm tra chất lượng; ghi trạng thái và nguyên nhân. Pose cũ không được phát lại như phép đo mới.
- Mẫu pose hợp lệ gồm `x_m`, `y_m`, `heading_rad`, timestamp lúc nhận frame, frame ID, ID marker đã dùng, sai số chiếu lại, phiên bản map/hiệu chuẩn và trạng thái. Mẫu không hợp lệ có `pose = null`, nguyên nhân và tuổi của phép đo hợp lệ cuối. Trường độ bất định `(x, y, θ)` được dành cho EKF nhưng chỉ điền sau khi đo nhiễu thực.
- Pi có cách nạp danh mục marker từ file cục bộ để thử không cần mission; luồng PC gửi catalog cùng phiên bản map trước mission dùng cùng một cấu trúc dữ liệu. Pi cung cấp pose/trạng thái cho dashboard qua API, đồng thời lưu log đủ để phân tích.

## Ba giai đoạn kiểm tra

Chi tiết vận hành nằm trong [aruco-test-stages.md](../../docs/feature-path-tracking/aruco-test-stages.md).

1. **Giai đoạn 0 — ID:** Camera nối Pi nhưng đặt ngoài xe; xác minh các ID dự kiến được nhận đúng và có ảnh/log chứng minh. Đây là cổng chức năng, chưa đánh giá pose.
2. **Giai đoạn 1 — pose, motor tắt:** Camera gắn trên xe, nhìn chéo xuống các marker sàn. Đặt xe tại các pose đo độc lập và đẩy xe bằng tay; ghi sai số vị trí/hướng, tỷ lệ phép đo hợp lệ, mất marker, độ trễ. Kiểm chứng các trạng thái lỗi và ghi ảnh/metadata để phát lại. Có pose và báo cáo số đo là cổng chức năng; ngưỡng hiệu năng sẽ chốt sau phép đo.
3. **Giai đoạn 2 — xe chạy thật:** Người vận hành cho xe chạy tay tốc độ thấp; ArUco chỉ ghi log. Dừng tại các mốc đã khảo sát để đo độc lập vị trí/hướng và so với ArUco. Khi xe đang lăn, báo tỷ lệ mất marker, nghiệm bị loại, sai số chiếu lại và độ trễ; độ dao động pose khi xe đứng yên được báo riêng. Không có camera tham chiếu thứ hai nên không kết luận sai số tọa độ liên tục trong lúc xe lăn.

Lưu các đoạn ảnh/video đại diện cùng timestamp, ID/góc marker, kết quả pose, phiên bản map/hiệu chuẩn và điều kiện chụp để chạy lại phương án một và nhiều marker trên cùng dữ liệu. Phép đo sai số dùng các vị trí/hướng đo độc lập, không lấy pose ArUco làm chuẩn cho chính nó.

## Hiện trạng và công việc mã nguồn

- [CameraFeed](../../RaspberryPi/Workspace/robot_pi/camera/camera_service.py) đã sở hữu camera, trả JPEG và timestamp; Pi Workspace chưa tính pose. [HTTP server](../../RaspberryPi/Workspace/robot_pi/api/http_server.py) chưa có endpoint pose. PC hiện tự tính pose từ ảnh Pi bằng [pipeline camera cũ](../../pc_software/src/autonomous_robot_pc/camera/pose_stream.py), được viết cho camera trên cao/marker trên xe.
- Cần bổ sung cấu hình và xác thực danh mục marker, hiệu chuẩn nội tại/ngoại tại, bộ phát hiện và ước lượng pose trên Pi Workspace, trạng thái/nhật ký, API pose và phần hiển thị/ghi log tương ứng trên PC. Pipeline homography camera trên cao chỉ dùng để đối chiếu, không dùng ma trận cũ cho camera di chuyển.
- Cần công cụ phát lại bộ ảnh đã lưu, phép phân tích sai số tại các pose đo độc lập và báo cáo tỷ lệ phép đo hợp lệ/độ trễ. Thử thuật toán một và nhiều marker bằng cùng dữ liệu.
- Bản vẽ và BOM phần cứng hiện còn mô tả camera trên cao với một marker trên nóc xe; trước khi lắp, tài liệu lắp đặt phải phản ánh camera trên xe và các marker sàn theo [ADR 0001](../../docs/adr/0001-onboard-camera-floor-aruco.md). Quyền sở hữu pose theo [ADR 0002](../../docs/adr/0002-pi-owns-aruco-pose.md).

## Thông số sẽ chốt từ phép đo

Model camera thực tế, độ phân giải/focus khi chạy, vùng nhìn, số lượng/khoảng cách/kích thước marker, góc và vị trí lắp camera, sai số hiệu chuẩn, ngưỡng loại nghiệm, tuổi tối đa của phép đo hợp lệ, Hz, độ trễ, sai số vị trí/hướng và mức nhiễu. Các giá trị `15–30 Hz` và `~100 ms` trong sơ đồ chỉ là tham khảo.
