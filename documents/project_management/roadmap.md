# Roadmap đề xuất

| Mốc | Nội dung | Điều kiện qua mốc |
|---|---|---|
| M0 | Phạm vi, BOM, tiêu chí, repository | GVHD chấp thuận kịch bản và tiêu chí đo |
| M1 | Motor open-loop | 4 bánh đúng chiều, stop/E-stop hoạt động |
| M2 | Encoder + PID | Tốc độ từng bánh đạt sai số mục tiêu |
| M3 | PC–Pi 4–STM32: UART + Wi-Fi + heartbeat | Chốt protocol; mất Pi/Wi-Fi khiến STM32 dừng an toàn |
| M4 | Camera USB trên Pi + ArUco | Port pipeline; pose đạt Hz, tỷ lệ hợp lệ và sai số mục tiêu trên Pi |
| M5 | Waypoint + Pure Pursuit | Xe chạy trọn đường không vật cản |
| M6 | ToF + dừng/né | Không va chạm trong kịch bản vật cản |
| M7 | Fail-safe + nghiệm thu | Đạt test plan và đủ bằng chứng định lượng |

Không chuyển sang mốc sau nếu tiêu chí an toàn của mốc trước chưa đạt.

Model nhận dạng trong PDF Pi là nhánh tùy chọn, chỉ thêm vào sau khi có dataset/weights và tiêu chí đánh giá. `pc_software` và vòng motor P hiện có không tự làm M3-M5 đạt nghiệm thu.
