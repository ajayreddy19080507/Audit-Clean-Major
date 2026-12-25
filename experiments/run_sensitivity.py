"""E4 guardrail ablation, E5 G2-threshold sensitivity, E6 reviewer-accuracy sensitivity.

Uses the same seeded tables and plans as E3. Guardrail signals are computed once per (table state, step) and re-used,
so thresholds, ablations and reviewer noise can be varied cheaply. The baseline configuration must reproduce E3 exactly.
Run:  PYTHONPATH=libs:. python3 -m experiments.run_sensitivity
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

from auditclean_core import apply_patch
from auditclean_eval import bootstrap_ci, cluster_bootstrap_ci, repair_metrics, step_effect
from auditclean_guard import Policy, dry_run, evaluate, g2_ratio

from .run_synthetic import sample_plan
from .synthetic import make_table

OUT = Path("results")
OFF = Policy(max_change_ratio=10.0)  # G2 never fires here; its ratio is stored and compared with theta afterwards
CODES = ["G1", "G2", "G4", "G5", "G6", "G7", "G8"]
THETAS = [0.1, 0.2, 0.3, 0.4, 0.5, 0.7, 1.0]
ACCS = [1.0, 0.95, 0.9, 0.8, 0.7, 0.6, 0.5]


class Signals:
    def __init__(self, clean):
        self.clean, self.cache = clean, {}

    def get(self, cur, step):
        key = (cur.digest(), step.id)
        if key not in self.cache:
            patch = dry_run(cur, step)
            nxt = apply_patch(cur, patch)
            flags = evaluate(cur, step, patch, OFF)
            self.cache[key] = (nxt, step_effect(cur, nxt, self.clean), frozenset(f.code for f in flags), g2_ratio(cur, step, patch))
        return self.cache[key]


def run(dirty, plan, mode, sig, theta=0.3, disabled=(), acc=1.0, rng=None):
    cur, recs = dirty, []
    for step in plan:
        nxt, eff, other, ratio = sig.get(cur, step)
        codes = set(other) | ({"G2"} if ratio > theta else set())
        flagged = bool(codes - set(disabled))
        gain = eff.fixed - eff.broken
        if mode == "auto" or not flagged:
            ok = True
        else:
            ok = (gain > 0) if rng.random() < acc else not (gain > 0)
        recs.append((eff.harmful, flagged))
        if ok:
            cur = nxt
    return cur, recs


def evaluate_config(tables, plans, theta=0.3, disabled=(), acc=1.0, tag=""):
    f1s, dmgs, precs, clusters = [], [], [], []
    for t, (dirty, clean, sig) in enumerate(tables):
        _, recs = run(dirty, plans[t], "auto", sig, theta, disabled)
        tp = sum(h and f for h, f in recs); fp = sum((not h) and f for h, f in recs)
        fn = sum(h and not f for h, f in recs); tn = len(recs) - tp - fp - fn
        clusters.append((tp, fp, fn, tn))
        out, _ = run(dirty, plans[t], "review", sig, theta, disabled, acc, random.Random(f"rev-{t}-{acc}{tag}"))
        m = repair_metrics(dirty, clean, out)
        f1s.append(m.f1); dmgs.append(m.damage_rate); precs.append(m.precision)
    tot = [sum(c[j] for c in clusters) for j in range(4)]
    rate = lambda a, b: a / b if b else 1.0
    res = {"counts": dict(zip(("tp", "fp", "fn", "tn"), tot))}
    for name, fn in (("recall", lambda c: rate(c[0], c[0] + c[2])), ("false_flag_rate", lambda c: rate(c[1], c[1] + c[3])),
                     ("precision", lambda c: rate(c[0], c[0] + c[1]))):
        lo, hi = cluster_bootstrap_ci(clusters, fn, n_boot=1000, seed=3)
        res[name] = {"value": fn(tot), "ci": [lo, hi]}
    for name, vals in (("f1", f1s), ("damage_rate", dmgs)):
        lo, hi = bootstrap_ci(vals, n_boot=1000, seed=1)
        res[name] = {"mean": sum(vals) / len(vals), "ci": [lo, hi]}
    return res


def main(trials=300, rows=250, k=8):
    t0 = time.time()
    summary = {"config": {"trials": trials, "rows": rows, "steps_per_plan": k}}
    e3 = json.load(open(OUT / "synthetic_results.json", encoding="utf-8"))
    for p_bad in (0.2, 0.5):
        tables, plans = [], []
        for t in range(trials):
            dirty, clean = make_table(t, rows)
            tables.append((dirty, clean, Signals(clean)))
            plans.append(sample_plan(random.Random(f"{p_bad}-{t}"), p_bad, k))
        auto = {"f1": [], "damage_rate": []}
        for t, (dirty, clean, sig) in enumerate(tables):
            out, _ = run(dirty, plans[t], "auto", sig)
            m = repair_metrics(dirty, clean, out)
            auto["f1"].append(m.f1); auto["damage_rate"].append(m.damage_rate)
        S = {"auto": {k_: {"mean": sum(v) / len(v), "ci": list(bootstrap_ci(v, n_boot=1000, seed=1))} for k_, v in auto.items()}}
        S["ablation"] = {"none": evaluate_config(tables, plans)}
        for c in CODES:
            S["ablation"][c] = evaluate_config(tables, plans, disabled=(c,))
        S["threshold"] = {str(th): evaluate_config(tables, plans, theta=th) for th in THETAS}
        S["noise"] = {str(a): evaluate_config(tables, plans, acc=a) for a in ACCS}
        base, ref = S["ablation"]["none"], e3[f"p_bad_{p_bad}"]
        same = (abs(base["f1"]["mean"] - ref["policies"]["guard+review"]["f1"]["mean"]) < 1e-12
                and abs(base["damage_rate"]["mean"] - ref["policies"]["guard+review"]["damage_rate"]["mean"]) < 1e-12
                and base["counts"] == ref["guardrail_detection"]["counts"])
        S["consistent_with_E3"] = same
        print(f"p_bad={p_bad}: baseline reproduces E3 exactly: {same}")
        summary[f"p_bad_{p_bad}"] = S
    summary["seconds"] = round(time.time() - t0, 1)
    (OUT / "sensitivity_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    S = summary["p_bad_0.5"]
    print("auto  damage %.2f%%  F1 %.3f" % (100 * S["auto"]["damage_rate"]["mean"], S["auto"]["f1"]["mean"]))
    for c, v in S["ablation"].items():
        print(f"ablate {c:4s} recall {v['recall']['value']:.3f} falseflag {v['false_flag_rate']['value']:.3f} damage {100*v['damage_rate']['mean']:.2f}% F1 {v['f1']['mean']:.3f}")
    for th, v in S["threshold"].items():
        print(f"theta {th:4s} recall {v['recall']['value']:.3f} falseflag {v['false_flag_rate']['value']:.3f} damage {100*v['damage_rate']['mean']:.2f}% F1 {v['f1']['mean']:.3f}")
    for a, v in S["noise"].items():
        print(f"acc {a:4s} damage {100*v['damage_rate']['mean']:.2f}% [{100*v['damage_rate']['ci'][0]:.2f},{100*v['damage_rate']['ci'][1]:.2f}] F1 {v['f1']['mean']:.3f}")
    print("seconds", summary["seconds"])


if __name__ == "__main__":
    main()
