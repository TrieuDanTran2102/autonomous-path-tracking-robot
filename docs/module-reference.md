# Module reference

Verified 2026-12-10 at `8ee780f`; selected symbols inspected, not an exhaustive API audit.

| Module | Observed interface and state | Status |
|---|---|---|
| Active STM32 startup (`../stm32_cube_test/Core/Src/main.c::main`) | Initializes HAL, GPIO/DMA/timers/UART/I2C, USB/log/app, starts RTOS motor task; some UART task/DMA calls commented | Partial source inspected; current user edits |
| Active control (`../stm32_cube_test/App/Src/app_main.c::app_init`, `app_step`) | Calibrates rear encoder counts at 2142/wheel revolution and diameter 0.065 m in code; initializes motor and P controller; 10 ms encoder sample; services console | Source observed; calibration/hardware not verified |
| Motion API (`../stm32_cube_test/App/Inc/robot_motion.h`) | Maneuvers, stop modes, rear target/enable/status API; target range ±500 RPM; targets alone do not arm motor | Header observed; call paths need targeted review |
| Raspberry Pi 4 (`../RaspberryPi/`) | Visible package metadata names `robot-pi` CLI and camera/telemetry dependencies; listed `robot_pi` source and tests are absent locally | Target gateway confirmed by developer; implementation unavailable for review |
| Separate STM32 skeleton (`../stm32_firmware/App/Src/pure_pursuit.c`) | `pure_pursuit_compute` returns -1 and zero command | TODO |
| Legacy ESP32 gateway (`../esp32_firmware/main/app_main.c`, `network_bridge.c`, `uart_bridge.c`) | Calls Wi-Fi/UART/network/heartbeat init; network and UART are TODO bodies | Superseded skeleton |
| PC CLI (`../pc_software/src/autonomous_robot_pc/main.py`) | `--config` check, version and skeleton message | Skeleton |
| PC path (`../pc_software/src/autonomous_robot_pc/path/path_validation.py`) | Checks >=2 points, positive speed, contiguous indices | Unit tested |
| PC protocol (`../pc_software/src/autonomous_robot_pc/communication/protocol.py`) | Message enum, CRC-16/MODBUS helper | Unit tested; full framing absent |
| PC camera/TCP (`../pc_software/src/autonomous_robot_pc/camera/aruco_localizer.py`, `communication/tcp_client.py`) | Raise `NotImplementedError` | Skeleton |

For any change, read the target file, its header, call sites and tests. This table is a routing aid, not a substitute for source inspection.
