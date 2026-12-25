# Camera trên xe quan sát mốc ArUco trên sàn

> **Superseded** bởi [ADR 0004](0004-overhead-camera-pc-computes-pose.md): camera chuyển lên cao, nối PC.

Thiết kế trước đây đặt camera cố định trên cao và marker trên nóc xe. Với mục tiêu dùng các marker cố định làm mốc định vị trong map, nhóm chọn camera gắn ở đầu xe, hướng chéo xuống sàn để quan sát nhiều marker cố định đã biết pose trong map; mỗi lần quan sát hợp lệ sẽ cung cấp thông tin để hiệu chỉnh pose xe, kể cả sau khi xe rời điểm xuất phát. Góc lắp, vùng nhìn, số lượng/vị trí marker và cách tính pose sẽ chốt bằng thiết kế và phép đo thực tế.

## Considered Options

- Camera trên cao nhìn marker trên nóc xe: phù hợp pipeline hiện có nhưng không giữ được ý tưởng dùng mốc cố định trên sàn để định vị.
- Camera trên cao nhìn marker cố định trên sàn: chỉ xác định được mốc sàn, không quan sát chuyển động của xe qua marker đó.
