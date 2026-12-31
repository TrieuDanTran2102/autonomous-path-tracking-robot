# Những việc để sau: báo kết thúc mission và bảng lịch sử mission trên dashboard

Tài liệu này ghi **tình hình nhánh `feature/path-follower-ekf` ngày 2026-12-28**, phần **đã làm** (Pi gửi báo cáo cuối mission về PC, xem phần 3) và các việc đã thống nhất là **chưa làm**: dashboard hiển thị thông báo kết thúc và có bảng lịch sử mission kèm độ chính xác. Lượt thử hiện tại chỉ kiểm tra khả năng rẽ của xe. Các số và công thức ở phần 4 trở đi là **đề xuất để thảo luận**, chưa chốt.

## 1. Tình hình hiện tại (2026-12-28)

Bảng dưới mô tả **trước** khi thêm báo cáo cuối mission; phần đã làm nằm ở phần 3, mục "Đã làm".

Nhánh `feature/path-follower-ekf`, HEAD `c17cb5e`, working tree sạch tại thời điểm ghi. Nhánh này gộp `final_26_12` (EKF, MPU6050) vào bộ bám đường và cho bộ bám đường lái theo pose EKF.

**Đã chạy được trên xe thật** (người vận hành báo cáo, chưa có log đính kèm trong tài liệu này):

| Bước | Kết quả |
| --- | --- |
| Hiệu chuẩn sân → chọn 4 waypoint → gửi mission → bấm START | Xe chạy tới từng waypoint theo thứ tự. |
| Đường đã thử | Các waypoint đã thử **nằm gần như trên một đường thẳng**. |

**Chưa kiểm chứng trên xe:**

- Xe xoay tại chỗ để chạy tới waypoint nằm chéo. Mã đã có chế độ `TURN` (quay tại chỗ rồi `DRIVE`, xem [PATH_FOLLOWER.md](../../RaspberryPi/Workspace/docs/PATH_FOLLOWER.md) và `path_follower.py`), nhưng chưa có lần chạy thật nào cho thấy nó rẽ đúng ở góc lớn. Đây là việc làm ngay: thử khả năng rẽ trước khi đụng tới các mục dưới.
- Chữ L, hình vuông kín và ghi sai số điểm cuối vẫn là các ô chưa tích trong [PATH_FOLLOWER_CHECKLIST.md](../PATH_FOLLOWER_CHECKLIST.md) (mục 4 và 5).

**Những gì dashboard và Pi đang có liên quan tới mục này** (đã đối chiếu với mã tại HEAD):

| Phía | Hiện có | Còn thiếu |
| --- | --- | --- |
| Pi | `GET /v1/mission/status` trả `state` (`IDLE`, `STARTING`, `RUNNING`, `DONE`, `STOPPED`), `reason`, `waypoint_index`, `mode`, `stop_confirmed`, `log_file`, `pose_source`, `camera_age_ms` (`follower/mission_runner.py`). Mỗi lượt chạy ghi `run_<giờ>_<8 ký tự hash>.csv` và `..._waypoints.csv` vào `~/.local/state/robot-pi/mission_runs/`, dòng cuối `# end,<state>,<reason>`. | (Đã bổ sung sau đó: `run_id`, `ended_at_ms`, báo cáo JSON và route `/v1/mission/runs`.) Pi vẫn không chủ động gửi gì lên PC. |
| PC | `gui.py` gửi mission (`send_mission`, `http_client.send_mission`) và hiện dòng "Mission accepted". Khung dưới preview hiện **POSE**, **POSE STREAM**, **LAST POSE EVENT**, **POSE LINK**, **RUN LOG** và **RUN SUMMARY**. | PC **không hỏi** `GET /v1/mission/status` ở bất kỳ chỗ nào (nay dashboard hỏi `/v1/mission/runs` ngầm và lưu báo cáo, nhưng chưa hiển thị). `RUN LOG` và `RUN SUMMARY` hiện là log **pose camera của PC** (`test_data/runs/pose_real_*.csv`), không phải log mission của Pi; đừng nhầm hai thứ. |

Hai điểm trên quyết định thiết kế ở phần 3: dữ liệu để tính độ chính xác **đã có sẵn trên Pi** (CSV mỗi nhịp điều khiển gồm pose đã dùng để lái, pose camera thô, chế độ, lệnh bánh và lý do dừng), lúc đó chưa ai tính và chưa ai chuyển lên PC; nay Pi tính ba số cơ bản và PC lưu báo cáo.

## 2. Thứ tự làm đề xuất

