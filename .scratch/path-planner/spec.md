# Spec: Bộ lập đường — kiểm tra và làm mịn Đường tham chiếu

Status: ready-for-agent

## Problem Statement

Người dùng vẽ một **Đường tham chiếu** trên dashboard PC và gửi lên Raspberry Pi bằng mission. Hiện Pi chỉ kiểm tra định dạng (đủ điểm, tọa độ hữu hạn, tốc độ dương) rồi lưu nguyên bản. Pi chưa có **Bản đồ điều hướng**, nên không biết đường có nằm trong vùng xe được đi hay có cắt vùng cấm không. Đường cũng chưa được xử lý thành dạng mà **Bộ bám đường** sau này có thể dùng: các điểm cách đều, không có góc gắt do tay vẽ, có phiên bản để biết đang giữ phiên bản nào. Không có chỗ nào để đọc lại **Đường đang bám**.

Dự án còn cần chuẩn bị chỗ cho việc tính **Đường thay thế** khi có **Vật cản**. Phần này chưa thể triển khai, vì vật cản ToF có hình dạng bất kỳ, đến liên tục, và hợp đồng dữ liệu của nó chưa được chốt. Nếu để đến lúc đó mới thiết kế, giao diện giữa Bộ lập đường và các phần khác sẽ bị quyết định vội.

## Solution

Tách **Bộ lập đường** thành một module riêng trên Pi, nối với **Bộ bám đường** (đợt sau) chỉ qua một kiểu dữ liệu duy nhất là **Đường đang bám**: danh sách điểm `(x, y)` theo mét trong hệ tọa độ của map, kèm định danh phiên bản.

Trong phiên này:

- Pi đọc **Bản đồ điều hướng** từ một file cục bộ có phiên bản. Map biểu diễn vùng được đi và vùng cấm bằng đa giác.
- Khi nhận mission, Bộ lập đường kiểm tra Đường tham chiếu theo map. Nếu hợp lệ, nó rải đều và làm mịn đường, rồi đặt kết quả làm Đường đang bám, kèm phiên bản và cảnh báo (nếu có). Nếu không hợp lệ, nó từ chối kèm mã lý do.
- Người dùng đọc lại Đường đang bám và phiên bản bằng một API riêng.
- Module **Tính Đường thay thế** được khai báo với giao diện và kiểu kết quả đầy đủ nhưng chưa có thuật toán: mọi lời gọi trả `NOT_IMPLEMENTED`. Chưa có endpoint nào gọi tới nó.

Không có lệnh chuyển động nào được tạo trong phiên này.

## User Stories

