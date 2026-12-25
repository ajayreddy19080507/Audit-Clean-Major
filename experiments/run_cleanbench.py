"""E9: AuditClean's evidence gate + grouped review on CleanBench (1,000 real tables, arXiv:2612.17791).

Uses the saved outputs of the cleaners that CleanBench ships (no model is called). The gate keeps the default EvidencePolicy
that was fixed on the Raha tables; nothing is tuned here. Scoring follows CleanBench's own rules (literal match with an accepted
repair, ambiguous and excluded cells ignored) and is checked against its saved counts.

  git clone https://github.com/kckevinchen/CleanBench   and unzip benchmark/sanitized_sources.zip into <sources>
  PYTHONPATH=libs:. python3 -m experiments.run_cleanbench --bench <CleanBench> --sources <sources>"""
from __future__ import annotations

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev

from auditclean_core import CellChange, Frame, Patch, apply_patch
from auditclean_guard import StepSpec, evaluate
from auditclean_guard.edits import group_edits

ACCURACIES = (0.6, 0.7, 0.8, 0.9)


class Bench:
    def __init__(self, bench: Path, sources: Path) -> None:
        self.root = bench / "reproducibility" / "table3"
        ref = json.loads((self.root / "reference.json").read_text(encoding="utf-8"))
        self.accepted = {(t["dataset"], t["row"], t["col"]): set(t["accepted"]) for t in ref["targets"]}
        self.immune = {tuple(c) for c in ref["immune"]}
        self.clean_cells = ref["population"]["clean_cells"]
        self.tables = {}
        for name, t in ref["tables"].items():
            with open(sources / t["source_path"], newline="", encoding="utf-8-sig") as fh:
                rows = list(csv.reader(fh))
            width = t["columns"]
            body = [tuple((r + [""] * width)[:width]) for r in rows[1:]]
            if len(body) != t["rows"] or len(rows[0]) != width:
                raise ValueError(f"{name}: shape {len(body)}x{len(rows[0])}, expected {t['rows']}x{width}")
            self.tables[name] = Frame(tuple(f"{i}:{c}" for i, c in enumerate(rows[0])), tuple(body))

    def score(self, edits) -> dict:
        """edits: {(table, row, col): new value}."""
        att = {k: v for k, v in edits.items() if k not in self.immune}
        tp = sum(k in self.accepted and v in self.accepted[k] for k, v in att.items())
        damaged = sum(k not in self.accepted for k in att)
        fp, fn = len(att) - tp, len(self.accepted) - tp
        return {"tp": tp, "fp": fp, "fn": fn, "damaged": damaged, "precision": tp / len(att) if att else 0.0, "recall": tp / len(self.accepted),
                "f1": 2 * tp / (2 * tp + fp + fn), "fpr": damaged / self.clean_cells}

    def gain(self, name: str, changes) -> int:
        """Repairs minus damaged cells of one group; the simulated reviewer approves a group only if this is positive."""
        g = 0
        for c in changes:
            k = (name, c.row, c.col)
            if k in self.immune:
                continue
            g += (c.new in self.accepted[k]) if k in self.accepted else -1
        return g