1. Thử rẽ trên sàn: một waypoint nằm chéo, rồi chữ L, rồi hình vuông (checklist mục 4). Ghi kết quả vào nhật ký của checklist.
2. Khi xe đã chạy chéo ổn định, quay lại tài liệu này. Dữ liệu của bước 1 chính là dữ liệu thật đầu tiên để chọn ngưỡng cho phần 4.
3. Làm phần 3 (báo kết thúc) trước, phần 5 (bảng lịch sử) sau, vì bảng cần sự kiện kết thúc làm nguồn.

## 3. Báo kết thúc mission từ Pi lên dashboard

| Mục | Quyết định hiện tại | Mở lại khi |
| --- | --- | --- |
| Gửi báo cáo kết thúc từ Pi về PC | **Đã làm (2026-12-28), chưa thử trên xe thật.** Pi ghi báo cáo ngay sau khi lượt chạy kết thúc; PC tải về `mission_reports/<run_id>/`. Xem mục "Đã làm" ngay dưới bảng. Dashboard chưa hiển thị gì. | Làm phần 5. |
| Cách PC biết mission kết thúc | **Đã chốt hướng (a): PC hỏi, Pi không đẩy.** PC hỏi `GET /v1/mission/runs` mỗi 5 s khi PI LINK đang CONNECTED (dashboard làm ngầm), hoặc chạy tay `python -m autonomous_robot_pc.mission_reports`. Lý do: PC luôn là bên gọi HTTP của Pi, chưa thấy chỗ nào Pi gọi ngược lên PC. | Cần cập nhật tức thời hơn 5 s, hoặc muốn dashboard báo "vừa xong" ngay. |
| PC mất kết nối khi mission kết thúc | **Đã xử lý.** Pi giữ mọi báo cáo trên đĩa và liệt kê 50 lượt mới nhất; PC bật lại là tải phần còn thiếu. Pi chưa xóa lượt cũ, nên `~/.local/state/robot-pi/mission_runs/` lớn dần và các lượt cũ hơn 50 lượt mới nhất không còn được liệt kê. | Thư mục Pi quá lớn, hoặc PC thường tắt quá lâu giữa các lượt. |
| Bản ghi kết thúc | **Đã làm** dưới dạng `run_<id>_report.json`: `run_id`, `state`, `reason`, `stop_confirmed`, `mission_sha256`, `pose_source`, `waypoint_count`, `waypoint_index`, `waypoints`, `start_pose`, `started_at_ms`, `ended_at_ms`, `end_line`, `recorder_fault`, `plot`, `metrics`. Chưa có phân loại nguồn lỗi (4.1) và chưa có các số của 4.2 ngoài ba số của `plot_mission_run`. | Làm bảng lịch sử (phần 5). |
| **Hình vẽ đi kèm báo cáo (đã thống nhất, đã làm)** | Báo cáo gồm hình `run_<id>.svg` (đường đặt đỏ nét đứt, đường xe xanh, lưới 0,25 m) do cùng mã với `plot_mission_run --latest` vẽ, cộng ba số `cte_max_m`, `cte_mean_m`, `end_error_m` trong `metrics` của JSON. Pi vẽ ngay trong tiến trình sau khi `RunRecorder.close()` ghi dòng `# end,...`, rồi ghi JSON cuối cùng bằng đổi tên file, nên PC không bao giờ thấy lượt còn thiếu file. Lượt lỗi hoặc dừng tay vẫn có hình (phần đã đi). Lượt lỗi trước tick đầu tiên chỉ có JSON (`metrics` là `null`, `plot` là `false`). | Đã xong; mở lại khi muốn gửi kèm thông báo tức thời (xem hàng "Cách PC biết"). |
| Chỗ tính độ chính xác | **Đã chọn tính trên Pi**, từ CSV vừa ghi, vì dữ liệu chi tiết nằm ở Pi. Mới tính ba số của `plot_mission_run`; các phép đo ở 4.2 chưa có. | Thêm phép đo ở 4.2. |
| Phân loại nguyên nhân lỗi | Xem bảng phần 4.1. | Cùng mục trên. |

### Đã làm: báo cáo mỗi lượt chạy và đường về PC (2026-12-28)

Mã đã có test (Pi: `test_mission_runner.py` lớp `RunReportTest`; PC: `tests/test_mission_reports.py`, chạy qua `PiHttpServer` thật), **chưa thử trên xe và Pi thật**.

