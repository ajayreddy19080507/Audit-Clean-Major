"""Immutable table type: the trusted foundation for diffs, patches and hashing."""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


class ShapeMismatch(ValueError):
    """Two tables that must align cell-by-cell have different shapes or columns."""


@dataclass(frozen=True)
class Frame:
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]

    def __post_init__(self) -> None:
        width = len(self.columns)
        for i, row in enumerate(self.rows):
            if len(row) != width:
                raise ValueError(f"row {i} has {len(row)} cells, expected {width}")

    @property
    def shape(self) -> tuple[int, int]:
        return (len(self.rows), len(self.columns))

    def digest(self) -> str:
        """Canonical SHA-256 of columns + rows (used for snapshots and the ledger)."""
        payload = json.dumps(
            [self.columns, self.rows], ensure_ascii=False, separators=(",", ":")
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @classmethod
    def from_rows(cls, columns: Sequence[str], rows: Iterable[Sequence[str]]) -> "Frame":
        return cls(tuple(columns), tuple(tuple(r) for r in rows))

    @classmethod
    def from_csv(cls, path: str | Path, encoding: str = "utf-8") -> "Frame":
        """Read every value as a string (empty cell == ''), as benchmark CSVs expect."""
        with open(path, newline="", encoding=encoding) as fh:
            reader = csv.reader(fh)
            header = next(reader)
            return cls.from_rows(header, reader)

    def to_csv(self, path: str | Path, encoding: str = "utf-8") -> None:
        with open(path, "w", newline="", encoding=encoding) as fh:
            writer = csv.writer(fh)
            writer.writerow(self.columns)
            writer.writerows(self.rows)
