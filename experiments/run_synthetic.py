"""E3: guardrail effectiveness and pipeline outcomes on seeded synthetic tables (no LLM in the loop).

Run:  PYTHONPATH=libs:. python3 -m experiments.run_synthetic --trials 300
Design fixed before running: K=8 steps per plan, p_bad in {0.2, 0.5}, 250 rows, tables seeded 0..T-1.
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import random
import re
import time
from pathlib import Path

from auditclean_core import Frame, apply_patch
from auditclean_eval import bootstrap_ci, cluster_bootstrap_ci, repair_metrics, step_effect
from auditclean_guard import dry_run, evaluate

from .step_library import BAD, GOOD
from .synthetic import COLS, make_table

OUT = Path("results")
POLICIES = ["noop", "find_replace", "auto", "guard", "guard+review", "oracle"]


def replace_all(frame, find, repl, cols=None):
    pat = re.compile(re.escape(find), re.I)  # Excel / Sheets default: case-insensitive substring
    rows = [[pat.sub(lambda m: repl, v) if cols is None or c in cols else v for c, v in enumerate(r)] for r in frame.rows]
    return Frame.from_rows(frame.columns, rows)


def find_replace(dirty):
    f = replace_all(dirty, "al", "AL")
    f = replace_all(f, "ga", "GA")
    f = replace_all(f, " ", "", {COLS.index("City")})
    return replace_all(f, "N/A", "0")


def sample_plan(rng, p_bad, k):
    g, b = GOOD[:], BAD[:]
    rng.shuffle(g)
    rng.shuffle(b)
    plan = []
    for _ in range(k):
        pool = b if rng.random() < p_bad else g
        pool = pool or (g if pool is b else b)
        plan.append(pool.pop())
    return plan


def run_policy(dirty, clean, plan, mode):
    cur, recs = dirty, []
    for step in plan:
        patch = dry_run(cur, step)
        nxt = apply_patch(cur, patch)
        eff = step_effect(cur, nxt, clean)
        flags = evaluate(cur, step, patch)
        gain = eff.fixed - eff.broken
        ok = {"auto": True, "guard": not flags, "guard+review": (not flags) or gain > 0, "oracle": gain > 0}[mode]
        recs.append({"id": step.id, "label": step.label, "flags": sorted({f.code for f in flags}),
                     "harmful": eff.harmful, "fixed": eff.fixed, "broken": eff.broken, "applied": ok})
        if ok:
            cur = nxt
    return cur, recs


def ratio(a, b):
    return a / b if b else 1.0


def main(trials, rows, k):
    t0 = time.time()
    summary = {"config": {"trials": trials, "rows": rows, "steps_per_plan": k, "python": platform.python_version()}}
    trial_rows = []
    for p_bad in (0.2, 0.5):
        per = {p: {"f1": [], "precision": [], "recall": [], "damage_rate": [], "net_gain": []} for p in POLICIES}
        step_clusters, steps_all = [], []
        for t in range(trials):
            dirty, clean = make_table(t, rows)
            plan = sample_plan(random.Random(f"{p_bad}-{t}"), p_bad, k)
            outs = {"noop": dirty, "find_replace": find_replace(dirty)}
            for mode in ("auto", "guard", "guard+review", "oracle"):
                outs[mode], recs = run_policy(dirty, clean, plan, mode)
                if mode == "auto":
                    steps_all += [dict(r, trial=t) for r in recs]
                    tp = sum(r["harmful"] and bool(r["flags"]) for r in recs)
                    fp = sum((not r["harmful"]) and bool(r["flags"]) for r in recs)
                    fn = sum(r["harmful"] and not r["flags"] for r in recs)
                    step_clusters.append((tp, fp, fn, len(recs) - tp - fp - fn))
            for p in POLICIES:
                m = repair_metrics(dirty, clean, outs[p])
                for key in per[p]:
                    per[p][key].append(getattr(m, key))
                trial_rows.append({"p_bad": p_bad, "trial": t, "policy": p, **{kk: getattr(m, kk) for kk in per[p]}})
        pol = {}
        for p in POLICIES:
            pol[p] = {}
            for key, vals in per[p].items():
                lo, hi = bootstrap_ci(vals, n_boot=2000, seed=1)
                pol[p][key] = {"mean": sum(vals) / len(vals), "ci": [lo, hi]}
        diffs = {}
        for p in ("find_replace", "guard", "guard+review", "oracle"):
            for key in ("damage_rate", "f1"):
                d = [a - b for a, b in zip(per[p][key], per["auto"][key])]
                lo, hi = bootstrap_ci(d, n_boot=2000, seed=2)
                diffs[f"{p}_minus_auto_{key}"] = {"mean": sum(d) / len(d), "ci": [lo, hi]}
        # step-level guardrail detection
        met = {"precision": lambda c: ratio(c[0], c[0] + c[1]), "recall": lambda c: ratio(c[0], c[0] + c[2]),
               "false_flag_rate": lambda c: ratio(c[1], c[1] + c[3])}
        tot = [sum(c[j] for c in step_clusters) for j in range(4)]
        det = {"counts": {"tp": tot[0], "fp": tot[1], "fn": tot[2], "tn": tot[3]}}
        for name, fn in met.items():
            lo, hi = cluster_bootstrap_ci(step_clusters, fn, n_boot=2000, seed=3)
            det[name] = {"value": fn(tot), "ci": [lo, hi]}
        cats, misses, by_code, good_flag = {}, {}, {}, {}
        for r in steps_all:
            cat = r["label"].split(":")[-1] if r["label"] != "good" else "good"
            c = cats.setdefault(cat, {"steps": 0, "harmful": 0, "harmful_flagged": 0, "flagged": 0})
            c["steps"] += 1
            c["flagged"] += bool(r["flags"])
            c["harmful"] += r["harmful"]
            c["harmful_flagged"] += r["harmful"] and bool(r["flags"])
            if r["harmful"] and not r["flags"]:
                misses[r["id"]] = misses.get(r["id"], 0) + 1
            if r["harmful"]:
                for code in r["flags"]:
                    by_code[code] = by_code.get(code, 0) + 1
            if r["label"] == "good":
                g = good_flag.setdefault(r["id"], [0, 0])
                g[0] += 1
                g[1] += bool(r["flags"])
        summary[f"p_bad_{p_bad}"] = {"policies": pol, "paired_differences": diffs, "guardrail_detection": det,
                                     "by_category": cats, "missed_harmful_by_step": misses,
                                     "codes_firing_on_harmful": by_code,
                                     "good_step_flag_rate": {k_: v[1] / v[0] for k_, v in good_flag.items()}}
    summary["seconds"] = round(time.time() - t0, 1)
    OUT.mkdir(exist_ok=True)
    (OUT / "synthetic_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with open(OUT / "synthetic_trials.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(trial_rows[0]))
        w.writeheader()
        w.writerows(trial_rows)
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=300)
    ap.add_argument("--rows", type=int, default=250)
    ap.add_argument("--k", type=int, default=8)
    a = ap.parse_args()
    s = main(a.trials, a.rows, a.k)
    for key in ("p_bad_0.2", "p_bad_0.5"):
        print("\n==", key)
        for p, m in s[key]["policies"].items():
            print(f"{p:13s} F1 {m['f1']['mean']:.3f}  prec {m['precision']['mean']:.3f}  rec {m['recall']['mean']:.3f}  damage {m['damage_rate']['mean']:.4f}  net {m['net_gain']['mean']:.1f}")
        d = s[key]["guardrail_detection"]
        print("guardrail", d["counts"], {k: round(d[k]["value"], 3) for k in ("precision", "recall", "false_flag_rate")})
        print("by category", s[key]["by_category"])
        print("missed", s[key]["missed_harmful_by_step"])
    print("seconds", s["seconds"])
