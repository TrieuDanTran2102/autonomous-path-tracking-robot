# Chuẩn bị và kiểm chứng ArUco giai đoạn 1 trước và sau khi gắn camera lên xe

> Trạng thái: quyết định chuẩn bị đã chốt, chưa triển khai mã. Giai đoạn 1 dùng camera gắn trên xe, motor không chạy, tính pose bằng ArUco trên Pi và chưa dùng EKF. Cây file và interface để review nằm trong [thiết kế mã nguồn giai đoạn 1](aruco-stage1-codebase-design.md). Xem thêm [kế hoạch ba giai đoạn](aruco-test-stages.md) và [spec định vị ArUco](../../.scratch/path-tracking-aruco/spec.md).

## Quyết định chuẩn bị đã thống nhất

- PiService tiếp tục sở hữu camera. Dashboard dùng preview để quan sát và gửi yêu cầu chụp; Pi lưu ảnh nguồn cùng metadata. `camera_probe.py` vẫn là công cụ kiểm tra camera độc lập.
- Dùng lại bộ nhận diện `DICT_4X4_50` hiện có. Danh mục mốc sẽ quản lý ID, kích thước vật lý, pose đã khảo sát và phiên bản map; các file PNG marker chỉ là mẫu để in.
- Tách ảnh dùng để hiệu chuẩn, ảnh mới dùng kiểm tra hiệu chuẩn và ảnh thử pose ArUco. Mỗi ảnh cần gắn với phiên chụp và cấu hình camera để có thể phát lại/đối chiếu.
- Chọn chessboard đen trắng in trên A4 cho phép thử hiệu chuẩn đầu tiên. Số ô và cạnh ô sẽ quyết định sau khi xem kích thước mẫu trong ảnh camera thật; cần đo và ghi kích thước ô trên bản in thực tế.
- Bộ ảnh và metadata sẽ nằm trong thư mục dữ liệu riêng trên Pi, ngoài cây mã nguồn `Workspace`; đường dẫn cụ thể sẽ được quyết định khi thiết kế mã nguồn. Ảnh `camera_probe.jpg` vẫn chỉ dùng kiểm tra nhanh và có thể bị ghi đè.
- Công cụ chụp ảnh sẽ là ứng dụng desktop PC riêng với entry point riêng, nằm cùng dự án `pc_software` và ưu tiên dùng lại mã kết nối/preview. Dashboard chính không nhận thêm chức năng chụp.
- Công cụ có hai khung: preview trực tiếp và ảnh đã lưu sau lần chụp thành công; chọn một trong ba mode `hiệu chuẩn`, `kiểm tra hiệu chuẩn`, `thử pose` trước khi chụp và có thể đổi mode trong cùng phiên.
- Pi phải trả định danh ảnh, frame ID và thời điểm để công cụ xác nhận đúng ảnh đã lưu. Khi camera chưa có frame tươi hoặc frame đã hết hạn, không lưu ảnh cũ và báo chụp thất bại.
- Công cụ dùng lại trực tiếp phần kết nối và preview hiện có; phần trạng thái CAMERA LINK đang gắn với `RobotApp` sẽ được tách dùng chung nếu cần, tránh sao chép logic. PI LINK theo phép kiểm tra kết nối hiện có; CAMERA LINK theo frame tươi từ Pi. Nút Chụp chỉ khả dụng khi cả hai sẵn sàng.
- Ảnh đã lưu gần nhất giữ ở khung bên phải cho đến khi ảnh mới lưu thành công; không có nút Reset thủ công. Nếu lần chụp mới thất bại hoặc camera ngắt, ảnh cũ vẫn hiện với nhãn thời điểm để không bị hiểu là ảnh trực tiếp. Thay ảnh hiển thị không xóa file trên Pi.
- Chế độ hẹn giờ đầu tiên là đếm ngược 3 giây rồi chụp một ảnh. Có thể hủy lượt đếm ngược; mất PI LINK hoặc CAMERA LINK trong lúc đếm ngược thì tự hủy, không gửi lệnh chụp. Chụp lặp theo chu kỳ và lọc ảnh gần trùng sẽ quyết định sau khi thử quy trình thật.
- Ảnh dữ liệu lưu trên Pi ở định dạng PNG từ frame chưa vẽ/khử méo; preview vẫn truyền JPEG. Mỗi ảnh kèm mode, mã phiên camera, frame ID, thời điểm chụp, kích thước ảnh và cấu hình thiết bị/chế độ camera. Kích thước ô in và pose marker là dữ liệu đo của bảng/mốc thử, không được suy ra từ tên file ảnh.
- Ứng dụng PC chỉ xem và thu ảnh; phép hiệu chuẩn chạy offline trên Pi từ bộ PNG đã lưu. Mỗi lần mở ứng dụng tạo một phiên chụp mới với mã riêng, chia ảnh theo ba mode và không ghi đè phiên trước. Lệnh chụp trả `capture_id`; ứng dụng lấy lại chính ảnh đã lưu theo ID để hiện ở khung ảnh chụp.
- Mỗi PNG có một file JSON cùng tên để giữ metadata từng ảnh; thông tin chung của phiên nằm trong `session.json`, không cần file chỉ mục tổng hợp ở bản đầu. Chỉ dùng một bản chessboard A4 vật lý; ghi loại bảng, số góc trong và cạnh ô đo thực tế vào cấu hình bảng, không cần quản lý nhiều mã bản in. Cấu hình bảng này khác danh mục marker ArUco.
- Nếu PiService khởi động lại, mã phiên camera thay đổi hoặc chế độ/độ phân giải camera đổi khi công cụ PC còn mở, kết thúc phiên ảnh hiện tại và tạo phiên mới trước khi chụp tiếp; không trộn ảnh từ hai cấu hình trong cùng một phiên.
- Công cụ chụp không nhập thông số bảng hiệu chuẩn. Lệnh hiệu chuẩn offline trên Pi đọc số góc trong và cạnh ô đo thực tế từ cấu hình bảng; có thể thu ảnh trước nhưng chưa tính hiệu chuẩn nếu thiếu thông số này.
- Bộ ảnh dùng một gốc dữ liệu trên Pi với `sessions/<session_id>/session.json` và ba thư mục `calibration/`, `validation/`, `pose_test/`. Mỗi ảnh trong thư mục mode có cặp `<capture_id>.png` và `<capture_id>.json`. `session.json` giữ cấu hình chung; JSON cạnh ảnh giữ `capture_id`, mode, mã phiên camera Pi, frame ID, thời điểm và kích thước ảnh. Mã phiên bộ ảnh khác mã phiên camera Pi.
- Ảnh `pose_test` có thể được chụp trước khi đo vị trí/hướng giá đỡ; ảnh chưa có phép đo độc lập phải được đánh dấu là chưa thể dùng tính sai số pose.
- Map thử một marker dùng cùng cấu trúc danh mục mốc đã chốt trong spec; giai đoạn đầu nạp file cục bộ trên Pi, chưa cần PC gửi danh mục.
- Danh mục mốc dùng JSON với cùng cấu trúc logic cho file cục bộ và payload PC gửi về sau. Danh mục mốc đã khảo sát cùng kết quả hiệu chuẩn thật nằm trong thư mục dữ liệu Pi ngoài cây mã nguồn; mã nguồn chỉ giữ ví dụ cấu hình và bộ đọc/kiểm tra.
- Lệnh hiệu chuẩn offline trên Pi tạo file máy đọc được gồm ma trận camera, hệ số méo, độ phân giải và phiên bản; kèm báo cáo ảnh dùng/ảnh loại và kết quả trên tập `validation`. Chưa lưu hàng loạt bản ảnh khử méo của mọi ảnh gốc.
- Số đo vị trí/hướng giá đỡ độc lập được bổ sung sau khi chụp vào JSON cạnh ảnh `pose_test`; phép tính sai số chỉ dùng ảnh đã đủ dữ liệu. Công cụ chụp PC không nhập tọa độ.
- Mã Pi tiếp tục dùng một chủ camera trong PiService và các package `robot_pi` hiện có; các lệnh offline có entry point riêng. Không nhân ba cây ứng dụng `calibration/`, `aruco/`, `collector/` với `camera.py`, `main.py` và `requirements.txt` trùng chức năng.
- Tách nội tại camera khỏi phép đổi camera–tâm xe. Nội tại có thể đo trước khi gắn; phép đổi lắp đặt chỉ đo và xác nhận sau khi camera gắn cố định trên xe.
- Công cụ chụp PC chỉ thu ảnh và hiện kết quả đã lưu. Lệnh offline trên Pi tìm góc chessboard, báo ảnh không nhận được mẫu và đánh giá ảnh dùng được.
- Giữ PNG gốc khi ảnh mờ hoặc không phù hợp; đánh dấu ảnh bị loại trong metadata/báo cáo để lệnh hiệu chuẩn bỏ qua, không xóa ảnh.

