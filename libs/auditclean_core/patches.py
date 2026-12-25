"""Cell-level patches: every change to a table is an invertible Patch."""
from __future__ import annotations

from dataclasses import dataclass

from .frame import Frame, ShapeMismatch


class PatchConflict(ValueError):
    """A patch's recorded old value does not match the table it is applied to."""


@dataclass(frozen=True)
class CellChange:
    row: int
    col: int
    old: str
    new: str


@dataclass(frozen=True)
class Patch:
    changes: tuple[CellChange, ...] = ()

    def __len__(self) -> int:
        return len(self.changes)

    def inverse(self) -> "Patch":
        return Patch(
            tuple(CellChange(c.row, c.col, c.new, c.old) for c in reversed(self.changes))
        )


def diff(before: Frame, after: Frame) -> Patch:
    """Cell-level difference between two tables of identical shape and columns."""
    if before.columns != after.columns or before.shape != after.shape:
        raise ShapeMismatch(f"cannot diff {before.shape} against {after.shape}")
    changes = tuple(
        CellChange(r, c, old, new)
        for r, (row_b, row_a) in enumerate(zip(before.rows, after.rows))
        for c, (old, new) in enumerate(zip(row_b, row_a))
        if old != new
    )
    return Patch(changes)


def apply_patch(frame: Frame, patch: Patch) -> Frame:
    """Apply a patch, refusing to touch a cell whose current value differs from `old`."""
    rows = [list(r) for r in frame.rows]
    for ch in patch.changes:
        if rows[ch.row][ch.col] != ch.old:
            raise PatchConflict(
                f"cell ({ch.row},{ch.col}) is {rows[ch.row][ch.col]!r}, patch expected {ch.old!r}"
            )
        rows[ch.row][ch.col] = ch.new
    return Frame(frame.columns, tuple(tuple(r) for r in rows))
