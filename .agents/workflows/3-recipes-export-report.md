---
description: Phase 3 - recipes, export and report
---
Goal: reuse cleaning steps and deliver the results.

Read first: AGENTS.md and @docs/PRODUCT_PLAN.md (sections 3-4).

Tasks
1. Recipes: save approved steps with a name and description; library page; edit and delete; apply to a new file with a column-compatibility check and a preview before running.
2. Export: cleaned CSV and Excel, with an option that prevents spreadsheet-formula injection.
3. Report (HTML and PDF): before/after quality score, steps with cell counts, five example changes per step, who approved what and when, change log.
4. Tests: a recipe re-run on a second file gives the expected output; report numbers match the data.

Acceptance: the full story works: clean file A, save a recipe, apply it to file B, download the cleaned file and the report.
