# Antigravity prompt: run the tests and the real LLM experiment

Before you start in Google Antigravity: open the repository as the workspace, set your key in the terminal that Antigravity uses
(Windows PowerShell: `$env:GEMINI_API_KEY="..."`; macOS/Linux: `export GEMINI_API_KEY="..."`), keep the terminal and review policies on
"ask", and use Planning mode. Have your **model id** ready (copy it from the model list in Google AI Studio). Then paste everything below, or run the workflow `/6-run-experiments`.

```
You are helping me RUN and REPORT the tests and experiments of my final-year project, AuditClean. The open workspace is the repository. First read AGENTS.md, docs/LLM_RUNNER.md and paper/TODO_BEFORE_SUBMISSION.md. Your job is to run commands and report facts. Do not change the science.

In this prompt TASK means: `py tasks.py` on Windows, `python3 tasks.py` on macOS/Linux (a cross-platform runner; no `make` needed).

RULES
1. Never print, echo, log or write my API key. It must already be in my terminal environment as GEMINI_API_KEY. If it is missing, stop and tell me how to set it.
2. Do not edit anything in libs/, experiments/, tests/, paper/build_paper.py or the results/*.json files. If a command fails, show me the full error, propose a fix, and wait for my approval before changing any code. Never weaken a test to make it pass.
3. Never invent, estimate or hand-edit a number. Every number in your report must come from a file that a command produced.
4. Ask before running any command that is not on this list: TASK test | llm-smoke | llm-selftest --model <id> | llm-dry --model <id> | llm-trial --model <id> | llm-run --model <id> | llm-summary [--dir <dir>] | paper; git clone; copy/cp; dir/ls; py --version / python3 --version. The only package install allowed is `pip install -r requirements-paper.txt`, and only after I say yes (needed just for the paper step).
5. Ask me for the model id. Do not choose one yourself.
6. Stop at every GATE and wait for my reply.

STEPS
1. Environment: report the OS and the Python version. If neither py nor python3 works, stop and tell me to install Python 3.12 from python.org (tick "Add python.exe to PATH"). If I am on Windows, tell me that the memory limit for sandboxed code is not enforced there (the time limit and the code allowlist still are) and ask me to confirm before continuing.
2. Run TASK test. Report passed/failed counts (I expect 68 tests, all OK). If anything fails: GATE.
3. Run TASK llm-smoke (offline mock run, labelled MOCK). Report that it finished.
4. Data: get https://github.com/BigDaMa/raha OUTSIDE this repository (git clone; if git is missing, ask me to download the ZIP from GitHub). Inspect its real folder layout, then copy the hospital, flights and beers datasets (dirty.csv and clean.csv) into data/raw/<name>/. Report the layout you found and the row and column counts of each file. Never commit data/raw.
5. Run TASK llm-selftest --model <id>. Report the reply or the full error. If it fails: GATE.
6. Run TASK llm-dry --model <id>. Report the planned number of API calls (about 265 expected). GATE: wait for my OK. My key allows about 500 calls a day, so pass --args "--min-interval 4 --max-calls 450" to the trial and the full run.
7. Run TASK llm-trial --model <id>, then TASK llm-summary --dir results/llm_trial. GATE: show me the summary and anything odd (planner issues, invalid direct-edit chunks).
8. After my OK, run TASK llm-run --model <id> (add --args if I gave a budget). If it stops on a budget or a rate limit, tell me; it can be resumed because responses are cached.
9. Run TASK llm-summary, then (after asking about the package install if needed) TASK paper. Confirm the paper rebuilt without errors and that Table VI no longer shows TBD.
10. Write results/RUN_REPORT.md containing: environment; each command with its exit status; the test count; data layout and sizes; API calls and cache hits; the per-dataset result table copied from the summary; planner issue counts; direct-edit invalid chunks; the McNemar lines; anything unusual; and the list of files produced. State facts only. Do not say whether the results support the paper.
11. End with a 10-line summary in chat and list which yellow placeholders remain in the paper.
```
