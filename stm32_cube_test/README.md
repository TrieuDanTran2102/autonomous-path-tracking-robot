# STM32 Cube Test

## Nạp firmware qua UART — STM32 F4VE V2.0

Phần này dùng USB-to-UART TTL **mức logic 3.3 V** (CH340, CP2102 hoặc FTDI) để nạp
firmware cho STM32F407VET6 qua bootloader có sẵn trong chip. Không cần ST-Link.

### 1. Đấu dây

Dùng header serial `J6` trên board F4VE V2.0. Nối chéo TX/RX và bắt buộc nối chung GND:

| USB-to-UART | Board F4VE V2.0 (J6) | Chân STM32 |
| --- | --- | --- |
| `GND` | `GND` | GND |
| `TXD` | `RX` | PA10 / USART1_RX |
| `RXD` | `TX` | PA9 / USART1_TX |
| `VCC` | **Không nối** | - |

`VCC` trên J6 là 5 V. Không nối chân này khi board đang được cấp nguồn qua USB hoặc
nguồn ngoài. Không dùng USB-to-UART chuẩn RS-232 hoặc loại xuất mức logic 5 V.

### 2. Đưa STM32 vào chế độ nạp UART

1. Tắt nguồn board.
2. Nối tạm chân `BT0` (BOOT0) với một chân `3V3` trên board.
3. Giữ `BT1` ở trạng thái mặc định/mức 0; không nối `BT1` lên 3V3.
4. Cấp nguồn lại rồi nhấn nút `RST` một lần. STM32 lúc này chạy bootloader UART,
   chưa chạy firmware xe.

### 3. Nạp từ Terminal trong VS Code

Mở PowerShell tại thư mục gốc repository. Nếu đây là Terminal mới, thêm công cụ STM32
CubeProgrammer vào PATH cho Terminal hiện tại:

```powershell
$env:Path += ";C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin"
```

Kiểm tra STM32 đã vào bootloader (thay `COM13` bằng cổng của USB-to-UART):

```powershell
STM32_Programmer_CLI -c port=COM13 br=115200 P=EVEN
```

Khi kết nối thành công, ghi và kiểm tra file firmware:

```powershell
STM32_Programmer_CLI -c port=COM13 br=115200 P=EVEN -w stm32_cube_test\build\stm32_cube_test.bin 0x08000000 -v
```

Nếu báo `Timeout error occured while waiting for acknowledgement`, kiểm tra theo thứ tự:
`BT0` đã nối 3V3 trước khi reset, `TXD`/`RXD` đã nối chéo, GND chung, đúng COM, và
USB-to-UART dùng mức 3.3 V.

### 4. Sau khi nạp thành công

1. Tháo dây `BT0` — `3V3`.
2. Nhấn `RST` hoặc tắt/bật nguồn board.
3. STM32 sẽ boot từ Flash tại `0x08000000` và chạy firmware vừa nạp.

Firmware hiện tại để chế độ thử bánh xe trong comment, do đó xe sẽ không tự chạy ngay
sau lần nạp mặc định. Xem `App/Src/app_main.c` khi muốn bật thử lần lượt một, hai hoặc
bốn bánh.

## 1. Tổng quan

Đây là project firmware được tạo bằng STM32CubeMX cho vi điều khiển
**STM32F407VET6**.

- CPU: ARM Cortex-M4
- HAL: STM32F4 HAL Driver
- Toolchain: GCC ARM Embedded
- Build system: Makefile
- Clock hiện tại: HSI 16 MHz
- RTOS: chưa sử dụng
- Application layer: thư mục `app/`
- Hardware/CubeMX layer: thư mục `Core/`
- Thư viện nền tảng: thư mục `Drivers/`

File cấu hình CubeMX chính là `stm32_cube_test.ioc`.

> Lưu ý: project hiện tại mới là skeleton. Các module trong `app/` đã
> định nghĩa interface và flow dự kiến, nhưng nhiều hàm vẫn chứa `TODO`
> và chưa kết nối đầy đủ với peripheral STM32.

## 2. Cấu trúc thư mục

