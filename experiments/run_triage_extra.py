"""E11: follow-up analyses for the triage model of run_triage.py (added after its held-out result was known).

(a) feature ablation, including a version that needs only one LLM run; (b) reviewer-accuracy sweep; (c) what grouping costs compared
with deciding every cell; (d) transfer to the Raha tables edited by Gemini, with no retraining; (e) exact undo of single groups; (f) the original evidence check against random choice on all 1,000 tables;
(g) the ranking on Raha + Baran edits (a non-LLM cleaner, so without the run-agreement feature); (h) running time;
(i) a stricter hold-out: no other version of the same base model (GPT-6-astra) in training.
  PYTHONPATH=libs:. python3 -m experiments.run_triage_extra --bench <CleanBench> --sources <unzipped sources>"""
from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

from auditclean_core import Frame, Patch, SnapshotChain, apply_patch
from auditclean_eval import repair_metrics
from auditclean_guard.edits import Evidence, group_edits

from .llm.datasets import load_dataset
from .llm.systems import run_direct_edit
from .run_cleanbench import Bench
from .run_guarded_edits import apply_groups, net_gain, replay
from .run_triage import CLEANERS, OPS, build, features, fit, per_table, review, split

N = len(OPS)
FEATURE_SETS = {"all": None, "no agreement (one run)": [N + 13], "no text-change size/digits": [N + 8, N + 9], "no table evidence": [N, N + 1, N + 2],
                "no size or counts": [N + 3, N + 4, N + 5, N + 6, N + 7, N + 12]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bench", type=Path, required=True)
    ap.add_argument("--sources", type=Path, required=True)
    ap.add_argument("--out", default="results/triage_extra.json")
    a = ap.parse_args(argv)
    b, evidence = Bench(a.bench, a.sources), {}
    data = {m: build(b, evidence, m) for m in CLEANERS}
    n_err = sum(split(k[0]) == "test" for k in b.accepted)

    def score(o):
        tp, att, dmg = (sum(v[i] for v in o.values()) for i in range(3))
        return {"f1": 2 * tp / (att + n_err), "damaged": dmg}

    avg = lambda rs: {k: float(np.mean([r[k] for r in rs])) for k in rs[0]}
    dev = lambda ms: [g for o in ms for run in data[o] for g in run if g["scored"] and split(g["n"]) == "dev"]

    def trained(ms, drop):
        rows = dev(ms)
        X = np.array([g["x"] for g in rows])
        if drop:
            X = np.delete(X, drop, 1)
        f = fit(X, np.array([float(g["gain"] > 0) for g in rows]))
        return lambda gs: f(np.delete(np.array([g["x"] for g in gs]), drop, 1) if drop else np.array([g["x"] for g in gs]))

    out = {"evidence_check": {}, "ablation": {}, "reviewer": {}, "grouping": {}, "transfer": {}, "undo": {}}
    for m in CLEANERS:
        test = [[g for g in run if split(g["n"]) == "test"] for run in data[m]]
        abl = {}
        for name, drop in FEATURE_SETS.items():
            f = trained([o for o in CLEANERS if o != m], drop)
            abl[name] = avg([score(per_table(b, G, review(G, (1 - f(G)) * np.array([g["size"] for g in G]), .5))) for G in test])
        out["ablation"][m] = abl
        f = trained([o for o in CLEANERS if o != m], None)
        out["reviewer"][m] = {str(acc): avg([score(per_table(b, G, review(G, (1 - f(G)) * np.array([g["size"] for g in G]), .5, random.Random(t), acc)))
                                             for G in test for t in range(10)]) for acc in (1.0, .9, .8, .7, .6)}
        cells = []
        for G in test:  # every cell decided on its own by a perfect reviewer
            o = defaultdict(lambda: [0, 0, 0])
            for g in G:
                for x in g["g"].changes:
                    k = (g["n"], x.row, x.col)
                    if k not in b.immune and k in b.accepted and x.new in b.accepted[k]:
                        o[g["n"]][0] += 1
                        o[g["n"]][1] += 1
            cells.append(score(o))
        out["grouping"][m] = {"every_group": avg([score(per_table(b, G, [g["gain"] > 0 for g in G])) for G in test]), "every_cell": avg(cells),
                              "groups": mean(len(G) for G in test), "edits": mean(sum(g["size"] for g in G) for G in test)}
        print(m, {k: (round(v["f1"], 3), round(v["damaged"])) for k, v in abl.items()}, "| all groups", round(out["grouping"][m]["every_group"]["f1"], 3),
              "all cells", round(out["grouping"][m]["every_cell"]["f1"], 3), flush=True)

    for m in CLEANERS:
        ours, rand, prec = [], [], []
        for G in data[m]:
            flagged = [not g["g"].supported for g in G]
            def full(keep):
                o = per_table(b, G, keep)
                tp, att, dmg = (sum(v[i] for v in o.values()) for i in range(3))
                return {"f1": 2 * tp / (att + len(b.accepted)), "damaged": dmg, "precision": tp / max(1, att)}
            ours.append(full([not fl or g["gain"] > 0 for g, fl in zip(G, flagged)]))
            prec.append({"accepted": full([not fl for fl in flagged])["precision"], "flagged": full(flagged)["precision"]})
            for t in range(20):
                pick = set(random.Random(t).sample(range(len(G)), sum(flagged)))
                rand.append(full([i not in pick or g["gain"] > 0 for i, g in enumerate(G)]))
        out["evidence_check"][m] = {"guided": avg(ours), "random": avg(rand), "precision": avg(prec), "decisions": mean(sum(not g["g"].supported for g in G) for G in data[m])}
        print("evidence check", m, {k: {a: round(c, 3) for a, c in v.items()} if isinstance(v, dict) else v for k, v in out["evidence_check"][m].items()}, flush=True)

    f = trained(CLEANERS, None)  # trained on CleanBench development tables only
    for ds in ("hospital", "beers", "flights", "synthetic"):
        dirty, clean = load_dataset(ds)
        props = [run_direct_edit(replay("results/llm_cache"), dirty, 25, s)[0] for s in range(3)]
        votes, ev, res = Counter(), Evidence(dirty), defaultdict(list)
        plain = []
        for p in props:
            gs = group_edits(dirty, p)
            plain.append(gs)
            votes.update((x.row, x.col, x.new) for g in gs for x in g.changes)
        for gs in plain:
            total = sum(len(g.changes) for g in gs)
            G = [{"x": features(ev, g, mean(votes[x.row, x.col, x.new] for x in g.changes) / 3, total), "size": len(g.changes), "gain": net_gain(g.changes, clean)} for g in gs]
            size = np.array([g["size"] for g in G], float)
            ours = (1 - f(G)) * size
            for q in (0, .1, .25, .5, 1.0):
                def run(pr):
                    r = repair_metrics(dirty, clean, apply_groups(dirty, [g for g, k in zip(gs, review(G, pr, q)) if k]))
                    return {"f1": r.f1, "damaged": r.n_damaged, "wrong": r.n_wrong_fixes}
                res["learned", q].append(run(ours))
                res["largest_first", q].append(run(size))
                res["random", q].append(avg([run(np.random.default_rng(t).random(len(G))) for t in range(10)]))
        out["transfer"][ds] = {"groups": mean(len(g) for g in plain), **{f"{n}@{q}": avg(v) for (n, q), v in res.items()}}
        print(ds, {k: (round(v["f1"], 3), round(v["damaged"], 1), round(v["wrong"], 1)) for k, v in out["transfer"][ds].items() if k != "groups"}, flush=True)

    drop = FEATURE_SETS["no agreement (one run)"]
    f1run = trained(CLEANERS, drop)
    out["raha_baran"] = {}
    for ds in ("hospital", "beers", "flights", "synthetic"):
        dirty, clean = load_dataset(ds)
        ev, res, ng = Evidence(dirty), defaultdict(list), []
        for s in range(3):
            gs = group_edits(dirty, Frame.from_csv(f"results/baselines_repaired/{ds}_{s}_repaired.csv"))
            total = sum(len(g.changes) for g in gs)
            G = [{"x": features(ev, g, 0.0, total), "size": len(g.changes), "gain": net_gain(g.changes, clean)} for g in gs]
            size = np.array([g["size"] for g in G], float)
            ng.append(len(gs))
            for q in (0, .5, 1.0):
                def run(pr):
                    r = repair_metrics(dirty, clean, apply_groups(dirty, [g for g, k in zip(gs, review(G, pr, q)) if k]))
                    return {"f1": r.f1, "damaged": r.n_damaged, "wrong": r.n_wrong_fixes}
                res["learned", q].append(run((1 - f1run(G)) * size))
                res["largest_first", q].append(run(size))
                res["random", q].append(avg([run(np.random.default_rng(t).random(len(G))) for t in range(10)]))
        out["raha_baran"][ds] = {"groups": mean(ng), **{f"{n}@{q}": avg(v) for (n, q), v in res.items()}}
        print("raha+baran", ds, {k: (round(v["f1"], 3), round(v["damaged"], 1), round(v["wrong"], 1)) for k, v in out["raha_baran"][ds].items() if k != "groups"}, flush=True)
    t0 = time.perf_counter()
    build(b, {}, "gpt_5_2_prompt_tuned")
    out["time"] = {"cleaner": "GPT-5.2", "tables_with_edits_3_runs": sum(len({g["n"] for g in run}) for run in data["gpt_5_2_prompt_tuned"]),
                   "group_and_feature_seconds_3_runs": round(time.perf_counter() - t0, 2)}
    print(out["time"])

    out["family_holdout"] = {}
    astra = [m for m in CLEANERS if "astra" in m]
    f = trained([m for m in CLEANERS if m not in astra], None)
    for m in astra:
        test = [[g for g in run if split(g["n"]) == "test"] for run in data[m]]
        out["family_holdout"][m] = avg([score(per_table(b, G, review(G, (1 - f(G)) * np.array([g["size"] for g in G]), .5))) for G in test])
        print("family hold-out", m, out["family_holdout"][m], flush=True)

    tried = ok = full = tables = 0
    t0, edits = time.perf_counter(), 0
    for m in CLEANERS:  # first run of every cleaner: commit all groups, undo one, compare digests; then roll everything back
        by = defaultdict(list)
        for g in data[m][0]:
            by[g["n"]].append(g["g"])
        for n, gs in by.items():
            chain = SnapshotChain(b.tables[n])
            for i, g in enumerate(gs):
                chain.commit(f"g{i}", g.patch)
                edits += len(g.changes)
            for i in random.Random(n).sample(range(len(gs)), min(3, len(gs))):
                rest = Patch(tuple(c for h in gs[:i] + gs[i + 1:] for c in h.changes))
                tried += 1
                ok += apply_patch(chain.head, gs[i].patch.inverse()).digest() == apply_patch(b.tables[n], rest).digest()
            tables += 1
            full += chain.revert_to(0) and chain.head.digest() == b.tables[n].digest() and chain.ledger.verify(chain.ledger.head)[0]
    out["undo"] = {"table_cleaner_pairs": tables, "edits": edits, "single_group_undo_tried": tried, "single_group_undo_exact": ok, "full_rollback_exact": full,
                   "seconds": round(time.perf_counter() - t0, 1)}
    print(out["undo"])
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
