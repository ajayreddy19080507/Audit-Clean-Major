"""The compared systems. Ground truth (`clean`) is used ONLY to compute logs and oracle review decisions, never in prompts."""
from __future__ import annotations

import json
import random

from auditclean_core import Frame, apply_patch
from auditclean_eval import step_effect
from auditclean_guard import evaluate

from .plan import PlanStep, parse_plan, strip_fences, to_spec
from .profile import profile, select_rows
from .prompts import direct_prompts, planner_prompts
from .providers import ProviderError
from .sandbox import SandboxError, run_cells, sandbox_dry_run


def propose_plan(provider, dirty: Frame, k_sample: int, seed: int, max_steps: int):
    """One planner call: the model sees the column profile and k sample rows, never the whole table."""
    system, user = planner_prompts(profile(dirty), select_rows(dirty, k_sample, seed), max_steps)
    c = provider.complete(system, user, temperature=0.0, seed=seed, json_mode=True)
    steps, issues = parse_plan(c.text, list(dirty.columns), max_steps)
    return steps, {"issues": issues, "valid_steps": len(steps)}


def check_contracts(step: PlanStep, columns: list[str]) -> tuple[bool, str]:
    """Run the step's own examples through the sandbox; every example must produce its expected output."""
    if not step.examples:
        return False, "no_examples"
    col, blank = step.targets[0], [""] * len(columns)
    rows = []
    for inp, _ in step.examples:
        r = list(blank)
        r[col] = inp
        rows.append(tuple(r))
    try:
        outs = run_cells(step.code, Frame(tuple(columns), tuple(rows)), (col,))
    except SandboxError as e:
        return False, e.kind
    return (all(o == exp for (_, exp), o in zip(step.examples, outs)), "mismatch")


def run_pipeline(dirty: Frame, clean: Frame, steps: list[PlanStep], mode: str, reviewer_acc: float = 1.0, rng=None):
    """mode: auto (apply all) | contracts (+contract tests) | guard (+guardrails, flagged steps rejected)
    | review (+guardrails; flagged steps decided by a simulated reviewer that is right with probability reviewer_acc)."""
    cols, cur, logs, rng = list(dirty.columns), dirty, [], rng or random.Random(0)
    for st in steps:
        spec = to_spec(st)
        log = {"id": st.id, "title": st.title, "targets": [cols[i] for i in st.targets], "flags": [], "applied": False}
        try:
            if mode != "auto":
                ok, why = check_contracts(st, cols)
                log["contract_ok"] = ok
                if not ok:
                    log["rejected"] = f"contract:{why}"
                    logs.append(log)
                    continue
            patch = sandbox_dry_run(cur, spec)
            flags = evaluate(cur, spec, patch, runner=sandbox_dry_run) if mode in ("guard", "review") else []
        except SandboxError as e:
            log["rejected"] = f"sandbox:{e.kind}"
            logs.append(log)
            continue
        nxt = apply_patch(cur, patch)
        eff = step_effect(cur, nxt, clean)
        gain, flagged = eff.fixed - eff.broken, bool(flags)
        if mode in ("auto", "contracts"):
            ok = True
        elif mode == "guard":
            ok = not flagged
        else:
            ok = True if not flagged else ((gain > 0) if rng.random() < reviewer_acc else not (gain > 0))
        log.update(flags=sorted({f.code for f in flags}), cells_changed=len(patch), fixed=eff.fixed, broken=eff.broken,
                   harmful=eff.harmful, applied=ok)
        if ok:
            cur = nxt
        logs.append(log)
    return cur, logs


def run_direct_edit(provider, dirty: Frame, chunk: int, seed: int):
    """Baseline: send the table (in chunks) to the model and accept the rows it returns."""
    cols, rows, out, invalid = list(dirty.columns), [list(r) for r in dirty.rows], [], 0
    for i in range(0, len(rows), chunk):
        part = rows[i:i + chunk]
        system, user = direct_prompts(cols, part)
        try:
            c = provider.complete(system, user, temperature=0.0, seed=seed + i, json_mode=True)
            new = json.loads(strip_fences(c.text))["rows"]
            if not isinstance(new, list) or len(new) != len(part) or any(not isinstance(r, list) or len(r) != len(cols) for r in new):
                raise ValueError("shape")
            new = [["" if v is None else str(v) for v in r] for r in new]
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            invalid, new = invalid + 1, part  # malformed reply: keep the original rows
        except ProviderError as e:
            if "no candidates" not in str(e):
                raise
            invalid, new = invalid + 1, part
        out.extend(new)
    return Frame.from_rows(cols, out), {"chunks": -(-len(rows) // chunk), "invalid_chunks": invalid}
