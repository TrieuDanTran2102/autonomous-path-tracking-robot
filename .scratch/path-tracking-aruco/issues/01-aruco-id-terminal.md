# 01: In ID ArUco trên terminal Pi

**What to build:** Lệnh chẩn đoán độc lập trên Raspberry Pi đọc camera qua `CameraFeed.latest()`, nhận dạng marker `DICT_4X4_50` và in ID lên terminal. Đây là lát cắt tối thiểu của giai đoạn 0 theo `docs/feature-path-tracking/aruco-stage0-minimum-design.md`.

**Blocked by:** None (can start immediately).
**Status:** ready-for-agent

- [ ] Một lệnh chạy trên Pi không cần token, UART hoặc STM32.
- [x] Frame có marker thì in đúng ID số nguyên; frame không có marker thì in `NO_MARKER`.
- [x] Báo lỗi camera riêng khi không mở/đọc được và giải phóng camera khi thoát.
- [x] Có kiểm tra với ảnh marker ID biết trước và ảnh trống; preview HTTP hiện có vẫn hoạt động.

## Comments

- Đã triển khai lệnh `python3 -m robot_pi.diagnostics.aruco_probe`, phép nhận dạng ID và test bằng ảnh sinh. Test Pi Workspace: 50/50 đạt trong WSL. Chưa kiểm tra với camera và marker thật trên Raspberry Pi; người vận hành cần đối chiếu ID in trên terminal.
