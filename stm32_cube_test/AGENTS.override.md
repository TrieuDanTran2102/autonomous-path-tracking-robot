# Project description
STM32F407VET6 firmware in C/assembly, built with GNU Arm Makefile and STM32 HAL/FreeRTOS (CMSIS-RTOS v2); Python serial/GUI utilities are also present.

# Common commands
- Build: `make` (current Makefile uses `build_usb/` for `stm32_cube_test.elf`, `.hex`, and `.bin`; recheck `BUILD_DIR` before relying on this path).
- Run: unknown. Test: unknown; no commands were declared in the inspected files.

# Directory structure
- `App/`: application headers and C sources.
- `Core/`: STM32 core headers and C sources.
- `Drivers/`: CMSIS and STM32F4 HAL libraries.
- `Middlewares/`: third-party middleware, including FreeRTOS.
- `software_read_encoder/`: Python utility scripts and dependency declaration.
- `Test/`: C test sources and mocks.

# Working rules
- First read the mandatory repository context listed in root `AGENTS.md`; then inspect only task-relevant source, interfaces, tests, and build metadata. Modify only files needed for the authorized task.
- Do not read auto-generated build/log/data directories; known generated paths are `build/`, `build/objects/`, `build/dependencies/`, `build/listings/`, and `build/maps/`.
- Do not refactor or auto-format code unless explicitly requested.
- When running build/test commands, print only error lines using `Select-String`, `grep`, or `tail`; never print the entire log.
- Keep responses concise: summarize changes and filenames without lengthy explanations.
- Delegate simple read-only work (file summaries, locating functions or variables, short code explanations, and commit message suggestions) to the `helper` agent; specify only the exact files requested by the user.

# Specific notes
- The `.ioc` declares STM32Cube FW_F4 V1.28.3, STM32F407VET6, GCC, and Makefile generation.
- Python requirements declare PySide6>=6.5, pyqtgraph>=0.13, pyserial>=3.5, and numpy>=1.24.
- The README specifies 3.3 V TTL UART for the F4VE V2.0 board's J6 header; do not connect J6 VCC when externally powered.
- Log/data output directories: unknown.
