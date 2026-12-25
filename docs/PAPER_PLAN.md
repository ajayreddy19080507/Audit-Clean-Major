# AuditClean — Paper Plan

*Goal: the strongest paper this project can honestly support. No plan can guarantee acceptance; this one removes the usual reasons for rejection.*

## 1. Positioning (the one-sentence claim)

> Existing LLM data cleaners report how many errors they fix; we show **how much good data they break**, and present a system whose every change is contract-tested, guardrailed, reviewable and reversible, together with an open protocol that measures collateral damage.

**Title options**
1. *Do No Harm: Guardrailed, Auditable LLM Code Generation for Tabular Data Cleaning*
2. *Silent Edits Considered Harmful: Measuring Collateral Damage in LLM Data Cleaning*
3. *AuditClean: Reversible and Verifiable LLM-Driven Data Cleaning*

## 2. Related work to read and cite (verify every detail yourself before writing)

**Classical cleaning:** HoloClean (arXiv 1702.00820; probabilistic repair); Raha (SIGMOD 2019) and Baran (PVLDB 2020), semi-supervised detection/correction with a small labelling budget; BClean (arXiv 2311.06517); REIN benchmark (arXiv 2302.04702).

**LLM-based cleaning (your closest competitors):**
- Cocoon, *Data Cleaning Using Large Language Models* (arXiv 2410.15547): evaluated on Hospital, Flights, Beers, Movies; reports the best F1 on all but Flights and notes Flights has ambiguous ground truth.
- LLMClean (arXiv 2404.18681): LLM-generated ontological functional dependencies for cleaning.
- AutoDCWorkflow (arXiv 2412.06724): LLM generates OpenRefine operation workflows for an analysis purpose; benchmark of 142 purposes over 96 tables.
- CleanAgent (Qi & Wang, 2024): LLM agent for data standardization (cited by AutoDCWorkflow).
- TR-Agent (IOS Press FAIA 2025, doi 10.3233/FAIA251753): interpretable LLM cleaning with an interactive Python shell; compared with HoloClean, Raha+Baran and prompting.
- Survey of LLM-enhanced data preparation (arXiv 2601.17058): names hallucination, scalability cost and weak evaluation protocols as open problems.

**Agent safety runtimes (your "auditable/reversible" lineage):** Cordon (arXiv 2606.17573; semantic transactions with commit, rollback, recovery, audit); ACRFence (arXiv 2603.20625; semantic rollback attacks in checkpoint-restore); enclawed (arXiv 2604.16838; hash-chained transaction buffer with rollback).

**Injection on tabular inputs (for RQ5):** BIPIA (arXiv 2312.14197), InjecAgent (arXiv 2403.02691), StruPhantom (arXiv 2504.09841).

**Tools / classics (from general knowledge; verify):** OpenRefine operation history and undo; Flash Fill-style program synthesis by example (Gulwani, POPL 2011).

**Feature matrix (Table 1).** Columns: LLM-driven · executable code/ops · human review of each step · cell-level diff/provenance · snapshots + exact rollback · pre-apply guardrails · measures collateral damage · local-model study. Fill AuditClean's column first; fill each competitor's cell **only after reading its paper**, and never claim a feature is absent unless you checked. Reviewers punish wrong claims about related work.

## 3. Research questions and hypotheses

| RQ | Question | Hypothesis |
|---|---|---|
| RQ1 | Does code generation with safety layers reduce collateral damage versus direct LLM editing at similar repair quality? | Damage rate drops substantially; F1 stays within a few points |
| RQ2 | How well do guardrails detect harmful steps? | High recall on harmful steps with acceptable false-flag rate |
| RQ3 | Which components matter (contract tests, each guardrail, sample-row count, iterations)? | Leave-one-out shows G1, G2, G6 and contract tests matter most (confirm empirically) |
| RQ4 | How do cloud and local models differ in quality, damage and cost? | Local models trail on F1 but benefit most from guardrails |
| RQ5 (stretch) | Can poisoned cells hijack the planner, and do fencing + validation help? | Attack success is non-zero without defenses and drops with them |
| RQ6 (optional) | Does an audit interface help humans catch bad steps? | Diff + rollback beats silent edits on errors caught |

## 4. Experimental protocol

**Datasets:** Hospital (1,000×20, ~2.6% erroneous cells), Beers (2,410×11, ~13%), Flights (2,376×7, ~24%; ambiguous truth, report separately with the caveat), plus one of Movies or Rayyan. Add a **synthetic corruption set**: take an obscure clean table and inject typos, format drift, missing values, FD violations and outliers at controlled rates (guards against benchmark contamination in LLM training data). Source: the Raha repository (github.com/BigDaMa/raha); check each folder has `dirty.csv` and `clean.csv`.

**Systems**
| ID | Description |
|---|---|
| S0 | No-op (dirty = output) |
| S1 | Direct LLM editing, chunked rows |
| S2 | Code generation, every step auto-applied |
| S3 | S2 + contract tests |
| S4 | S3 + guardrails (flagged steps rejected) |
| S5 | S4 with an oracle reviewer (approves a step only if net gain > 0): upper bound |
| S6 | S4 + LLM critic (G9) |
Classical baselines: Raha+Baran and HoloClean (re-run with the same cell-matching rules; also quote published numbers with a note that setups differ).

**Models:** at least two cloud models of different capability and one local 7-14B model via Ollama or llama.cpp. Record exact model IDs and dates (models change).
**Controls:** same prompts and token budget for S1-S6; temperature 0; 5 repeats; prompts tuned on a dev dataset only, then frozen; the planner never sees ground truth.

