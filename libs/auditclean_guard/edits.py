"""Evidence-gated direct edits: turn a table rewritten by an LLM into grouped, reviewable, invertible patches.

The model may rewrite cells freely, but nothing it returns is applied as is. Its output is diffed against the input, the
changed cells are grouped by (column, edit operation), and each cell edit is checked against evidence found in the DIRTY
table only (no ground truth, no labels). Supported edits can be committed automatically; the rest go to a reviewer, one
decision per group instead of one per cell. Standard library only."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from auditclean_core import CellChange, Frame, Patch, diff

MISSING_EDIT = {"", "n/a", "na", "null", "none", "nan", "-", "unknown", "?", "empty"}


@dataclass(frozen=True)
class EvidencePolicy:
    min_support: int = 2         # V: the new value must already occur at least this often in the column
    min_context_rows: int = 3    # C: at least this many OTHER rows must share the context value
    context_majority: float = 0.5  # C: share of those rows that must already hold the new value


@dataclass(frozen=True)
class EditGroup:
    col: int
    op: tuple[str, ...]          # ("space",), ("case",), ("affix", kind, text), ("fill",), ("blank",) or ("value", old, new)
    supported: bool
    changes: tuple[CellChange, ...]

    @property
    def patch(self) -> Patch:
        return Patch(self.changes)


def _missing(v: str) -> bool:
    return v.strip().lower() in MISSING_EDIT


def shape(v: str) -> str:
    """Letters -> A/a, digits -> 9, runs collapsed; used to compare value formats."""
    s = re.sub(r"[0-9]+", "9", v)
    s = re.sub(r"[^\W\d_]+", lambda m: "A" if m[0].isupper() else "a" if m[0].islower() else "Aa", s)
    return s


def edit_op(old: str, new: str) -> tuple[str, ...]:
    """Name the operation that turns `old` into `new` (first match wins)."""
    if _missing(new):
        return ("blank",)
    if _missing(old):
        return ("fill",)
    if "".join(old.split()) == "".join(new.split()):
        return ("space",)
    if old.casefold() == new.casefold():
        return ("case",)
    for kind, long, short in (("drop", old, new), ("add", new, old)):
        if long.startswith(short):
            return ("affix", kind + "_suffix", re.sub(r"\d+", "9", long[len(short):]))
        if long.endswith(short):
            return ("affix", kind + "_prefix", re.sub(r"\d+", "9", long[: -len(short)]))
    return ("value", old, new)


class Evidence:
    """Counts taken from the dirty table. Never sees ground truth."""

    def __init__(self, dirty: Frame, policy: EvidencePolicy = EvidencePolicy()) -> None:
        self.dirty, self.policy = dirty, policy
        cols = range(len(dirty.columns))
        self.values = [Counter(r[j] for r in dirty.rows) for j in cols]
        self.shapes = [Counter(shape(r[j]) for r in dirty.rows) for j in cols]
        self._ctx: dict[tuple[int, int], dict[str, Counter]] = {}

    def vocabulary(self, j: int, old: str, new: str) -> bool:
        c = self.values[j]
        return c[new] >= self.policy.min_support and c[new] > c[old]

    def format(self, j: int, old: str, new: str) -> bool:
        s = self.shapes[j]
        return s[shape(new)] > s[shape(old)]

    def _context(self, k: int, j: int) -> dict[str, Counter]:
        if (k, j) not in self._ctx:
            m: dict[str, Counter] = defaultdict(Counter)
            for r in self.dirty.rows:
                if not _missing(r[k]):
                    m[r[k]][r[j]] += 1
            self._ctx[k, j] = m
        return self._ctx[k, j]

    def context(self, row: int, j: int, new: str) -> bool:
        """Some other column k: rows that share this row's k-value mostly hold `new` in column j already."""
        r = self.dirty.rows[row]
        for k in range(len(r)):
            if k == j or _missing(r[k]):
                continue
            c = self._context(k, j)[r[k]]
            n = sum(c.values()) - 1  # all rows that share the value, minus this one
            if n >= self.policy.min_context_rows and c[new] / n > self.policy.context_majority:
                return True
        return False

    def supports(self, ch: CellChange) -> bool:
        op = edit_op(ch.old, ch.new)[0]
        if op in ("blank", "fill"):
            return False
        if self.vocabulary(ch.col, ch.old, ch.new) or self.context(ch.row, ch.col, ch.new):
            return True
        return op in ("space", "case", "affix") and self.format(ch.col, ch.old, ch.new)


def group_edits(dirty: Frame, proposed: Frame, policy: EvidencePolicy = EvidencePolicy()) -> list[EditGroup]:
    """Diff the model's table against the input and return disjoint edit groups, largest first."""
    ev = Evidence(dirty, policy)
    groups: dict[tuple, list[CellChange]] = defaultdict(list)
    for ch in diff(dirty, proposed).changes:
        groups[ch.col, edit_op(ch.old, ch.new), ev.supports(ch)].append(ch)
    out = [EditGroup(c, op, sup, tuple(chs)) for (c, op, sup), chs in groups.items()]
    return sorted(out, key=lambda g: (-len(g.changes), g.col, g.op, g.supported))