> Quyết định về nút Chụp và lưu ảnh trên Pi mở rộng phạm vi so với spec ArUco trước đây. Phạm vi và điểm nối kiểm thử đã được chốt trong [spec giai đoạn 1](../../.scratch/aruco-stage1/spec.md) trước khi chia ticket hoặc triển khai.

## Cấu trúc đề xuất để review

Phác thảo bên dưới ghi lại ý tưởng **trước khi thiết kế module**. Một số tên file đã đổi sau khi kiểm tra mã hiện tại; dùng [thiết kế mã nguồn giai đoạn 1](aruco-stage1-codebase-design.md) làm nguồn cho cây file và interface mới nhất. Các quyết định Q40–Q42 về tách hai loại hiệu chuẩn, kiểm tra ảnh offline và giữ ảnh bị loại đã được xác nhận.

### Mã nguồn PC

| File | Vai trò dự kiến |
| --- | --- |
| `pc_software/src/autonomous_robot_pc/capture_main.py` **mới** | Entry point riêng; không thêm chế độ mới vào `main.py` của dashboard. |
| `pc_software/src/autonomous_robot_pc/capture_window.py` **mới** | Cửa sổ hai khung preview/ảnh đã lưu, mode chụp, đếm ngược 3 giây và trạng thái. |
| `pc_software/src/autonomous_robot_pc/connection_panel.py`, `communication/connection_service.py`, `camera/pi_camera.py` **dùng lại** | PI LINK, thao tác HTTP ngoài luồng UI và preview. |
| `pc_software/src/autonomous_robot_pc/communication/http_client.py` **mở rộng** | Yêu cầu Pi lưu ảnh và đọc lại ảnh theo `capture_id`. |
| `pc_software/src/autonomous_robot_pc/gui.py` **chỉ chỉnh nếu cần** | Tách phần CAMERA LINK dùng chung, không đặt chức năng chụp vào dashboard chính. |

