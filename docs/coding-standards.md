# Coding standards

Verified 2026-12-10 at `8ee780f` from `.editorconfig`, `pc_software/pyproject.toml`, and selected C/Python source. Follow nearby style; this is a local summary.

- Python targets >=3.10, ruff line length 100. Existing modules use type hints and small explicit functions. Keep PC protocol/data validation deterministic and testable.
- C code uses module headers in `App/Inc` and implementations in `App/Src`. Keep board initialization in Cube `Core/` USER CODE regions where needed; preserve CubeMX-owned files and interrupt/timing relationships.
- Check input bounds, null pointers and error returns. For motor controls, establish safe state on failure and verify actual stop behavior on hardware before relying on it.
- Do not hard-code unmeasured geometry or credentials. Calibrations in active STM32 source are observed values that need provenance/physical verification.
- Keep changes focused and update relevant docs when behavior or interfaces change. [Core principles](workflows/00-core-principles.md) govern review and validation.
