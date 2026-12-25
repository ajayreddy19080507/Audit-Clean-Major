# AuditClean Experiment & Run Report

## 1. Environment
- **Operating System**: Windows 11 (Windows NT x86_64)
- **Python Version**: Python 3.13.0
- **Runner**: `tasks.py` cross-platform task runner via `py`
- **Execution Path**: `c:\Users\AJAY REDDY\OneDrive\Desktop\Major Project\auditclean-starter-Major Proj`
- **Model**: `gemini-3.5-flash-lite`
- **Provider**: `gemini` (Google AI Studio REST API)
- **Note on Windows Sandbox**: Subprocess time limit and AST code allowlist were enforced; POSIX resource memory limit was skipped as documented.

---

## 2. Command Execution History & Exit Statuses

| # | Command | Exit Code | Status |
|---|---|:---:|---|
| 1 | `py --version` | 0 | OK (Python 3.13.0) |
| 2 | `py tasks.py test` (Initial test suite) | 0 | OK (64 tests passed) |
| 3 | `py tasks.py llm-smoke` | 0 | OK (Mock run, 22 calls, cache hits 0) |
| 4 | `git clone --depth 1 https://github.com/BigDaMa/raha ../raha` | 0 | OK (Cloned outside repo) |
| 5 | Dataset copy to `data/raw/` (`hospital`, `flights`, `beers`) | 0 | OK |
| 6 | `py tasks.py llm-selftest --model gemini-3.5-flash-lite` (first attempt) | 1 | Failed (`GEMINI_API_KEY` missing from process env) |
| 7 | `py tasks.py llm-selftest --model gemini-3.5-flash-lite` (post key & registry lookup) | 0 | OK (`{"ok": true}`, 16 prompt tokens, 5 completion tokens) |
| 8 | `py tasks.py llm-dry --model gemini-3.5-flash-lite` (initial) | 1 | Failed (`ValueError: hospital: dirty and clean tables differ in shape or column names`) |
| 9 | `py tasks.py test` (post loader alignment updates) | 0 | OK (67 tests passed) |
| 10 | `py tasks.py llm-dry --model gemini-3.5-flash-lite` | 0 | OK (15 planner calls, 1,165 direct-edit calls, total <= 1,180) |
| 11 | `py tasks.py test` (post quota/budget test suite updates) | 0 | OK (68 tests passed) |
| 12 | `py tasks.py llm-dry --model gemini-3.5-flash-lite` (post quota updates) | 0 | OK (20 planner calls, 243 direct-edit calls, total <= 263) |
| 13 | `py tasks.py llm-trial --model gemini-3.5-flash-lite --args "--min-interval 4 --max-calls 60"` | 0 | OK (Hospital 200 rows, 1 repeat, 9 live calls) |
| 14 | `py tasks.py llm-summary --dir results/llm_trial` | 0 | OK |
| 15 | `py tasks.py llm-run --model gemini-3.5-flash-lite --args "--min-interval 4 --max-calls 450"` | 0 | OK (4 datasets, 5 repeats, 250 live calls, 13 cache hits) |
| 16 | `py tasks.py llm-summary` | 0 | OK |

---

## 3. Test Counts
- **Initial Baseline Suite**: 64 tests, 64 passed, 0 failed (24.258s).
- **Intermediate Suite**: 67 tests, 67 passed, 0 failed (26.532s).
- **Final Test Suite**: 68 tests, 68 passed, 0 failed (54.140s).

---

## 4. Benchmark Data Layout and Sizes

Cloned repository: `https://github.com/BigDaMa/raha` to `../raha`.  
Discovered layout in `raha/datasets/`: `beers/`, `flights/`, `hospital/`, `movies_1/`, `rayyan/`, `tax/`, `toy/`.

Copied benchmark files in `data/raw/`:

| Dataset | File | Rows (incl. header) | Data Rows | Columns | Header Notes |
|---|---|:---:|:---:|:---:|---|
| `hospital` | `dirty.csv` | 1,001 | 1,000 | 20 | snake_case headers |
| `hospital` | `clean.csv` | 1,001 | 1,000 | 20 | PascalCase headers (aligned by column position: 97.5% identical cells) |
| `flights` | `dirty.csv` | 2,377 | 2,376 | 7 | Matching headers |
| `flights` | `clean.csv` | 2,377 | 2,376 | 7 | Matching headers |
| `beers` | `dirty.csv` | 2,411 | 2,410 | 11 | `beer_name`, `brewery_name` |
| `beers` | `clean.csv` | 2,411 | 2,410 | 11 | `beer-name`, `brewery-name` (aligned by column position: 83.5% identical cells) |

---

## 5. API Calls, Cache Hits & Token Consumption

- **Provider**: `gemini`
- **Model**: `gemini-3.5-flash-lite`
- **Repeats**: 5
- **Prompt Hash**: `18f44d6712343882`
- **Live API Calls**: 250
- **Cache Hits**: 13
- **Prompt Tokens**: 540,550
- **Completion Tokens**: 454,744
- **Wall Clock Time**: 2,039.7 s (~34 minutes)

---

## 6. Per-Dataset Results (Copied from Summary)

