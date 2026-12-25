"""Reference definitions of every metric used in the paper. Change only with tests + PAPER_PLAN.

Per cell: d = dirty value, t = clean (ground-truth) value, p = value after cleaning.
  error cell    : d != t            correct cell : d == t
  changed       : p != d
  correct repair: error cell and p == t
  wrong fix     : error cell, changed, p != t
  unfixed       : error cell and p == d
  damaged       : correct cell that was changed (collateral damage)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

from auditclean_core.frame import Frame, ShapeMismatch


def _check_aligned(*frames: Frame) -> None:
    first = frames[0]
    for other in frames[1:]:
        if other.columns != first.columns or other.shape != first.shape:
            raise ShapeMismatch(f"tables differ: {first.shape} vs {other.shape}")


@dataclass(frozen=True)
class RepairMetrics:
    n_cells: int
    n_errors: int
    n_correct: int
    n_changed: int
    n_correct_repairs: int
    n_wrong_fixes: int
    n_unfixed: int
    n_damaged: int
    precision: float
    recall: float
    f1: float
    damage_rate: float   # damaged / correct cells
    net_gain: int        # correct_repairs - damaged


def repair_metrics(dirty: Frame, clean: Frame, repaired: Frame,
                   normalize: Callable[[str], str] = lambda s: s) -> RepairMetrics:
    """Precision/recall/F1 follow the usual repair definition (correct repairs over cells changed /
    over errors). Vacuous precision (no cell changed) is 1.0; F1 is then 0.0 unless recall > 0."""
    _check_aligned(dirty, clean, repaired)
    errors = correct = changed = ok = wrong = unfixed = damaged = 0
    for row_d, row_t, row_p in zip(dirty.rows, clean.rows, repaired.rows):
        for d, t, p in zip(row_d, row_t, row_p):
            d, t, p = normalize(d), normalize(t), normalize(p)
            if d != t:
                errors += 1
                if p == t:
                    ok += 1
                elif p == d:
                    unfixed += 1
                else:
                    wrong += 1
            else:
                correct += 1
                if p != d:
                    damaged += 1
    changed = ok + wrong + damaged
    precision = ok / changed if changed else 1.0
    recall = ok / errors if errors else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return RepairMetrics(
        n_cells=errors + correct, n_errors=errors, n_correct=correct, n_changed=changed,
        n_correct_repairs=ok, n_wrong_fixes=wrong, n_unfixed=unfixed, n_damaged=damaged,
        precision=precision, recall=recall, f1=f1,
        damage_rate=damaged / correct if correct else 0.0, net_gain=ok - damaged,
    )


@dataclass(frozen=True)
class StepEffect:
    fixed: int       # cells that became correct
    broken: int      # cells that were correct and are now wrong
    lateral: int     # changed cells that were wrong and are still wrong
    harmful: bool    # broken > fixed (and at least `min_broken` cells broken)


def step_effect(before: Frame, after: Frame, clean: Frame, min_broken: int = 1) -> StepEffect:
    """Effect of ONE step against ground truth (evaluation only; never shown to the LLM)."""
    _check_aligned(before, after, clean)
    fixed = broken = lateral = 0
    for row_b, row_a, row_t in zip(before.rows, after.rows, clean.rows):
        for b, a, t in zip(row_b, row_a, row_t):
            if a == b:
                continue
            if a == t:
                fixed += 1
            elif b == t:
                broken += 1
            else:
                lateral += 1
    return StepEffect(fixed, broken, lateral, broken >= min_broken and broken > fixed)


@dataclass(frozen=True)
class DetectorScores:
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float
    recall: float
    f1: float


def guardrail_scores(flagged: Sequence[bool], harmful: Sequence[bool]) -> DetectorScores:
    """Treat guardrail flags as a detector of harmful steps."""
    if len(flagged) != len(harmful):
        raise ValueError("flagged and harmful must have the same length")
    tp = sum(f and h for f, h in zip(flagged, harmful))
    fp = sum(f and not h for f, h in zip(flagged, harmful))
    fn = sum((not f) and h for f, h in zip(flagged, harmful))
    tn = len(flagged) - tp - fp - fn
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return DetectorScores(tp, fp, fn, tn, precision, recall, f1)


def cell_correctness(clean: Frame, repaired: Frame) -> list[bool]:
    """Flat per-cell 'is correct' vector, used for paired significance tests between systems."""
    _check_aligned(clean, repaired)
    return [p == t for row_t, row_p in zip(clean.rows, repaired.rows)
            for t, p in zip(row_t, row_p)]
