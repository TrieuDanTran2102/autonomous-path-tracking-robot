# Path tracking robot

Các thuật ngữ dùng chung khi mô tả map, mission và đường đi của xe.

## Language

**Bản đồ điều hướng**:
Biểu diễn sân trong một hệ tọa độ xác định, phân biệt vùng xe được đi và vùng cấm. Ảnh dùng để hiển thị có thể đi kèm nhưng không thay thế thông tin này.

**Đường tham chiếu**:
Đường dự kiến ban đầu từ ý định của người dùng trên **Bản đồ điều hướng**, trước khi điều chỉnh để tránh vật cản.

**Đường thay thế**:
Đường dự kiến được tính lại khi có vật cản ảnh hưởng đến **Đường tham chiếu**; đường này có thể lệch khỏi đường tham chiếu.

**Bộ lập đường**:
Phần của hệ thống làm việc trên các đường dự kiến: kiểm tra và làm mịn **Đường tham chiếu** do người dùng vẽ, và tính **Đường thay thế** khi vật cản ảnh hưởng đến đường đó. Không phát lệnh chuyển động.
_Avoid_: Path planner khi chỉ muốn nói việc người dùng vẽ đường.

**Bộ bám đường**:
Phần của hệ thống nhận một đường dự kiến cùng **Pose xe** và tạo lệnh chuyển động để xe đi theo đường đó. Không quyết định đường nào được đi.

**Đường đang bám**:
**Đường tham chiếu** hoặc **Đường thay thế** mà **Bộ bám đường** đang giữ để đi theo tại một thời điểm, có định danh để phân biệt các phiên bản.

**Mission**:
Một lần xe đi từ điểm bắt đầu đến điểm cuối theo một **Đường tham chiếu**, có thể được thay bằng **Đường thay thế** trong lúc đi. Điểm bắt đầu và điểm cuối là bắt buộc.

**Tiến độ trên đường**:
Quãng đường tính bằng mét dọc theo một đường dự kiến, từ điểm đầu đến vị trí xe đã đi tới. Phân biệt các phần "đã đi" và "chưa đi" của đường, không phụ thuộc số lượng hay chỉ số waypoint.

**Vật cản**:
Vùng bị chiếm tạm thời, quan sát được trong lúc xe chạy và quy về hệ tọa độ của **Bản đồ điều hướng**. Hình dạng không biết trước và có thể thay đổi theo thời gian. Khác với vùng cấm cố định của bản đồ.

**Nguy cơ va chạm**:
Tình huống vùng chiếm chỗ của xe, cộng khoảng đệm, khi quét dọc phần **chưa đi** của đường đang xét từ **Pose xe** hiện tại, giao với một **Vật cản** còn hiệu lực.

**Vệt chạy thực tế**:
Chuỗi vị trí xe đã đi qua trong một mission, phân biệt với **Đường tham chiếu** và **Đường thay thế** là các đường dự kiến.

**Marker ArUco**:
Mẫu mã hình vuông có ID thuộc một từ điển ArUco; có thể nhận diện trong ảnh khi chưa biết vị trí của nó trên **Bản đồ điều hướng**.

**Mốc ArUco**:
**Marker ArUco** cố định trên sân, có vị trí và hướng đã biết trên **Bản đồ điều hướng**, dùng làm chuẩn tham chiếu để quy vị trí trong ảnh về **Bản đồ điều hướng**.

**Marker xe**:
**Marker ArUco** gắn trên xe; vị trí và hướng của nó trong ảnh được dùng để suy ra **Pose xe**. Phân biệt với **Mốc ArUco**, cố định trên sân.

**Quan sát marker ArUco**:
Kết quả nhận dạng một **Marker ArUco** trong một ảnh camera, gồm ID và vị trí bốn góc của marker trên ảnh. Quan sát này chưa phải **Pose xe**.
_Avoid_: Quan sát Mốc ArUco khi marker chưa được đăng ký trong bản đồ.

