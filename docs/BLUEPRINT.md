# AuditClean — Project Blueprint

> **Note:** screens, features and build order are in `PRODUCT_PLAN.md` (it takes priority). This document describes the engine, safety design and API behind those screens.

*Auditable, reversible, measurable LLM data cleaning. Final-year project + IEEE conference paper.*

## 1. The product in one paragraph

A web application where an LLM proposes data-cleaning steps as **small, tested, reviewable functions**.
Every step is sandboxed, shown as a cell-level diff, checked by policy guardrails, and approved by a
human (or a simulated reviewer in experiments). Every action lands in a **tamper-evident ledger** and
every state is an **invertible snapshot**, so nothing changes silently and everything can be undone.
A built-in **Experiments Lab** measures what the paper claims: repair quality *and* collateral damage.

**Non-goals:** a general ETL platform, row deduplication across tables, streaming data, training models.

## 2. What the project must demonstrate (maps 1:1 to the paper)

| ID | Contribution | What we build | How we prove it |
|---|---|---|---|
| C1 | Auditable step abstraction | Contract-tested pure functions, cell-level provenance, invertible patches, hash-chained ledger | Rollback fidelity = 100% over randomized histories; tamper detection = 100% |
| C2 | Pre-apply safety layer | Guardrails G1-G8, contract tests, optional LLM critic | Harmful-step detection precision/recall; lower damage rate than baselines |
| C3 | Collateral-damage-aware evaluation | Damage rate, net gain, step-level harm, paired significance tests, open harness | Used on 4+ datasets and 3+ LLMs, all runs reproducible |
| C4 | Practicality and privacy | Prompts contain profile + sample rows only; cloud vs local model; cost tracking | Tokens/cost per dataset; local-vs-cloud quality gap |
| C5 (stretch) | Injection robustness | Untrusted-data fencing + output validation | Attack success rate on a poisoned-CSV suite, with/without defenses |

## 3. Architecture

```
┌──────────────────────── Web dashboard (React + TypeScript) ────────────────────────┐
│ Projects │ Profile │ Plan review │ Diff explorer │ Audit log │ Snapshots │ Lab │ ⚙  │
└────────────────────────────────────▲───────────────────────────────────────────────┘
                                     │ REST + Server-Sent Events
┌────────────────────────────────────┴───────────────────────────────────────────────┐
│ API (FastAPI): auth · projects · plans · steps · snapshots · exports · experiments │
└───────┬───────────────────────────┬───────────────────────────┬────────────────────┘
        │                           │                           │
┌───────▼─────────┐   ┌─────────────▼───────────┐   ┌───────────▼───────────────┐
│ Core engine     │   │ LLM gateway             │   │ Experiment runner         │
│ profiler        │   │ Gemini · OpenAI-compat. │   │ systems S0-S6             │
│ planner         │   │ (Ollama / llama.cpp)    │   │ reviewer policies         │
│ safety/         │   │ JSON-schema outputs     │   │ metrics + statistics      │
│  AST allowlist  │   │ record/replay cache     │   │ figures + LaTeX tables    │
│  sandbox        │   │ tokens + cost           │   └───────────────────────────┘
│  contract tests │   └─────────────────────────┘
│  guardrails     │
└───────┬─────────┘
┌───────▼────────────────────────────────────────────────────────────────────────────┐
│ TRUST KERNEL  libs/auditclean_core (stdlib only, ~300 lines, property-tested)      │
│ Frame · Patch (invertible) · SnapshotChain (exact rollback) · hash-chained Ledger  │
└────────────────────────────────────────────────────────────────────────────────────┘
Storage: SQLite/PostgreSQL (metadata) · content-addressed patch files · run artifacts
```

**Design principle:** keep the safety-critical code tiny and independently tested (the trust kernel).
Everything else can be replaced without weakening the guarantees.

## 4. Core data model

**Plan** (LLM output, validated against a Pydantic schema):
```json
{
  "iteration": 1,
  "steps": [{
    "id": "s1",
    "title": "Normalize state codes to 2-letter uppercase",
    "target_columns": ["State"],
    "rationale": "7 states appear in 31 spellings",
    "code": "def transform(value, row):\n    v = value.strip().upper()\n    return {'CALIFORNIA': 'CA'}.get(v, v)",
    "contract_examples": [{"input": "ca ", "expected": "CA"}, {"input": "California", "expected": "CA"}],
    "expected_change_ratio": 0.12
  }]
}
```
**Step lifecycle:** `PROPOSED → VALIDATED (schema + AST) → CONTRACT_TESTED → DRY_RUN → CLEAR | FLAGGED → APPROVED | REJECTED → APPLIED → (REVERTED)`

