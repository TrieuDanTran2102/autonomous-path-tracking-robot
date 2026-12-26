# Các phương án tính pose từ ArUco trên sàn

> Trạng thái: đã chốt thứ tự thử A rồi B, chưa chốt thuật toán cuối. Độ khó dưới đây là đánh giá tương đối cho prototype trên Pi theo kiến trúc trong [ADR 0001](../adr/0001-onboard-camera-floor-aruco.md), chưa phải kết quả đo hiệu năng hoặc sai số.

## Bài toán đã chốt

Camera ở đầu xe, hướng chéo xuống sân. Nhiều marker ArUco cố định trên sàn có ID và pose `(x, y, θ)` đã đo trong hệ tọa độ map. Khi thấy marker, Pi cần xuất pose **tâm xe** `(x, y, θ)` kèm thời điểm chụp, ID marker và trạng thái phép đo. Khi không thấy marker, Pi báo không có phép đo ArUco mới; EKF dùng IMU/encoder là giai đoạn sau.

Với mọi phương án, ID marker phải gắn với pose đã đo trong map; kích thước marker thực, hiệu chuẩn camera, phép biến đổi cứng từ camera đến tâm xe và quy ước trục/hướng phải nhất quán. Phát hiện marker chỉ cho các góc ảnh và ID; phép tính pose là bước tiếp theo ([OpenCV ArUco detection](https://docs.opencv.org/4.x/d5/dae/tutorial_aruco_detection.html)).

## So sánh

| Phương án | Cách tính | Độ khó | Điểm lợi | Điểm hại và điều kiện |
| --- | --- | --- | --- | --- |
| **A. Một marker + `solvePnP`** | Từ bốn góc của một marker, kích thước thật và hiệu chuẩn camera, tính tư thế marker so với camera; ghép với pose marker trong map và vị trí camera trên xe để lấy pose tâm xe. Với hình vuông có thể dùng `SOLVEPNP_IPPE_SQUARE` ([OpenCV PnP](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html)). | **Trung bình** | Chỉ cần một marker nhìn thấy trọn vẹn; hợp với camera nhìn chéo; là nền tốt để kiểm thử phép biến đổi tọa độ. | Marker nhỏ/xa hoặc góc ảnh nhiễu làm pose dao động. Marker phẳng có thể cho hai nghiệm gần hợp lý; phải kiểm tra sai số chiếu lại, hình học sàn và tính liên tục theo thời gian. Cần hiệu chuẩn nội tại/biến dạng ống kính, kích thước marker và vị trí camera trên xe. |
| **B. Nhiều marker + PnP chung** | Gộp góc ảnh của mọi marker nhìn thấy với tọa độ bốn góc tương ứng trong map, rồi ước lượng một pose camera chung. Có thể dùng bố trí `Board` đã biết của OpenCV hoặc tập điểm tự quản lý ([OpenCV Board](https://docs.opencv.org/4.13.0/db/da9/tutorial_aruco_board_detection.html)). | **Trung bình–cao** | Khi nhìn thấy nhiều marker, có thêm điểm để giảm nhiễu và kiểm tra marker sai; một marker bị che vẫn có thể còn marker khác. | Phải đo và quản lý chính xác vị trí/hướng của nhiều marker. Lợi ích giảm khi chỉ thấy một marker; cần quy tắc loại điểm sai và phương án dự phòng A. |
| **C. Homography mặt sàn tính lại theo từng frame** | Dùng bốn góc của marker hoặc nhiều góc từ các marker để suy ra phép biến đổi ảnh ↔ mặt sàn; từ các điểm ảnh tham chiếu đã hiệu chuẩn cho vị trí/hướng xe, đổi sang map ([OpenCV homography](https://docs.opencv.org/4.x/d7/dff/tutorial_feature_homography.html)). | **Trung bình về mã, cao về hiệu chuẩn/kiểm chứng** | Giữ toàn bộ phép tính trên mặt phẳng 2D; có thể tái sử dụng một phần hàm đổi tọa độ hiện có. | Ma trận homography của camera **cố định trên cao** trong repo không dùng lại được khi camera di chuyển. Với một marker nhỏ, suy ra vị trí xe nằm xa marker là phép ngoại suy nhạy nhiễu. Phải biết ảnh chiếu của tâm xe/hướng tiến trên sàn; tâm ảnh thường không trùng tâm xe. Góc nghiêng/độ cao camera so với sàn thay đổi sẽ làm sai kết quả. |
| **D. Tia nhìn cắt mặt sàn + khớp hình học 2D** | Từ góc ảnh đã bỏ méo, dựng tia nhìn từ camera; dùng độ cao/góc lắp camera để tìm giao với mặt sàn, rồi khớp các góc marker trong hệ xe với các góc đã biết trong map. Đây là phương án hình học tự xây trên [mô hình camera OpenCV](https://docs.opencv.org/4.x/d4/d94/tutorial_camera_calibration.html), không phải một hàm ArUco có sẵn. | **Trung bình–cao** | Tận dụng giả định xe chạy trên mặt phẳng; cho phép kiểm tra trực tiếp sai số vị trí/góc lắp. | Rất nhạy với sai số độ cao, pitch/roll của thân xe và sàn không phẳng; tia gần song song mặt sàn dễ khuếch đại nhiễu. Vẫn cần hiệu chuẩn camera và vị trí lắp; một điểm tâm marker không đủ xác định hướng xe. |

## Điểm khác với code hiện tại

[PC localizer](../../pc_software/src/autonomous_robot_pc/camera/aruco_localizer.py) và [Pi prototype](../../RaspberryPi/src/robot_pi/vision.py) đang tìm **một marker trên xe** bằng camera trên cao, áp dụng homography cố định rồi bù offset marker → tâm xe. [Pi Workspace](../../RaspberryPi/Workspace/robot_pi/camera/camera_service.py) hiện chụp và cấp ảnh, chưa tính pose. Bốn phương án trên đều cần thêm bảng pose marker sàn, phép đo camera → tâm xe và tính pose trên Pi Workspace. Phương án C có thể tái sử dụng phép tính homography nhưng phải tạo homography mới cho từng frame.

## Thứ tự thử đã thống nhất

Thử **A** trước vì mỗi phép đo chỉ cần một marker và dễ đối chiếu với vị trí xe đo bằng tay. Khi ảnh thật có từ hai marker trở lên, thử **B** trên cùng bộ ảnh rồi so sánh; giữ A làm phương án khi chỉ còn một marker. C và D là phương án đối chứng nếu kết quả A/B không đạt. Thuật toán cuối sẽ là phương án đơn giản nhất đạt các chỉ số đo trên Pi và camera thật.

Đánh giá bằng các vị trí/hướng xe đo độc lập trên sân, gồm marker gần/xa, ở giữa/rìa ảnh, khi xe đứng yên và khi di chuyển. Ghi tỷ lệ frame có pose hợp lệ, sai số vị trí/hướng, độ trễ từ lúc chụp đến lúc xuất pose và thời gian mất marker. Các ngưỡng đạt sẽ chốt sau khi có dữ liệu Pi và camera thật.

Camera chỉ cần thấy đủ mặt sàn phía trước để tìm marker khi xe chạy; ảnh toàn sân trên dashboard đến từ map đã nạp. Đo vùng nhìn thực để quyết định số lượng/khoảng cách marker. Các đoạn không có marker được ghi là không có phép đo ArUco mới, cùng tuổi của phép đo cuối; giai đoạn EKF sau này sẽ xử lý ước lượng giữa các mốc.

Danh mục `ID → pose marker` gắn với phiên bản map và được chuyển cho Pi trước mission. Khi marker bị dời, phải cập nhật danh mục và phiên bản map tương ứng.
