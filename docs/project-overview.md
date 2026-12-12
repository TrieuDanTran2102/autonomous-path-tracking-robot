# Project overview

Updated 2026-12-10 at `8ee780f` from the developer's Raspberry Pi 4 correction; implementation evidence: `../pc_software/src/autonomous_robot_pc/main.py`, `../stm32_cube_test/App/Src/app_main.c`, `../stm32_cube_test/App/Inc/robot_motion.h`.

The intended system is a four-wheel skid-steer robot following PC-defined waypoints. In the corrected target diagram, an overhead camera supplies ArUco imagery to PC vision/path software; the PC communicates over Wi-Fi with a Raspberry Pi 4, which is planned to communicate over USART3/UART with the STM32F407. The STM32 controls motors and monitors encoders; ToF and communication safety are intended capabilities. Telemetry should return through the Pi to the PC. The older `../README.md` still excludes ROS 2, SLAM and LiDAR from the base scope.

Current implementation is uneven: the Cube STM32 tree contains motor/encoder control paths, while PC main remains a CLI skeleton. Raspberry Pi package metadata is present, but the source files listed there are absent in this workspace. The ESP32 directories are remnants of the previous architecture. Hardware acceptance and integrated path tracking remain unverified. The older `../stm32_firmware/` tree is an API skeleton and should not be mistaken for the active Cube project. See [architecture](architecture.md) and [baseline](reports/validation-baseline.md).