**Patch:** list of `(row, col, old, new)`; applying refuses if `old` does not match (conflict detection).
**Snapshot:** version *k* = base + patches 1..k; its digest is recorded. **Revert** appends a new patch that restores version *k*; history is never rewritten.
**Ledger entry:** `{seq, ts, actor (llm|user|system), event, payload, prev_hash, hash}`; editing or deleting any entry breaks `verify()`.

## 5. End-to-end pipeline

1. **Upload** CSV (size/type limits) → `Frame`.
2. **Profile**: type, nulls, distinct count, top values, pattern signatures, near-duplicate clusters, numeric outliers, candidate functional dependencies, *k* sample rows.
3. **Plan**: LLM receives profile + sample rows only, inside an untrusted-data block; returns a Plan (one bounded repair retry if invalid).
4. **Validate**: JSON schema, then AST allowlist.
5. **Contract tests**: LLM-supplied examples must pass; determinism and idempotence checks.
6. **Dry run** on a full copy inside the sandbox → cell-level `Patch`.
7. **Guardrails** evaluate the patch → `CLEAR` or `FLAGGED/BLOCKED` with reasons.
8. **Review**: human approves/rejects in the UI (experiments: simulated reviewer policies).
9. **Apply**: commit patch to the snapshot chain, append to the ledger, re-profile; optionally iterate (max N rounds).
10. **Export**: cleaned CSV, audit bundle (plan, code, patches, ledger.jsonl), HTML report.

## 6. Guardrails and policy (configurable in Settings)

| ID | Rule | Default | Action |
|---|---|---|---|
| G1 Scope | cells changed outside `target_columns` | 0 | block |
| G2 Blast radius | changed cells ÷ column size | > 30% | flag |
| G3 Shape | rows/columns added or removed | none | block |
| G4 Blanks and imputation | non-empty → empty, or a missing marker (N/A, null, -) → a value | > 0 | flag |
| G5 Type drift | numeric-looking → non-numeric | > 0 | flag |
| G6 Domain drift | new values in columns with ≤ 50 distinct values | > 0 | flag |
| G7 Idempotence | step applied to its own output still changes cells | any | flag |
| G8 Determinism | two dry runs produce different patches | any | block |
| G9 (optional) LLM critic | second model reviews a diff sample | risk ≥ high | flag |

Each guardrail is evaluated independently so the paper can run leave-one-out ablations.

## 7. Sandbox (defense in depth)

1. **AST allowlist**: only `def transform(value, row)`; imports limited to `re, math, datetime, unicodedata, string`; no dunder attribute access; no `open/exec/eval/compile/__import__/getattr/setattr/globals`.
2. **Isolated subprocess**: timeout, memory limit (rlimits on Linux/macOS), no inherited environment, JSON over stdin/stdout.
3. **Docker mode** (recommended for demos/production): `--network none --read-only --pids-limit --memory --cpus`.
4. **Escape suite** (30+ payloads, all must fail): forbidden imports, `().__class__.__bases__` walks, builtins access, file reads/writes, env-var reads, socket attempts, infinite loops, memory bombs, recursion bombs, fork bombs.

## 8. LLM gateway and prompting

- **Providers:** Gemini, any OpenAI-compatible endpoint (Ollama, llama.cpp, vLLM), plus one more cloud model for comparison. Exact model IDs recorded per run.
- **Controls:** JSON-schema outputs, retries with backoff, rate limiting, token and cost accounting, **record/replay cache** (identical request → identical response) for reproducible experiments.
- **Prompt registry:** versioned prompt files; the SHA-256 of each prompt is stored in the ledger.
- **Injection hygiene:** data goes in a delimited block labelled as untrusted; instructions never mix with data; output must pass the schema and the AST check regardless of what the data says.

## 9. Dashboard pages

| Page | What it shows | Details that make it feel professional |
|---|---|---|
| Projects | datasets, status, last activity | sample dataset button, drag-and-drop upload |
| Profile | column cards: type, quality score, histograms, pattern chips, near-duplicate clusters | click a card to open sample values |
| Plan review | step cards with risk badge, rationale, code viewer, contract results, guardrail flags | approve/reject, "approve all clear", per-step dry-run |
| Diff explorer | virtualized grid with change heatmap; filters by step/column/change type | cell history popover (which step, why, old → new) |
| Audit log | timeline of ledger events | **hash-chain verified** badge, export, filter by actor |
| Snapshots | version list, compare any two versions | revert with preview of cells restored |
| Experiments Lab | run configs, leaderboard, F1-vs-damage scatter, guardrail PR chart, per-column heatmap, cost/latency | export PNG/SVG figures and LaTeX tables, reproducibility card |
| Settings | providers, policy thresholds, sandbox mode | key stored server-side, never returned |
| Report | printable cleaning report | summary, steps, before/after stats |