**Phép đo Pose xe bằng ArUco**:
Kết quả suy ra **Pose xe** từ một hoặc nhiều **Quan sát marker ArUco** và dữ liệu hiệu chuẩn; phép đo có thể không hợp lệ khi thiếu dữ liệu hoặc hình học không đáng tin.

**Pose xe**:
Vị trí tâm hình chiếu thân xe trên mặt sàn và hướng đầu xe trong hệ tọa độ của **Bản đồ điều hướng** tại một thời điểm, như **Phép đo Pose xe bằng ArUco** từ camera trên cao cho biết.
_Avoid_: Dùng "pose xe" để nói kết quả đã hợp nhất với gyro và tốc độ bánh; đó là **Pose ước lượng**.

**Tốc độ bánh**:
Vận tốc tiếp tuyến của một bánh sau (m/s, có dấu) do encoder của bánh đó đo. Chỉ có hai bánh sau. Phân biệt với vận tốc tâm xe, vốn phải suy ra từ tốc độ bánh và có thể sai khi bánh trượt.

**Bộ lọc vị trí**:
Phần của hệ thống hợp nhất **Pose xe** từ camera, **Tốc độ yaw (gz)** và **Tốc độ bánh** để tạo **Pose ước lượng**. Không phát lệnh chuyển động và không quyết định xe có được chạy hay không.

**Pose ước lượng**:
Vị trí và hướng của xe trong hệ tọa độ của **Bản đồ điều hướng** do **Bộ lọc vị trí** tạo ra tại một thời điểm, có thể được cập nhật khi **Pose xe** từ camera chưa kịp đến. **Bộ bám đường** đọc đây, không đọc **Pose xe** trực tiếp.
_Avoid_: Pose xe, khi muốn nói kết quả đã hợp nhất.

**Phiên camera**:
Khoảng thời gian một lần camera trên PC được mở, từ lúc mở đến lúc đóng hoặc PC dừng. Mỗi lần mở camera tạo một phiên mới, có mã định danh `camera_session_id`, và mọi **Pose xe** trong phiên được lưu theo mã này. Khác với **Mission**: một Mission có thể gặp nhiều phiên camera, và phiên camera mới không tự có nghĩa là Mission mới.

**Tuổi pose**:
Thời gian từ lúc Pi nhận **Pose xe** mới nhất, tính theo đồng hồ của Pi. Dùng để biết **Pose xe** còn đủ mới hay không, không so trực tiếp với đồng hồ của PC.

**Tốc độ yaw (gz)**:
Tốc độ quay quanh trục thẳng đứng của xe do gyro MPU6050 đo, đã trừ **Bias gyro**. Dương khi xe quay trái (ngược chiều kim đồng hồ nhìn từ trên xuống), khi module nằm phẳng và trục Z hướng lên. Trên STM32 là mrad/s (`int16`), trên Pi là rad/s.
_Avoid_: Yaw khi muốn nói góc hướng; gz chỉ là tốc độ, góc hướng chỉ có khi tích phân hoặc hợp nhất.

**Bias gyro**:
Giá trị gz mà gyro báo khi xe đứng yên hoàn toàn. STM32 đo bằng cách lấy trung bình 100 mẫu (khoảng 2 giây) ngay sau khi khởi động, khi motor tắt và xe đứng yên, rồi trừ khỏi mọi mẫu sau đó. Trước khi đo xong thì **Mẫu IMU** chưa tồn tại (trạng thái IMU là "đang hiệu chuẩn").

**Mẫu IMU**:
Một giá trị **Tốc độ yaw (gz)** đã trừ **Bias gyro**, lấy ở nhịp 50 Hz. Pi gán thời gian lúc nhận (STM32 không gửi timestamp) và giữ một số mẫu mới nhất cho EKF. Phân biệt với **Pose xe**: mẫu IMU là tốc độ quay, không phải vị trí hay hướng.