1. Là người dùng, tôi muốn gửi một Đường tham chiếu đã vẽ lên Pi, để xe có thể dùng nó cho mission.
2. Là người dùng, tôi muốn Pi báo ngay khi một điểm nằm ngoài vùng được đi, để tôi sửa đường trước khi chạy.
3. Là người dùng, tôi muốn Pi báo khi một đoạn đường cắt qua vùng cấm dù hai đầu đoạn nằm trong vùng được đi, để tôi không bỏ sót lỗi giữa hai điểm.
4. Là người dùng, tôi muốn kiểm tra tính cả khoảng đệm quanh thân xe, để đường không sát vùng cấm đến mức xe không lọt qua.
5. Là người dùng, tôi muốn thấy mã lý do cụ thể khi đường bị từ chối, để biết chỗ cần sửa.
6. Là người dùng, tôi muốn điểm bắt đầu và điểm cuối của đường được giữ nguyên chính xác sau khi làm mịn, để xe xuất phát và dừng đúng chỗ tôi đã chọn.
7. Là người dùng, tôi muốn đường được rải đều và làm mịn, để xe không phải bám theo những góc gắt hoặc điểm dày/thưa do tay vẽ.
8. Là người dùng, tôi muốn đường sau khi làm mịn không lệch quá một độ lệch cho phép so với đường tôi vẽ, để ý định của tôi không bị thay đổi.
9. Là người dùng, tôi muốn đường sau khi làm mịn vẫn nằm trong vùng được đi, để việc làm mịn không đẩy đường ra ngoài.
10. Là người dùng, tôi muốn nếu làm mịn khiến đường ra khỏi vùng được đi thì hệ thống tự dùng bản chỉ rải đều và báo cảnh báo, để mission vẫn nhận được thay vì bị từ chối vô lý.
11. Là người dùng, tôi muốn các điểm trùng liên tiếp bị loại bỏ kèm cảnh báo, để một cú nhấp đôi không làm hỏng mission.
12. Là người dùng, tôi muốn phản hồi cho biết phiên bản của Đường đang bám vừa được tạo, để tôi biết đang nói về đường nào.
13. Là người dùng, tôi muốn đọc lại Đường đang bám hiện tại và phiên bản của nó, để xác nhận Pi đang giữ đúng đường tôi vừa gửi.
14. Là người dùng, tôi muốn nhận phản hồi rõ ràng khi chưa có Đường đang bám nào, để không nhầm với một đường rỗng.
15. Là người dùng, tôi muốn gửi lại cùng một mission mà không tạo ra trạng thái lạ, để việc thử lại sau khi mất mạng an toàn.
16. Là người dùng, tôi muốn việc gửi một mission mới không hợp lệ không làm mất Đường đang bám đang có, để lỗi vẽ không phá mission đang giữ.
17. Là người vận hành, tôi muốn biết khi file Bản đồ điều hướng thiếu hoặc hỏng, để Pi không nhận mission theo một map không xác định.
18. Là người vận hành, tôi muốn Pi báo rõ rằng map không khả dụng bằng một mã riêng, để phân biệt với lỗi do đường vẽ.
19. Là người vận hành, tôi muốn mỗi Đường đang bám gắn với phiên bản map đã dùng để kiểm tra, để biết mission được kiểm tra theo map nào.
20. Là người vận hành, tôi muốn kích thước xe và khoảng đệm là tham số cấu hình, để đổi xe hoặc chỉnh biên độ an toàn mà không sửa mã.
21. Là người vận hành, tôi muốn khoảng cách rải điểm và độ lệch làm mịn tối đa là tham số cấu hình, để chỉnh theo kích thước sân và xe.
22. Là nhà phát triển PC, tôi muốn PC client hiện có tiếp tục gửi mission mà không phải đổi, để dashboard không bị hỏng.
23. Là nhà phát triển PC, tôi muốn `target_speed_mps` trở thành tùy chọn nhưng vẫn phải lớn hơn 0 nếu có, để hợp đồng cũ vẫn dùng được và hợp đồng mới không ép phải có tốc độ.
24. Là nhà phát triển, tôi muốn `target_speed_mps` được lưu trong file mission nhưng không đi vào Đường đang bám, để Bộ bám đường sau này tự quyết định cách dùng tốc độ.
25. Là nhà phát triển, tôi muốn Đường đang bám chỉ chứa `(x, y)` và phiên bản, để Bộ lập đường không phải biết động học xe.
26. Là nhà phát triển, tôi muốn lõi kiểm tra và làm mịn là hàm thuần nhận map và danh sách điểm, để test được bằng nhiều trường hợp hình học mà không cần HTTP.
27. Là nhà phát triển, tôi muốn lõi thuật toán tách khỏi phần lưu trạng thái, để sau này thêm tiến độ trên đường và vật cản mà không sửa thuật toán.
28. Là nhà phát triển, tôi muốn module Tính Đường thay thế được khai báo với giao diện và kiểu kết quả đầy đủ, để đợt sau chỉ cần thay thân hàm.
29. Là nhà phát triển, tôi muốn gọi Tính Đường thay thế nhận về một kết quả có kiểu với trạng thái `NOT_IMPLEMENTED` thay vì lỗi, để biết rõ nó chưa được làm.
30. Là nhà phát triển, tôi muốn kiểu kết quả của Tính Đường thay thế đã có chỗ cho `PROPOSED` và `BLOCKED` kèm lý do, để hợp đồng không phải đổi khi có thuật toán.
31. Là nhà phát triển, tôi muốn không có endpoint nào gọi được Tính Đường thay thế trong phiên này, để không có hành vi chưa hoàn thiện nào lộ ra ngoài.
32. Là nhà phát triển, tôi muốn các mã lỗi mới theo cùng kiểu `{"error": "<mã>"}` như hiện nay, để PC client xử lý lỗi theo cùng cách.
33. Là nhà phát triển, tôi muốn phản hồi thành công có danh sách cảnh báo (có thể rỗng), để biết các điều chỉnh tự động mà hệ thống đã làm.
34. Là người đọc tài liệu, tôi muốn các quyết định đã hoãn (kiểm tra va chạm, tiến độ trên đường, Đường thay thế, vật cản) được ghi lại, để phiên sau không phải hỏi lại.

## Implementation Decisions

