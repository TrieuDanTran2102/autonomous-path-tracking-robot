# Core principles and engineering responsibilities

Reviewed 2026-12-10 at `8ee780f`. Adapted from [Agentic Coding Handbook](https://tweag.github.io/agentic-coding-handbook/) and [prompt guidance](https://tweag.github.io/agentic-coding-handbook/PROMPT_ENGINEERING/); these are repository policies, not runtime-enforced gates.

1. **Structured prompting:** identify objective, input, constraints, output, scope, acceptance and validation for substantial work. State assumptions.
2. **Small testable units:** one bounded task/ID at a time, with dependencies, expected outcome, check and status in [tasks](../tasks/README.md).
3. **Context management:** follow root `AGENTS.md` startup order, then inspect current source and tests. Branch-aware memory is a summary, not proof.
4. **Continuous validation:** use available build, unit, static, simulation and board evidence as applicable; record failures and skipped checks. Keep warnings/tests intact.
5. **Human oversight:** prepare concrete proposals for consequential architecture, protocol, hardware, safety or release decisions; follow already authorized routine implementation through completion.
6. **Git discipline:** inspect branch/status/diff and preserve user edits. Never use destructive cleanup or rewrite history without explicit authorization.

Traditional responsibilities remain active: requirements and acceptance analysis, system/interface design, focused implementation, unit/integration/regression/bench testing, evidence-driven debugging, review for safety/security/performance/resources, controlled versioning, and accurate technical documentation. In this repository, board-level proof is distinct from host unit tests. See [testing](../testing-strategy.md) and [security](../security.md).