```text
stm32_cube_test/
│
├── app/
│   ├── Inc/
│   │   ├── app_main.h
│   │   ├── robot_types.h
│   │   ├── motor_control.h
│   │   ├── encoder.h
│   │   ├── pid_controller.h
│   │   ├── pure_pursuit.h
│   │   ├── tof_manager.h
│   │   ├── uart_protocol.h
│   │   └── safety_manager.h
│   │
│   └── Src/
│       ├── app_main.c
│       ├── motor_control.c
│       ├── encoder.c
│       ├── pid_controller.c
│       ├── pure_pursuit.c
│       ├── tof_manager.c
│       ├── uart_protocol.c
│       └── safety_manager.c
│
├── Core/
│   ├── Inc/
│   │   ├── main.h
│   │   ├── stm32f4xx_hal_conf.h
│   │   ├── stm32f4xx_it.h
│   │   └── README.md
│   │
│   └── Src/
│       ├── main.c
│       ├── stm32f4xx_it.c
│       ├── stm32f4xx_hal_msp.c
│       ├── system_stm32f4xx.c
│       ├── syscalls.c
│       ├── sysmem.c
│       └── README.md
│
├── Drivers/
│   ├── CMSIS/
│   │   ├── Core/
│   │   └── Device/ST/STM32F4xx/
│   │
│   ├── STM32F4xx_HAL_Driver/
│   │   ├── Inc/
│   │   └── Src/
│   │
│   └── README.md
│
├── Test/
│   └── README.md
│
├── build/
│   ├── *.o
│   ├── *.d
│   ├── *.lst
│   ├── stm32_cube_test.elf
│   ├── stm32_cube_test.hex
│   ├── stm32_cube_test.bin
│   └── stm32_cube_test.map
│
├── stm32_cube_test.ioc
├── Makefile
├── STM32F407xx_FLASH.ld
├── .mxproject
└── README.md
```

## 3. Vai trò của từng thư mục

### 3.1. `app/` - Application layer

Thư mục `app/` chứa logic cấp cao của robot, không phụ thuộc trực tiếp
vào code sinh bởi CubeMX.

#### `app/Inc/`

Chứa các header định nghĩa API và kiểu dữ liệu của application:

| File | Vai trò |
| --- | --- |
| `app_main.h` | API điều phối chính: `app_init()` và `app_step()` |
| `robot_types.h` | Kiểu dữ liệu pose, velocity và waypoint |
| `motor_control.h` | API điều khiển motor và PWM |
| `encoder.h` | API đọc encoder và tính tốc độ bánh xe |
| `pid_controller.h` | Cấu hình và API bộ điều khiển PID |
| `pure_pursuit.h` | API thuật toán path tracking Pure Pursuit |
| `tof_manager.h` | API quản lý cảm biến ToF và phát hiện vật cản |
| `uart_protocol.h` | API giao tiếp, parse và gửi frame UART |
| `safety_manager.h` | API quản lý trạng thái an toàn của robot |

#### `app/Src/`

Chứa phần triển khai của các module application:

| File | Vai trò |
| --- | --- |
| `app_main.c` | Điều phối khởi tạo và một chu kỳ xử lý của robot |
| `motor_control.c` | Chuyển lệnh normalized thành direction và PWM |
| `encoder.c` | Đọc counter, tính delta và tốc độ bánh xe |
| `pid_controller.c` | Tính toán P, I, D và giới hạn output |
| `pure_pursuit.c` | Chọn lookahead point và tính lệnh vận tốc |
| `tof_manager.c` | Khởi tạo, đọc và lọc dữ liệu ToF |
| `uart_protocol.c` | Xử lý buffer, frame, CRC và command UART |
| `safety_manager.c` | Kiểm tra vật cản, timeout và emergency stop |

### 3.2. `Core/` - CubeMX-generated layer

Thư mục `Core/` chứa code khởi tạo hệ thống do STM32CubeMX sinh:

- `Core/Src/main.c`: entry point của firmware.
- `Core/Src/stm32f4xx_it.c`: interrupt service routines.
- `Core/Src/stm32f4xx_hal_msp.c`: khởi tạo cấp thấp cho clock, GPIO,
  DMA và NVIC của peripheral.
- `Core/Src/system_stm32f4xx.c`: cấu hình system core và system clock.
- `Core/Src/syscalls.c`: system call tối thiểu cho Newlib/Picolibc.
- `Core/Src/sysmem.c`: quản lý heap thông qua `_sbrk()`.
- `Core/Inc/main.h`: header dùng chung của `main.c`.
- `Core/Inc/stm32f4xx_hal_conf.h`: bật/tắt các module HAL.

Hiện tại `main.c` gọi `HAL_Init()` và `SystemClock_Config()`, sau đó
đi vào `while (1)` rỗng. `app_init()` và `app_step()` chưa được gọi.

### 3.3. `Drivers/` - Hardware abstraction

Thư mục `Drivers/` chứa thư viện nền tảng của ST:

- `CMSIS/`: định nghĩa Cortex-M4, thanh ghi STM32F4, device header và
  startup/vector table.
- `STM32F4xx_HAL_Driver/`: các API HAL cho GPIO, RCC, Flash, PWR, DMA,
  EXTI, Cortex và các peripheral khác.

