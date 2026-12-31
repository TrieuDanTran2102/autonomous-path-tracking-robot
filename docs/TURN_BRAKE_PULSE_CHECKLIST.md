# Xoay đúng góc: phanh sớm, chờ đứng yên, đo lại, nhích xung

**Mục tiêu:** xe xoay tại chỗ tới hướng của điểm kế tiếp, lệch không quá **5°**, rồi mới chạy thẳng.

**Trạng thái:** phần **phanh đã có** trên nhánh `feature/path-follower-turn-brake` (commit `1219c0a`, tách từ `feature/path-follower-learned-coast`), chưa thử trên sàn. Phần **nhích xung chưa có**. Các con số ghi "mô phỏng" lấy từ mô hình bánh xe đơn giản, phải đo lại trên xe thật.

**Cách tích:** đổi `- [ ]` thành `- [x]`. Mục có **[BẮT BUỘC]** là đủ để dùng khi báo cáo, các mục khác làm nếu còn thời gian.

Ý tưởng lấy từ [skid-motion](https://github.com/chinokoyuki/skid-motion) (giấy phép MIT, xe 4 bánh trượt). Dự án đó mới chỉ được kiểm tra bằng mô phỏng.

---

## 1. Flow

```text
        có waypoint mới, lệch hướng > 10°   (hoặc đang chạy mà lệch > 25°)
                              │
                              ▼
                    ┌───────────────────┐
        ┌──────────►│ 1. TURN           │  hai bên quay ngược nhau, 30 %
        │           └─────────┬─────────┘
        │                     │ góc còn lại <= góc trôi đã học (TURN_COAST)
        │                     ▼
        │           ┌───────────────────┐
        │   ┌──────►│ 2. SETTLE         │  gửi BRAKE một lần, chờ xe đứng yên
        │   │       └─────────┬─────────┘
        │   │                 │ tốc độ xoay <= 8°/s liên tục 0,3 s
        │   │                 ▼
        │   │       ┌───────────────────┐
        │   │       │ 3. ĐO LẠI góc lệch│
        │   │       └─────────┬─────────┘
        │   │                 │
        │   │     ┌───────────┼──────────────────┐
        │   │   <= 5°      5° đến 20°          > 20°
        │   │     │           │                  │
        │   │     ▼           ▼                  │
        │   │  5. DRIVE   ┌───────────────────┐  │
        │   │             │ 4. PULSE          │  │
        │   │             │ xoay 0,25–0,6 s   │  │
        │   │             └─────────┬─────────┘  │
        │   └───────────────────────┘            │
        └────────────────────────────────────────┘

Hết 6 xung mà chưa đạt 5°:  lệch <= 10° -> DRIVE (đi thẳng sẽ tự sửa nốt)
                            lệch >  10° -> STOP, lý do "turn_not_converging"
```

| Bước | Vì sao cần |
| --- | --- |
| **Phanh sớm** | Xe còn trôi sau khi ngừng xoay, nên phải ngừng trước khi tới góc |
| **BRAKE thay cho 0/0** | Với 0/0, PWM giảm từ 100 % về 0 mất khoảng 0,33 s, bánh vẫn bị đẩy thêm. BRAKE (`0x62`) khóa điện cả bốn bánh ngay |
| **Chờ đứng yên** | Đo lúc xe còn trôi thì góc sẽ sai |
| **Đo lại** | Lấy góc EKF mới, không đoán |
| **Nhích xung** | Sai số nhỏ mà xoay liên tục thì dễ lố lần nữa |

### Khác với skid-motion: xung phải dài hơn

Skid-motion dùng xung 20–120 ms. Xe này **không dùng được** mức đó, vì firmware chỉ cho PWM tăng 200 %/giây: sau 0,1 s mới được 20 %, chưa thắng nổi ma sát. Góc xoay của một xung theo mô phỏng:

| Ma sát sàn | 0,1 s | 0,2 s | 0,25 s | 0,3 s | 0,4 s | 0,5 s |
| --- | --- | --- | --- | --- | --- | --- |
| Thấp | 0° | 0,5° | 1,8° | 4° | 11° | 20° |
| Vừa | 0° | 0° | 0,1° | 0,6° | 3,3° | 9° |
| Cao | 0° | 0° | 0° | 0° | 0,7° | 3,2° |

Sàn khác nhau cho kết quả rất khác, nên độ dài xung **phải tự chỉnh khi chạy**:

- Xung vừa rồi xoay chưa tới 1°: xung sau dài thêm 0,05 s, tối đa 0,6 s.
- Xung vừa rồi làm xe lố qua đích: xung sau ngắn đi 0,025 s và xoay ngược lại.
- Còn lại: giữ nguyên độ dài.

---

## 2. Thông số đề xuất

Đặt trong `~/.config/robot-pi/main.env`, thêm tiền tố `PI_FOLLOWER_`. Pi từ chối khởi động nếu tên lạ, nên **chỉ thêm dòng "mới" sau khi code đã có**.

| Tên | Giá trị đầu | Có sẵn? | Ý nghĩa |
| --- | --- | --- | --- |
| `TURN_COAST_DEG` | 12 | Có | Ngừng xoay sớm bao nhiêu độ; Pi tự học thêm sau mỗi lần xoay trong một lượt |
| `TURN_COAST_MAX_DEG` | 40 | Có | Không ngừng sớm hơn góc này |
| `SETTLE_RATE_DEG_S` | 8 | Có | Dưới mức này coi như đứng yên |
| `TURN_SETTLE_S` | 0.4 | Có | Thời gian chờ tối thiểu |
| `TURN_SETTLE_MAX_S` | 1.0 | Có | Thời gian chờ tối đa |
| `TURN_BRAKE` | 1 | Có | 1 = BRAKE, 0 = gửi 0/0 như cũ |
| `TURN_ACCEPT_DEG` | 25 → 10 → 5 | Có | Lệch dưới mức này thì đi. Giữ 25 cho TN3; hạ xuống 10 khi có phanh, xuống 5 khi có nhích xung. Phải >= `TURN_EXIT_DEG` (đang là 10), nên muốn 5 thì hạ cả hai |
| `TURN_PULSE_S` | 0.25 | Mới | Độ dài xung đầu; 0 = tắt nhích xung |
| `TURN_PULSE_STEP_S` | 0.05 | Mới | Mỗi lần tăng bao nhiêu |
| `TURN_PULSE_MAX_S` | 0.6 | Mới | Xung dài nhất |
| `TURN_PULSE_MAX_COUNT` | 6 | Mới | Số xung tối đa mỗi lần xoay |

`TURN_BRAKE=0` và `TURN_PULSE_S=0` phải đưa xe về đúng cách chạy hiện tại.

---

## 3. Cách làm trong code

Chỉ sửa phía Pi. **Không cần nạp lại STM32**, vì firmware và `uart_frame.py` đã có lệnh `BRAKE`.

**Giai đoạn A: phanh [BẮT BUỘC]**

- [x] `follower/follower_config.py`: thêm `turn_brake`.
- [x] `follower/path_follower.py`: thêm trường `brake` vào `WheelCommand`; ở SETTLE trả về `brake=True`.
- [x] `follower/mission_runner.py`, hàm `_follow`:

```python
if command.brake:
    if not braked:                       # chỉ gửi một lần
        self._confirmed("BRAKE", self._uart.request_bench_command, Command.BRAKE)
        braked, speed_enabled = True, False
else:
    ...                                  # SPEED rồi ENABLE như hiện tại
    braked = False
```

> **Chỗ dễ sai:** BRAKE làm STM32 **tắt điều tốc**. Muốn chạy lại phải gửi `SPEED` khác 0 rồi `ENABLE`. Quên đặt `speed_enabled = False` thì xe đứng im sau lần phanh đầu.

**Giai đoạn B: nhích xung**

- [ ] `follower_config.py`: thêm bốn thông số `turn_pulse_*` (mức chấp nhận dùng `turn_accept_deg` có sẵn).
- [ ] `path_follower.py`: thêm chế độ `PULSE`, đếm số xung, tự chỉnh độ dài, thêm lỗi `turn_not_converging`.
- [ ] `mission_runner.py`: chạy xung theo thứ tự `SPEED` → `ENABLE` → chờ đủ thời gian → `BRAKE`. Phải chờ trong runner, vì nhịp 0,1 s của vòng điều khiển quá thô. Chia thời gian chờ thành đoạn ngắn để STOP cắt được ngay.
- [ ] Cập nhật `RaspberryPi/Workspace/docs/PATH_FOLLOWER.md` và `config/main.env.example`.

Làm xong và thử giai đoạn A trên xe rồi mới sang B.

---

## 4. Test phần mềm (trên PC, không cần xe)

Chạy từ thư mục gốc, trong Git Bash:

```bash
PYTHONPATH="RaspberryPi/Workspace;." stm32_cube_test/.venv/Scripts/python.exe -m unittest discover -s RaspberryPi/Workspace/test
```

**Giai đoạn A [BẮT BUỘC]** (`FakeStm32` trong `test_mission_runner.py` phải học thêm lệnh BRAKE)

- [x] A1. Hết TURN thì BRAKE được gửi **đúng một lần** cho mỗi lần dừng.
- [x] A2. Sau BRAKE, lần chạy kế tiếp gửi `SPEED` rồi `ENABLE` đúng thứ tự.
- [x] A3. Đang SETTLE thì không có lệnh chạy bánh nào được gửi.
- [x] A4. Bấm STOP lúc đang phanh: không còn lệnh nào của runner sau STOP.
- [x] A5. STM32 không trả lời BRAKE: mission dừng, lý do bắt đầu bằng `uart_brake_`.
- [x] A6. `TURN_BRAKE=0`: chuỗi lệnh giống hệt trước khi sửa.
- [x] A7. Toàn bộ test cũ vẫn đạt.

**Giai đoạn B**

- [ ] B1. Lệch 4°: đi luôn, không nhích.
- [ ] B2. Lệch +12° nhích sang trái, lệch −12° nhích sang phải.
- [ ] B3. Xung không làm xe nhúc nhích: xung sau dài thêm 0,05 s, không vượt 0,6 s.
- [ ] B4. Xung làm xe lố: xung sau đổi chiều và ngắn hơn.
- [ ] B5. Hết 6 xung, lệch 8°: đi tiếp. Lệch 15°: dừng với `turn_not_converging`.
- [ ] B6. Bấm STOP giữa một xung: xe dừng ngay, không chờ hết xung.
- [ ] B7. Mất heartbeat hoặc mất pose lúc đang nhích: mission dừng đúng lý do.
- [ ] B8. Góc qua mốc ±180° (ví dụ từ 170° sang −170°): xoay 20°, không xoay 340°.

---

## 5. Thực nghiệm trên xe

### Chuẩn bị [BẮT BUỘC]

- [ ] Pin mỗi cục ≥ 3,7 V, lệch nhau ≤ 0,1 V. Ghi số đo. Pin yếu làm sai mọi kết quả xoay.
- [ ] Encoder đúng bên: quay tay bánh sau trái chỉ RL đổi, bánh sau phải chỉ RR đổi.
- [ ] Để xe đứng yên 3 giây sau khi cấp nguồn. `gz` báo `state=2`. **Kiểm tra lại trước mỗi lần START**: ngày 28/12 gyro đã mất hai lần, và khi mất gyro xe trôi thêm khoảng 48° thay vì 25°.
- [ ] Không để dây nguồn kéo xe khi xoay.
- [ ] Dán hai vạch vuông góc trên sàn để kiểm tra góc bằng mắt.
- [ ] Dùng cùng một mặt sàn cho mọi bài. Tấm bạt và nền gạch phải chỉnh riêng.
- [ ] Có người đứng cạnh công tắc nguồn motor.

### TN1. So ba kiểu dừng, xe kê trên giá (làm được ngay, chưa cần code)

Tắt `main.py`. Mở `com_gui.py` qua cáp USB. Dòng **Stop time** dưới hàng Maneuvers tự đo hai bánh sau bằng encoder.

- [x] Bấm **Rotate left**, chờ 2 giây, bấm **Stop**, chờ bánh đứng yên 1 giây. Làm 3 lần.
- [x] Làm lại 3 lần với **Ramp stop**.
- [x] Làm lại 3 lần với **Brake**. Xong thì bấm **Stop** để nhả phanh.
- [ ] Chép dòng **Stop time** vào bảng. Nhìn bằng mắt hai bánh trước, vì chúng không có encoder.
- [ ] **Đạt khi** `brake` có góc lăn thêm nhỏ nhất và **cả bốn bánh** đều dừng. Bánh nào vẫn trôi thì kiểm tra dây của bánh đó trước khi viết code.

| Kiểu dừng | Dừng sau (s) | Lăn thêm (°) |
| --- | --- | --- |
| `stop` | 0,24–0,34 | 98 |
| `ramp stop` | 0,33–0,43 | 153 |
| `brake` | 0,06–0,16 | 42 |

Đo ngày 28/12/2026, trên giá, mỗi kiểu 3 lần, trung bình hai bánh sau.

### TN2. Tìm xung ngắn nhất làm xe nhúc nhích (làm được ngay, chưa cần code)

Xe trên sàn, trong tầm camera, `main.py` đang chạy. Đọc góc bằng `watch_ekf` trước và sau mỗi lần, khi xe đã đứng yên.

```bash
python3 RaspberryPi/Workspace/drive.py rotate-left --duration 0.25
```

Lệnh này kết thúc bằng STOP (thả trôi) và dùng PWM đã lưu cho `rotate-left`, nên góc có thể khác một chút so với xung có phanh.

| Thời gian (s) | Trái 1 | Trái 2 | Trái 3 | Phải 1 | Phải 2 | Phải 3 |
| --- | --- | --- | --- | --- | --- | --- |
| 0.20 | | | | | | |
| 0.25 | | | | | | |
| 0.30 | | | | | | |
| 0.40 | | | | | | |
| 0.50 | | | | | | |

- [ ] Điền bảng.
- [ ] Đặt `TURN_PULSE_S` bằng thời gian ngắn nhất làm xe xoay **1–5°** ở cả hai chiều.
- [ ] 0,5 s vẫn không nhúc nhích: kiểm tra pin và sàn trước. Trái phải chênh hơn 2 lần: ghi lại, có thể phải tách riêng độ dài xung hai chiều.

### TN3. Mốc so sánh, bản hiện tại [BẮT BUỘC]

Bản hiện tại là `094a7f2`: xoay xong lệch dưới 25° thì chạy luôn và vừa đi vừa sửa hướng. Bản trước đó (`9fb7a4a`) đã có một số đo thật ngày 28/12, lượt `164223`: xoay qua lại 23 lần trong 27 giây, không lần nào chạy được.

Mission cần ít nhất 2 waypoint:

- **Điểm 0:** ngay tâm marker của xe (trong vòng 8 cm). Xe bỏ qua điểm này ngay khi START.
- **Điểm 1:** cách xe khoảng 0,5 m, lệch 90° so với đầu xe.

Sau mỗi lần chạy, đặt xe về đúng vị trí và hướng cũ, rồi bấm START lại (không cần gửi lại mission). Giữ PI LINK xanh để báo cáo tự về `mission_reports/`.

- [x] Đã có số từ các lượt chạy ngày 28/12 (16:25–17:19, có gyro, chưa phanh), không cần chạy lại.

| 64 lần xoay | Trung bình |
| --- | --- |
| Xoay thêm sau lệnh dừng | 25° |
| Còn lệch khi đã đứng yên | 20° |

### TN4. Có phanh, chưa nhích xung [BẮT BUỘC]

Thêm `PI_FOLLOWER_TURN_COAST_DEG=12` vào `main.env` (phanh đã bật sẵn). Giữ `TURN_ACCEPT_DEG=25` ở 3 lượt đầu; ổn rồi mới hạ xuống 10. Không thử trên giá được: xe kê lên thì góc không đổi, Pi không bao giờ tới bước phanh.

- [x] Lượt đầu tiên, tay đặt sẵn ở STOP: xe xoay, phanh, rồi **chạy tiếp được** sau khi phanh.
- [ ] Trái 90° × 3 và phải 90° × 3, đặt waypoint như TN3.
- [ ] Trái 45° × 3 và phải 45° × 3.
- [ ] **Đạt khi** không lần nào lố quá 10°, xe không xoay qua xoay lại, và tốt hơn TN3 rõ rệt.

Chưa đạt thì đổi **một** thông số rồi làm lại:

| Thấy | Chỉnh `TURN_COAST_DEG` |
| --- | --- |
| Lố qua đích | 12 → 18 → 25 |
| Dừng khi còn thiếu nhiều | 12 → 8 |

### TN5. Có phanh và nhích xung

Đặt `TURN_PULSE_S` theo TN2.

- [ ] 45°, 90°, 135°, mỗi góc trái × 3 và phải × 3 (18 lần).
- [ ] 180°, 3 lần.
- [ ] **Đạt khi** ít nhất 16/18 lần lệch ≤ 5°, không lần nào quá 10°, trung bình không quá 3 xung mỗi lần xoay.

| Thấy | Chỉnh |
| --- | --- |
| Nhiều xung mà xe không nhúc nhích | `TURN_PULSE_S` tăng 0,05 |
| Một xung đã lố qua đích | `TURN_PULSE_S` giảm 0,05 |
| Xe nhích qua nhích lại quanh đích | `TURN_ACCEPT_DEG` lên 6–7 |
| Đo góc khi xe chưa dừng hẳn | `TURN_SETTLE_S` lên 0,6 |

### TN6. Chạy đường thật [BẮT BUỘC]

- [ ] Một điểm chéo 45° (điểm 0 ở tâm xe, điểm 1 ở chỗ chéo), 3 lần.
- [x] Chữ L 0,5 m × 0,5 m, 3 lần liên tiếp đều `DONE` (28/12: `185727`, `185818`, `185848`).
- [x] Hình vuông 0,5 m, 1 lần (28/12: `185943`, `DONE`, 14,2 s).

Kết quả 28/12, `main.env`: `MIN` 20, `DRIVE` 22, `TURN` 30, `MAX` 35, `TURN_COAST_DEG` 16, `STEER_GAIN` 25, `STEER_MAX` 8, `GOAL_TOLERANCE_M` 0,10. Trong `camera.yaml`: `exposure` -7, `forward_m` -0,05, `left_m` -0,03 (tâm xoay của xe cách tâm marker 5 cm về sau và 3 cm về bên phải, tính từ 19 lần xoay).

| Lượt | Đường | Kết quả | Thời gian | Tâm xe dịch khi xoay | Còn lệch khi chạy tiếp |
| --- | --- | --- | --- | --- | --- |
| `185348` | Chữ L, chưa khai báo tâm xe | `DONE` | 6,1 s | 7,8 cm | 12,7° |
| `185727` | Chữ L | `DONE` | 5,6 s | 1,5 cm | 3,3° |
| `185818` | Chữ L | `DONE` | 6,3 s | 0,8 cm | 1,2° |
| `185848` | Chữ L | `DONE` | 5,7 s | 2,8 cm | 1,9° |
| `185943` | Hình vuông, 3 góc | `DONE` | 14,2 s | 2,7 / 10,6 / 2,3 cm | 8,8° / 4,0° / 0,3° |

### TN7. An toàn [BẮT BUỘC]

- [ ] Bấm STOP lúc đang TURN, lúc đang phanh, lúc đang nhích: xe dừng và không tự chạy lại.
- [ ] Che marker lúc đang xoay: xe dừng, lý do `pose_unusable`.
- [ ] Rút UART lúc đang xoay trên giá: bánh dừng trong khoảng 1 giây.

---

## 6. Ghi kết quả

Lấy số trong file CSV của mỗi lượt ở `mission_reports/<run_id>/`:

- **Lố lớn nhất:** `heading_error_deg` lớn nhất sau khi đổi dấu, trong các dòng `TURN`, `SETTLE`, `PULSE`.
- **Sai số góc:** `heading_error_deg` ở dòng `DRIVE` đầu tiên sau khi xoay.
- **Thời gian xoay:** `t_s` từ dòng `TURN` đầu tiên tới dòng `DRIVE` đầu tiên.

Góc này do EKF tính. Mỗi bài so ít nhất một lần với vạch trên sàn để chắc EKF không sai.

| Lần | Bài | Góc | Chiều | Pin (V/cục) | `COAST_DEG` | `PULSE_S` | Lố lớn nhất | Sai số góc | Số xung | Thời gian | `run_id` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | TN3 | 90° | Trái | | 0.25 | — | | | — | | |
| 2 | TN3 | 90° | Phải | | 0.25 | — | | | — | | |
| 3 | TN4 | 90° | Trái (lượt 1) | | 12 | 0 | 6,2° | 4,1° | — | 1,7 s | `run_20261228_183204_4e45e50d` |
| 3 | TN4 | 49° | Trái | | 12 | 0 | 6,8° | 6,2° | — | 1,3 s | `run_20261228_183529_230e5b23` |
| 3 | TN4 | 92° | Trái | | 12 | 0 | 7,8° | 4,9° | — | 1,6 s | `run_20261228_183627_d1e73679` |
| 3 | TN4 | 174° | Trái | | 12 | 0 | 12,2° | 12,2° | — | 2,4 s | `run_20261228_183645_0c29d68b` |
| 4 | TN4 | 116° | Phải | | 12 | 0 | 6,9° | 4,2° | — | 2,3 s | `run_20261228_183500_8de56bb1` |
| 4 | TN4 | 107° | Phải | | 12 | 0 | 7,7° | 6,8° | — | 2,0 s | `run_20261228_183612_8e00922a` |
| 4 | TN4 | 12° | Phải | | 12 | 0 | 0,6° | 0,1° | — | 1,1 s | `run_20261228_183721_89aca17d` |
| 4 | TN4 | 101° | Phải | | 12 | 0 | 6,5° | 6,5° | — | 1,6 s | `run_20261228_183721_89aca17d` (điểm 2) |
| 3 | TN4 | 81° | Trái (`MIN` 20, `DRIVE` 22, `STEER_GAIN` 25) | | 12 | 0 | 16,6° | 15,9° | — | 1,5 s | `run_20261228_185043_f5846d10` |
| 5 | TN5 | 90° | Trái | | 12 | | | | | | |
| 6 | TN5 | 90° | Phải | | 12 | | | | | | |

**Bảng tóm tắt cho báo cáo** (trung bình các lần thử trên xe thật)

| Phiên bản | Lố lớn nhất | Sai số góc trung bình | Sai số góc lớn nhất | Thời gian xoay |
| --- | --- | --- | --- | --- |
| Hiện tại (TN3) | | | | |
| Có phanh (TN4, 8 lần xoay 12–174°) | 12° | 5,6° | 12° | 1,1–2,4 s |
| Phanh và nhích xung (TN5) | | | | |

---

## 7. Khi có sự cố

- [ ] Phanh gây lỗi: đặt `PI_FOLLOWER_TURN_BRAKE=0`, khởi động lại `main.py`.
- [ ] Nhích xung không ổn định: đặt `PI_FOLLOWER_TURN_PULSE_S=0`, giữ lại phanh.
- [ ] Chạy ổn cả TN6 thì **ngừng chỉnh**, quay video và lưu lại `main.env`.
