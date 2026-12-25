"""E12: is the edit-group ranking stable? Follow-up tests on the saved CleanBench outputs (run after the held-out result was known;
the ranking model, its inputs and its settings are unchanged unless a test says otherwise).

(a) the 13 other cleaners of CleanBench; (b) 50 random table splits; (c) number of labelled tables; (d) other ranking models;
(e) reviewers with one-sided mistakes and reviewers who look at a few example cells; (f) damage by edit operation;
(g) review effort needed for a target; (h) running time on large tables. Needs numpy and scikit-learn.
  PYTHONPATH=libs:. python3 -m experiments.run_robustness --bench <CleanBench> --sources <unzipped sources>"""
from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier

from auditclean_core import CellChange, Frame, Patch, apply_patch
from auditclean_guard.edits import Evidence, group_edits

from .llm.datasets import load_dataset
from .run_cleanbench import Bench, load_run
from .run_triage import CLEANERS, OPS, build, features, fit, split

VOTES = len(OPS) + 13


class Run:
    """One saved run as arrays: per edit group its inputs, table, size, repairs, scored edits and damaged cells."""

    def __init__(self, b, groups):
        self.x = np.array([g["x"] for g in groups])
        self.n = np.array([g["n"] for g in groups])
        self.size = np.array([g["size"] for g in groups], float)
        self.op = np.array([g["g"].op[0] for g in groups])
        self.gain = np.array([g["gain"] for g in groups])
        self.scored = np.array([g["scored"] for g in groups])
        c, self.cells = [], []
        for g in groups:
            s = []  # per cell: +1 correct repair, 0 wrong repair, -1 damaged; ambiguous cells left out
            for ch in g["g"].changes:
                k = (g["n"], ch.row, ch.col)
                if k not in b.immune:
                    s.append((ch.new in b.accepted[k]) * 1 if k in b.accepted else -1)
            self.cells.append(s)
            c.append((s.count(1), len(s), s.count(-1)))
        self.c = np.array(c, float)

    def take(self, m):
        r = object.__new__(Run)
        for a in ("x", "n", "size", "op", "gain", "scored", "c"):
            setattr(r, a, getattr(self, a)[m])
        r.cells = [s for s, k in zip(self.cells, m) if k]
        return r


def top(pr, q):
    f = np.zeros(len(pr), bool)
    f[np.argsort(-pr, kind="stable")[:round(q * len(pr))]] = True
    return f


def score(r, keep, n_err):
    tp, att, dmg = r.c[keep].sum(0)
    return np.array([2 * tp / (att + n_err), dmg])


