# Testing strategy

Verified 2026-12-10 at `8ee780f`. Existing plan: `../documents/testing/test_plan.md`; actual tests: `../pc_software/tests/`, `../stm32_cube_test/Test/`, `../stm32_cube_test/software_read_encoder/test_*.py`.

Use a ladder of evidence: pure Python unit tests for CRC/path/pose math; host C tests for motor/control logic when buildable; firmware compilation/static checks; simulated communications; bench test with wheels off ground; controlled on-ground tests for stopping, timeout and tracking. Each step verifies only its own scope. Record exact command, revision, environment and result. Safety requirements need negative and boundary cases (invalid frame/CRC, stale pose, heartbeat loss, sensor fault, max PWM, E-stop). Hardware tests require operator supervision and measured outcomes. Current bootstrap executed only 3 PC tests and config validator; see [baseline](reports/validation-baseline.md).