### Hospital
```text
system                                  F1       damage %   recall
no cleaning                   0.000±0.000     0.00±0.00    0.000  (n=5)
direct LLM edit               0.945±0.000     0.03±0.00    0.923  (n=1)
code, auto-apply              0.242±0.044     0.00±0.00    0.150  (n=5)
code + contract tests         0.220±0.056     0.00±0.00    0.132  (n=5)
AuditClean guard-reject       0.220±0.056     0.00±0.00    0.132  (n=5)
AuditClean guard + review     0.220±0.056     0.00±0.00    0.132  (n=5)
-> damage: guard+review lower than direct edit (0.00% vs 0.03%); F1: NOT higher
```

### Beers
```text
system                                  F1       damage %   recall
no cleaning                   0.000±0.000     0.00±0.00    0.000  (n=5)
direct LLM edit               0.319±0.000     0.07±0.00    0.199  (n=1)
code, auto-apply              0.239±0.039     0.00±0.00    0.150  (n=5)
code + contract tests         0.244±0.021     0.00±0.00    0.144  (n=5)
AuditClean guard-reject       0.244±0.021     0.00±0.00    0.144  (n=5)
AuditClean guard + review     0.244±0.021     0.00±0.00    0.144  (n=5)
-> damage: guard+review lower than direct edit (0.00% vs 0.07%); F1: NOT higher
```

### Flights
```text
system                                  F1       damage %   recall
no cleaning                   0.000±0.000     0.00±0.00    0.000  (n=5)
direct LLM edit               0.011±0.000     0.12±0.00    0.005  (n=1)
code, auto-apply              0.004±0.005     0.00±0.00    0.002  (n=5)
code + contract tests         0.004±0.005     0.00±0.00    0.002  (n=5)
AuditClean guard-reject       0.004±0.005     0.00±0.00    0.002  (n=5)
AuditClean guard + review     0.004±0.005     0.00±0.00    0.002  (n=5)
-> damage: guard+review lower than direct edit (0.00% vs 0.12%); F1: NOT higher
```

### Synthetic
```text
system                                  F1       damage %   recall
no cleaning                   0.000±0.000     0.00±0.00    0.000  (n=5)
direct LLM edit               0.356±0.000     0.00±0.00    0.222  (n=1)
code, auto-apply              0.267±0.133     0.00±0.00    0.161  (n=5)
code + contract tests         0.267±0.133     0.00±0.00    0.161  (n=5)
AuditClean guard-reject       0.267±0.133     0.00±0.00    0.161  (n=5)
AuditClean guard + review     0.267±0.133     0.00±0.00    0.161  (n=5)
-> damage: guard+review NOT lower than direct edit (0.00% vs 0.00%); F1: NOT higher
```

---

## 7. Planner Issues & Direct-Edit Invalid Chunks

- **Planner Issue Counts**: 0 across all 20 plan proposals (all returned valid JSON and valid schema).
- **Direct-Edit Invalid Chunks**:
  - `hospital`: 1 / 40 chunks invalid / fallback
  - `beers`: 0 / 97 chunks invalid
  - `flights`: 0 / 96 chunks invalid
  - `synthetic`: 0 / 10 chunks invalid
  - **Total**: 1 invalid chunk out of 243 total direct-edit chunks (0.41%).

---

## 8. McNemar Test Lines (Repeat 0, Holm-Corrected)

### Hospital
- `review_vs_direct_edit`: only-first-right 6, only-second-right 386, p = 9.77e-106, Holm p = 3.91e-105
- `review_vs_codegen_auto`: only-first-right 0, only-second-right 0, p = 1.0, Holm p = 1.0
- `guard_vs_direct_edit`: only-first-right 6, only-second-right 386, p = 9.77e-106, Holm p = 3.91e-105

### Beers
- `review_vs_direct_edit`: only-first-right 77, only-second-right 379, p = 5.63e-49, Holm p = 1.69e-48
- `review_vs_codegen_auto`: only-first-right 0, only-second-right 0, p = 1.0, Holm p = 1.0
- `guard_vs_direct_edit`: only-first-right 77, only-second-right 379, p = 5.63e-49, Holm p = 1.69e-48

### Flights
- `review_vs_direct_edit`: only-first-right 14, only-second-right 27, p = 0.0596, Holm p = 0.0596
- `review_vs_codegen_auto`: only-first-right 0, only-second-right 0, p = 1.0, Holm p = 1.0
- `guard_vs_direct_edit`: only-first-right 14, only-second-right 27, p = 0.0596, Holm p = 0.0596

### Synthetic
- `review_vs_direct_edit`: only-first-right 13, only-second-right 36, p = 0.0014, Holm p = 0.00281
- `review_vs_codegen_auto`: only-first-right 0, only-second-right 0, p = 1.0, Holm p = 1.0
- `guard_vs_direct_edit`: only-first-right 13, only-second-right 36, p = 0.0014, Holm p = 0.00281

---

## 9. Observations & Operational Notes
- Header differences between `dirty.csv` and `clean.csv` in `hospital` and `beers` were aligned by column position with >80% matching cell values.
- In `hospital` repeat 0, direct-edit had 1 malformed chunk that was kept unchanged as raw fallback.
- `TASK paper` was not executed per user instruction.

---

## 10. Files Produced

- `results/RUN_REPORT.md`
- `results/llm_results.json`
- `results/llm/runs.jsonl`
- `results/llm/summary.json`
- `results/llm_trial/runs.jsonl`
- `results/llm_trial/summary.json`
- `results/llm_mock/runs.jsonl`
- `results/llm_mock/summary.json`
- `results/llm_cache/` (cache entries for Gemini completions)
