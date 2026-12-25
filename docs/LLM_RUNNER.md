# Running the real LLM experiment (RQ6)

**No `make`? On Windows use `py tasks.py <task>` (macOS/Linux: `python3 tasks.py <task>`).** Every `make X` below has the same name there:
`py tasks.py test`, `llm-smoke`, `llm-selftest --model <id>`, `llm-dry --model <id>`, `llm-trial --model <id>`, `llm-run --model <id>`,
`llm-summary [--dir results/llm]`, `paper`. Extra runner options go in `--args "--max-calls 300"`.
Install Python 3.12 from python.org first (tick "Add python.exe to PATH"). Only `paper` needs extra packages:
`py -m pip install -r requirements-paper.txt`.

**Windows note:** the sandbox's *memory* limit uses a Linux/macOS feature and is skipped on Windows; the time limit and the code allowlist
still apply. For the strongest isolation use WSL (`wsl --install`, then `sudo apt install python3 make git`, and keep the project in the Linux home folder).

The runner compares five systems on real benchmark tables, using a real LLM, and writes the numbers that fill Table VI of the paper.
It uses only the Python standard library. It was tested offline with a mock provider (62 tests); the live API calls are exactly
the part you must run on your own computer, because they need your API key and internet.

## 1. Get the data
Follow `data/raw/README.md` (Hospital, Beers, Flights from the Raha repository).

## 2. Get a key and choose a model
- Cloud: create an API key in Google AI Studio and set it in your terminal (do not put it in files or commit it):
  - macOS/Linux: `export GEMINI_API_KEY="your-key"`
  - Windows PowerShell (saved for your user, key not stored in command history; `tasks.py` finds it without restarting):
    `$k = Read-Host 'Paste key' -AsSecureString; [Environment]::SetEnvironmentVariable('GEMINI_API_KEY', [System.Net.NetworkCredential]::new('', $k).Password, 'User')`
  - **Never paste your key into a chat (Antigravity, Claude or anywhere else).** If you did, delete that key in Google AI Studio and create a new one.
- Pick a **current model id from Google AI Studio's model list** (model names change; do not guess). Use the same model for every system.
- Local (free, private): install Ollama, run `ollama pull <model>`, then use `--provider openai --base-url http://localhost:11434/v1 --model <model>`.

## 3. Check everything before spending quota
```bash
make llm-selftest MODEL=<model-id>      # one tiny request: checks key, model and connection
make llm-dry MODEL=<model-id>           # prints how many API calls the full run needs
```
A full run (3 benchmark datasets + the synthetic table, 5 repeats) needs about 265 calls: the direct-edit baseline is run once per dataset
(it does not depend on the sampled rows) and the planner 5 times. If your key allows 500 calls a day, use `--args "--min-interval 4 --max-calls 450"`.
If a quota or budget is reached the runner stops cleanly; run the same command again later and it continues from the cache.
To cut cost: `--chunk 50`, `--max-rows 500`, `--repeats 3`, or `--max-calls N` (the run stops safely when the budget is used up).
Responses are cached in `results/llm_cache/`, so a repeated or interrupted run costs nothing for finished calls.

Free-tier quotas limit requests per minute: add `--args "--min-interval 4"` (about 15 calls a minute). The runner also waits and retries on rate-limit replies.
If the dirty and clean files spell their column headers differently (Hospital and Beers do), cells are matched by column position automatically and a note is stored in the summary.

## 4. Run
```bash
make llm-trial MODEL=<model-id>         # 1 dataset, 200 rows, 1 repeat: a quick look at real behaviour
make llm-run   MODEL=<model-id>         # full run -> results/llm/ and results/llm_results.json
make llm-summary                        # plain-language summary: who won where, planner problems, McNemar
make paper                              # Table VI and the abstract sentence update automatically
```

## 5. What the systems are
| Name | What it does |
|---|---|
| `direct_edit` | Sends the table in chunks and accepts the rows the model returns (baseline) |
| `codegen_auto` | The model writes functions; every valid one is applied |
| `codegen_contracts` | Same, but a function must pass its own examples first |
| `guard` | Plus guardrails G1-G8; a flagged step is rejected |
| `review` | Plus guardrails; a flagged step is decided by a simulated reviewer using the answer key (`--reviewer-accuracy 0.8` adds mistakes). An upper bound, as the paper says |

All LLM systems get the same cautionary rules, temperature 0 and the same model. The planner sees only a column summary and 20 sample rows;
each repeat changes which rows are sampled. The answer key (`clean.csv`) is never in any prompt.

## 6. Read the results honestly
- Report what you get, even if AuditClean does not win everywhere. Look at `runs.jsonl` for `plan.issues` (invalid JSON, rejected code, unknown columns).
- Flights has ambiguous ground truth: report it separately. Public benchmarks may be in the model's training data: run the `synthetic` dataset too
  (`--datasets hospital beers flights synthetic`).
- `mcnemar_repeat0` compares systems on repeat 0 per cell, with Holm correction across datasets.
- Never report mock-provider output: `make llm-smoke` writes to `results/llm_mock/` and the paper builder ignores it.

## 7. Safety notes
LLM-written code runs only through an AST allowlist and an isolated subprocess with time and memory limits (Linux/macOS; on Windows use WSL or Docker).
Do not run the direct-edit baseline on sensitive data: it sends the table to the provider.