**Metrics** (defined in `libs/auditclean_eval/metrics.py`): repair precision/recall/F1; **damage rate** = originally correct cells that changed ÷ originally correct cells; net gain = fixed − broken; step-level harm (broken > fixed); guardrail precision/recall at flagging harmful steps; rollback fidelity; ledger tamper detection; tokens, cost, latency.
**Statistics:** mean ± std over repeats, 95% bootstrap CIs, paired McNemar test on per-cell correctness between systems, Holm correction across comparisons, effect sizes (difference in damage rate with CI).
**Ablations:** contract tests on/off; each guardrail left out; sample rows k ∈ {5, 20, 50}; profile-only vs profile+samples; iterations 1-3; model size.
**Error analysis:** taxonomy of harmful steps (over-general regex, hallucinated mapping, locale/unit assumptions, FD misuse); per-column breakdown; Flights ambiguity; three annotated failure cases.
**Optional user study (RQ6):** 12-20 participants, within-subject (silent edits vs change log vs diff + rollback) with injected bad edits; measure errors caught, time, SUS score. Anonymize and get your guide's/college's approval.

## 5. Paper outline (IEEEtran two-column; check the venue's page limit, plan ~6 pages)

| Section | Pages | Content |
|---|---|---|
| Abstract | — | 150-200 words, with real numbers |
| I. Introduction | 0.75 | Silent-edit problem, evaluation gap, 3-4 contributions, headline result |
| II. Related Work | 0.6 | Classical, LLM-based, agent-safety runtimes; Table 1 |
| III. System Design | 1.5 | Step abstraction, contract tests, guardrails G1-G8, patches/ledger; Fig. 1 architecture, Fig. 2 step lifecycle, Algorithm 1 (step admission) |
| IV. Evaluation Method | 1.0 | Datasets, systems, metric definitions, statistics |
| V. Results | 1.8 | RQ1 main table + F1-vs-damage scatter (Fig. 3); RQ2 guardrail PR (Fig. 4); RQ3 ablations (Table 4); RQ4 local vs cloud + cost |
| VI. Discussion and Limitations | 0.5 | Contamination, ground-truth ambiguity, simulated reviewers, sandbox scope |
| VII. Conclusion | 0.25 | Findings + future work (user study, more domains) |
| References, Artifact statement, Acknowledgments | — | Code/prompts/logs link; AI-use disclosure |

**Abstract template**
> LLM-based data cleaners can repair many errors but often edit cells silently, leaving users unable to inspect or undo changes, and prevailing evaluations report repair F1 without measuring damage to cells that were already correct. We present AuditClean, in which the model proposes small contract-tested transformation functions that are executed in a sandbox, checked by [N] policy guardrails, presented as cell-level diffs, and recorded in a hash-chained ledger with invertible snapshots. We introduce a collateral-damage-aware protocol (damage rate, step-level harm, guardrail precision/recall) and evaluate [N] LLMs, including a local [size] model, on [datasets]. Compared with direct LLM editing, AuditClean lowers damage rate from [x]% to [y]% while retaining [z]% of repair F1; guardrails flag [p]% of harmful steps at [q]% precision; every snapshot was restored exactly. Code, prompts and logs are released at [URL].

## 6. Acceptance checklist (what reviewers actually punish)

| Likely objection | Pre-empt it by |
|---|---|
| "Just an LLM wrapper" | Table 1 + the trust kernel, guardrails and measured effect of each |
| "Not novel versus Cocoon / AutoDCWorkflow / TR-Agent" | State the gap plainly: they optimize repair quality; you add safety, reversibility and collateral-damage measurement |
| "Old or small benchmarks" | Add the synthetic corruption set; discuss contamination |
| "Weak or unfair baselines" | Same model, prompts and budget; re-run classical baselines; say how labelling budgets differ |
| "No statistics" | Repeats, CIs, McNemar, Holm |
| "Unclear Flights results" | Explain ambiguous ground truth; report separately |
| "Not reproducible" | Release code, prompts, cache, seeds, logs; `make reproduce` |
| "Overclaims" | Every claim tied to a table; limitations section is honest |

**Before submitting:** one-sentence contribution test passed by a friend; figures readable in grayscale and vector format; IEEE template compliance (check with IEEE PDF eXpress at camera-ready); proofreading and similarity check (IEEE venues use CrossCheck); mock review by your guide; submit a day early.
**AI-use disclosure:** IEEE venues require disclosing AI-generated content (text, figures, code) in the acknowledgments, naming the system and where it was used. Write the paper yourself, use AI for feedback and editing support, and disclose it.

## 7. Venue strategy

- **Stretch (long shot):** ICDE 2027 (IEEE, Copenhagen, 17-21 May 2027) lists data preparation/cleaning, provenance, and LLMs for data engineering. Research-track deadlines are too early for your results and the bar is very high, so treat it as a target for an extended version later.
- **Realistic:** IEEE-sponsored workshops co-located with data/AI/software conferences (e.g., workshops at ICDE, COMPSAC and similar), and IEEE conferences on edge/data/AI with deadlines between January and April 2027. Verify each year's dates; I could not confirm 2027 workshop calls yet.
- **Venue check (do all four):** found on IEEE's conference search; last year's proceedings are in IEEE Xplore; named program committee with at least two reviews per paper; no "guaranteed acceptance" or pay-to-publish language. Avoid venues that promise acceptance; they hurt your credibility.

## 8. Writing timeline (from January)

Week 1 outline + figures from real results · Week 2 methods + evaluation · Week 3 results + discussion · Week 4 intro + related work · Week 5 feedback from guide, revisions · Week 6 formatting, similarity check, submit.

## 9. Artifact checklist (release with the paper)

`results/<run_id>/` with config, model IDs, seeds, prompt hashes, ledger.jsonl, metrics.json, cost.json · record/replay cache · dataset download script · `make reproduce` · tagged release archived with a DOI.
