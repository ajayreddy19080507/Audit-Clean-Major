# AuditClean Local Model Experiment Report (Report 3)

## 1. Environment & Setup
- **Operating System**: Windows 11 (Windows NT x86_64)
- **Python Version**: Python 3.13.0
- **Runner**: `tasks.py` cross-platform task runner via `py`
- **Execution Path**: `c:\Users\AJAY REDDY\OneDrive\Desktop\Major Project\auditclean-starter-Major Proj`
- **Model**: `llama3.2:3b` via Ollama local server (`http://localhost:11434/v1`)
- **Provider**: `openai` compatible endpoint (`OpenAICompatProvider`)
- **Approved Code Modification**: In `experiments/llm/providers.py` line 118, added `"max_tokens": 3000` to the `payload` dictionary inside `OpenAICompatProvider.complete`.
- **Pre-run Test Verification**: `py tasks.py test` passed all 68/68 tests (56.554 s).

---

## 2. Command Execution History & Performance

### 1. Dry Run
- **Command**:
  ```powershell
  $env:PYTHONPATH="libs;."
  py -m experiments.llm.run_llm --provider openai --base-url http://localhost:11434/v1 --model llama3.2:3b --datasets synthetic flights beers hospital --systems noop codegen_auto codegen_contracts guard review --repeats 5 --out results/llm_local_full --cache-dir results/llm_local_cache --dry-run
  ```
- **Exit Code**: 0 (OK)
- **Output**:
  ```text
  note: beers: headers differ between dirty and clean; aligned by column position (83.5% of cells identical); dirty headers used
  note: hospital: headers differ between dirty and clean; aligned by column position (97.5% of cells identical); dirty headers used
  planner calls: 20, direct-edit calls: 0, total <= 20 (cache hits are free)
  ```
- **Initial Cache Status**: 6 cached planner calls in `results/llm_local_cache/` (`synthetic` r0–r4, `flights` r0).
- **New Calls Needed**: Exactly 14 calls.

### 2. Execution Run
- **Command**:
  ```powershell
  $env:PYTHONPATH="libs;."
  py -m experiments.llm.run_llm --provider openai --base-url http://localhost:11434/v1 --model llama3.2:3b --datasets synthetic flights beers hospital --systems noop codegen_auto codegen_contracts guard review --repeats 5 --out results/llm_local_full --cache-dir results/llm_local_cache
  ```
- **Exit Code**: 0 (OK)
- **Metrics**:
  - Live API Calls: 14
  - Cache Hits: 6
  - Prompt Tokens: 48,337
  - Completion Tokens: 37,193
  - Total Wall-Clock Time: 12,104.9 s (~3.36 hours)
  - Timeouts / Interrupted Calls: 0 (All calls completed within the 30-minute threshold).

---

## 3. Results Summary (`py tasks.py llm-summary --dir results/llm_local_full`)

