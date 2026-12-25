"""E7: cost of the safety machinery in the pure-Python reference implementation (single core).

Run:  PYTHONPATH=libs:. python3 -m experiments.run_overhead
"""
from __future__ import annotations

import json
import os
import platform
import statistics
import time
from pathlib import Path

from auditclean_core import Ledger, SnapshotChain
from auditclean_guard import StepSpec, dry_run, evaluate

from .llm.sandbox import sandbox_dry_run
from .step_library import LIBRARY
from .synthetic import make_table

OUT = Path("results")


def med_ms(fn, reps=3):
    ts = []
    for _ in range(reps):
        t = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(ts), 1)


def main():
    step = next(s for s in LIBRARY if s.id == "g_city_strip")
    res = {"python": platform.python_version(), "machine": platform.machine(), "cpus": os.cpu_count(), "rows": {}}
    for n in (1_000, 10_000, 100_000):
        dirty, _ = make_table(0, n)
        patch = dry_run(dirty, step)
        row = {"cells": n * len(dirty.columns), "cells_changed": len(patch),
               "dry_run_ms": med_ms(lambda: dry_run(dirty, step)),
               "guardrails_ms": med_ms(lambda: evaluate(dirty, step, patch)),
               "digest_ms": med_ms(lambda: dirty.digest())}

        def commit_revert():
            chain = SnapshotChain(dirty)
            chain.commit("s", patch)
            return chain
        row["commit_ms"] = med_ms(commit_revert)
        chain = commit_revert()
        row["revert_ms"] = med_ms(lambda: chain.revert_to(0))
        sb = StepSpec("sb", "t", step.targets, step.fn, "", "def transform(value, row):\n    return value.strip()")
        row["sandbox_dry_run_ms"] = med_ms(lambda: sandbox_dry_run(dirty, sb), reps=3)
        res["rows"][str(n)] = row
        print(n, row, flush=True)
    led = Ledger()
    for i in range(1000):
        led.append("user", "step_applied", {"i": i}, ts="t")
    res["ledger_verify_1000_entries_ms"] = med_ms(lambda: led.verify(led.head))
    print("ledger verify (1,000 entries):", res["ledger_verify_1000_entries_ms"], "ms")
    (OUT / "overhead_results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