### Mã nguồn Pi Workspace

| File | Vai trò dự kiến |
| --- | --- |
| `robot_pi/camera/camera_service.py` **mở rộng** | Tiếp tục là nơi duy nhất mở camera; cung cấp frame tươi cho yêu cầu chụp. |
| `robot_pi/camera/capture_store.py` **mới** | Lưu PNG và JSON theo phiên/mode, trả `capture_id`, đọc lại đúng ảnh đã lưu. |
| `robot_pi/api/http_server.py`, `robot_pi/app/pi_service.py` **mở rộng** | Nối lệnh chụp/đọc ảnh với PiService và xác thực HTTP hiện có. |
| `robot_pi/app/paths.py` **mở rộng** | Chỉ định gốc dữ liệu ảnh ngoài cây nguồn; cho phép cấu hình đường dẫn. |
| `robot_pi/diagnostics/calibrate_camera.py` **mới** | Lệnh offline đọc ảnh chessboard và validation, tạo nội tại camera cùng báo cáo. |
| `robot_pi/vision/camera_intrinsics.py` **mới** | Logic hiệu chuẩn/kiểm tra nội tại dùng bởi lệnh offline; không sở hữu camera. |
| `robot_pi/vision/marker_catalog.py` **mới** | Đọc và kiểm tra danh mục mốc JSON theo schema trong spec. |
| `robot_pi/vision/aruco_scan.py` **dùng lại** | Nhận ID và bốn góc ảnh trước khi tính pose. |
| `robot_pi/vision/aruco_pose.py` **dự kiến cho bước PnP** | Tính pose camera từ quan sát marker, nội tại và danh mục mốc; sau khi gắn xe mới bổ sung phép đổi sang tâm xe. |

Chưa tạo `requirements.txt`, `camera.py` hay `main.py` riêng cho từng bước; các dependency và chủ camera hiện có được dùng chung. File hiệu chuẩn camera trên cao của PC không thay thế nội tại và phép lắp của camera trên xe.

### Dữ liệu trên Pi, ngoài repository

