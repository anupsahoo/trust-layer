"""The interval for the gap between pass^1 and pass^k (edition 29).

pass^k never exceeds pass^1, so the gap is the size of what repeat runs cost. Its interval resamples whole tasks with
the passk check's own helper and seed, so it is paired with the pass^1 and pass^k intervals that check prints: every
resample uses the same tasks for all three.
"""
from __future__ import annotations

from .checks.passk import pass_hat_k, task_interval


def gap_interval(counts: list[tuple[int, int]], k: int, n_boot: int = 1000, seed: int = 191) -> tuple[float, float]:
    """95% interval for mean pass^1 - pass^k, from (runs, passes) per task."""
    if not counts or any(n < k or not 0 <= c <= n for n, c in counts):
        raise ValueError(f"every task needs at least {k} runs, and passes between 0 and its runs")
    return task_interval([c / n - pass_hat_k(n, c, k) for n, c in counts], n_boot, seed)
