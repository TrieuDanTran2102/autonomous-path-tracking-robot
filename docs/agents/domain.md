# Domain docs

The robot system has one shared domain across its PC, Raspberry Pi, STM32, configuration, and hardware components.

## Before exploring a topic

Read the root `GLOSSARY.md` when it exists. Read relevant decisions in `docs/adr/` when that directory exists. Proceed when either is absent; `/domain-modeling` creates these files as terms and decisions are resolved.

## Layout

- `GLOSSARY.md` at the repository root defines shared terms.
- `docs/adr/` holds architecture decision records for the robot system.

Use glossary terms in issues, proposals, tests, and code changes. Surface a conflict with an existing ADR explicitly before proposing a different decision.
