"""Column profile and sample-row selection: the only view of the table the planner ever gets."""
from __future__ import annotations

import random
import re
from collections import Counter

from auditclean_core import Frame

_MISSING = {"", "n/a", "na", "null", "none", "nan", "-", "unknown", "?"}


def pattern(v: str) -> str:
    """Shape of a value: letters -> A/a, digits -> 9, other characters kept; runs collapsed (e.g. ' Dothan ' -> ' Aa+ ')."""
    out = []
    for ch in v:
        c = "A" if ch.isupper() else "a" if ch.isalpha() else "9" if ch.isdigit() else ch
        if out and out[-1][0] == c:
            out[-1] = (c, True)
        else:
            out.append((c, False))
    return "".join(c + ("+" if multi and c in "Aa9" else "") for c, multi in out)


def profile(frame: Frame, top: int = 8) -> dict:
    cols = []
    for j, name in enumerate(frame.columns):
        vals = [r[j] for r in frame.rows]
        cnt = Counter(vals)
        pats = Counter(pattern(v) for v in vals)
        nonempty = [v for v in vals if v.strip()]
        numeric = sum(bool(re.fullmatch(r"\s*[-+]?\d+(\.\d+)?\s*", v)) for v in nonempty)
        cols.append({"name": name, "empty": sum(1 for v in vals if not v.strip()),
                     "missing_markers": sum(1 for v in vals if v.strip().lower() in _MISSING and v.strip()),
                     "distinct": len(cnt), "numeric_share": round(numeric / len(nonempty), 3) if nonempty else 0.0,
                     "leading_trailing_space": sum(1 for v in vals if v != v.strip()),
                     "top_values": [[v, n] for v, n in cnt.most_common(top)],
                     "top_patterns": [[p, n] for p, n in pats.most_common(6)]})
    return {"n_rows": len(frame.rows), "columns": cols}


def select_rows(frame: Frame, k: int, seed: int) -> list[list[str]]:
    """Greedy, seeded selection of k rows that together cover as many distinct (column, pattern) shapes as possible."""
    rng = random.Random(seed)
    order = list(range(len(frame.rows)))
    rng.shuffle(order)
    pats = [[(j, pattern(v)) for j, v in enumerate(frame.rows[i])] for i in order]
    covered, chosen = set(), []
    pool = list(range(len(order)))
    while pool and len(chosen) < k:
        best = max(pool, key=lambda t: len(set(pats[t]) - covered))  # ties: earliest in the shuffled order
        covered |= set(pats[best])
        chosen.append(best)
        pool.remove(best)
    return [list(frame.rows[order[t]]) for t in chosen]