- **Pi.** Mỗi lượt sau START có `run_id` (trong `GET /v1/mission/status`, cùng `ended_at_ms`). Khi kết thúc, Pi vẽ hình và ghi `<run_id>_report.json` trong `~/.local/state/robot-pi/mission_runs/`. Ba route mới, cần token: `GET /v1/mission/runs` (danh sách), `GET /v1/mission/runs/<run_id>` (file kèm kích thước và SHA-256), `GET /v1/mission/runs/<run_id>?file=<tên>` (một file). Chỉ bốn tên file của lượt đó được phục vụ. Mã: `follower/run_report.py`, `follower/mission_runner.py`, `api/http_server.py`.
- **PC.** `mission_reports.py` tải các lượt chưa có về `mission_reports/<run_id>/` ở gốc repo (4 file: CSV, waypoint, SVG, JSON). Mỗi file được kiểm kích thước và SHA-256; thư mục chỉ xuất hiện khi đủ file. Dashboard tự làm việc này mỗi 5 s khi PI LINK CONNECTED (không có widget mới; thông báo ngắn ở thanh trạng thái); chạy tay: `python -m autonomous_robot_pc.mission_reports --host <ip> --token <token> [--watch 5]`.
- **Chưa làm / giới hạn.** Bảng lịch sử đã có (phần 5), và khi một lượt vừa về, thanh trạng thái hiện một câu tóm tắt (trạng thái, nguồn lỗi, sai số điểm cuối); chưa có cửa sổ hay âm báo.

## 4. Độ chính xác: đề xuất các phép đo (cần thảo luận)

### 4.1 Trạng thái và nguyên nhân (từ Pi)

`state` và `reason` có sẵn trong `mission_runner.py`. Đề xuất gộp thành một cột **Trạng thái** cho người đọc và một cột **Nguồn lỗi**:

| `state` / `reason` trên Pi | Trạng thái hiển thị | Nguồn lỗi |
| --- | --- | --- |
| `DONE` / `mission_complete` | Hoàn thành | — |
| `STOPPED` / `operator_stop` | Bị dừng tay | Người vận hành |
| `STOPPED` / `pose_unusable`, `camera_session_changed` | Lỗi | PC (camera, đường pose) |
| `STOPPED` / `ekf_stalled`, `runner_exception`, `pi_stopping` | Lỗi | Pi |
| `STOPPED` / `motor_link_lost`, `uart_<lệnh>_<chi tiết>` | Lỗi | STM32 hoặc đường UART |
| `STOPPED` / `mission_timeout` (180 s), `no_progress`, `moving_away_from_waypoint`, `turning_wrong_way`, `invalid_pose` | Lỗi | Bộ bám đường (xe không tới được hoặc đi sai hướng); chưa quy được cho phần cứng nào |
| `stop_confirmed` là `False` hoặc `None` | Cờ cảnh báo riêng | STM32 chưa xác nhận dừng; coi là nghiêm trọng, không giấu sau trạng thái "Hoàn thành" |

Nguồn lỗi chỉ là **gợi ý từ chuỗi `reason`**, chưa phải chẩn đoán. Ví dụ `pose_unusable` có thể do camera, Wi-Fi hoặc marker bị che. Danh sách `reason` còn tăng khi mã đổi; cần một bảng ánh xạ có chỗ báo "không rõ" cho `reason` lạ.

### 4.2 Sai số giữa mission và đường xe chạy thực tế

Cái cần so là **đường mission** (đường gấp khúc qua các waypoint, bắt đầu từ vị trí xe lúc START, như file `_waypoints.csv`) với **vệt xe thực tế**. Đề xuất các phép đo, từ dễ tới khó:

| Phép đo | Cách tính | Ghi chú |
| --- | --- | --- |
| Sai số điểm cuối | Khoảng cách từ vị trí cuối đã dừng tới waypoint cuối. | Chỉ số dễ hiểu nhất. Ngưỡng tới điểm của bộ bám đường là 0,08 m nên khoảng cách **lúc bộ bám đường báo xong** luôn nhỏ hơn 0,08 m theo định nghĩa; nên đo thêm **sau khi xe dừng hẳn** (bánh còn quán tính). |
| Sai số ngang (cross-track) | Với mỗi nhịp, khoảng cách từ pose tới đường gấp khúc gần nhất. Báo **trung bình, RMS và lớn nhất**. | Phản ánh xe lệch khỏi đường bao nhiêu. Đoạn `TURN` quay tại chỗ không tạo sai số ngang đáng kể. |
| Khoảng cách Hausdorff rời rạc (hoặc Fréchet) | Hai chiều: từ vệt tới đường **và** từ đường tới vệt. | Bắt được trường hợp xe **bỏ sót một đoạn** mà sai số ngang một chiều không thấy. Một con số duy nhất, tiện cho cột "độ chính xác". |
| Tỉ lệ độ dài | Độ dài vệt thực tế chia độ dài đường mission. | Gần 1 là tốt. Lớn nhiều nghĩa là xe đi vòng hoặc lắc. |
| Sai số tới từng waypoint | Khoảng cách gần nhất giữa vệt và từng waypoint. | Với mission có chữ L, cho thấy góc bị cắt hay không. |