Global: dark mode, keyboard shortcuts, toasts, empty/loading/error states, responsive layout, accessibility checks.
Stretch: maker-checker mode (two roles: analyst proposes, reviewer approves).

## 10. API surface

`POST/GET /projects` · `POST /projects/{id}/datasets` · `GET /datasets/{id}/profile` ·
`POST /datasets/{id}/plans` · `GET /plans/{id}` · `POST /steps/{id}/dry-run` · `GET /steps/{id}/diff` ·
`POST /steps/{id}/approve|reject` · `GET /projects/{id}/snapshots` · `POST /projects/{id}/revert` ·
`GET /projects/{id}/ledger` · `POST /projects/{id}/ledger/verify` · `GET /projects/{id}/export?format=csv|bundle|report` ·
`POST/GET /experiments` · `GET /experiments/{id}/figures` · `GET/PUT /settings` · `GET /events` (SSE)

## 11. Repository layout

```
auditclean/
├── AGENTS.md · README.md · Makefile · docker-compose.yml
├── .github/workflows/ci.yml · .agents/workflows/
├── docs/            BLUEPRINT.md, PAPER_PLAN.md, adr/, security.md, user-manual.md
├── libs/            auditclean_core/ (trust kernel)   auditclean_eval/ (metrics, stats)   ← provided
├── backend/auditclean/  profile.py  llm/  planner/  safety/  engine.py  api/  db/  export/
├── backend/tests/   unit/ property/ sandbox_escape/ injection/ integration/
├── frontend/src/    pages/ components/ api/ charts/        frontend/e2e/ (Playwright)
├── experiments/     datasets.py  systems/  reviewers/  configs/  run.py  aggregate.py
├── paper/           main.tex  refs.bib  figures/ (generated)  tables/ (generated)
├── data/            raw/ (git-ignored)  synthetic/  samples/
└── results/         <run_id>/ config, prompt hashes, ledger.jsonl, metrics.json, cost.json
```

## 12. Quality bar

- Kernel and metrics: 100% of provided tests pass; add randomized property tests for any new invariant.
- Core + safety: coverage ≥ 85%, `mypy --strict`, ruff clean.
- Sandbox escape suite and injection suite run in CI.
- `make demo` works from a clean clone; `make reproduce` regenerates every paper table and figure.
- Performance: 100k rows × 20 columns dry-run < 30 s; diff grid stays responsive.
- Security: no secrets in the repo; uploads limited; CSV-formula-injection-safe export option.

## 13. Roadmap (October 2026 → March 2027)

| Month | Build | Research | Exit criterion |
|---|---|---|---|
| Oct | Kernel (done), profiler, LLM gateway, planner, sandbox, CLI | Read related work; download datasets; freeze metric definitions | CLI cleans a sample CSV end to end |
| Nov | API + minimal dashboard (upload → diff → approve → export); systems S1-S3 | Pilot on a dev dataset; tune prompts there only | Full workflow demo works |
| Dec | Guardrails, contract tests, ledger UI, snapshots, Experiments Lab | Full runs (datasets × systems × 3 LLMs × 5 repeats), ablations | All tables populated |
| Jan | UI polish, escape + injection suites | Write paper draft, figures; optional user study | Draft reviewed by your guide |
| Feb | Docker, e2e, docs, hardening | Submit; address mock-review comments | Submission sent |
| Mar | Final report, demo video, v1.0 release + Zenodo DOI | Prepare camera-ready / rebuttal | Viva-ready |

## 14. Final-year deliverables map and viva questions

- **SRS** ← sections 1-2 plus user stories. **SDS** ← sections 3-11. **Test report** ← CI output, escape/injection suites, e2e. **User manual** ← docs/ with screenshots. **Demo** ← 10-minute scenario on the sample dataset.
- Likely viva questions: *Why not just use pandas or OpenRefine? How do you know the sandbox is safe? What if the LLM hallucinates a mapping? How is this different from existing LLM cleaners? How did you avoid test leakage? Why does Flights score poorly? What happens if a cell contains an instruction? What would you do with more time?* Prepare a one-minute answer to each.

## 15. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Scope creep | Phases 1-4 are the paper; Phase 5 and stretch items only after results exist |
| LLM drift / nondeterminism | Temperature 0, record/replay cache, model IDs and dates logged, 5 repeats |
| API quota/cost | Cache everything, small tables, local model for bulk runs |
| Weak baselines criticism | Same LLM and budget for every system; re-run classical baselines yourself |
| Sandbox escape | Layered defense, escape suite, Docker mode, never exec in API process |
| Benchmark contamination | Add synthetic corruption of an obscure clean table; discuss in limitations |
