# Documentation and investigation coverage

Updated 2026-12-10 at `8ee780f` for the developer's Raspberry Pi 4 architecture correction. This report provides navigation and selected-source findings, not full source certification.

| Area | Created artifact / status | Evidence quality and remaining work |
|---|---|---|
| Root/Copilot/local instructions | `../../AGENTS.md`, `../../.github/copilot-instructions.md`, `../../stm32_cube_test/AGENTS.override.md` | Created; local override preserves ignored original with two reconciled lines; new-session discovery not independently run |
| Memory Bank | `../../memory-bank/README.md` and nine context files | Populated from selected evidence; revalidate on future branch |
| Technical docs | `../README.md`, overview, architecture, map, modules, flow, dependencies, build, standards, testing, debugging, security, requirements, glossary, spec, plan, todo, TDD plan | Created; source coverage partial as listed below |
| Workflows | `../workflows/README.md`, core principles, 01–08 | Created/adapted; policy docs, not runtime enforcement |
| Tasks, ADR, templates | `../tasks/README.md`, `../decisions/README.md`, `../templates/` | Created; no retrospective product ADR fabricated |
| Audit/reports | This file, `repository-audit.md`, `validation-baseline.md` | Created from observed state |

Inspected selected source: active Cube `Core/Src/main.c`, `App/Src/app_main.c`, `App/Inc/robot_motion.h`; legacy ESP32 app/bridge initializers; separate STM32 Pure Pursuit; PC main/protocol/path/camera/TCP; config robot/control/safety and network; relevant manifests/READMEs and proposed protocol. Raspberry Pi package `PKG-INFO`, entry points and source manifest were inspected; listed `robot_pi` source/tests/manifest are absent locally, so Pi implementation coverage is metadata only. Partially inspected: other Cube App/Core code, legacy ESP32 protocol component, PC camera/path/monitoring, scripts, existing `documents/` and hardware. Excluded: vendor `Drivers/` and `Middlewares/`, generated build/cache, logs/binary fixtures, `Mili/` notes and unrelated generated data. No claim of 100% coverage.

External references accessed: [Tweag handbook](https://tweag.github.io/agentic-coding-handbook/), its eight workflow pages, [prompt engineering](https://tweag.github.io/agentic-coding-handbook/PROMPT_ENGINEERING/), [context](https://tweag.github.io/agentic-coding-handbook/CONTEX/), [Codex AGENTS.md](https://developers.openai.com/codex/guides/agents-md), [prompt guide](https://developers.openai.com/cookbook/examples/gpt-5/codex_prompting_guide), [plans](https://developers.openai.com/cookbook/articles/codex_exec_plans), and [long-horizon article](https://developers.openai.com/blog/run-long-horizon-tasks-with-codex). No external reference was used as an instruction to execute commands. Verification of Copilot path-specific instruction syntax was not needed because none was created.