**Vệt thực tế lấy từ đâu** là câu hỏi chính, chưa chốt:

- Cột `x_m`, `y_m` trong CSV là pose **đã dùng để lái** (EKF hoặc camera, tùy `pose_source`). So đường mission với chính pose mà xe tin là của nó chỉ chứng minh bộ bám đường làm đúng việc của nó, **không** chứng minh xe thật sự đi đúng chỗ. Nếu EKF lệch thì sai số vẫn nhỏ.
- Cột `camera_x_m`, `camera_y_m` là pose camera thô, **độc lập với EKF** nên là bằng chứng tốt hơn; có độ trễ (EKF đang bù khoảng 150–170 ms) và có thể mất khi camera không thấy marker. Đề xuất tính sai số bằng **pose camera** làm số chính, và EKF làm số tham chiếu phụ.
- Vẫn không có tham chiếu thứ ba độc lập với camera; giới hạn này đã ghi ở [deferred-work.md của feature path tracking](../feature-path-tracking/deferred-work.md) ("Kiểm chứng sai số pose liên tục lúc xe đang lăn"). Đo thước tại điểm dừng cuối vẫn là cách kiểm chứng duy nhất cho sai số điểm cuối.

### 4.3 So đường sau này khi có vật cản

Khi Bộ lập đường tạo đường thay thế (chưa triển khai, xem mục "Bộ lập đường: để sau" trong [deferred-work.md](../feature-path-tracking/deferred-work.md)), lấy **đường mission làm gốc** và có hai so sánh:

1. Đường thay thế so với mission: tỉ lệ giữ đường tham chiếu và mức tăng chiều dài (hai chỉ số đã ghi sẵn là "làm sau").
2. Vệt xe thực tế so với **đường thay thế** (độ bám) và so với mission (độ lệch tổng).

Bảng lịch sử nên có sẵn chỗ cho hai cột này nhưng để trống ("—") cho tới lúc đó, để không phải đổi cấu trúc bảng.

### 4.4 Thông số khác nên ghi

| Thông số | Nguồn | Vì sao |
| --- | --- | --- |
| Thời lượng, giờ bắt đầu và kết thúc | `started_at_ms`, CSV (`t_s` cuối) | Cơ bản. |
| Số waypoint đã tới / tổng | `waypoint_index`, `waypoint_count` | Mission lỗi giữa chừng thấy ngay tiến độ. |
| Số lần đổi `TURN` ↔ `DRIVE`, tổng thời gian `TURN` | cột `mode` | Xe lắc hoặc đổi chế độ liên tục là dấu hiệu chỉnh sai tham số. |
| Sai số góc lớn nhất | `heading_error_deg` | Liên quan trực tiếp tới thử khả năng rẽ. |
| Tỉ lệ nhịp EKF phải bắc cầu qua khoảng mất camera, `camera_age_ms` lớn nhất | `camera_age_ms`, `gyro_ok`, `wheel_ok` | Cho biết độ tin của vệt thực tế. |
| `pose_source` (`ekf` hay `camera`), hash mission, các tham số bộ bám đường (`turn_percent`, `drive_percent`, `min_percent`, Kp) | status, `main.env` | Để so các lượt chạy với nhau; không có thì không biết vì sao lượt này khác lượt trước. Kp nằm trong firmware STM32 (`SPEED_CONTROLLER_DEFAULT_KP`); chưa kiểm tra Pi có đọc lại được không. |
| Điện áp pin trước lượt chạy | Chưa có nguồn tự động | Checklist đang đo bằng tay; pin yếu làm xe ì. Có thể là ô nhập tay trên dashboard. |
| Đường dẫn tới CSV và hình `.svg` | `log_file` | Mở lại lượt chạy từ bảng. |

## 5. Bảng lịch sử mission trên dashboard

