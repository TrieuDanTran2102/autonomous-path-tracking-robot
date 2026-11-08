# Quy định phiên bản firmware và phần mềm

## 1. Định dạng phiên bản

Dùng `MAJOR.MINOR.PATCH` theo Semantic Versioning:

- `MAJOR`: thay đổi giao thức hoặc kiến trúc khiến thành phần cũ không còn tương thích.
- `MINOR`: thêm chức năng tương thích ngược.
- `PATCH`: sửa lỗi, hiệu chỉnh tham số hoặc cải thiện không làm đổi giao diện.
- Trước nghiệm thu có thể dùng hậu tố `-dev`, `-alpha.N`, `-beta.N` hoặc `-rc.N`.

Ví dụ: `0.5.0-beta.1`, `1.0.0`, `1.0.1`.

## 2. Một phiên bản hệ thống duy nhất

Repository dùng một phiên bản tích hợp chung trong file `VERSION`. Khi phát hành, ba thành phần STM32, Raspberry Pi 4 và PC phải được kiểm thử với cùng tag Git.

Tên artifact đề xuất:

```text
stm32_firmware-0.5.0.hex
raspberry_pi_software-0.5.0.tar.gz  # tên artifact đề xuất khi đã có app Pi
pc_software-0.5.0.zip
```

Mỗi thành phần phải in phiên bản khi khởi động hoặc trong màn hình About/log:

```text
system_version=0.5.0 git_commit=<short_sha> build_date=<UTC timestamp>
```

## 3. Quy tắc tag và branch

- Tag phát hành: `vMAJOR.MINOR.PATCH`, ví dụ `v0.5.0`.
- Branch chức năng: `feature/<ten-ngan>`.
- Branch sửa lỗi: `fix/<ten-ngan>`.
- Không gắn tag khi build hoặc test tích hợp chưa đạt.
- Mỗi tag phải có ghi chú trong `CHANGELOG.md` và bộ cấu hình tương ứng được commit.

## 4. Các mốc phiên bản đề xuất

| Phiên bản | Mốc hoàn thành |
|---|---|
| `0.1.0` | Điều khiển hở bốn động cơ, chuẩn hóa chiều dương. |
| `0.2.0` | Encoder và PID tốc độ từng bánh. |
| `0.3.0` | Giao tiếp PC–Pi 4–STM32, protocol và heartbeat. |
| `0.4.0` | Camera, ArUco và pose `(x, y, heading)`. |
| `0.5.0` | Nạp waypoint và bám quỹ đạo Pure Pursuit. |
| `0.6.0` | Phát hiện vật cản và dừng an toàn. |
| `0.7.0` | Tránh cục bộ và fail-safe đầy đủ. |
| `1.0.0` | Đạt toàn bộ tiêu chí nghiệm thu của Đồ án 2. |

## 5. Thay đổi cấu hình

Mọi thay đổi tham số điều khiển ảnh hưởng kết quả chạy phải được commit cùng mã nguồn hoặc lưu trong thư mục log của lần test. Không ghi mật khẩu Wi-Fi vào repository; dùng file local bị loại bởi `.gitignore`.
