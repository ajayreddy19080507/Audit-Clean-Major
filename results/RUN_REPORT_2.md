# AuditClean Supplemental Experiments & Run Report (Report 2)

## 1. Environment & Setup
- **Operating System**: Windows 11 (Windows NT x86_64)
- **Python Version**: Python 3.13.0
- **Runner**: `tasks.py` cross-platform task runner via `py`
- **Execution Path**: `c:\Users\AJAY REDDY\OneDrive\Desktop\Major Project\auditclean-starter-Major Proj`
- **Remote Model**: `gemini-3.5-flash-lite` (Provider: `gemini`)
- **Local Model**: `llama3.2:3b` via Ollama (Provider: `openai` compatible endpoint at `http://localhost:11434/v1`)
- **Pre-run Test Baseline**: `py tasks.py test` passed 68/68 tests (26.4 s).

---

## 2. Benchmark Datasets Layout & Sizes

Benchmark datasets added from `../raha/datasets/` into `data/raw/`:

| Dataset | File | Total Rows (incl. Header) | Data Rows | Columns | Source / Layout Notes |
|---|---|:---:|:---:|:---:|---|
| `rayyan` | `dirty.csv` | 1,001 | 1,000 | 11 | Copied from `../raha/datasets/rayyan/` |
| `rayyan` | `clean.csv` | 1,001 | 1,000 | 11 | Copied from `../raha/datasets/rayyan/` |
| `movies` | `dirty.csv` | 7,391 | 7,390 | 17 | Copied from `../raha/datasets/movies_1/` |
| `movies` | `clean.csv` | 7,391 | 7,390 | 17 | Copied from `../raha/datasets/movies_1/` |

### Rayyan Ground Truth Cell Breakdown
- **Total Cells**: 11,000 (1,000 rows × 11 columns)
- **Erroneous Cells**: 948 (8.62%)
- **Correct Cells**: 10,052 (91.38%)

---

## 3. Experiment A: Repeated Direct-Editing Baseline

### Objective & Configuration
- Evaluate `direct_edit` across 3 distinct repeats on `hospital`, `beers`, `flights`, and `synthetic` to measure variance and confirm baseline stability.
- Settings: `--systems direct_edit --repeats 3 --direct-repeats 3 --min-interval 4 --max-calls 450 --out results/llm_direct_rep`.

### Execution
1. **Dry Run**:
   - Command: `py tasks.py llm-dry --model gemini-3.5-flash-lite --args "--systems direct_edit --datasets hospital beers flights synthetic --repeats 3 --direct-repeats 3"`
   - Exit Code: 0 (OK)
   - Planned Calls: 729 total (243 cached from single-repeat baseline, 486 new).
2. **Execution**:
   - Command: `py tasks.py llm-run --model gemini-3.5-flash-lite --args "--systems direct_edit --datasets hospital beers flights synthetic --repeats 3 --direct-repeats 3 --min-interval 4 --max-calls 450 --out results/llm_direct_rep"`
   - Exit Code: 0 (OK)
   - Metrics: 83 live API calls, 646 cache hits, 1,381,959 prompt tokens, 1,315,585 completion tokens, 1,759.6 s wall-clock time (~29.3 minutes).

### Summary Results (`py tasks.py llm-summary --dir results/llm_direct_rep`)

| Dataset | System | F1 | Recall | Damage % | Invalid / Unchanged Chunks |
|---|---|:---:|:---:|:---:|:---:|
| `hospital` | `direct_edit` | 0.946 ± 0.011 | 0.928 | 0.02 ± 0.01% | 3 / 120 chunks kept unchanged |
| `beers` | `direct_edit` | 0.318 ± 0.003 | 0.199 | 0.08 ± 0.02% | 0 / 291 chunks kept unchanged |
| `flights` | `direct_edit` | 0.010 ± 0.001 | 0.005 | 0.12 ± 0.00% | 2 / 288 chunks kept unchanged |
| `synthetic` | `direct_edit` | 0.365 ± 0.006 | 0.229 | 0.00 ± 0.00% | 0 / 30 chunks kept unchanged |

