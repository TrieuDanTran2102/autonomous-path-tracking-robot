# Tiêu chí nghiệm thu đo được

Các ngưỡng dưới đây là baseline đề xuất; nhóm và GVHD nên chốt lại sau khi đo sân/xe thực tế.

| ID | Tiêu chí | Mức đạt đề xuất | Bằng chứng |
|---|---|---:|---|
| AC-01 | Hoàn thành đường thử có ít nhất 3 vật cản | ≥ 9/10 lần không va chạm | Video + log từng lần |
| AC-02 | Sai số vị trí cuối | ≤ 0.15 m | Pose mục tiêu và pose cuối |
| AC-03 | Sai số bám đường RMS | ≤ 0.15 m | Telemetry và script phân tích |
| AC-04 | Thời gian dừng khi mất heartbeat | ≤ 1.0 s | Log fault + PWM |
| AC-05 | Dừng trước vật cản khi không có đường an toàn | Không vượt vùng stop 0.30 m | Video + ToF log |
| AC-06 | Pose camera | ≥ 20 Hz, mất marker được phát hiện | Timestamp/quality log |
| AC-07 | Tính lặp lại | Báo cáo đủ 10 lần chạy | Bảng tổng hợp |
| AC-08 | Fail-safe | 100% ca lỗi định nghĩa đưa PWM về 0 | Test record |

Ngoài pass/fail, báo cáo phải có thời gian hoàn thành, quãng đường, mean/max/RMSE sai số và nguyên nhân mọi lần thất bại.
