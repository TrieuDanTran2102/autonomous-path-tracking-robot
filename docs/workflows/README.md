# Workflow selection

Reviewed 2026-12-10 at `8ee780f`. Use [core principles](00-core-principles.md) on every substantial task. Select a primary workflow by the request, then add another only when it improves verification.

| Request | Primary workflow | Typical addition |
|---|---|---|
| New behavior, safety rule or interface | [Spec first](01-spec-first.md) | [TDD](02-tdd.md), [validations](07-automatic-validations.md) |
| Pure logic with clear expected results | [TDD](02-tdd.md) | [spec first](01-spec-first.md) |
| Resume context or handoff | [Memory Bank](03-memory-bank.md) | relevant task workflow |
| Understand/refactor existing code | [Exploratory](04-exploratory-refactoring.md) | [validations](07-automatic-validations.md) |
| Camera image, GUI or visual calibration | [Visual feedback](05-visual-feedback.md) | [TDD](02-tdd.md) for geometry |
| Fault or regression | [Debugging](06-debugging.md) | [TDD](02-tdd.md) for regression |
| Build/lint/test gate | [Automatic validations](07-automatic-validations.md) | task workflow |
| Protocol/toolchain/module migration | [Code migration](08-code-migration.md) | [spec first](01-spec-first.md) |

For small read-only questions, inspect the relevant source and answer without creating a task file. Do not force every step on a one-line change. For board actions, use the safety ladder in [testing strategy](../testing-strategy.md). References: [Tweag workflow index](https://tweag.github.io/agentic-coding-handbook/WORKFLOWS/), [Codex plans](https://developers.openai.com/cookbook/articles/codex_exec_plans).