---

## 4. Experiment B: Local Weaker Model (`llama3.2:3b`)

### Configuration & Infrastructure Modifications
- Model: `llama3.2:3b` via Ollama local server (`http://localhost:11434/v1`).
- Code modification (User-approved exception): In `experiments/llm/providers.py`, `post_json` default HTTP timeout was increased from 120 s to 900 s, then to 1,800 s to accommodate slow CPU inference.

### B3a. Synthetic Test Run (2 Repeats)
- Command:
  ```powershell
  $env:PYTHONPATH="libs;."
  py -m experiments.llm.run_llm --provider openai --base-url http://localhost:11434/v1 --model llama3.2:3b --datasets synthetic --systems noop codegen_auto codegen_contracts guard review --repeats 2 --out results/llm_local_test --cache-dir results/llm_local_cache
  ```
- Exit Code: 0 (OK)
- Performance: 2 live calls, 0 cache hits, 5,082 prompt tokens, 1,112 completion tokens, 670.9 s wall-clock time.
- Planner Validation: 0 invalid JSON schema errors, 0 rejected syntax errors, 0 unknown columns.
- Results (`py tasks.py llm-summary --dir results/llm_local_test`):
  - `noop`: F1 0.000 ± 0.000, recall 0.000, damage 0.00%
  - `codegen_auto`: F1 0.101 ± 0.101, recall 0.064, damage 0.00%
  - `codegen_contracts`: F1 0.000 ± 0.000, recall 0.000, damage 0.00% (in repeat 1, the step was rejected by contract test `contract:mismatch`)
  - `guard`: F1 0.000 ± 0.000, recall 0.000, damage 0.00%
  - `review`: F1 0.000 ± 0.000, recall 0.000, damage 0.00%
  - McNemar test `review_vs_codegen_auto`: only-first-right 0, only-second-right 0, p = 1.0, Holm p = 1.0.

### B3b. Local Pilot Run (`synthetic`, `flights`, `beers`)
- Command:
  ```powershell
  $env:PYTHONPATH="libs;."
  py -m experiments.llm.run_llm --provider openai --base-url http://localhost:11434/v1 --model llama3.2:3b --datasets synthetic flights beers --systems noop codegen_auto codegen_contracts guard review --repeats 5 --out results/llm_local --cache-dir results/llm_local_cache
  ```
- Status: Interrupted / Stopped as partial pilot per user decision.
- Execution Log Facts:
  - Synthetic repeats 0 and 1 hit cache; repeats 2, 3, and 4 completed and were written to cache.
  - Flights repeat 0 completed (prompt: 2,540 tokens, valid plan).
  - Flights repeat 1 exceeded the 1,800 s HTTP socket timeout during CPU inference due to repetitive token loops.
  - Summary check: `py tasks.py llm-summary --dir results/llm_local` returned `FileNotFoundError` because `run_llm.py` generates `summary.json` at process termination. Per user instruction, results were recorded as a finished partial pilot without code edits.

---

## 5. Experiment C: Recall Tuning on Rayyan and Movies

### Settings Evaluated
- Tuning restricted exclusively to `rayyan` and `movies` (never touching `hospital`, `beers`, `flights`, or `synthetic`).
- **Setting A (Default)**: $k = 20$, $\text{max\_steps} = 10$, $\text{min\_interval} = 4$, 3 repeats, systems: `codegen_contracts`, `guard`, `review`.
- **Setting B (Alternative)**: $k = 50$, $\text{max\_steps} = 15$, $\text{min\_interval} = 4$, 3 repeats, systems: `codegen_contracts`, `guard`, `review`.

