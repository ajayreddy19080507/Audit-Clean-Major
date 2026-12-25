---
description: Phase 2 - AI suggestions with preview, approve and undo
---
Goal: clean a file end to end with AI suggestions the user controls.

Read first: AGENTS.md, @docs/PRODUCT_PLAN.md, @docs/BLUEPRINT.md sections 3-8, and `libs/auditclean_core`.

Tasks
1. LLM gateway: Gemini and OpenAI-compatible providers, JSON-schema output, versioned prompt files, record/replay cache. The model sees only the column summary and a few sample rows.
2. Planner: each suggestion has a plain-English title, a small `transform(value, row)` function and example inputs/outputs.
3. Safety: AST allowlist, sandbox, contract tests, guardrails G1-G8, risk label (Safe / Check / Risky).
4. Clean workspace UI: suggestion cards ("will change N cells"), before -> after preview, Approve/Skip, chat box for custom requests, version history with Undo and Revert (SnapshotChain + Ledger).
5. Tests: guardrail unit tests, sandbox escape suite, undo restores the exact earlier data.

Acceptance: the demo file is cleaned end to end; a risky step is flagged; undo restores the exact earlier data.