Application nên gọi HAL thông qua API phù hợp thay vì thao tác trực tiếp
với thanh ghi, trừ khi có yêu cầu đặc biệt về hiệu năng hoặc phần cứng.

### 3.4. `Test/`

Tài liệu định hướng cho các nhóm kiểm thử:

- `motor_direction`: kiểm tra chiều quay và PWM từng bánh.
- `encoder_calibration`: kiểm tra PPR, chiều encoder và sai số tốc độ.
- `pid_step_response`: đo overshoot và settling time.
- `uart_protocol`: kiểm tra frame, CRC, timeout và sequence.
- `tof_safety`: kiểm tra ngưỡng cảnh báo/dừng và mất sensor.
- `path_tracking_hil`: kiểm thử Pure Pursuit theo mô hình hardware-in-
  the-loop.

### 3.5. `build/`

Ba firmware đầu ra nằm ngay ở thư mục `build/`:

| File | Ý nghĩa |
| --- | --- |
| `stm32_cube_test.elf` | Firmware kèm symbol debug |
| `stm32_cube_test.hex` | Firmware dạng Intel HEX |
| `stm32_cube_test.bin` | Firmware binary để flash |

Các file trung gian được tách riêng:

```text
build/
├── stm32_cube_test.elf
├── stm32_cube_test.hex
├── stm32_cube_test.bin
├── objects/       # *.o
├── dependencies/  # *.d
├── listings/      # *.lst
└── maps/          # *.map
```

Thư mục `build/legacy/` giữ các file trung gian từ cách build cũ, nếu có. CubeMX có thể tạo lại `Makefile` mặc định khi Generate Code; lúc đó cần khôi phục phần tách thư mục và các dòng `App/Src` trong Makefile.

### 3.6. Các file ở thư mục gốc

- `stm32_cube_test.ioc`: cấu hình MCU, pin, clock và project của CubeMX.
- `Makefile`: danh sách source, include path, compiler flags và các bước
  tạo file `.elf`, `.hex`, `.bin`.
- `STM32F407xx_FLASH.ld`: linker script mô tả layout Flash, RAM, heap và
  stack.
- `.mxproject`: metadata của STM32CubeMX/CubeIDE.
- `README.md`: tài liệu tổng quan project.

## 4. Flow runtime của firmware

```text
┌─────────────────────────────┐
│ MCU power-on / reset        │
└──────────────┬──────────────┘
               ▼
┌─────────────────────────────┐
│ startup_stm32f407xx.s       │
│ - Set stack pointer          │
│ - Set vector table          │
│ - Reset_Handler              │
│ - Init .data và .bss         │
└──────────────┬──────────────┘
               ▼
┌─────────────────────────────┐
│ main()                      │
│ Core/Src/main.c             │
└──────────────┬──────────────┘
               ▼
┌─────────────────────────────┐
│ HAL_Init()                  │
│ - Init HAL                  │
│ - Init Flash interface      │
│ - Init SysTick               │
└──────────────┬──────────────┘
               ▼
┌─────────────────────────────┐
│ SystemClock_Config()        │
│ - Bật HSI                   │
│ - SYSCLK = 16 MHz           │
│ - Không sử dụng PLL         │
└──────────────┬──────────────┘
               ▼
┌─────────────────────────────┐
│ Peripheral initialization   │
│ Hiện chưa có peripheral     │
│ ứng dụng được cấu hình      │
└──────────────┬──────────────┘
               ▼
┌─────────────────────────────┐
│ app_init()                  │
│ Khởi tạo các module robot   │
└──────────────┬──────────────┘
               ▼
┌─────────────────────────────┐
│ while (1)                   │
│    app_step()               │
└─────────────────────────────┘
```

Flow ứng dụng dự kiến:

```text
app_init()
    │
    ├── uart_protocol_init()
    ├── motor_control_init()
    ├── encoder_init()
    ├── tof_manager_init()
    ├── safety_manager_init()
    └── Khởi tạo PID/path tracking

app_step()
    │
    ├── uart_protocol_process()
    ├── tof_manager_update()
    ├── encoder_update()
    ├── safety_manager_update()
    ├── Tính toán Pure Pursuit
    ├── Tính PID tốc độ
    └── Xuất lệnh motor
```

## 5. Flow điều khiển robot dự kiến

```text
Sensor input
    │
    ├── Encoder trái/phải
    ├── ToF
    └── Dữ liệu/path command qua UART
    │
    ▼
Data acquisition và filtering
    │
    ▼
Robot pose / sai số path
    │
    ▼
Pure Pursuit
    │
    ▼
Lệnh vận tốc tuyến tính và vận tốc góc
    │
    ▼
Phân bổ lệnh cho hai bánh
    │
    ▼
PID tốc độ từng bánh
    │
    ▼
Motor PWM và direction
```

