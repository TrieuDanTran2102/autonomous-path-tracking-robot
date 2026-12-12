# Codebase map and inspection inventory

Verified 2026-12-10 at `8ee780f`. Status refers to this bootstrap, not all future revisions.

| Path | Responsibility | Inspection | Evidence / dependency |
|---|---|---|---|
| `stm32_cube_test/Core/Src/main.c` | Cube/HAL entry, peripheral and RTOS setup | Partial source | HAL, FreeRTOS, App |
| `stm32_cube_test/App/Src/app_main.c`, `App/Inc/robot_motion.h` | Active motor, encoder and rear P control | Full selected files | motor/encoder/console APIs |
| `stm32_cube_test/App/`, `Test/`, `software_read_encoder/` | Motor, USB, protocol, C tests and Python GUI | Metadata/partial; many user edits | nested AGENTS override; Makefile |
| `stm32_firmware/App/Src/` | Earlier planned control modules | Partial selected files | HAL integration pending |
| `esp32_firmware/main/`, `components/robot_protocol/` | Superseded ESP-IDF gateway | Partial selected files | historical Wi-Fi, UART, heartbeat |
| `pc_software/src/`, `tests/` | PC vision, path, protocol, monitoring | Partial selected files; tests executed | NumPy, OpenCV, PyYAML |
| `esp32_test/` | Separate legacy ESP32 experiment | Filenames only | CMake/ESP-IDF |
| `RaspberryPi/` | Target Pi 4 gateway; visible package metadata/config/logs | Metadata inspected; listed Python source/tests absent | developer-confirmed role; `robot_motion.h` names Pi UART peer |
| `config/`, `scripts/` | YAML parameters and validation tools | Selected files | PyYAML, CSV |
| `hardware/`, `documents/`, `test_data/` | Wiring/BOM, original docs, fixtures | README/selected protocol; rest metadata | physical verification pending |
| `Mili/`, `.vscode/`, vendor `Drivers/`, `Middlewares/`, generated build/log/cache | Notes, tooling, external/generated content | Excluded except build metadata | not source of project behavior |

See [audit](reports/repository-audit.md) for branch/state and [coverage](reports/documentation-coverage.md) for gaps. Source links are intentionally relative in detailed documents.
