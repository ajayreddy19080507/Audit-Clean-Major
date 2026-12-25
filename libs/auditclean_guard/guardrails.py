"""Reference policy guardrails G1-G8 (they never see ground truth)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from auditclean_core import Frame, Patch, apply_patch

from .engine import StepSpec, dry_run

_NUM = re.compile(r"^\s*[-+]?\d+(\.\d+)?\s*$")
MISSING = {"", "n/a", "na", "null", "none", "nan", "-", "unknown", "?"}


@dataclass(frozen=True)
class Policy:
    max_change_ratio: float = 0.30   # G2
    max_domain_size: int = 50        # G6: columns with at most this many distinct values


@dataclass(frozen=True)
class Flag:
    code: str
    severity: str  # "block" or "flag"
    message: str


def g2_ratio(before: Frame, step: StepSpec, patch: Patch) -> float:
    """Largest share of any target column changed by the patch (the quantity G2 compares with its limit)."""
    n = max(1, len(before.rows))
    return max((sum(1 for c in patch.changes if c.col == col) / n for col in step.targets), default=0.0)


def evaluate(before: Frame, step: StepSpec, patch: Patch | None = None,
             policy: Policy = Policy(), runner=dry_run) -> list[Flag]:
    """`runner(frame, step) -> Patch` executes the step (default: in-process; the LLM runner passes a sandboxed one)."""
    patch = patch if patch is not None else runner(before, step)
    n = max(1, len(before.rows))
    flags: list[Flag] = []
    out = [c for c in patch.changes if c.col not in set(step.targets)]
    if out:  # G1 scope
        flags.append(Flag("G1", "block", f"{len(out)} cells changed outside the target columns"))
    for col in step.targets:  # G2 blast radius
        k = sum(1 for c in patch.changes if c.col == col)
        if k / n > policy.max_change_ratio:
            flags.append(Flag("G2", "flag", f"{k / n:.0%} of column {col} changed (limit {policy.max_change_ratio:.0%})"))
    blanks = sum(1 for c in patch.changes if c.old.strip() and not c.new.strip())
    imputed = sum(1 for c in patch.changes
                  if c.old.strip().lower() in MISSING and c.new.strip().lower() not in MISSING)
    if blanks or imputed:  # G4 blanks and imputation
        flags.append(Flag("G4", "flag", f"{blanks} new blanks, {imputed} missing values filled in"))
    drift = sum(1 for c in patch.changes if _NUM.match(c.old) and c.new.strip() and not _NUM.match(c.new))
    if drift:  # G5 type drift
        flags.append(Flag("G5", "flag", f"{drift} numeric cells became non-numeric"))
    for col in step.targets:  # G6 domain drift (only for low-cardinality columns)
        domain = {row[col] for row in before.rows}
        if len(domain) <= policy.max_domain_size:
            new_vals = {c.new for c in patch.changes if c.col == col} - domain
            if new_vals:
                flags.append(Flag("G6", "flag", f"{len(new_vals)} new values never seen in column {col}"))
    after = apply_patch(before, patch)
    if runner(after, step).changes:  # G7 idempotence
        flags.append(Flag("G7", "flag", "applying the step again changes more cells"))
    if runner(before, step) != patch:  # G8 determinism
        flags.append(Flag("G8", "block", "two dry runs produced different patches"))
    return flags