**Phân rã.** Ba phần:
- Lõi **Bộ lập đường**: hàm thuần kiểm tra và làm mịn. Đầu vào là Bản đồ điều hướng, danh sách điểm và các tham số cấu hình. Đầu ra là kết quả hợp lệ (đường đã làm mịn, cảnh báo) hoặc không hợp lệ (mã lý do).
- Lớp **phiên mission** mỏng, nằm cạnh phần lưu mission hiện có. Nó giữ Đường đang bám, phiên bản và phiên bản map đã dùng. Nó gọi lõi và không chứa thuật toán hình học.
- Module **Tính Đường thay thế**: chỉ khai báo giao diện và kiểu kết quả.

Ranh giới giữa Bộ lập đường và Bộ bám đường (đợt sau) chỉ là kiểu dữ liệu Đường đang bám. Bộ bám đường chạy trên Pi theo ADR 0003; quyết định này có thể đổi nhưng không ảnh hưởng spec này.

**Đường đang bám.** Danh sách điểm `(x, y)` theo mét trong hệ tọa độ map (gốc ở góc trái dưới, `x` sang phải, `y` lên trên, đơn vị mét), cộng định danh phiên bản. Không chứa hướng, độ cong hay tốc độ.

**Bản đồ điều hướng.** Hình học đa giác: một đa giác ngoài là vùng được đi, trừ một tập đa giác là vùng cấm. Có định danh phiên bản. Đọc từ một file cục bộ trên Pi khi khởi động, cùng cấu trúc logic với bản PC sẽ gửi sau (nạp map từ PC chưa làm). Kích thước xe được biểu diễn bằng một bán kính duy nhất (nửa bề rộng xe cộng khoảng đệm) và là tham số cấu hình, không cố định trong mã.

**Kiểm tra Đường tham chiếu.** Đường hợp lệ khi thỏa tất cả các điều kiện sau, tính cả khoảng đệm quanh thân xe:
- có ít nhất hai điểm, tọa độ hữu hạn;
- điểm bắt đầu và điểm cuối nằm trong vùng được đi (cả hai là điểm bắt buộc);
- mọi đoạn nằm trong vùng được đi và không cắt vùng cấm.

Các điều kiện định dạng sẵn có (chỉ số liên tiếp, giới hạn kích thước, digest) vẫn áp dụng. Điểm trùng liên tiếp bị loại bỏ và sinh cảnh báo. Không hợp lệ thì từ chối bằng mã lý do cụ thể, và Đường đang bám hiện có không bị thay đổi.

**Làm mịn.** Đường hợp lệ được rải đều theo một khoảng cách cấu hình, rồi làm mịn góc gắt trong một độ lệch tối đa cấu hình so với đường vẽ. Điểm đầu và điểm cuối được giữ nguyên chính xác. Đường đã làm mịn phải kiểm tra lại với map; nếu không hợp lệ thì dùng bản chỉ rải đều và thêm cảnh báo. Thuật toán làm mịn cụ thể do bên triển khai chọn, miễn thỏa các hành vi trên. Khoảng cách rải và độ lệch tối đa chưa chốt số; để là tham số có mặc định hợp lý.

**API.** Tiền tố `/v1/`, cùng cơ chế token như hiện nay.
- `POST /v1/mission`: giữ digest và các điều kiện hiện có. `target_speed_mps` trở thành tùy chọn; nếu có thì phải lớn hơn 0. Thành công trả 200 `{"accepted": true, "sha256": ..., "path_version": ..., "warnings": [...]}`; trường `warnings` có thể rỗng. Không hợp lệ trả 400 `{"error": "<mã>"}` theo quy ước hiện tại, với các mã lý do mới cho lỗi do map (ví dụ điểm ngoài vùng đi được, đoạn cắt vùng cấm). Map thiếu hoặc hỏng trả 503 `{"error": "map_unavailable"}`.
- `GET /v1/mission/plan`: trả Đường đang bám (các điểm `(x, y)`), phiên bản, phiên bản map và cảnh báo. Chưa có đường thì trả phản hồi rõ ràng riêng, không phải đường rỗng.
- `target_speed_mps` tiếp tục được lưu cùng body mission nhưng không có mặt trong Đường đang bám.

**Mission hợp lệ mới thay thế Đường đang bám; mission không hợp lệ không đổi gì.** Gửi lại cùng một mission cho cùng phiên bản và cùng kết quả.

