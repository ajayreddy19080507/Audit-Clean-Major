"""Small statistics toolbox for paired system comparisons (standard library only)."""
from __future__ import annotations

import math
import random
from statistics import mean
from typing import Callable, Sequence


def paired_counts(correct_a: Sequence[bool], correct_b: Sequence[bool]) -> tuple[int, int]:
    """b = cells only A got right, c = cells only B got right (McNemar's discordant pairs)."""
    if len(correct_a) != len(correct_b):
        raise ValueError("vectors must have equal length")
    b = sum(a and not o for a, o in zip(correct_a, correct_b))
    c = sum(o and not a for a, o in zip(correct_a, correct_b))
    return b, c


def mcnemar_p(b: int, c: int, exact_max_n: int = 1000) -> float:
    """Two-sided McNemar p-value: exact binomial for small n, continuity-corrected chi-square above."""
    n = b + c
    if n == 0:
        return 1.0
    if n <= exact_max_n:
        k = min(b, c)
        tail = sum(math.comb(n, i) for i in range(k + 1))
        return min(1.0, 2 * tail / 2 ** n)
    stat = (abs(b - c) - 1) ** 2 / n
    return math.erfc(math.sqrt(stat / 2))


def bootstrap_ci(values: Sequence[float], n_boot: int = 10_000, alpha: float = 0.05,
                 seed: int = 0, stat: Callable[[Sequence[float]], float] = mean
                 ) -> tuple[float, float]:
    """Percentile bootstrap confidence interval (e.g. over repeated runs)."""
    if not values:
        raise ValueError("no values")
    rng = random.Random(seed)
    n = len(values)
    stats = sorted(stat([values[rng.randrange(n)] for _ in range(n)]) for _ in range(n_boot))
    lo = stats[int((alpha / 2) * n_boot)]
    hi = stats[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
    return lo, hi


def holm_adjust(pvalues: Sequence[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values (family-wise error control across comparisons)."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * pvalues[i])
        adjusted[i] = min(1.0, running)
    return adjusted


def cluster_bootstrap_ci(clusters: Sequence[Sequence[float]], metric: Callable[[Sequence[float]], float],
                         n_boot: int = 2000, alpha: float = 0.05, seed: int = 0) -> tuple[float, float]:
    """Resample whole clusters (e.g. trials) with replacement; `metric` receives the element-wise sum of
    the sampled clusters' count vectors (e.g. tp, fp, fn, tn). Gives honest CIs for pooled ratios."""
    if not clusters:
        raise ValueError("no clusters")
    rng = random.Random(seed)
    n, width = len(clusters), len(clusters[0])
    vals = []
    for _ in range(n_boot):
        tot = [0.0] * width
        for _ in range(n):
            row = clusters[rng.randrange(n)]
            for j in range(width):
                tot[j] += row[j]
        vals.append(metric(tot))
    vals.sort()
    return vals[int((alpha / 2) * n_boot)], vals[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
