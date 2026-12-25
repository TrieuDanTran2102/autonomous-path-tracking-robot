# Camera cố định trên cao nối PC, PC tính Pose xe

Hai quyết định trước đây đặt camera trên xe ([ADR 0001](0001-onboard-camera-floor-aruco.md)) và để Pi tính pose ArUco ([ADR 0002](0002-pi-owns-aruco-pose.md)). Nhóm đổi hướng: camera gắn cố định trên cao và nối trực tiếp với PC; marker gắn trên xe (**Marker xe**) cùng các **Mốc ArUco** trên sân cùng nằm trong ảnh. PC chạy thuật toán ArUco để tính **Pose xe** rồi gửi về Pi qua HTTP hiện có. Pi không còn nhận hay gửi ảnh; Pi nhận pose theo từng **Phiên camera** và giữ **Bộ lập đường** cùng **Bộ bám đường** ([ADR 0003](0003-pi-runs-path-tracker.md) giữ nguyên). STM32 vẫn là nơi duy nhất cấp PWM.

Quyết định này thay thế ADR 0001 và 0002. Mã camera Pi, đường ArUco giai đoạn 0 trên Pi, công cụ thu ảnh và các module camera Pi bên PC đã được xóa (quyết định D25 trong `.scratch/overhead-camera-pc/decisions.md`; mã cũ ở tag `pre-prune-pi-camera`). Chỉ giữ công cụ ngoại tuyến hiệu chuẩn nội tại và pose camera từ mốc làm tham chiếu.

## Considered Options

- **Giữ camera trên xe (ADR 0001)**: giữ được ý tưởng dùng mốc cố định làm chuẩn, nhưng pose phải tính trên Pi từ ảnh chuyển động, và PC phải nhận ảnh qua Wi-Fi để xem.
- **Camera trên Pi nhìn từ trên cao**: vẫn chuyển ảnh qua mạng, không giải quyết gì thêm.

## Consequences

- Qua mạng chỉ truyền pose (vài trăm byte) thay vì ảnh. Pi không còn xử lý ảnh, nên CPU của Pi dành cho Bộ lập đường và Bộ bám đường.
- PC thành một phần của vòng an toàn: PC treo, mất Wi-Fi hoặc camera không thấy **Marker xe** đều phải làm Pi biết pose không còn mới (**Tuổi pose**) và, khi có Bộ bám đường, dừng xe.
- Vùng xe chạy bị giới hạn bởi tầm nhìn của camera trên cao; che khuất và ánh sáng ảnh hưởng trực tiếp đến pose.
- Phương pháp hiệu chuẩn camera với mặt sàn chưa chốt ([deferred-work](../../.scratch/overhead-camera-pc/deferred-work.md)).
- Chi tiết quyết định và các điều kiện mở lại stage0/stage1 nằm ở [decisions.md](../../.scratch/overhead-camera-pc/decisions.md).