### Execution
1. **Setting A Run**:
   - Command: `py tasks.py llm-run --model gemini-3.5-flash-lite --args "--datasets rayyan movies --systems codegen_contracts guard review --repeats 3 --min-interval 4 --out results/llm_dev_default"`
   - Exit Code: 0 (OK)
   - Metrics: 6 live API calls, 0 cache hits, 46,594 prompt tokens, 1,920 completion tokens, 71.5 s.
2. **Setting B Run**:
   - Command: `py tasks.py llm-run --model gemini-3.5-flash-lite --args "--datasets rayyan movies --systems codegen_contracts guard review --repeats 3 --k-sample 50 --max-steps 15 --min-interval 4 --out results/llm_dev_k50"`
   - Exit Code: 0 (OK)
   - Metrics: 6 live API calls, 0 cache hits, 80,881 prompt tokens, 2,531 completion tokens, 86.5 s.

### Side-by-Side Comparison

| Dataset | Configuration | System | F1 | Recall | Damage % |
|---|---|---|:---:|:---:|:---:|
| `rayyan` | Default ($k=20, \text{steps}=10$) | `codegen_contracts` | 0.000 ± 0.000 | 0.000 | 1.41 ± 0.16% |
| `rayyan` | Default ($k=20, \text{steps}=10$) | `guard` | 0.000 ± 0.000 | 0.000 | 1.37 ± 0.19% |
| `rayyan` | Default ($k=20, \text{steps}=10$) | `review` | 0.000 ± 0.000 | 0.000 | 1.37 ± 0.19% |
| `rayyan` | Alternative ($k=50, \text{steps}=15$) | `codegen_contracts` | 0.000 ± 0.000 | 0.000 | 0.81 ± 0.57% |
| `rayyan` | Alternative ($k=50, \text{steps}=15$) | `guard` | 0.000 ± 0.000 | 0.000 | 0.81 ± 0.57% |
| `rayyan` | Alternative ($k=50, \text{steps}=15$) | `review` | 0.000 ± 0.000 | 0.000 | 0.81 ± 0.57% |
| `movies` | Default ($k=20, \text{steps}=10$) | `codegen_contracts` | 0.002 ± 0.003 | 0.001 | 0.00 ± 0.00% |
| `movies` | Default ($k=20, \text{steps}=10$) | `guard` | 0.002 ± 0.003 | 0.001 | 0.00 ± 0.00% |
| `movies` | Default ($k=20, \text{steps}=10$) | `review` | 0.002 ± 0.003 | 0.001 | 0.00 ± 0.00% |
| `movies` | Alternative ($k=50, \text{steps}=15$) | `codegen_contracts` | 0.006 ± 0.005 | 0.003 | 0.00 ± 0.00% |
| `movies` | Alternative ($k=50, \text{steps}=15$) | `guard` | 0.006 ± 0.005 | 0.003 | 0.00 ± 0.00% |
| `movies` | Alternative ($k=50, \text{steps}=15$) | `review` | 0.006 ± 0.005 | 0.003 | 0.00 ± 0.00% |

### Step C5 Status
- Step C5 was skipped per explicit user decision. `results/llm_tuned` does not exist.

---

## 6. Read-Only Investigation: Rayyan Codegen Contracts

### Step Summary Table (`runs.jsonl`)

| Folder | Repeat | Step Title | Targets | Flags | Changed | Fixed | Broken | Applied / Rejection Reason |
|---|:---:|---|---|:---:|:---:|:---:|:---:|---|
| `dev_default` | 0 | Standardize article_language values | `article_language` | None | 121 | 0 | 121 | Applied (`contract_ok=True`) |
| `dev_default` | 0 | Clean ISSN format errors like month prefixes | `journal_issn` | None | 24 | 0 | 13 | Applied (`contract_ok=True`) |
| `dev_default` | 1 | Normalize article_language values | `article_language` | None | 119 | 0 | 119 | Applied (`contract_ok=True`) |
| `dev_default` | 1 | Clean up ISSN format | `journal_issn` | None | 45 | 0 | 45 | Applied (`contract_ok=True`) |
| `dev_default` | 2 | Normalize article_language values | `article_language` | None | 127 | 0 | 127 | Applied (`contract_ok=True`) |
| `dev_k50` | 0 | Normalize Article Language to lowercase standard code | `article_language` | None | 121 | 0 | 121 | Applied (`contract_ok=True`) |
| `dev_k50` | 1 | Normalize article_language casing | `article_language` | None | 118 | 0 | 118 | Applied (`contract_ok=True`) |
| `dev_k50` | 1 | Strip trailing extraneous text from journal_issn | `journal_issn` | None | 5 | 0 | 5 | Applied (`contract_ok=True`) |
| `dev_k50` | 2 | Extract clean ISSN | `journal_issn` | None | None | None | None | Rejected (`contract:runtime` - `NameError: name 're' is not defined`) |

