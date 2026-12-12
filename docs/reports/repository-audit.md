# Repository audit

Reviewed 2026-12-10 at `8ee780f02bc63eabb51260019ef6e6402734588f` on `feature/motor-driver-encoder`. Git worktree had multiple pre-existing modified STM32 Cube files and untracked RaspberryPi, USB/bootloader and utility files; all preserved. No submodules were listed by `git submodule status`.

## Identity and implementation

Developer correction on 2026-12-10: the target gateway is Raspberry Pi 4, giving PC → Pi 4 → STM32F407. The former ESP32-S3 directories remain as legacy code. The robot also has Python PC vision/path/telemetry plans, YAML/CSV config, and hardware/wiring docs. Observed entry points: active Cube `stm32_cube_test/Core/Src/main.c::main` and PC `pc_software/src/autonomous_robot_pc/main.py::main`; the ESP32 `app_main` is historical. Pi package metadata lists `robot_pi.cli:main`, but its Python source is absent in this workspace. The active STM32 loop services motor/encoder/P control; PC camera/TCP are stubs. See [architecture](../architecture.md), [module reference](../module-reference.md), [code map](../codebase-map.md).

## Build and tests

Active Cube: Makefile, GNU Arm GCC, HAL/FreeRTOS; Pi package metadata: Python dependencies and a `robot-pi` entry point, but no source/manifest currently present; PC: setuptools/pytest/ruff. Legacy ESP32 uses ESP-IDF/CMake. In this environment Python, pytest, ruff, make and Arm GCC were found. PC tests: 3 passed with cache warning. Config validator: exit 1 due to unresolved robot geometry/camera calibration. No STM32/Pi integration build, flash or hardware validation performed. Details: [baseline](validation-baseline.md).

## Existing guidance and documents

Pre-existing nested `stm32_cube_test/AGENTS.md` is excluded locally by `.git/info/exclude`. New `stm32_cube_test/AGENTS.override.md` preserves its rules while reconciling mandatory root context loading and current Makefile `build_usb/` output; Codex gives the override precedence. Root README and `documents/` provide intended design, protocol, project plan and acceptance; `hardware/` has BOM/wiring/power metadata. New root `AGENTS.md`, Copilot pointer, Memory Bank and `docs/` layer these. No existing root AGENTS, override or Copilot file was found before bootstrap.

## Risks and next analysis

Potential risks: unverified physical stop/encoder calibration; Pi source missing locally; `config/network.yaml` still names the old ESP32 path; protocol integration absent; robot/camera config unresolved; dirty STM32 worktree may differ from HEAD; third-party/generated content not reviewed. Recommended tasks in [todo](../todo.md). Detailed inspection coverage and excluded categories are in [coverage](documentation-coverage.md). Do not infer a verified full system from the repository README.
