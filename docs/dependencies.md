# Dependencies

Verified 2026-12-10 at `8ee780f` from build manifests and source. Versions below are declarations, not installed-version verification.

| Component | Declared direct dependencies/build |
|---|---|
| PC | Python >=3.10; NumPy >=1.26,<3; OpenCV contrib >=4.9,<5; PyYAML >=6,<7; optional pytest >=8,<9 and ruff >=0.6,<1 (`../pc_software/pyproject.toml`) |
| Active STM32 | GNU Arm toolchain, Makefile, STM32F4 HAL/CMSIS and FreeRTOS middleware (`../stm32_cube_test/Makefile`, `.ioc`) |
| Raspberry Pi 4 target | Visible `../RaspberryPi/src/autonomous_path_tracking_pi.egg-info/PKG-INFO` declares Python >=3.10, NumPy >=1.22,<3, headless OpenCV contrib >=4.8,<5, pyserial >=3.5,<4 and PyYAML >=6,<7; manifest/source absent |
| Legacy ESP32 | ESP-IDF/CMake, ESP32-S3 target (`../esp32_firmware/CMakeLists.txt`, `sdkconfig.defaults`); no longer in target architecture |
| Hardware | STM32F407VET6, Raspberry Pi 4, camera, motor driver, encoders and planned ToF; Pi model from developer correction, other hardware from `../README.md`/`../hardware/` |

Do not upgrade dependencies or hardware configuration as part of documentation upkeep. Vendor libraries and generated code were excluded from deep review. The `.ioc` and Makefile are the authoritative current STM32 build inputs; nested `AGENTS.override.md` reflects the Makefile `build_usb/` path.
