---
description: Phase 5 - research add-on (experiments and paper). Start only after phases 1-4 work
---
Goal: produce the evidence for a smaller IEEE paper from the same code.

Read first: @docs/PAPER_PLAN.md and `libs/auditclean_eval`.

Tasks
1. `experiments/`: dataset loaders (Hospital, Beers, Flights plus a synthetic set), systems S0-S6, reviewer policies, run configs, repeats, results folders.
2. Metrics: repair precision/recall/F1, damage rate, guardrail precision/recall, rollback fidelity, paired tests.
3. An admin-only Experiments page and figure/table generation.
4. `make reproduce`.

Acceptance: results regenerate identically; no code path reads ground truth outside experiments and eval.
