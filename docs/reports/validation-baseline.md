# Validation baseline

Observed 2026-12-10 on `feature/motor-driver-encoder`, HEAD `8ee780f02bc63eabb51260019ef6e6402734588f`, Windows/PowerShell, Python 3.12. The worktree contained pre-existing STM32 edits and untracked RaspberryPi/USB files. The bootstrap edited instruction/documentation files only; no production source edit, commit/push, flash or deployment was performed.

| Command/check | Result | Interpretation |
|---|---|---|
| `python -m pytest pc_software/tests -q` | Exit 0; 3 passed; one `PytestCacheWarning` because `.pytest_cache` could not write `nodeids` | Only CRC/path unit tests; no integration proof |
| `python scripts/validate_config.py config` | Exit 1; camera intrinsics/homography and robot wheel geometry/encoder/gear ratio marked TBD; control/network/safety OK | Configuration incomplete for a full run |
| `git status --short`, branch, HEAD, submodule/worktree, tool discovery | Read-only; branch/revision captured; `idf.py` absent from PATH | State recorded, not build proof |
| Documentation self-check (Python, read-only) | Exit 0; 56 new populated Markdown files; all relative links resolved; no trailing whitespace; 8 numbered workflows and 9 Memory Bank entries present | Static documentation consistency only; a new Codex session was not launched |

Skipped: `make` in `stm32_cube_test/` because the active source/Makefile had pre-existing user changes and no build output should be conflated with a clean baseline; ESP-IDF build because `idf.py` absent; ruff and other Python test suites because not needed for documentation-only bootstrap; flash/DFU and hardware tests because they operate physical devices. Next validation: build active Cube with current user state intentionally, run host C/serial tests, install/locate ESP-IDF through normal project setup, then bench-test motor stop, encoder direction and timeout under supervision.
