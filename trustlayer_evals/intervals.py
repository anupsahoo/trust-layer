"""Intervals that resample whole tasks only (edition 29).

The passk check's interval redraws each task's runs from its pass rate, which pulls pass^k toward (c/n)^k, below the
unbiased point. This one keeps every task's own runs and resamples the tasks, so it is centred on the point. It is
used by edition 29 and changes no check.
"""
from __future__ import annotations

import random
from math import comb


def task_bootstrap(counts: list[tuple[int, int]], k: int, n_boot: int = 2000, seed: int = 29) -> dict:
    """Seeded 95% percentile intervals for mean pass^1, mean pass^k and the gap pass^1 - pass^k, from (runs, passes)
    per task. The same draw of tasks serves all three, so the gap is paired."""
    if not counts or any(n < k or not 0 <= c <= n for n, c in counts):
        raise ValueError(f"every task needs at least {k} runs, and passes between 0 and its runs")
    one = [c / n for n, c in counts]
    allk = [comb(c, k) / comb(n, k) for n, c in counts]
    rng = random.Random(seed)
    names = ("pass^1", f"pass^{k}", "gap")
    draws: dict[str, list[float]] = {name: [] for name in names}
    t = len(counts)
    for _ in range(n_boot):
        pick = [rng.randrange(t) for _ in range(t)]
        a, b = sum(one[i] for i in pick) / t, sum(allk[i] for i in pick) / t
        for name, x in zip(names, (a, b, a - b)):
            draws[name].append(x)
    out = {}
    for name, xs in draws.items():
        xs.sort()
        out[name] = [xs[int(0.025 * n_boot)], xs[int(0.975 * n_boot) - 1]]
    return out
