# Raspberry Pi sở hữu pose ArUco

> **Superseded** bởi [ADR 0004](0004-overhead-camera-pc-computes-pose.md): PC tính **Pose xe** từ camera trên cao và gửi về Pi.

Pipeline hiện tại cấp ảnh từ Pi rồi tính pose ArUco trên PC, trong khi kiến trúc mới cần phép đo ArUco tại Pi để đưa vào EKF sau này. Nhóm chọn `RaspberryPi/Workspace/robot_pi` làm nơi tính và công bố pose ArUco; PC nhận pose để hiển thị và ghi log. Bộ xử lý PC hiện tại có thể dùng để đối chiếu khi chuyển đổi, nhưng pose vận hành có một nguồn chính trên Pi.

Ở giai đoạn 0, Pi mới công bố **Quan sát marker ArUco** (ID, góc ảnh và thông tin frame), chưa có **Pose xe**. Khi nguồn là `PI CAMERA`, dashboard hiển thị quan sát này và không tính pose bằng pipeline camera nhìn từ trên cao trên PC; chế độ demo cũ tiếp tục dùng pipeline đó để đối chiếu.
