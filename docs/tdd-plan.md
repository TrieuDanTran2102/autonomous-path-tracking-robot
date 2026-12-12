# TDD guidance for this repository

Verified 2026-12-10 at `8ee780f`. Existing PC tests cover CRC and waypoint validation. For new pure logic, begin with a behavior-level failing test, implement the minimum correct code, then refactor with tests green. For firmware logic, use host-side tests when dependencies can be isolated; validate compilation and hardware behavior separately. Never write a test that merely repeats the implementation, and do not force TDD for generated Cube code or board-only behavior. See [TDD workflow](workflows/02-tdd.md) and [testing strategy](testing-strategy.md).