```text
<photo-data-root>/
├── chessboard.json                  # Một bản A4: số góc trong, cạnh ô đo thực tế
├── marker_maps/
│   └── <map_version>.json           # Danh mục ID, cạnh marker, pose đã khảo sát
├── sessions/
│   └── <session_id>/
│       ├── session.json             # Cấu hình camera áp dụng cho phiên
│       ├── calibration/
│       │   ├── <capture_id>.png
│       │   └── <capture_id>.json
│       ├── validation/
│       │   ├── <capture_id>.png
│       │   └── <capture_id>.json
│       └── pose_test/
│           ├── <capture_id>.png
│           └── <capture_id>.json   # Có thể bổ sung số đo giá đỡ sau khi chụp
└── intrinsics/
    └── <calibration_version>/
        ├── intrinsics.json          # Kết quả Pi có thể nạp
        └── report.md                # Ảnh dùng/loại, kết quả validation
```

Sau khi gắn camera lên xe, phép đo lắp camera–tâm xe sẽ là dữ liệu có phiên bản riêng; không ghi đè nội tại camera chỉ vì vị trí lắp thay đổi. Đường dẫn gốc thực tế, hợp đồng HTTP và tên module cuối cùng sẽ được chốt trong bước thiết kế mã nguồn.

## Mục tiêu và ranh giới phép thử

Có thể chuẩn bị gần hết pipeline tính pose khi camera vẫn nối với Pi nhưng chưa gắn lên xe. Với một marker có kích thước và pose đã biết, ảnh thật từ camera có thể dùng để tính **pose camera so với marker/map thử nghiệm** và đối chiếu với vị trí camera đo độc lập. Chưa thể khẳng định **pose tâm xe** cho đến khi camera được gắn cố định và đo phép biến đổi từ camera tới tâm xe.

Mã Pi hiện tại ở [`aruco_scan.py`](../../RaspberryPi/Workspace/robot_pi/vision/aruco_scan.py) mới phát hiện ID và bốn góc pixel của marker. Các thành phần hiệu chuẩn camera, danh mục marker, PnP và phép đổi sang tâm xe thuộc phần chuẩn bị giai đoạn 1.

## Trước khi gắn camera lên xe

| Bước | Việc chuẩn bị và phép thử | Kết quả cần giữ |
| --- | --- | --- |
| 1. Hiệu chuẩn nội tại camera | Dùng đúng Pi, camera và chế độ ảnh dự kiến; hiện đã quan sát được ảnh 640 × 480. Chụp mẫu hiệu chuẩn ở nhiều vị trí và góc trong ảnh, rồi kiểm tra bằng ảnh không dùng khi hiệu chuẩn. Nếu đổi độ phân giải hoặc quang học, kiểm tra lại hiệu chuẩn. | Ma trận camera, hệ số méo ảnh, kích thước ảnh, ảnh gốc và phiên bản hiệu chuẩn. |
| 2. Thiết lập mốc thử | Cố định một marker trên mặt phẳng, đo cạnh thực của marker và quy ước tâm/hướng marker trong hệ tọa độ thử. Có thể thêm marker thứ hai sau khi đo độc lập pose của nó. | ID, kích thước, pose của từng marker và phiên bản map thử. |
| 3. Thu ảnh nhìn chéo | Cố định camera trên giá đỡ cứng ở vài độ cao, góc nghiêng và khoảng cách. Chụp marker ở giữa/rìa ảnh, gần/xa, bị che một phần và không có marker. Đo độc lập vị trí/hướng của giá đỡ để đối chiếu; ảnh cầm tay không đủ làm mốc sai số tọa độ. | Ảnh gốc, thời điểm chụp, điều kiện chụp và phép đo vị trí/hướng độc lập. |
| 4. Thử PnP một marker | Từ bốn góc pixel, kích thước marker và hiệu chuẩn nội tại, ước lượng pose camera trong hệ marker/map thử. So với vị trí giá đỡ đã đo. Lưu các nghiệm PnP ứng viên, sai số chiếu lại và lý do loại; một marker phẳng có thể tạo nghiệm mơ hồ. | Pose camera, marker đã dùng, trạng thái hợp lệ/không hợp lệ và dữ liệu chất lượng. |
| 5. Chuẩn bị phép đổi sang tâm xe | Định nghĩa trục camera, trục xe, tâm xe và hướng đầu xe; kiểm tra công thức biến đổi bằng dữ liệu hình học giả lập. | Quy ước tọa độ và bài kiểm chứng phép đổi. Giá trị lắp đặt thật vẫn để trống. |
| 6. Thử trạng thái và phát lại | Chạy cùng ảnh đã lưu qua pipeline Pi; thử không thấy marker, ID ngoài danh mục, thiếu hiệu chuẩn, PnP mơ hồ và frame hết hạn. Không dùng lại pose cũ như phép đo mới. | Với mỗi kết quả: frame/timestamp, ID, pose hoặc `null`, lý do, phiên bản map/hiệu chuẩn và thời gian xử lý; giữ ảnh đáng ngờ. |
| 7. Đo hiệu năng trên Pi | Chạy camera thật ngoài xe, đo tốc độ xử lý, tuổi kết quả và số frame bị bỏ. Không suy tốc độ PnP từ FPS preview hoặc phép đo HTTP giai đoạn 0. | Log và số đo trên đúng Pi/camera để chọn ngưỡng sau này. |

