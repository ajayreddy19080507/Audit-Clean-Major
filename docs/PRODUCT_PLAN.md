# AuditClean: Product Plan

*Product first. The research paper is a smaller add-on built on the same code.*

## 1. What it is
AuditClean is a web app that helps people clean messy spreadsheets with AI. It finds the problems, suggests fixes in plain English, shows a preview, and lets you undo anything.

## 2. Who uses it
Anyone with messy Excel or CSV files: a college office (student records), a small shop (customer lists), a clinic (patient lists), an HR team.

## 3. The demo story (college office)
A clerk has `students.xlsx` with 5,000 rows. It has duplicates, dates in three formats, phone numbers in different styles, department names spelled many ways ("CSE", "Comp Sci", "Computer Science") and empty marks.

1. The clerk logs in and uploads the file.
2. The health report says: quality score 54/100, with the problems listed by type.
3. The clean workspace suggests fixes, such as "Make all dates DD-MM-YYYY. This will change 1,204 cells."
4. The clerk checks each preview, approves the safe fixes, skips a risky one, and undoes one mistake.
5. The clerk saves the approved steps as a recipe called "Monthly student cleanup".
6. Next month, the clerk uploads the new file, applies the recipe, and checks the preview.
7. The clerk downloads the cleaned Excel file and a "what we changed" report.

## 4. The screens

| Screen | What the user does and sees |
|---|---|
| **Login** | Sign up and log in with email and password. Each person sees only their own files. |
| **Dashboard** | Files with their quality scores, problems fixed this month, recent activity, saved recipes, and a big Upload button. |
| **Upload** | Drag and drop a CSV or Excel file. Checks type and size, and shows the first rows so the user can confirm the headers. |
| **Health report** | Quality score (0 to 100), problem cards (empty cells, duplicates, mixed formats, spelling variants, outliers, wrong types), a table of every column with small charts, and a "Fix this" button on each problem. |
| **Clean workspace** | AI suggestions as cards: plain-English title, "will change N cells", risk label (Safe, Check, Risky), and a before and after preview. Approve or Skip. A chat box for requests like "make phone numbers 10 digits". A version history with Undo and "Go back to version 3". |
| **Recipes** | Save approved steps as a named recipe. A library of recipes. Apply a recipe to a new file: it checks the columns match, shows a preview, then runs. Edit or delete recipes. |
| **Export and report** | Download the cleaned file (CSV or Excel). Download a report (PDF): before and after score, every step with cell counts, five example changes per step, who approved what and when. |
| **Settings** (small) | Choose the AI model, see the privacy note ("the AI sees only column summaries and a few sample rows"), light or dark theme. |

## 5. Must-have and nice-to-have
**Must-have:** login, dashboard, upload, health report, AI suggestions, preview, approve and skip, undo and versions, recipes, CSV and Excel export, PDF report.
**Nice-to-have:** chat requests, charts everywhere, dark mode, sharing recipes with a teammate, multi-sheet Excel, scheduled recipes, Google sign-in.

## 6. How it works inside (simple)
- The AI never edits your data directly. It writes a small fix, and the app tests it on a copy.
- The app shows a preview and flags risky fixes (too many cells, new values invented, wrong column touched).
- Only after you approve does the fix change the data. Every change is saved as a version, so undo is exact.
- The AI sees only a summary of each column and a few sample rows, not your whole file.
- Everything is written to an activity log that cannot be quietly edited.

## 7. Tools
React + TypeScript (screens), Python + FastAPI (server), pandas (data work), SQLite or PostgreSQL (database), Gemini or another AI model, Docker. Built with Google Antigravity using the phase prompts in `.agents/workflows/`.

## 8. Build order

| Phase | When | You build | You can demo when it is done |
|---|---|---|---|
| 1 | Oct | Login, dashboard, upload, health report | Upload a file and see its health report |
| 2 | Nov | AI suggestions, preview, approve, undo | Clean a file from start to finish |
| 3 | Dec | Recipes, export, report | The full college story, including the recipe on a second file |
| 4 | Jan | Polish, tests, docs, demo data, Docker | A finished product for the viva |
| 5 | Jan to Feb | Research add-on: experiments and paper | Evidence for the IEEE paper |
| Final | Mar | Project report, demo video, viva practice | |

Do not start phase 5 until phases 1 to 4 work.

## 9. What examiners look for, and how this meets it
A real problem (messy data costs everyone time). Working software (the 7-step story runs live). A clean interface (the screens above). Complete features (login to report). Testing (unit, integration, end-to-end). Documentation (README, user manual, demo script). Security (login, upload limits, safe execution of AI code). Something new (the preview, safety checks and exact undo). A bonus (an IEEE paper).

## 10. Where the paper fits
The paper is a small add-on. It measures one extra thing: how many correct cells a cleaning tool accidentally breaks, with and without our safety checks. It uses the same code and is written in phase 5. `PAPER_PLAN.md` has the details.
