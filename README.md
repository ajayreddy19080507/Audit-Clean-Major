# AuditClean starter kit

Auditable, reversible, measurable LLM data cleaning (final-year project + IEEE paper).

## What is in here
| Path | Purpose |
|---|---|
| `docs/PRODUCT_PLAN.md` | **Start here.** Screens, features, demo story and build order (product first) |
| `docs/BLUEPRINT.md` | Architecture, data model, guardrails, dashboard, API, repo layout, roadmap |
| `docs/PAPER_PLAN.md` | Related work, research questions, experiment protocol, paper outline, acceptance checklist |
| `AGENTS.md` | Standing rules for Google Antigravity (or any coding agent) |
| `.agents/workflows/` | Phase prompts (`/1-foundation` ... `/5-research-addon`) and `/6-run-experiments` (run the tests and the real LLM experiment, then report) |
| `docs/ANTIGRAVITY_RUN_TESTS_PROMPT.md` | The same run-and-report prompt, ready to paste |
| `libs/auditclean_core/` | Trust kernel: Frame, Patch, SnapshotChain (exact rollback), hash-chained Ledger. Standard library only |
| `libs/auditclean_eval/` | Reference metrics (repair P/R/F1, **damage rate**, step harm, guardrail scores) and statistics (McNemar, bootstrap CI, Holm) |
| `libs/auditclean_guard/` | Reference step engine and guardrails G1-G8 (standard library only) |
| `experiments/` | Synthetic benchmark, 22-step library, integrity / guardrail / sensitivity / overhead experiments (`make reproduce`) |
| `experiments/llm/` | **LLM experiment runner**: sandbox, Gemini + OpenAI-compatible providers, cache, systems (see `docs/LLM_RUNNER.md`) |
| `libs/auditclean_guard/edits.py`, `experiments/run_guarded_edits.py` | **Guarded direct edits (E8)**: diff, group, evidence gate, grouped review, exact undo of single groups (`make guarded-edits`, no API key) |
| `experiments/baselines/run_raha_baran.py` | Raha + Baran on the same files and metrics (`results/raha_baran.json`); guard their output with `python3 -m experiments.run_guarded_edits --baran-dir results/baselines_repaired` |
| `experiments/run_cleanbench.py`, `experiments/run_triage.py` | CleanBench tests (E9, E10) on the saved outputs of its 21 cleaners; no API key. Clone github.com/kckevinchen/CleanBench, unzip `benchmark/sanitized_sources.zip`, then pass `--bench` and `--sources`. E10 needs numpy |
| `experiments/run_triage_extra.py` | Follow-up tests (E11): ablation, reviewer mistakes, grouping cost, transfer to the Raha tables and Raha + Baran, stricter hold-out, undo, running time. Same options as E10; about one minute |
| `experiments/run_robustness.py` | More follow-up tests (E12): 50 random splits, number of labelled tables, other ranking models, kinds of reviewer mistake, damage by operation, 13 other cleaners, large tables. Same options as E10; also needs scikit-learn; about three minutes |
| `paper/build_revised_paper.py` (not in the public repository until the paper is published) | Builds the revised paper's tables and numbers from `results/`: `python3 paper/build_revised_paper.py <old paper.docx> <new paper.docx> . paper/figures` |
| `results/` | JSON/CSV outputs of the experiments (the paper's numbers come from these files) |
| `paper/` | IEEE-format draft (`AuditClean_IEEE_Paper_Draft.docx`), figure and paper build scripts, TODO list |
| `tests/` | 74 tests: rollback fidelity, ledger tampering, metrics, statistics, guardrails, sandbox (35 malicious payloads), runner |
| `demo/` | 60-second viva demo: dirty/clean CSVs, Find & Replace vs AuditClean outputs, script (`make demo-data`) |

## Quick check
```bash
make test        # 74 tests   (no make? Windows: py tasks.py test)
make reproduce   # re-run all experiments, regenerate figures and the paper (~4 min)
make llm-smoke   # offline test of the LLM runner (mock provider)
PYTHONPATH=libs python3 -m auditclean_eval --dirty dirty.csv --clean clean.csv --repaired repaired.csv
```

## Using it with Google Antigravity
1. Create a Git repo, copy this folder's contents into it, open it as the workspace.
2. Keep `AGENTS.md` at the repo root. If your version expects rules in `.agents/rules/`, copy it there (each rules file must stay under 12,000 characters).
3. Run the workflows in order, one per phase. Ask for a plan, review it, then let the agent implement. Keep terminal and review policies conservative.
4. Datasets: clone https://github.com/BigDaMa/raha and copy the `hospital`, `flights`, `beers` folders (dirty.csv + clean.csv) into `data/raw/`.
