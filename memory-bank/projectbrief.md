# Project brief

Updated from the developer's architecture correction on 2026-12-10, `8ee780f`; root `README.md` now reflects the Raspberry Pi 4 target.

The project aims to build a four-wheel skid-steer robot that follows a PC-defined waypoint path. The developer-confirmed target uses an overhead camera/ArUco, PC software for path and monitoring, Raspberry Pi 4 between the PC and STM32F407, and STM32 for motor control and safety. PC↔Pi Wi-Fi and Pi↔STM32 USART3/UART are planned links, not verified integration. Active board-specific work is in `stm32_cube_test/`; separate `stm32_firmware/` and ESP32 trees are legacy/skeletal. See [overview](../docs/project-overview.md).