**Luồng frame cần chú ý:** [`CameraFeed`](../../RaspberryPi/Workspace/robot_pi/camera/camera_service.py) hiện công bố frame theo nhịp JPEG preview, mặc định 10 Hz. Spec giai đoạn 1 yêu cầu nhánh xử lý frame gốc độc lập với nhịp preview. Có thể chuẩn bị và đo nhánh này trước khi gắn camera, đồng thời giữ hoạt động nhận ID/dashboard của giai đoạn 0.

## Sau khi gắn cố định camera lên xe

1. **Đo ngoại tại thật:** đo vị trí và hướng 3D của camera so với tâm xe, thống nhất trục xe và hướng tiến. Điền phép biến đổi đã đo vào cấu hình. Nếu camera bị dời hoặc đổi góc, phép đo này không còn hợp lệ.
2. **Kiểm tra vùng nhìn thật:** giữ đúng cấu hình ảnh/focus đã hiệu chuẩn; xem thân xe có che hình không, marker trên sàn có hiện ở vùng cần thiết không. Chỉ sau đó mới quyết định kích thước, số lượng và khoảng cách marker; tránh vệt bánh xe.
3. **Khảo sát marker trong map thật:** đo ID, cạnh, tâm và hướng từng marker trong hệ map; gắn `map_version`. Marker lạ, đặt sai hoặc bị dời không được dùng để tạo pose hợp lệ.
4. **Đo pose xe đứng yên:** đặt tâm xe và hướng đầu xe tại nhiều mốc đo độc lập; so `(x, y, θ)` do Pi xuất với mốc thực. Thử marker gần/xa, giữa/rìa ảnh, lưu cả frame hợp lệ và bị loại cùng thời gian xử lý.
5. **Đẩy xe bằng tay, motor tắt:** quan sát pose có liên tục, mất marker và nhận lại marker ra sao. Khi không có phép đo mới, xuất trạng thái cùng `pose = null`. Chỉ dùng các điểm dừng đo độc lập để kết luận sai số tọa độ; biến thiên pose lúc xe đang lăn gồm cả chuyển động thật.
6. **Chọn ngưỡng từ dữ liệu thật:** dựa trên ảnh và log để chọn điều kiện loại nghiệm, tuổi phép đo và mức hiệu năng. Khi có ảnh thấy nhiều marker, phát lại cùng ảnh để so PnP một marker với nhiều marker.

## Cổng hoàn thành giai đoạn 1

Pi xuất được pose **tâm xe** tại các vị trí/hướng đã đo độc lập, đồng thời báo đúng trạng thái không có phép đo và lưu đủ dữ liệu để giải thích frame sai. Thử bằng giá đỡ trước khi gắn xe chỉ xác nhận pose camera; nó chưa thay thế phép kiểm chứng pose tâm xe. Giai đoạn này chưa cần đổi telemetry STM32, dùng EKF, điều khiển xe theo pose hay đưa pose Pi lên dashboard PC.

## Tài liệu kỹ thuật tham khảo

- [OpenCV: Camera calibration with ArUco and ChArUco](https://docs.opencv.org/4.13.0/da/d13/tutorial_aruco_calibration.html).
- [OpenCV: Perspective-n-Point (PnP) pose computation](https://docs.opencv.org/4.13.0/d5/d1f/calib3d_solvePnP.html).