### Sampled Broken Cells (8 Examples per Damaging Step, Seed 0)

#### 1. `dev_default` Repeat 0 — Step: "Standardize article_language values" (121 broken)
- Row 903, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 369, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 812, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 929, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 429, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 29, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 268, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 533, `[article_language]`: `'ENG'` -> `'eng'` (clean: `'ENG'`)

#### 2. `dev_default` Repeat 0 — Step: "Clean ISSN format errors like month prefixes" (13 broken)
- Row 644, `[journal_issn]`: `'Jan-55'` -> `''` (clean: `'Jan-55'`)
- Row 990, `[journal_issn]`: `'Feb-65'` -> `''` (clean: `'Feb-65'`)
- Row 18, `[journal_issn]`: `'Jan-68'` -> `''` (clean: `'Jan-68'`)
- Row 434, `[journal_issn]`: `'Feb-65'` -> `''` (clean: `'Feb-65'`)
- Row 740, `[journal_issn]`: `'Apr-74'` -> `''` (clean: `'Apr-74'`)
- Row 690, `[journal_issn]`: `'Sep-60'` -> `''` (clean: `'Sep-60'`)
- Row 391, `[journal_issn]`: `'Feb-62'` -> `''` (clean: `'Feb-62'`)
- Row 235, `[journal_issn]`: `'Jan-47'` -> `''` (clean: `'Jan-47'`)

#### 3. `dev_default` Repeat 1 — Step: "Normalize article_language values" (119 broken)
- Row 910, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 369, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 816, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 963, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 429, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 29, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 268, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 533, `[article_language]`: `'ENG'` -> `'eng'` (clean: `'ENG'`)

#### 4. `dev_default` Repeat 1 — Step: "Clean up ISSN format" (45 broken)
- Row 652, `[journal_issn]`: `'1076-6294 (Print)     1076-6294'` -> `'1076-6294'` (clean: `'1076-6294 (Print)     1076-6294'`)
- Row 687, `[journal_issn]`: `'0021-9355 (Print)'` -> `'0021-9355'` (clean: `'0021-9355 (Print)'`)
- Row 29, `[journal_issn]`: `'15265161 (ISSN)'` -> `'15265161'` (clean: `'15265161 (ISSN)'`)
- Row 378, `[journal_issn]`: `'0098-4108 (Print)     0098-4108 (Linking)'` -> `'0098-4108'` (clean: `'0098-4108 (Print)     0098-4108 (Linking)'`)
- Row 754, `[journal_issn]`: `'0546-1766 (Print) 0546-1766'` -> `'0546-1766'` (clean: `'0546-1766 (Print) 0546-1766'`)
- Row 739, `[journal_issn]`: `'0195-6701 (Print) 0195-6701'` -> `'0195-6701'` (clean: `'0195-6701 (Print) 0195-6701'`)
- Row 654, `[journal_issn]`: `'1949-8349 (Print)     1949-8357'` -> `'1949-8349'` (clean: `'1949-8349 (Print)     1949-8357'`)
- Row 553, `[journal_issn]`: `'0301-620X (Print) 0301-620x'` -> `'0301-620X'` (clean: `'0301-620X (Print) 0301-620x'`)

