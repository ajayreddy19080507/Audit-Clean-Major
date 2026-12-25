"""E10: which edit groups should a person review first? Held-out test on CleanBench.

Tables are split once by hash into a development and a test half. For each cleaner, a small logistic regression is trained on
the development tables of the OTHER cleaners, then scored on the test tables of this one (unseen tables and unseen cleaner).
Groups are reviewed in order of (1 - p) x size; the groups that are not reviewed are accepted. Needs numpy.
  PYTHONPATH=libs:. python3 -m experiments.run_triage --bench <CleanBench> --sources <unzipped sources>"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

from auditclean_core import CellChange, Patch, apply_patch
from auditclean_guard.edits import Evidence, edit_op, group_edits

from .run_cleanbench import Bench, load_run

CLEANERS = ["gpt_4_1_prompt_tuned", "gpt_5_2_prompt_tuned", "gpt_5_5_prompt_tuned", "gpt_6_astra_prompt_tuned", "gpt_6_astra_codex",
            "gpt_6_astra_copilot", "cocoon", "cleanagent"]
OPS = ["space", "case", "affix", "value", "fill", "blank"]
BUDGETS = [0, .1, .25, .5, .75, 1.0]


def split(table: str) -> str:
    return "dev" if int(hashlib.sha256(("split-v1|" + table).encode()).hexdigest(), 16) % 2 == 0 else "test"


def edit_distance(a: str, b: str, cap: int = 7) -> int:
    if abs(len(a) - len(b)) >= cap:
        return cap
    p = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        q = [i]
        for j, y in enumerate(b, 1):
            q.append(min(p[j] + 1, q[-1] + 1, p[j - 1] + (x != y)))
        p = q
    return min(p[-1], cap)


def features(ev: Evidence, g, votes: float, edits_in_table: int) -> list[float]:
    """Label-free features of one edit group. `votes`: share of three repeated runs that propose the same edit."""
    c, rows = g.changes[0], len(ev.dirty.rows)
    col = ev.values[g.col]
    digits = lambda s: re.sub(r"\D", "", s)
    return [float(edit_op(c.old, c.new)[0] == o) for o in OPS] + [
        float(ev.vocabulary(c.col, c.old, c.new)), float(ev.format(c.col, c.old, c.new)),
        float(np.mean([ev.context(x.row, x.col, x.new) for x in g.changes[:20]])),
        math.log1p(len(g.changes)), len(g.changes) / rows, len(col) / rows, math.log1p(col[c.old]), math.log1p(col[c.new]),
        edit_distance(c.old, c.new) / 7, float(digits(c.old) != digits(c.new)), math.log1p(len(c.old)),
        float(any(ch.isalpha() for ch in c.old)), math.log1p(edits_in_table), votes]


def build(b: Bench, evidence: dict, method: str) -> list[list[dict]]:
    runs = [load_run(b, b.root / "methods" / method / f"run_0{r}")[1] for r in (1, 2, 3)]
    votes = Counter((k, v) for r in runs for k, v in r.items())
    out = []
    for r in runs:
        by = defaultdict(list)
        for (n, i, c), v in sorted(r.items()):
            by[n].append(CellChange(i, c, b.tables[n].rows[i][c], v))
        groups = []
        for n, chs in by.items():
            ev = evidence.setdefault(n, Evidence(b.tables[n]))
            for g in group_edits(b.tables[n], apply_patch(b.tables[n], Patch(tuple(chs)))):
                vo = mean(votes[(n, x.row, x.col), x.new] for x in g.changes) / 3
                groups.append({"n": n, "g": g, "x": features(ev, g, vo, len(chs)), "gain": b.gain(n, g.changes), "size": len(g.changes),
                               "votes": vo, "scored": any((n, x.row, x.col) not in b.immune for x in g.changes)})
        out.append(groups)
    return out


def fit(X: np.ndarray, y: np.ndarray, l2: float = 1.0, steps: int = 60):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    design = lambda A: np.c_[np.ones(len(A)), (A - mu) / sd]
    sig = lambda z: 1 / (1 + np.exp(-np.clip(z, -30, 30)))
    Z, w = design(X), np.zeros(X.shape[1] + 1)
    for _ in range(steps):
        p = sig(Z @ w)
        w -= np.linalg.solve((Z * (p * (1 - p))[:, None]).T @ Z + l2 * np.eye(len(w)), Z.T @ (p - y) + l2 * w)
    return lambda A: sig(design(A) @ w)


def auc(s: np.ndarray, y: np.ndarray) -> float:
    pos, neg = s[y == 1], s[y == 0]
    order = np.sort(neg)
    return float((np.searchsorted(order, pos, "left") + np.searchsorted(order, pos, "right")).sum() / (2 * len(pos) * len(neg)))


def per_table(b: Bench, groups, keep) -> dict:
    out = defaultdict(lambda: [0, 0, 0])  # correct repairs, scored edits, damaged cells
    for g, k in zip(groups, keep):
        for x in g["g"].changes if k else ():
            key = (g["n"], x.row, x.col)
            if key in b.immune:
                continue
            z = out[g["n"]]
            z[1] += 1
            if key in b.accepted:
                z[0] += x.new in b.accepted[key]
            else:
                z[2] += 1
    return out


def review(groups, priority, budget: float, rng=None, accuracy: float = 1.0) -> list[bool]:
    first = set(sorted(range(len(groups)), key=lambda i: -priority[i])[:round(budget * len(groups))])
    return [i not in first or ((g["gain"] > 0) == (accuracy >= 1 or rng.random() < accuracy)) for i, g in enumerate(groups)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bench", type=Path, required=True)
    ap.add_argument("--sources", type=Path, required=True)
    ap.add_argument("--out", default="results/triage_cleanbench.json")
    a = ap.parse_args(argv)
    b, evidence = Bench(a.bench, a.sources), {}
    data = {m: build(b, evidence, m) for m in CLEANERS}
    test_tables = [n for n in b.tables if split(n) == "test"]
    errors = Counter(k[0] for k in b.accepted if split(k[0]) == "test")
    n_err = sum(errors.values())

    def score(o):
        tp, att, dmg = (sum(v[i] for v in o.values()) for i in range(3))
        return {"f1": 2 * tp / (att + n_err), "damaged": dmg, "precision": tp / max(1, att), "recall": tp / n_err}

    avg = lambda rs: {k: float(np.mean([r[k] for r in rs])) for k in rs[0]}
    out = {}
    for m in CLEANERS:
        train = [g for o in CLEANERS if o != m for run in data[o] for g in run if g["scored"] and split(g["n"]) == "dev"]
        model = fit(np.array([g["x"] for g in train]), np.array([float(g["gain"] > 0) for g in train]))
        curves, noisy, kept, aucs = defaultdict(list), defaultdict(list), defaultdict(list), []
        for run in data[m]:
            G = [g for g in run if split(g["n"]) == "test"]
            size, p = np.array([g["size"] for g in G], float), model(np.array([g["x"] for g in G]))
            use = np.array([g["scored"] for g in G])
            aucs.append(auc(p[use], np.array([g["gain"] > 0 for g in G]).astype(int)[use]))
            rand = [np.random.default_rng(t).random(len(G)) for t in range(10)]
            orders = {"learned": (1 - p) * size, "votes": (1.01 - np.array([g["votes"] for g in G])) * size, "largest_first": size,
                      "evidence_gate": np.array([(0 if g["g"].supported else 1e6) + g["size"] for g in G])}
            for q in BUDGETS:
                for name, pr in orders.items():
                    o = per_table(b, G, review(G, pr, q))
                    curves[name, q].append(score(o))
                    if q == .5:
                        kept[name].append(o)
                curves["random", q].append(avg([score(per_table(b, G, review(G, r, q))) for r in rand]))
            kept["random"].append(per_table(b, G, review(G, rand[0], .5)))
            for t in range(10):
                noisy["learned"].append(score(per_table(b, G, review(G, orders["learned"], .5, random.Random(t), .8))))
                noisy["random"].append(score(per_table(b, G, review(G, rand[t], .5, random.Random(t), .8))))
        arr = {k: [np.array([o.get(n, [0, 0, 0]) for n in test_tables], float) for o in v] for k, v in kept.items()}
        err = np.array([errors.get(n, 0) for n in test_tables], float)
        rng, diffs = np.random.default_rng(0), defaultdict(list)
        for _ in range(1000):  # paired bootstrap over tables
            i = rng.integers(0, len(test_tables), len(test_tables))
            s = {k: np.mean([[2 * y[i, 0].sum() / (y[i, 1].sum() + err[i].sum()), y[i, 2].sum()] for y in v], 0) for k, v in arr.items()}
            for other in ("random", "largest_first"):
                diffs[other].append(s["learned"] - s[other])
        ci = {o: {"f1": np.percentile(np.array(d)[:, 0], [2.5, 97.5]).round(4).tolist(), "damaged": np.percentile(np.array(d)[:, 1], [2.5, 97.5]).round(1).tolist()}
              for o, d in diffs.items()}
        G1 = [[g for g in run if split(g["n"]) == "test"] for run in data[m]]
        out[m] = {"auc": float(np.mean(aucs)), "groups": mean(len(g) for g in G1), "edits": mean(sum(x["size"] for x in g) for g in G1),
                  "curves": {n: {str(q): avg(curves[n, q]) for q in BUDGETS} for n in ("learned", "votes", "largest_first", "evidence_gate", "random")},
                  "reviewer_80pct_right": {k: avg(v) for k, v in noisy.items()}, "ci95_learned_minus": ci}
        c = out[m]["curves"]
        print(f"{m:26s} AUC {out[m]['auc']:.2f} | no review F1 {c['learned']['0']['f1']:.3f} dmg {c['learned']['0']['damaged']:.0f} | half reviewed: "
              + "  ".join(f"{n} {c[n]['0.5']['f1']:.3f}/{c[n]['0.5']['damaged']:.0f}" for n in c) + f" | CI vs random dmg {ci['random']['damaged']}", flush=True)
    Path(a.out).write_text(json.dumps({"split": "sha256('split-v1|' + table) even = dev", "dev_tables": len(b.tables) - len(test_tables),
                                       "test_tables": len(test_tables), "methods": out}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
