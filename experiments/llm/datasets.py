"""Dataset loading: Raha-style folders (<data_dir>/<name>/dirty.csv + clean.csv) or the seeded synthetic generator."""
from __future__ import annotations

import random
from pathlib import Path

from auditclean_core import Frame

from ..synthetic import make_table

NOTES: dict[str, str] = {}  # dataset name -> note about how it was loaded (stored in the run summary)


def _read(path: Path) -> Frame:
    try:
        return Frame.from_csv(path, "utf-8")
    except UnicodeDecodeError:
        return Frame.from_csv(path, "latin-1")


def load_dataset(name: str, data_dir: str | Path = "data/raw", max_rows: int | None = None, seed: int = 0, synthetic_rows: int = 250):
    if name == "synthetic":
        dirty, clean = make_table(seed, synthetic_rows)
    else:
        base = Path(data_dir) / name
        if not (base / "dirty.csv").exists() or not (base / "clean.csv").exists():
            raise FileNotFoundError(f"expected {base}/dirty.csv and {base}/clean.csv (copy the dataset folders from github.com/BigDaMa/raha)")
        dirty, clean = _read(base / "dirty.csv"), _read(base / "clean.csv")
    if dirty.shape != clean.shape:
        raise ValueError(f"{name}: dirty and clean tables differ in shape ({dirty.shape} vs {clean.shape})")
    if dirty.columns != clean.columns:
        # Some benchmark files spell the headers differently (e.g. provider_number vs ProviderNumber). Cells are compared by
        # position, so align by column order, but only if the cells really line up (most cells must be identical).
        total = len(dirty.rows) * len(dirty.columns)
        same = sum(d == c for rd, rc in zip(dirty.rows, clean.rows) for d, c in zip(rd, rc))
        if total and same / total < 0.5:
            raise ValueError(f"{name}: headers differ and only {same / total:.0%} of cells match, so the files are probably not aligned")
        NOTES[name] = f"headers differ between dirty and clean; aligned by column position ({same / total:.1%} of cells identical); dirty headers used"
        print(f"note: {name}: {NOTES[name]}", flush=True)
        clean = Frame(dirty.columns, clean.rows)
    if max_rows and len(dirty.rows) > max_rows:
        idx = sorted(random.Random(seed).sample(range(len(dirty.rows)), max_rows))
        dirty = Frame(dirty.columns, tuple(dirty.rows[i] for i in idx))
        clean = Frame(clean.columns, tuple(clean.rows[i] for i in idx))
    return dirty, clean
