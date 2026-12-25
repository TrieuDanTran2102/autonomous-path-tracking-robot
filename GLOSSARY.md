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
**Marker ArUco** cố định có vị trí và hướng đã biết trên **Bản đồ điều hướng**, dùng làm mốc quan sát để xác định **Pose xe**.

**Quan sát marker ArUco**:
Kết quả nhận dạng một **Marker ArUco** trong một ảnh camera, gồm ID và vị trí bốn góc của marker trên ảnh. Quan sát này chưa phải **Pose xe**.
_Avoid_: Quan sát Mốc ArUco khi marker chưa được đăng ký trong bản đồ.

**Phép đo Pose xe bằng ArUco**:
Kết quả suy ra **Pose xe** từ một hoặc nhiều **Quan sát marker ArUco** và dữ liệu hiệu chuẩn; phép đo có thể không hợp lệ khi thiếu dữ liệu hoặc hình học không đáng tin.

**Pose xe**:
Vị trí tâm hình chiếu thân xe trên mặt sàn và hướng đầu xe trong hệ tọa độ của **Bản đồ điều hướng** tại một thời điểm.