def reviewed(r, pr, q, n_err):
    return score(r, ~top(pr, q) | (r.gain > 0), n_err)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bench", type=Path, required=True)
    ap.add_argument("--sources", type=Path, required=True)
    ap.add_argument("--out", default="results/robustness.json")
    a = ap.parse_args(argv)
    b, evidence, out = Bench(a.bench, a.sources), {}, {}
    data = {m: [Run(b, g) for g in build(b, evidence, m)] for m in CLEANERS}
    tables = sorted(b.tables)
    err = Counter(k[0] for k in b.accepted)
    n_err = lambda S: sum(err[t] for t in S)
    dev0, test0 = [{t for t in tables if split(t) == h} for h in ("dev", "test")]
    cut = lambda r, S: r.take(np.isin(r.n, list(S)))

    def train(ms, S, drop=(), model=None):
        rs = [r for m in ms for r in data[m]]
        X = np.concatenate([r.x[r.scored & np.isin(r.n, S)] for r in rs])
        y = np.concatenate([(r.gain > 0)[r.scored & np.isin(r.n, S)] for r in rs]).astype(float)
        cols = [i for i in range(X.shape[1]) if i not in drop]
        if model is None:
            f = fit(X[:, cols], y)
            return lambda x: f(x[:, cols])
        model.fit(X[:, cols], y)
        return lambda x: model.predict_proba(x[:, cols])[:, 1]

    save = lambda: Path(a.out).write_text(json.dumps(out, indent=1))
    E0, dl, tl = n_err(test0), list(dev0), list(test0)
    say = lambda *x: print(*x, flush=True)

    # (a) other cleaners: excel and google_sheets have one run, so the run-agreement input is left out for all
    f = train(CLEANERS, dl, (VOTES,))
    out["other_cleaners"] = {}
    for d in sorted((b.root / "methods").iterdir()):
        if d.name in CLEANERS or not d.is_dir():
            continue
        res = []
        for rd in sorted(d.glob("run_*")):
            edits, by, groups = load_run(b, rd)[1], {}, []
            for (n, i, c), v in sorted(edits.items()):
                by.setdefault(n, []).append(CellChange(i, c, b.tables[n].rows[i][c], v))
            for n, chs in by.items():
                if n not in test0:
                    continue
                ev = evidence.setdefault(n, Evidence(b.tables[n]))
                for g in group_edits(b.tables[n], apply_patch(b.tables[n], Patch(tuple(chs)))):
                    groups.append({"n": n, "g": g, "x": features(ev, g, 0.0, len(chs)), "gain": b.gain(n, g.changes), "size": len(g.changes), "scored": True})
            r = Run(b, groups)
            rng = np.random.default_rng(0)
            row = {"groups": len(groups), "edits": float(r.size.sum())}
            for name, v in (("none", score(r, np.ones(len(groups), bool), E0)), ("ours", reviewed(r, (1 - f(r.x)) * r.size, .5, E0)),
                            ("largest", reviewed(r, r.size, .5, E0)), ("random", np.mean([reviewed(r, rng.random(len(groups)), .5, E0) for _ in range(10)], 0))):
                row[name + "_f1"], row[name + "_damaged"] = map(float, v)
            res.append(row)
        out["other_cleaners"][d.name] = {"runs": len(res), **{k: float(np.mean([x[k] for x in res])) for k in res[0]}}
        say(d.name, {k: round(v, 3) for k, v in out["other_cleaners"][d.name].items()})
    save()

    # (b) 50 random splits of the tables into two halves
    out["splits"] = {m: [] for m in CLEANERS}
    for s in range(50):
        t = tables[:]
        random.Random(s).shuffle(t)
        tr, te = t[:500], set(t[500:])
        e, rng = n_err(te), np.random.default_rng(s)
        for m in CLEANERS:
            f = train([o for o in CLEANERS if o != m], tr)
            v = []
            for r in data[m]:
                r = cut(r, te)
                v.append(np.concatenate([score(r, np.ones(len(r.n), bool), e), reviewed(r, (1 - f(r.x)) * r.size, .5, e), reviewed(r, r.size, .5, e),
                                         np.mean([reviewed(r, rng.random(len(r.n)), .5, e) for _ in range(5)], 0)]))
            out["splits"][m].append(np.mean(v, 0).tolist())  # f1, damaged for: none, ours, largest, random
    for m in CLEANERS:
        A = np.array(out["splits"][m])
        say("splits", m, "removed ours/largest/random %", (100 * (1 - A[:, [3, 5, 7]] / A[:, [1]])).mean(0).round(1), "ours<random", (A[:, 3] < A[:, 7]).sum(),
            "ours<largest", (A[:, 3] < A[:, 5]).sum(), "f1 up", (A[:, 2] > A[:, 0]).sum())
    save()

    # (c) how many labelled tables the ranking needs
    out["learning"] = {m: {} for m in CLEANERS}
    test = {m: [cut(r, test0) for r in data[m]] for m in CLEANERS}
    for m in CLEANERS:
        for k in (10, 25, 50, 100, 200, len(dl)):
            v = []
            for s in range(1 if k == len(dl) else 20):
                f = train([o for o in CLEANERS if o != m], random.Random(s).sample(sorted(dl), k))
                v.append(float(np.mean([reviewed(r, (1 - f(r.x)) * r.size, .5, E0)[1] for r in test[m]])))
            out["learning"][m][k] = v
        say("learning", m, {k: round(np.mean(v), 1) for k, v in out["learning"][m].items()})
    save()

    # (d) other ranking models and priorities, on the original split
    out["models"] = {}
    nosize = [len(OPS) + i for i in (3, 4, 5, 6, 7, 12)]
    for m in CLEANERS:
        ms, row = [o for o in CLEANERS if o != m], {}
        fs = {"logistic": train(ms, dl), "logistic_no_size": train(ms, dl, nosize),
              "forest": train(ms, dl, (), RandomForestClassifier(300, min_samples_leaf=5, random_state=0, n_jobs=2)),
              "boosting": train(ms, dl, (), HistGradientBoostingClassifier(random_state=0))}
        for name, f in fs.items():
            row[name] = float(np.mean([reviewed(r, (1 - f(r.x)) * r.size, .5, E0)[1] for r in test[m]]))
        row["probability_only"] = float(np.mean([reviewed(r, 1 - fs["logistic"](r.x), .5, E0)[1] for r in test[m]]))
        row["size_only"] = float(np.mean([reviewed(r, r.size, .5, E0)[1] for r in test[m]]))
        out["models"][m] = row
        say("models", m, {k: round(v, 1) for k, v in row.items()})
    save()

    # (e) reviewers; (f) operations; (g) effort
    out["reviewer_bias"], out["reviewer_examples"], out["operations"], out["effort"] = {}, {}, {}, {}
    grid = (0, .1, .2, .3, .4, .5)
    for m in CLEANERS:
        f = train([o for o in CLEANERS if o != m], dl)
        pri = [(1 - f(r.x)) * r.size for r in test[m]]
        rng = np.random.default_rng(1)
        G = {}
        for wa in grid:        # share of harmful groups accepted by mistake
            for wr in grid:    # share of useful groups rejected by mistake
                v = []
                for r, p in zip(test[m], pri):
                    t = top(p, .5)
                    for _ in range(10):
                        u = rng.random(len(p))
                        v.append(score(r, ~t | np.where(r.gain > 0, u >= wr, u < wa), E0))
                G[f"{wa}|{wr}"] = np.mean(v, 0).tolist()
        out["reviewer_bias"][m] = G
        K = {}
        for k in (1, 3, 5):    # the reviewer judges k random cells of the group correctly and accepts if most are repairs
            v = []
            for r, p in zip(test[m], pri):
                t = top(p, .5)
                for d in range(10):
                    R = random.Random(d)
                    ok = np.array([bool(s) and (lambda z: 2 * z.count(1) > len(z))(R.sample(s, min(k, len(s)))) for s in r.cells])
                    v.append(score(r, ~t | ok, E0))
            K[k] = np.mean(v, 0).tolist()
        out["reviewer_examples"][m] = K
        z = {}
        for o in OPS:
            z[o] = {"repairs": float(np.mean([r.c[r.op == o, 0].sum() for r in test[m]])), "damaged": float(np.mean([r.c[r.op == o, 2].sum() for r in test[m]])),
                    "damaged_after": float(np.mean([r.c[(r.op == o) & (~top(p, .5) | (r.gain > 0)), 2].sum() for r, p in zip(test[m], pri)]))}
        out["operations"][m] = z
        eff = {}
        for name, ps in (("ours", pri), ("largest", [r.size for r in test[m]]), ("random", None)):
            for goal in (.5, .8, .9):
                v = []
                for i, r in enumerate(test[m]):
                    for d in range(10 if ps is None else 1):
                        p = np.random.default_rng(d).random(len(r.n)) if ps is None else ps[i]
                        idx = np.argsort(-p, kind="stable")
                        gone = np.cumsum(np.where(r.gain[idx] > 0, 0, r.c[idx, 2]))
                        v.append((np.searchsorted(gone, goal * r.c[:, 2].sum()) + 1) / len(idx))
                eff[f"{name}@{goal}"] = float(np.mean(v))
        out["effort"][m] = eff
        say("bias", m, "accept-all-too-easily .3:", np.round(G["0.3|0"], 3), "too strict .3:", np.round(G["0|0.3"], 3), "examples", {k: np.round(v, 3).tolist() for k, v in K.items()})
        say("ops", m, {o: (round(v["repairs"]), round(v["damaged"]), round(v["damaged_after"])) for o, v in z.items()})
        say("effort", m, {k: round(v, 2) for k, v in eff.items()})
    save()

    # (h) time on large tables: the Beers table repeated, 1% of its cells edited
    f, out["scaling"] = train(CLEANERS, dl), []
    dirty = load_dataset("beers")[0]
    for rows in (1000, 10000, 50000, 100000):
        R = random.Random(0)
        body = [dirty.rows[i % len(dirty.rows)] for i in range(rows)]
        new = [list(r) for r in body]
        for _ in range(rows * len(dirty.columns) // 100):
            i, j = R.randrange(rows), R.randrange(len(dirty.columns))
            new[i][j] = R.choice((new[i][j] + " ", new[i][j].upper(), body[R.randrange(rows)][j], ""))
        A, B = Frame(dirty.columns, tuple(body)), Frame(dirty.columns, tuple(map(tuple, new)))
        t0 = time.perf_counter()
        gs, ev = group_edits(A, B), Evidence(A)
        x = np.array([features(ev, g, 0.0, 1) for g in gs])
        np.argsort(-(1 - f(x)) * np.array([len(g.changes) for g in gs]))
        out["scaling"].append({"rows": rows, "cells": rows * len(dirty.columns), "groups": len(gs), "seconds": round(time.perf_counter() - t0, 2)})
        say("scaling", out["scaling"][-1])
    save()


if __name__ == "__main__":
    main()
