---
description: Phase 4 - polish, tests, docs, demo data, deployment
---
Goal: make it look and feel like a finished product.

Tasks
1. UI polish: dashboard stats, recent activity, empty/loading/error states, dark mode, keyboard access, responsive layout, helpful messages.
2. Demo data: `data/samples/college_students.xlsx` (duplicates, mixed date formats, department spelling variants, phone formats, empty marks) and a second month's file for the recipe demo.
3. Quality: unit, integration and end-to-end (Playwright) tests, lint, type checks, CI.
4. Docs: README, user manual with screenshots, API docs, a 10-minute demo script.
5. Deployment: Docker Compose and `make demo` from a clean clone.

Acceptance: a fresh clone runs with one command; the 10-minute demo works without errors.
