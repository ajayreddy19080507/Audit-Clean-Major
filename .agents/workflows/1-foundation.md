---
description: Phase 1 - login, dashboard shell, file upload, health report
---
Goal: a user can sign up, log in, upload a CSV/Excel file and see its health report.

Read first: AGENTS.md and @docs/PRODUCT_PLAN.md (sections 4-6). Post a short plan and wait for approval.

Tasks
1. Backend (FastAPI): users with hashed passwords, session or JWT auth, per-user file isolation, upload endpoint (CSV/XLSX, size limit, encoding and header detection), file storage.
2. Profiler: per-column type, empty cells, duplicates, mixed formats (dates, phones, case), spelling variants, outliers, wrong types; overall quality score 0-100.
3. Frontend (React + TypeScript): login and sign-up, app shell with sidebar, dashboard (files, scores, recent activity), upload page with preview, health report page (score, problem cards, per-column table, small charts).
4. Tests for auth, upload limits and profiler counts using `data/samples/`.

Acceptance: a new user signs up, uploads the sample file and sees correct problem counts; a second user cannot see that file.