### Synthetic
| System | F1 | Recall | Damage % | $n$ |
|---|:---:|:---:|:---:|:---:|
| `no cleaning` (`noop`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `code, auto-apply` (`codegen_auto`) | 0.061 ± 0.081 | 0.036 | 0.00 ± 0.00% | 5 |
| `code + contract tests` (`codegen_contracts`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `AuditClean guard-reject` (`guard`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `AuditClean guard + review` (`review`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |

- McNemar test `review_vs_codegen_auto`: only-first-right 0, only-second-right 0, p = 1.0, Holm p = 1.0.

### Flights
| System | F1 | Recall | Damage % | $n$ |
|---|:---:|:---:|:---:|:---:|
| `no cleaning` (`noop`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `code, auto-apply` (`codegen_auto`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `code + contract tests` (`codegen_contracts`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `AuditClean guard-reject` (`guard`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `AuditClean guard + review` (`review`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |

- McNemar test `review_vs_codegen_auto`: only-first-right 0, only-second-right 0, p = 1.0, Holm p = 1.0.

### Beers
| System | F1 | Recall | Damage % | $n$ |
|---|:---:|:---:|:---:|:---:|
| `no cleaning` (`noop`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `code, auto-apply` (`codegen_auto`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `code + contract tests` (`codegen_contracts`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `AuditClean guard-reject` (`guard`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `AuditClean guard + review` (`review`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |

- McNemar test `review_vs_codegen_auto`: only-first-right 0, only-second-right 0, p = 1.0, Holm p = 1.0.

### Hospital
| System | F1 | Recall | Damage % | $n$ |
|---|:---:|:---:|:---:|:---:|
| `no cleaning` (`noop`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `code, auto-apply` (`codegen_auto`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `code + contract tests` (`codegen_contracts`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `AuditClean guard-reject` (`guard`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |
| `AuditClean guard + review` (`review`) | 0.000 ± 0.000 | 0.000 | 0.00 ± 0.00% | 5 |

- McNemar test `review_vs_codegen_auto`: only-first-right 0, only-second-right 0, p = 1.0, Holm p = 1.0.

---

## 4. Prompt Token Counts (First Planner Call)

| Dataset | Prompt Tokens | Status vs. 7,000 Threshold |
|---|:---:|---|
| `synthetic` | 2,546 | OK ($\le$ 7,000) |
| `flights` | 2,462 | OK ($\le$ 7,000) |
| `beers` | 3,110 | OK ($\le$ 7,000) |
| `hospital` | 2,050 | OK ($\le$ 7,000) |

- **Truncation Check**: All prompt token counts are well below 7,000 tokens (and within the model's 8,192 context limit). No prompts were truncated.

---

## 5. Planner Issues Breakdown

| Dataset | Total Plans | Invalid JSON Plans | Rejected Code Steps | Unknown Column Errors |
|---|:---:|:---:|:---:|:---:|
| `synthetic` | 5 | 0 / 5 | 2 (`contract:mismatch` in r1, r3) | 0 |
| `flights` | 5 | 2 / 5 (r0, r1) | 0 | 0 |
| `beers` | 5 | 4 / 5 (r0, r2, r3, r4) | 0 | 0 |
| `hospital` | 5 | 5 / 5 (all repeats) | 0 | 0 |

### Notes on Invalid JSON & Rejections:
1. **Invalid JSON Mechanism**:
   - `flights` (r0, r1), `beers` (r0, r2, r3, r4), and `hospital` (r0–r4) triggered token repetition loops during generation, hitting the configured `"max_tokens": 3000` cut-off. This truncated the JSON stream, leading to JSON parsing failures.
   - When plans parsed validly (`flights` r2–r4, `beers` r1), generated steps were whitespace stripping operations that modified 0 cells.
2. **Rejected Code Mechanism**:
   - In `synthetic` repeat 1, step `s1` (`Remove Phone Numbers`) was rejected by the contract test (`contract:mismatch`).
   - In `synthetic` repeat 3, step `s1` (`Remove leading/trailing spaces from Name`) was rejected by the contract test (`contract:mismatch`).

---

## 6. Guard and Review Step Flags

| Dataset | System | Flagged Steps | Guardrails Triggered |
|---|---|:---:|---|
| `synthetic` | `guard` / `review` | 0 | None (`{}`) |
| `flights` | `guard` / `review` | 0 | None (`{}`) |
| `beers` | `guard` / `review` | 0 | None (`{}`) |
| `hospital` | `guard` / `review` | 0 | None (`{}`) |

- Across all 4 datasets, no guardrails were triggered by `guard` or `review` because all applied code steps were whitespace-strip operations that resulted in 0 cell changes.

---

## 7. Files to Send

1. `results/RUN_REPORT_3.md` (This document)
2. `results/llm_local_full/runs.jsonl`
3. `results/llm_local_full/summary.json`
4. `results/llm_local_cache/` (All 20 cached JSON planner responses)
5. `results/RUN_REPORT_2.md`
6. `results/RUN_REPORT.md`