**Tính Đường thay thế (chỉ giao diện).** Đầu vào đã khai báo: Bản đồ điều hướng, Đường đang bám, Pose xe, tập Vật cản (kiểu của Vật cản để trống cho đến khi có hợp đồng ToF). Đầu ra có kiểu: trạng thái (`PROPOSED`, `BLOCKED`, `NOT_IMPLEMENTED`) cùng đường đề xuất hoặc lý do. Phiên này mọi lời gọi trả `NOT_IMPLEMENTED` và không có endpoint nào gọi tới.

**Ghi tài liệu.** Các quyết định đã chốt nhưng hoãn (kiểm tra Nguy cơ va chạm, Tiến độ trên đường theo độ dài cung, cảnh báo tự gần, thuật toán Đường thay thế, đề xuất và chấp nhận Đường thay thế, endpoint pose/vật cản) đã được ghi trong tài liệu việc để sau của feature. Phiên này không làm lại việc đó.

## Testing Decisions

**Test tốt là gì.** Chỉ kiểm tra hành vi quan sát được qua seam, không kiểm tra cấu trúc nội bộ. Ví dụ: "đường có điểm ngoài vùng đi được bị từ chối với mã X", không phải "hàm nội bộ Y được gọi".

**Seam 1: HTTP trên Pi (seam chính).** Dựng server thật với phần lưu mission và một file map trong thư mục tạm. Test gửi mission qua `POST /v1/mission`, đọc lại qua `GET /v1/mission/plan`, kiểm tra mã trạng thái và nội dung. Phải bao gồm:
- đường hợp lệ được nhận và đọc lại được, phiên bản đổi khi gửi mission khác;
- đường không hợp lệ bị từ chối và Đường đang bám cũ giữ nguyên;
- map thiếu hoặc hỏng trả 503;
- chưa có đường thì `GET` trả phản hồi riêng;
- `target_speed_mps` tùy chọn: có thì >0, không có vẫn nhận được, và không xuất hiện trong Đường đang bám;
- gửi lại cùng mission cho cùng kết quả.

**Seam 2: giao diện công khai của Bộ lập đường.** Gọi trực tiếp hàm kiểm tra và làm mịn cùng hàm Tính Đường thay thế. Dùng cho:
- ma trận hình học: đa giác lõm, đường chạm biên, đoạn cắt vùng cấm giữa hai điểm hợp lệ, khoảng đệm quanh xe, điểm trùng liên tiếp;
- hai đầu mút được giữ nguyên chính xác sau làm mịn; đường đã làm mịn nằm trong độ lệch cho phép và trong vùng đi được; làm mịn thất bại thì quay về bản chỉ rải đều kèm cảnh báo;
- hợp đồng `NOT_IMPLEMENTED` của Tính Đường thay thế, vì không có endpoint để kiểm tra qua HTTP.

**Tiền lệ.** Đã có các test mức HTTP dựng server Pi thật kèm phần lưu mission (trong test liên kết PC–Pi và trong test mô phỏng STM32). Dùng cùng kiểu. Test hiện có kiểm tra `target_speed_mps` bắt buộc cần cập nhật theo quyết định mới. Test của PC client phải tiếp tục đạt mà không sửa.

## Out of Scope

- Kiểm tra Nguy cơ va chạm, tiến độ trên đường, cảnh báo `PATH_SELF_PROXIMITY`.
- Thuật toán Tính Đường thay thế, đề xuất và chấp nhận Đường thay thế.
- Endpoint pose, accept và vật cản; hợp đồng dữ liệu vật cản từ ToF.
- Bộ bám đường, lệnh `(v, ω)` xuống STM32, thay đổi giao thức UART hoặc firmware.
- EKF và hợp nhất cảm biến.
- Endpoint nạp map từ PC; công cụ tạo map; thay đổi dashboard PC.
- Hai chỉ số so đường (tỷ lệ giữ đường gốc, mức tăng chiều dài).
- Chốt số cho khoảng cách rải, độ lệch làm mịn, kích thước xe và khoảng đệm (chỉ là tham số cấu hình).

## Further Notes

- Tài liệu liên quan: sơ đồ `planner-tracker.dataflow.html`, ADR 0003 (Pi chạy Bộ bám đường), `deferred-work.md` mục "Bộ lập đường: để sau", và `GLOSSARY.md` cho thuật ngữ.
- Hợp đồng hiện tại của mission dùng `x_m`, `y_m` cho tọa độ; Đường đang bám dùng cùng đơn vị mét.
- Nếu bên triển khai thấy cần đổi hợp đồng đã chốt ở đây (ví dụ cách biểu diễn lỗi), cần hỏi lại thay vì tự đổi, vì PC client phụ thuộc vào quy ước 400 + mã lỗi hiện nay.
