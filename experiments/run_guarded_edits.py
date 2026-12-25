"""E8: route DIRECT LLM edits through AuditClean (diff -> group -> evidence gate -> review -> ledger).

Replays the cached real-model responses in results/llm_cache, so it needs no API key and makes no API call.
Writes results/guarded_edits.json.   PYTHONPATH=libs:. python3 -m experiments.run_guarded_edits"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from statistics import mean, stdev

from auditclean_core import Frame, Patch, SnapshotChain, apply_patch, diff
from auditclean_eval import repair_metrics
from auditclean_guard import StepSpec, evaluate
from auditclean_guard.edits import group_edits

from .llm.datasets import load_dataset
from .llm.providers import CachedProvider, GeminiProvider, Meter
from .llm.systems import propose_plan, run_direct_edit, run_pipeline

MODEL = "gemini-3.5-flash-lite"


def replay(cache: str) -> CachedProvider:
    return CachedProvider(GeminiProvider(MODEL, api_key="replay-only"), cache, "replay", Meter())


def net_gain(changes, clean: Frame) -> int:
    fixed = sum(clean.rows[c.row][c.col] == c.new for c in changes)
    broken = sum(clean.rows[c.row][c.col] == c.old for c in changes)
    return fixed - broken


def apply_groups(dirty: Frame, groups) -> Frame:
    return apply_patch(dirty, Patch(tuple(c for g in groups for c in g.changes)))


def majority(frames: list[Frame], dirty: Frame) -> Frame:
    """Self-consistency baseline: keep an edit only if at least two of the three repeats propose the same value."""
    rows = []
    for i, base in enumerate(dirty.rows):
        row = []
        for j, old in enumerate(base):
            vals = [f.rows[i][j] for f in frames]
            row.append(next((v for v in vals if v != old and vals.count(v) >= 2), old))
        rows.append(tuple(row))
    return Frame(dirty.columns, tuple(rows))


def old_guardrails(dirty: Frame, proposed: Frame) -> Frame:
    """The paper's G1-G6 on the same edits, one step per edited column; flagged columns are rejected (guard-reject)."""
    keep = []
    changes = diff(dirty, proposed).changes
    for col in sorted({c.col for c in changes}):
        patch = Patch(tuple(c for c in changes if c.col == col))
        # A fixed patch has no function to re-run, so G7/G8 cannot apply: the second dry run is empty / identical.
        runner = lambda f, s, p=patch: p if f is dirty else Patch(())
        if not evaluate(dirty, StepSpec("direct", "direct", (col,), None), patch, runner=runner):
            keep.extend(patch.changes)
    return apply_patch(dirty, Patch(tuple(keep)))


def merge_code(dirty: Frame, code_out: Frame, gated: Frame) -> Frame:
    """Hybrid: reviewed code steps first, then gated direct edits on the cells that the code left alone."""
    return Frame(dirty.columns, tuple(
        tuple(c if c != d else g for d, c, g in zip(rd, rc, rg)) for rd, rc, rg in zip(dirty.rows, code_out.rows, gated.rows)))


def run_one(ds: str, seed: int, outs: dict, dirty: Frame, clean: Frame, code_out: Frame) -> dict:
    prop = outs[seed]
    groups = group_edits(dirty, prop)
    sup, uns = [g for g in groups if g.supported], [g for g in groups if not g.supported]
    good = lambda gs: [g for g in gs if net_gain(g.changes, clean) > 0]
    n_edits = sum(len(g.changes) for g in groups)
    res = {}

    def rec(name, frame, decisions=0):
        m = repair_metrics(dirty, clean, frame)
        res[name] = {"f1": m.f1, "precision": m.precision, "recall": m.recall, "damage_rate": m.damage_rate, "changed": m.n_changed,
                     "fixed": m.n_correct_repairs, "wrong": m.n_wrong_fixes, "damaged": m.n_damaged, "decisions": decisions}

    rec("code_steps", code_out)
    rec("direct", prop)
    rec("direct_old_guardrails", old_guardrails(dirty, prop))
    rec("direct_majority_of_3", majority([outs[s] for s in sorted(outs)], dirty))
    gated = apply_groups(dirty, sup)
    rec("gate_only", gated)
    rec("gate_review", apply_groups(dirty, sup + good(uns)), len(uns))
    rec("review_all_groups", apply_groups(dirty, good(groups)), len(groups))
    allch = [c for g in groups for c in g.changes]
    rec("review_every_cell", apply_patch(dirty, Patch(tuple(c for c in allch if net_gain([c], clean) > 0))), n_edits)
    rec("hybrid_code_plus_gate", merge_code(dirty, code_out, gated))
    for acc in (0.6, 0.7, 0.8, 0.9):
        f, d = [], []
        for t in range(50):  # imperfect reviewer on the unsupported groups
            rng = random.Random(f"{ds}-{seed}-{acc}-{t}")
            ok = [g for g in uns if (net_gain(g.changes, clean) > 0) == (rng.random() < acc)]
            m = repair_metrics(dirty, clean, apply_groups(dirty, sup + ok))
            f.append(m.f1); d.append(m.damage_rate)
        res[f"gate_review_acc_{acc}"] = {"f1": mean(f), "damage_rate": mean(d), "decisions": len(uns)}

    # Integrity: commit every group, then undo single groups while keeping the others, then roll back to the upload.
    chain = SnapshotChain(dirty)
    for i, g in enumerate(groups):
        chain.commit(f"g{i}", g.patch)
    rng, sel_ok = random.Random(seed), 0
    picks = rng.sample(range(len(groups)), min(20, len(groups)))
    for i in picks:
        undone = apply_patch(chain.head, groups[i].patch.inverse())
        sel_ok += undone.digest() == apply_groups(dirty, groups[:i] + groups[i + 1:]).digest()
    full_ok = chain.head.digest() == prop.digest() and chain.revert_to(0) and chain.head.digest() == dirty.digest()
    res["_integrity"] = {"groups": len(groups), "edits": n_edits, "selective_undo_ok": sel_ok, "selective_undo_tried": len(picks),
                         "full_rollback_ok": bool(full_ok), "ledger_ok": chain.ledger.verify(chain.ledger.head)[0]}
    cells = lambda gs: [c for g in gs for c in g.changes]
    res["_gate"] = {"supported_edits": len(cells(sup)), "unsupported_edits": len(cells(uns)),
                    "supported_correct": sum(clean.rows[c.row][c.col] == c.new for c in cells(sup)),
                    "unsupported_correct": sum(clean.rows[c.row][c.col] == c.new for c in cells(uns))}
    return res


