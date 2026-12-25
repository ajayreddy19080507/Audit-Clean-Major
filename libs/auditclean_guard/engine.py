"""Reference step engine: a step is a pure per-cell function applied to its target columns."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from auditclean_core import CellChange, Frame, Patch

StepFn = Callable[[str, dict], str]  # (cell value, read-only copy of the row) -> new cell value


@dataclass(frozen=True)
class StepSpec:
    id: str
    title: str
    targets: tuple[int, ...]
    fn: StepFn
    label: str = ""  # experiment bookkeeping only ("good" / "bad:<category>"); never read by guardrails
    code: str = ""   # source text of LLM-written steps (executed only by the sandbox runner)


def dry_run(frame: Frame, step: StepSpec) -> Patch:
    """Apply `step` to a copy of the table and return the resulting cell-level patch."""
    changes = []
    for r, row in enumerate(frame.rows):
        ctx = dict(zip(frame.columns, row))
        for c in step.targets:
            new = step.fn(row[c], dict(ctx))
            if not isinstance(new, str):
                raise TypeError(f"step {step.id} returned {type(new).__name__}, expected str")
            if new != row[c]:
                changes.append(CellChange(r, c, row[c], new))
    return Patch(tuple(changes))
