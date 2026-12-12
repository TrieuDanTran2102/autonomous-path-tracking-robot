# Build and run

Verified 2026-12-10 at `8ee780f` from `../pc_software/pyproject.toml`, `../stm32_cube_test/Makefile`, `../esp32_firmware/README.md`, `../scripts/README.md`. Discovery is not proof that each build succeeds.

| Target | Local command | Status in bootstrap |
|---|---|---|
| PC tests | From root: `python -m pytest pc_software/tests -q` | Ran: 3 passed, one cache write warning |
| PC lint | `ruff check pc_software/src pc_software/tests` | Available, not run |
| Config | `python scripts/validate_config.py config` | Ran: exit 1, unresolved robot/camera values |
| Telemetry analysis | `python scripts/analyze_run.py test_data/fixtures/sample_telemetry.csv` | Discovered, not run |
| Active STM32 | From `stm32_cube_test/`: `make` | Built 2026-12-12 with UART console and DMA RX changes; earlier build showed one pre-existing `status.c` unused-function warning; board runtime not checked |
| Raspberry Pi 4 | `robot-pi` console entry point is listed in package metadata | Source/manifest absent locally; no runnable command verified |
| Legacy ESP32 | From `esp32_firmware/`: `idf.py set-target esp32s3`, `idf.py build` | Superseded target; not run |

`make flash` now targets ROM UART on COM13 at 57600 even parity, requiring BOOT0 = 1 and reset; `make flash-usb` preserves the USB DFU route. Neither was run during this edit. The current firmware console/log uses USART1 UART at 921600 8N1 after BOOT0 returns to 0. The active STM32 output remains `build_usb/`. See the [STM32 README](../stm32_cube_test/README.md). Do not infer board safety from a successful build. [Baseline](reports/validation-baseline.md) records the earlier bootstrap checks.
