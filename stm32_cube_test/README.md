# STM32 Cube Test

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

Chứa các file sinh ra sau khi build:

| File | Ý nghĩa |
| --- | --- |
| `*.o` | Object file sau khi compile |
| `*.d` | Dependency file |
| `*.lst` | Listing/assembly output |
| `*.elf` | Firmware kèm symbol debug |
| `*.hex` | Firmware dạng Intel HEX |
| `*.bin` | Firmware binary để flash |
| `*.map` | Báo cáo phân bố code, data và symbol |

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

Project hiện mới dừng ở mức skeleton:

- `app_main.c` chưa gọi các module application.
- `Core/Src/main.c` chưa gọi `app_init()` và `app_step()`.
- `motor_control.c` chưa nối PWM và GPIO direction.
- `encoder.c` chưa nối timer encoder.
- `tof_manager.c` chưa nối I2C và driver ToF.
- `uart_protocol.c` chưa triển khai DMA ring buffer, parser và CRC.
- `pure_pursuit.c` chưa tính lookahead point và curvature.
- `safety_manager.c` chưa đọc các điều kiện an toàn thực tế.
- Các module HAL cho UART, Timer, I2C, ADC hoặc SPI chưa được cấu hình
  đầy đủ trong `.ioc`.

Ngoài ra, cần kiểm tra và cập nhật `Makefile` để:

1. Thêm toàn bộ file `.c` trong `app/Src/` vào `C_SOURCES`.
2. Thêm `-Iapp/Inc` vào `C_INCLUDES`.
3. Gọi `app_init()` sau khi khởi tạo HAL/peripheral.
4. Gọi `app_step()` bên trong vòng lặp `while (1)`.

Flow thực tế hiện tại là:

```text
main()
  ├── HAL_Init()
  ├── SystemClock_Config()
  └── while (1) rỗng
```

Flow mục tiêu sau khi tích hợp `app` là:

```text
main()
  ├── HAL_Init()
  ├── SystemClock_Config()
  ├── MX peripheral init
  ├── app_init()
  └── while (1)
          └── app_step()
```