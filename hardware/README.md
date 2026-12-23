# Hardware

Phạm vi phần cứng của dự án là chọn thiết bị, bố trí module, đi dây, phân phối nguồn và kiểm thử; không thiết kế khung, bánh hoặc động cơ.

Trình tự:

1. Chốt điện áp/dòng stall của động cơ và chọn driver đủ dòng.
2. Hoàn tất BOM và power budget.
3. Chốt pin mapping STM32–driver–encoder–ToF–Raspberry Pi 4 và USB camera vào Pi.
4. Vẽ sơ đồ dây nguồn/tín hiệu và xác định mass chung.
5. Bố trí module, camera marker, cảm biến và nút dừng khẩn cấp.
6. Kiểm tra ngắn mạch, cực tính và điện áp từng rail trước khi gắn tải.

Mọi thay đổi dây phải được cập nhật trong `wiring/pin_mapping.csv` trước khi cấp nguồn lại.

Phương án Pi 4 thay ESP32 là kiến trúc đích; bảng BOM/nguồn/dây hiện vẫn có nhiều giá trị chưa đo. Kiểm thử mức UART 3,3 V, mass chung và nguồn Pi/camera trước khi nối với STM32. Sơ đồ nối GPIO14/15 và PB11/PB10 ở `documents/architecture/raspberry_pi_migration.md`.

## Schematic module STM32F407 (bản nháp)

`robot-stm32-modules.kicad_sch` là sơ đồ KiCad bố cục theo khối, gồm hai header 2×24 của bo STM32F407VET6 (chép từ ảnh header trong `schematic.docx`), hai bộ nguồn LM2596, Pi 4, DRV8833 cho motor sau, TB6612FNG cho motor trước, hai encoder sau, hai ToF và UART CH340. `RobotModule.kicad_sym` chứa ký hiệu module tùy chỉnh; mục `RobotModule` trong `sym-lib-table` dùng để sửa các ký hiệu này.

Các số chân trên module ngoài hai header STM32 mới là vị trí logic, chưa phải chân socket/footprint thực tế. Cần kiểm tra bằng ảnh hoặc datasheet đúng module trước khi thiết kế PCB. Nguồn Pi từ hai cell cần ổn áp 5 V phù hợp; điện áp encoder/ToF, chân SHUT và mạch dừng động cơ còn cần xác nhận. Sơ đồ chưa phải bản được duyệt để cấp nguồn hoặc gửi sản xuất.

`robot-stm32-modules-v3.kicad_sch` là bản cập nhật dùng đúng hai hàng socket 1×8 cho từng module DRV8833 và TB6612FNG theo ảnh người dùng cung cấp ngày 2026-12-14. Bốn socket đã gán footprint `Connector_PinSocket_2.54mm:PinSocket_1x08_P2.54mm_Vertical`; hai header STM32 J6/J7 giữ footprint 2×24 đã được gán trong KiCad. Bản này sửa thứ tự chân ToF thành VIN, GND, SDA, SCL, INT, SHUT. Cần đo khoảng cách hai hàng và xác nhận hướng cắm module trước khi đặt PCB. File `RobotModuleV3.kicad_sym` chứa các ký hiệu của bản này.

`robot-stm32-modules-v4.kicad_sch` tiếp tục gán footprint socket cái 2,54 mm cho J12/J13 (1×6, motor sau/encoder), J14/J16 (1×3, UART Pi/CH340), J15 (1×2, nguồn Pi), J17/J18 (1×6, ToF). Các đầu nối motor và nguồn Pi cần kiểm tra dòng chịu tải, kiểu dây/đầu cắm và vị trí chân số 1 thực tế trước khi chế tạo PCB. Bản v3 đang mở trong KiCad được giữ nguyên.

`robot-stm32-modules-v5.kicad_sch` gán thêm socket cái 1×2, bước chân 2,54 mm cho J10/J11 của hai motor trước; các footprint từ v4 được giữ nguyên. J1–J5 vẫn chưa có footprint vì đầu nối pin và loại module nguồn Pi chưa được chốt.

Mở `robot-stm32-modules-v5.kicad_pro` từ KiCad Project Manager rồi mở schematic trong project để dùng lệnh **Update PCB from Schematic**. Mở trực tiếp file `.kicad_sch` ở chế độ standalone sẽ làm lệnh này bị mờ. Sau khi thêm project file, `kicad-cli sch erc` báo 0 lỗi và 0 cảnh báo; kiểm tra này không xác nhận pinout và footprint thực tế của module.