def load_run(b: Bench, folder: Path) -> tuple[dict, dict]:
    """All literal predictions, and the subset that really changes a cell."""
    raw = {}
    for line in (folder / "predictions.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if isinstance(r.get("corrected_value"), str):
            raw[r["dataset"], r["row"], r["col"]] = r["corrected_value"]
    real = {k: v for k, v in raw.items() if b.tables[k[0]].rows[k[1]][k[2]] != v}
    return raw, real


def flat(groups) -> dict:
    return {(n, c.row, c.col): c.new for n, g in groups for c in g.changes}


def old_guardrails(b: Bench, by_table) -> dict:
    keep = {}
    for n, chs in by_table.items():
        f = b.tables[n]
        for col in sorted({c.col for c in chs}):
            p = Patch(tuple(c for c in chs if c.col == col))
            if not evaluate(f, StepSpec("x", "x", (col,), None), p, runner=lambda fr, s, p=p, f=f: p if fr is f else Patch(())):
                keep.update({(n, c.row, c.col): c.new for c in p.changes})
    return keep


def evaluate_run(b: Bench, real: dict, tag: str) -> dict:
    by_table = defaultdict(list)
    for (n, r, c), v in sorted(real.items()):
        by_table[n].append(CellChange(r, c, b.tables[n].rows[r][c], v))
    groups = []
    for n, chs in by_table.items():
        prop = apply_patch(b.tables[n], Patch(tuple(chs)))
        groups += [(n, g) for g in group_edits(b.tables[n], prop)]
    sup, uns = [x for x in groups if x[1].supported], [x for x in groups if not x[1].supported]
    good = lambda gs: [(n, g) for n, g in gs if b.gain(n, g.changes) > 0]
    res = {"original": b.score(real), "old_guardrails": b.score(old_guardrails(b, by_table)), "gate_only": b.score(flat(sup)),
           "flagged_only": b.score(flat(uns)), "gate_review": b.score(flat(sup + good(uns))), "review_all_groups": b.score(flat(good(groups)))}
    for acc in ACCURACIES:
        rs = []
        for t in range(20):
            rng = random.Random(f"{tag}-{acc}-{t}")
            ok = [(n, g) for n, g in uns if (b.gain(n, g.changes) > 0) == (rng.random() < acc)]
            rs.append(b.score(flat(sup + ok)))
        res[f"gate_review_acc_{acc}"] = {k: mean(r[k] for r in rs) for k in rs[0]}
    res["effort"] = {"edits": len(real), "groups": len(groups), "decisions": len(uns), "auto_accepted_edits": len(flat(sup)),
                     "tables_edited": len(by_table)}
    return res


def majority(runs: list[dict]) -> dict:
    votes = defaultdict(lambda: defaultdict(int))
    for r in runs:
        for k, v in r.items():
            votes[k][v] += 1
    return {k: v for k, vs in votes.items() for v, n in vs.items() if n >= 2}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bench", type=Path, required=True)
    ap.add_argument("--sources", type=Path, required=True)
    ap.add_argument("--methods", nargs="+")
    ap.add_argument("--out", default="results/cleanbench.json")
    a = ap.parse_args(argv)
    b = Bench(a.bench, a.sources)
    out = {}
    for mdir in sorted((b.root / "methods").iterdir()):
        if a.methods and mdir.name not in a.methods:
            continue
        runs, reals = [], []
        for rdir in sorted(mdir.glob("run_*")):
            raw, real = load_run(b, rdir)
            saved = [json.loads(x) for x in (rdir / "table_counts.jsonl").read_text(encoding="utf-8").splitlines()]
            s = b.score(raw)
            for ours, theirs in (("tp", "tp"), ("fp", "fp"), ("fn", "fn"), ("damaged", "fp_clean")):
                if s[ours] != sum(x[theirs] for x in saved):
                    raise ValueError(f"{mdir.name}/{rdir.name}: our {ours} differs from CleanBench's")
            r = evaluate_run(b, real, f"{mdir.name}-{rdir.name}")
            r["as_published"], r["effort"]["no_change_predictions"] = s, len(raw) - len(real)
            runs.append(r)
            reals.append(real)
        name = json.loads((mdir / "run_01" / "run.json").read_text(encoding="utf-8"))["method"]
        summ = {p: {k: {"mean": mean(r[p][k] for r in runs), "sd": stdev(r[p][k] for r in runs) if len(runs) > 1 else None}
                    for k in runs[0][p]} for p in runs[0]}
        out[mdir.name] = {"method": name, "runs": len(runs), "summary": summ, "majority_of_3": b.score(majority(reals)) if len(reals) == 3 else None,
                          "per_run": runs}
        o, g, e = summ["original"], summ["gate_review"], summ["effort"]
        print(f"{name:28s} F1 {o['f1']['mean']:.3f}->{g['f1']['mean']:.3f}  damaged {o['damaged']['mean']:7.0f}->{g['damaged']['mean']:6.0f}  "
              f"recall {o['recall']['mean']:.3f}->{g['recall']['mean']:.3f}  decisions {e['decisions']['mean']:.0f}/{e['edits']['mean']:.0f}", flush=True)
    Path(a.out).write_text(json.dumps({"policy": "default EvidencePolicy, not tuned on CleanBench", "methods": out}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
