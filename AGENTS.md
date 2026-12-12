# Repository instructions

This repository develops a four-wheel path-tracking robot. The developer-confirmed target system uses an overhead ArUco camera and PC path editor, a Raspberry Pi 4 gateway, and STM32F407 motor control. The integrated system is **not yet verified**; `stm32_cube_test/` contains the active board-specific firmware. See [project overview](docs/project-overview.md).

## Discovery and startup: every task

Codex loads this file at session startup. For each new user task, actively check the following core context in order, even within an existing session:

1. Applicable `AGENTS.md` / `AGENTS.override.md` from repository root toward the target directory. `stm32_cube_test/AGENTS.override.md` adds local rules; its ignored local `AGENTS.md` is superseded.
2. `memory-bank/README.md`, `projectbrief.md`, `productContext.md`, `systemPatterns.md`, `techContext.md`, `activeContext.md`, `progress.md`, `knownIssues.md`, `decisionLog.md`.
3. `docs/README.md`, `docs/workflows/README.md`, `docs/workflows/00-core-principles.md`.
4. Active task record/spec/plan, relevant architecture and module documents, chosen workflow, actual source, and relevant tests. Read recent `sessionLog.md` entries when resuming.

Check branch, `git status --short`, and documentation revision before editing. Read detailed documents according to task relevance. If a required file is missing or stale, report it and use available evidence. Do not claim old memory is current just because it was written recently.

## Evidence and engineering work

The six standing principles are structured prompting, small testable units, context management, continuous validation, human oversight, and Git discipline. Apply traditional requirements analysis, system design, implementation, testing, debugging, code review, version control and documentation responsibilities as detailed in [core principles](docs/workflows/00-core-principles.md).

- Approved requirements describe intended behavior; approved ADRs describe intended architecture; source describes implemented behavior; observed tests describe verified behavior. Plans and memory are summaries. Investigate disagreements.
- Classify each request as exploration, feature, bug, refactor, migration, documentation, or hardware/integration work. Choose the applicable [workflow](docs/workflows/README.md); combine workflows when needed.
- For substantial work, define objective, inputs, scope, constraints, acceptance criteria, validation and deliverables. Break it into small verifiable tasks. For simple changes, keep planning proportional.
- Inspect interfaces, data flow, ownership, timing, safety and existing conventions before editing. Implement focused changes, validate, review correctness/security/resource use, then update relevant docs and memory. Do not invent successful tests.
- Preserve user edits. Inspect diff before and after. Never reset/clean/stash user changes automatically. Do not commit, push, flash, deploy or change hardware configuration without authorization appropriate to the action.
- User and higher-priority runtime instructions take precedence. Seek human input only when a material safety, architecture or requirement decision truly needs it; prepare a concrete reviewable proposal first. Routine authorized edits do not require a separate gate.

## Repository constraints

- `stm32_cube_test/` is active STM32CubeMX/HAL/FreeRTOS firmware. Preserve `Core/` generated-code boundaries and the nested instructions. Review `.ioc`, pin mapping, timer/encoder calibration, interrupt/DMA and motor stop behavior before hardware-facing changes.
- The target communication path is PC → Raspberry Pi 4 → STM32. `esp32_firmware/` and `esp32_test/` represent the older design. `stm32_firmware/` and `pc_software/` contain substantial skeleton code. The visible `RaspberryPi/` package metadata lists Python modules, but their source files are absent in this workspace; do not claim Pi integration is implemented.
- Treat `config/*.yaml` values marked `null` as unresolved measurements. Do not infer hardware dimensions or safe control gains. Keep credentials out of source, docs and logs.
- Protocol changes require checking `documents/interfaces/communication_protocol.md` (older ESP32-oriented proposal), the PC code, the actual Raspberry Pi source when available, and active STM32 firmware. Confirm frame layout, endianness, bounds, CRC and failure behavior; do not assume the old protocol is the Pi contract.
- Run relevant available checks; hardware behavior requires board-level verification. Never equate a successful compile or unit test with physical safety.

## Completion and handoff

For implemented tasks: requirements satisfied, focused diff reviewed, applicable checks observed, limitations stated, and affected technical docs/memory updated. Use `IMPLEMENTED` rather than `VERIFIED` when hardware or integration checks are missing. Read-only exploration normally needs no memory edit. Summarize changes, actual checks, skipped checks and risks in the final response.

Detailed policies: [core principles](docs/workflows/00-core-principles.md), [codebase map](docs/codebase-map.md), [validation](docs/testing-strategy.md), [tasks](docs/tasks/README.md), [decisions](docs/decisions/README.md). External basis: [Codex AGENTS.md guide](https://developers.openai.com/codex/guides/agents-md), [Agentic Coding Handbook](https://tweag.github.io/agentic-coding-handbook/).