def guard_other_cleaner(folder: str, data_dir: str, out: str) -> None:
    """The gate reads only the input and output tables, so it can also check a non-LLM cleaner (here: saved Raha + Baran tables)."""
    res = {}
    for f in sorted(Path(folder).glob("*_repaired.csv")):
        ds, seed = f.stem.split("_")[:2]
        dirty, clean = load_dataset(ds, data_dir)
        prop = Frame.from_csv(f)
        groups = group_edits(dirty, prop)
        sup, uns = [g for g in groups if g.supported], [g for g in groups if not g.supported]
        row = {"decisions": len(uns), "edits": sum(len(g.changes) for g in groups)}
        for name, fr in (("raw", prop), ("gate_only", apply_groups(dirty, sup)),
                         ("gate_review", apply_groups(dirty, sup + [g for g in uns if net_gain(g.changes, clean) > 0]))):
            m = repair_metrics(dirty, clean, fr)
            row[name] = {"f1": m.f1, "precision": m.precision, "recall": m.recall, "wrong": m.n_wrong_fixes, "damaged": m.n_damaged}
        res[f"{ds}/{seed}"] = row
        print(ds, seed, "decisions", row["decisions"], "of", row["edits"], {k: (round(v["f1"], 3), v["wrong"], v["damaged"]) for k, v in row.items() if isinstance(v, dict)})
    Path(out).write_text(json.dumps(res, indent=1), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--baran-dir", help="folder with <dataset>_<seed>_repaired.csv from experiments/baselines/run_raha_baran.py")
    ap.add_argument("--data-dir", default="data/raw")
    ap.add_argument("--cache-dir", default="results/llm_cache")
    ap.add_argument("--out", default="results/guarded_edits.json")
    ap.add_argument("--datasets", nargs="+", default=["hospital", "beers", "flights", "synthetic"])
    a = ap.parse_args(argv)
    if a.baran_dir:
        return guard_other_cleaner(a.baran_dir, a.data_dir, "results/guarded_baran.json")
    runs = {}
    for ds in a.datasets:
        dirty, clean = load_dataset(ds, a.data_dir)
        outs = {s: run_direct_edit(replay(a.cache_dir), dirty, 25, s)[0] for s in range(3)}
        for s in range(3):
            steps, _ = propose_plan(replay(a.cache_dir), dirty, 20, s, 10)
            code_out, _ = run_pipeline(dirty, clean, steps, "guard")
            runs[f"{ds}/{s}"] = run_one(ds, s, outs, dirty, clean, code_out)
    summary = {}
    for ds in a.datasets:
        rs = [runs[f"{ds}/{s}"] for s in range(3)]
        summary[ds] = {name: {k: {"mean": mean(r[name][k] for r in rs), "sd": stdev(r[name][k] for r in rs)} for k in rs[0][name]}
                       for name in rs[0] if not name.startswith("_")}
    Path(a.out).write_text(json.dumps({"model": MODEL, "repeats": 3, "source": "replayed from the cache, no new API calls",
                                       "summary": summary, "runs": runs}, indent=1), encoding="utf-8")
    for ds, sy in summary.items():
        print(f"== {ds}")
        for name, m in sy.items():
            extra = f" P {m['precision']['mean']:.3f} fixed {m['fixed']['mean']:7.1f} wrong {m['wrong']['mean']:6.1f} damaged {m['damaged']['mean']:5.1f}" if "precision" in m else ""
            print(f"{name:26s} F1 {m['f1']['mean']:.3f}±{m['f1']['sd']:.3f} dmg% {100 * m['damage_rate']['mean']:.3f}{extra} decisions {m['decisions']['mean']:.1f}")
        print("   integrity", [runs[f'{ds}/{s}']['_integrity'] for s in range(3)])
        print("   gate", [runs[f'{ds}/{s}']['_gate'] for s in range(3)])


if __name__ == "__main__":
    main()