#### 5. `dev_default` Repeat 2 — Step: "Normalize article_language values" (127 broken)
- Row 845, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 350, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 768, `[article_language]`: `'ENG'` -> `'eng'` (clean: `'ENG'`)
- Row 889, `[article_language]`: `'English; ABSTRACT LANGUAGE:English'` -> `'eng'` (clean: `'English; ABSTRACT LANGUAGE:English'`)
- Row 369, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 27, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 252, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 970, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)

#### 6. `dev_k50` Repeat 0 — Step: "Normalize Article Language to lowercase standard code" (121 broken)
- Row 903, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 369, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 812, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 929, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 429, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 29, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 268, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 533, `[article_language]`: `'ENG'` -> `'eng'` (clean: `'ENG'`)

#### 7. `dev_k50` Repeat 1 — Step: "Normalize article_language casing" (118 broken)
- Row 912, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 369, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 817, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 969, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 429, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 29, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 268, `[article_language]`: `'English'` -> `'eng'` (clean: `'English'`)
- Row 533, `[article_language]`: `'ENG'` -> `'eng'` (clean: `'ENG'`)

#### 8. `dev_k50` Repeat 1 — Step: "Strip trailing extraneous text from journal_issn" (5 broken)
- Row 710, `[journal_issn]`: `'09593985 (ISSN)'` -> `'09593985'` (clean: `'09593985 (ISSN)'`)
- Row 908, `[journal_issn]`: `'1053881X (ISSN)'` -> `'1053881X'` (clean: `'1053881X (ISSN)'`)
- Row 29, `[journal_issn]`: `'15265161 (ISSN)'` -> `'15265161'` (clean: `'15265161 (ISSN)'`)
- Row 154, `[journal_issn]`: `'00913960 (ISSN)'` -> `'00913960'` (clean: `'00913960 (ISSN)'`)
- Row 620, `[journal_issn]`: `'09663622 (ISSN)'` -> `'09663622'` (clean: `'09663622 (ISSN)'`)

### Damage Mechanism Breakdown
1. **Targeting Clean Conventions**: The LLM identified `'English'` and converted it to ISO lowercase `'eng'`, but the benchmark ground truth clean table intentionally retains `'English'` and `'ENG'`, rendering 100% of the modified cells as damaged.
2. **ISSN Cleansing Inconsistencies**: The LLM stripped descriptive parenthetical tags (e.g. `(Print)`, `(ISSN)`) or cleared month formats (e.g. `'Jan-55'`), whereas the ground truth benchmark clean dataset retains those exact strings.
3. **Missing Module Import**: In `dev_k50` Repeat 2, the generated code called `re.sub` without importing `re`, triggering a contract runtime failure (`contract:runtime: NameError: name 're' is not defined`), preventing any cells from being modified.

---

## 7. Complete List of Files to Send to Claude

The following files contain the primary experimental data and run reports for Experiments A, B, and C:

1. **Reports**:
   - `results/RUN_REPORT.md` (Initial baseline experiment run report)
   - `results/RUN_REPORT_2.md` (Supplemental experiments report: Experiments A, B, and C)

2. **Experiment A (Repeated Direct-Edit Baseline)**:
   - `results/llm_direct_rep/runs.jsonl`
   - `results/llm_direct_rep/summary.json`

3. **Experiment B (Local Model Pilot)**:
   - `results/llm_local_test/runs.jsonl`
   - `results/llm_local_test/summary.json`
   - `results/llm_local_cache/` (Raw cached planner requests and completions for `synthetic` r0–r4 and `flights` r0)

4. **Experiment C (Dev Recall Tuning on Rayyan & Movies)**:
   - `results/llm_dev_default/runs.jsonl`
   - `results/llm_dev_default/summary.json`
   - `results/llm_dev_k50/runs.jsonl`
   - `results/llm_dev_k50/summary.json`

5. **Top-level Results Files**:
   - `results/llm_results.json`

