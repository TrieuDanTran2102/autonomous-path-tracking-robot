# Test data

- `raw/`: video/ảnh/log nguyên bản, không chỉnh sửa.
- `processed/`: dữ liệu sau hiệu chuẩn, lọc hoặc gắn nhãn.
- `runs/`: mỗi lần chạy thực tế một thư mục theo quy tắc trong test plan.
- `fixtures/`: file nhỏ, ổn định dùng cho unit/integration test.

Ba thư mục đầu được `.gitignore` để tránh đưa dữ liệu lớn lên Git. Chỉ commit dataset nhỏ khi có mục đích kiểm thử rõ ràng.