| Mục | Quyết định hiện tại | Mở lại khi |
| --- | --- | --- |
| Vị trí và dạng | **Đã làm (2026-12-28).** Panel MISSION HISTORY nằm cuối cột giữa, **bên dưới khung preview và khối chữ** POSE / POSE LOG. Mỗi dòng một mission, mới nhất ở trên. Nguồn dữ liệu là thư mục `mission_reports/` trên PC (không hỏi Pi trực tiếp), nên không lệch giữa các phiên. | Cần thêm cột hoặc đổi bố cục. |
| Cột | **Đã làm:** Giờ · Thời lượng · **Trạng thái** · **Nguồn lỗi** · Waypoint (tới/tổng) · Sai số cuối · CTE tb / max · Hausdorff · Góc lệch max · Quay · Pose · Đường thay thế (luôn "—" tới khi Pi có Bộ lập đường). Hausdorff và góc lệch max tính ở PC từ CSV, theo pose mà xe đã bám theo (`pose_source`), nên chưa phải sai số so với vị trí thật. Chưa có cột Mission/thay thế/thực tế riêng và chưa có so sánh theo pose camera (xem 4.2). | Có đường thay thế, hoặc chốt dùng pose camera làm số chính. |
| Tô màu trạng thái | **Đã làm:** xanh = Hoàn thành, vàng = Bị dừng tay, đỏ = Lỗi, xám = Chưa rõ; luôn kèm chữ. Dấu ⚠ ở ô trạng thái khi STM32 chưa xác nhận STOP (trừ lượt bị dừng tay mà `stop_confirmed` là `null`, vì lệnh STOP của người vận hành sở hữu việc dừng), hoặc khi báo cáo có vấn đề (Pi không ghi được log, CSV hỏng). Nguồn lỗi chỉ là gợi ý từ chuỗi `reason`, bảng ánh xạ ở `monitoring/mission_history.py` (`classify`); `reason` lạ hiện "Không rõ". | Thêm `reason` mới ở Pi (ví dụ `wheel_stalled`). |
| Chi tiết một dòng | **Đã làm:** chọn dòng thì bên phải hiện hình `.svg` do Pi vẽ (trên nền trắng) và các dòng chữ: lý do dừng, STM32 xác nhận STOP, tỉ lệ độ dài vệt / đường đặt, cảnh báo, đường dẫn thư mục. Chưa có điện áp pin và RPM tóm tắt. | Cần xem thêm tham số chạy (xem 4.4). |
| Lưu giữa các phiên | **Đã chọn:** thư mục `mission_reports/` trên PC là nguồn sự thật cho bảng; dashboard đọc lại khi mở và mỗi 5 s khi PI LINK đang CONNECTED. Một PC khác sẽ chỉ thấy các lượt nó đã tải về. | Chạy dashboard từ hai PC cùng lúc. |
| Xuất ra báo cáo | Chưa làm. Có thể xuất CSV của bảng để đưa vào báo cáo. | Cần số liệu cho báo cáo. |

## 6. Câu hỏi còn mở cần thảo luận

1. Vệt thực tế lấy từ pose camera hay pose EKF làm số chính (xem 4.2)?
2. ~~PC hỏi định kỳ hay Pi đẩy?~~ Đã chốt: PC hỏi, mỗi 5 s (phần 3).
3. ~~Tính độ chính xác trên Pi hay trên PC?~~ Đã chọn Pi (phần 3); các phép đo thêm ở 4.2 cũng nên tính ở Pi.
4. Ngưỡng nào thì gọi là "chính xác"? Đề xuất **không đặt ngưỡng đạt/không đạt** cho tới khi có dữ liệu thật từ các lượt chạy chéo, chữ L và hình vuông; trước mắt chỉ hiện số.
5. Một lượt bị dừng tay giữa chừng có tính độ chính xác không? Đề xuất có, nhưng chỉ trên phần đã đi, và ghi rõ trạng thái "bị dừng".
6. Lượt chạy bị PC mất kết nối giữa chừng: Pi vẫn chạy tiếp tới khi dừng (đúng thiết kế hiện tại), PC lấy kết quả khi kết nối lại.

## 7. Ngoài phạm vi tài liệu này

Các việc sau đã có chỗ ghi riêng và không lặp lại ở đây: tránh vật cản và Bộ lập đường ([feature-path-tracking/deferred-work.md](../feature-path-tracking/deferred-work.md)), hiển thị gz trên dashboard ([feature-imu-gyro/deferred-work.md](../feature-imu-gyro/deferred-work.md)), các ô thử xe của báo cáo 29/12 ([PATH_FOLLOWER_CHECKLIST.md](../PATH_FOLLOWER_CHECKLIST.md)).