Safety manager nằm ngang trong flow trên và có quyền chuyển robot về
trạng thái dừng:

```text
ToF / UART timeout / encoder fault / emergency stop
                         │
                         ▼
                  safety_manager
                         │
             ┌───────────┴───────────┐
             ▼                       ▼
        SAFETY_OK              SAFETY_ESTOP
             │                       │
             ▼                       ▼
        Cho phép motor          Stop tất cả motor
```

## 6. Flow interrupt

```text
Hardware event
      │
      ▼
Vector table
      │
      ▼
Interrupt handler trong stm32f4xx_it.c
      │
      ├── SysTick_Handler()
      │       └── HAL_IncTick()
      │
      ├── HardFault_Handler()
      │       └── while (1)
      │
      ├── BusFault_Handler()
      │       └── while (1)
      │
      └── Peripheral IRQ
              └── Chưa được triển khai đầy đủ
```

`SysTick_Handler()` hiện gọi `HAL_IncTick()`, nhờ đó các API như
`HAL_Delay()` và `HAL_GetTick()` có thể sử dụng system tick.

## 7. Flow build

```text
*.c + startup_stm32f407xx.s
              │
              ▼
       arm-none-eabi-gcc
              │
              ▼
           *.o files
              │
              ▼
   STM32F407xx_FLASH.ld
              │
              ▼
       stm32_cube_test.elf
              │
              ├── objcopy -O ihex
              │       └── stm32_cube_test.hex
              │
              └── objcopy -O binary
                      └── stm32_cube_test.bin
```

Các thông số compiler chính trong `Makefile`:

```make
CPU = -mcpu=cortex-m4
FPU = -mfpu=fpv4-sp-d16
FLOAT-ABI = -mfloat-abi=hard
DEBUG = 1
OPT = -Og
```

Linker script hiện cấu hình bộ nhớ:

```text
FLASH  : 0x08000000, 512 KB
RAM    : 0x20000000, 128 KB
CCMRAM : 0x10000000, 64 KB
Heap   : 0x200 bytes
Stack  : 0x400 bytes
```

## 8. Trạng thái triển khai hiện tại

Phần điều khiển động cơ đã được tích hợp:

- `Core/Src/main.c` gọi `app_init()` và `app_step()`.
- `motor_control.c` điều khiển 4 motor qua TIM1/TIM3, 2 PWM input cho mỗi motor DRV8833.
- `encoder.c` đọc TIM2/TIM4 ở chế độ TI12, tính delta, tổng xung và RPM.
- Firmware khởi động với hai DRV8833 ở chế độ sleep; phải gọi `motor_control_enable()` sau khi đã kiểm tra điều kiện an toàn. Lệnh chạy phải được cập nhật trong 250 ms.

Các phần khác vẫn là skeleton:

- PID tốc độ, Pure Pursuit và điều hướng chưa được nối với lệnh motor.
- `tof_manager.c` chưa nối I2C và driver ToF.
- `uart_protocol.c` chưa triển khai DMA ring buffer, parser và CRC.
- `pure_pursuit.c` chưa tính lookahead point và curvature.
- `safety_manager.c` chưa đọc các điều kiện an toàn thực tế.
- Chưa có lệnh chuyển động tự động khi vừa flash; xem `App/README.md` để kiểm tra từng bánh.

`Makefile` đã thêm ba nguồn `App/Src` cần cho phần motor và encoder, cùng đường dẫn `App/Inc`. Khi Generate Code lại từ CubeMX, kiểm tra các dòng này vì Makefile có thể bị ghi đè.

Để tích hợp các module ứng dụng còn lại về sau:

1. Thêm file `.c` tương ứng trong `App/Src/` vào `C_SOURCES`.
2. Gọi module trong `app_init()` hoặc `app_step()` theo thứ tự phụ thuộc.

Flow thực tế hiện tại là:

```text
main()
  ├── HAL_Init()
  ├── SystemClock_Config()
  ├── MX peripheral init
  ├── app_init() → PWM duty 0, hai encoder chạy, DRV8833 ngủ
  └── while (1)
          └── app_step() → lấy mẫu encoder, kiểm tra timeout motor
```

Flow mục tiêu sau khi tích hợp điều hướng và an toàn là:

```text
main()
  ├── HAL_Init()
  ├── SystemClock_Config()
  ├── MX peripheral init
  ├── app_init()
  └── while (1)
          └── app_step()
```
