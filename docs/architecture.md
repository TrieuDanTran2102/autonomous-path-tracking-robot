# Architecture and boundaries

Updated 2026-12-10 at `8ee780f`. The Raspberry Pi 4 gateway is the developer-confirmed target architecture, now reflected in `../README.md` and `../documents/architecture/system_architecture.md`. Evidence for the STM32 side: `../stm32_cube_test/Core/Src/main.c`, `../stm32_cube_test/App/Src/app_main.c`, and `../stm32_cube_test/App/Inc/robot_motion.h`. The protocol document retains a proposed frame from the former ESP32 design.

```mermaid
flowchart LR
  Camera[Overhead camera / ArUco] --> PC[PC vision and path software]
  PC -->|planned Wi-Fi| PI[Raspberry Pi 4 gateway]
  PI -->|planned USART3 / UART| STM[STM32F407 controller]
  STM --> Motors[Motor driver / 4 wheels]
  Enc[Rear encoders] --> STM
  ToF[ToF sensors, planned] --> STM
  STM -. planned telemetry .-> PI
  PI -. planned telemetry .-> PC
```

The PC → Raspberry Pi 4 → STM32 links are planned and not verified end to end. The active Cube `robot_motion.h` names Raspberry Pi as the planned USART3 peer. In the active Cube tree, `main()` initializes HAL/peripherals, USB/debug, app logic and RTOS; `taskMotor_handle()` calls the app loop. `app_step()` updates motor PWM, samples encoders, updates the rear P loop and calls `motor_console_process()`. Preserve fail-safe behavior and timing when changing that loop.

The visible `../RaspberryPi/` package metadata names a camera/telemetry service, but its listed Python source files are absent from this workspace. Confirm Pi process ownership, exact PC↔Pi transport, Pi↔STM32 frame format, physical sensor wiring, stop latency and camera location before implementation.
