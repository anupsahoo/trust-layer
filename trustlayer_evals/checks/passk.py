"""Check 1: repeat runs (edition 19)."""
from __future__ import annotations

import random
from math import comb

from ..common import BadInput, as_bool, numbered, read_rows


def pass_at_k(n: int, c: int, k: int) -> float:
    """Chance that at least one of k runs works, from c passes in n runs (unbiased)."""
    return 1.0 if n - c < k else 1 - comb(n - c, k) / comb(n, k)


def pass_hat_k(n: int, c: int, k: int) -> float:
    """Chance that all k runs work, from c passes in n runs (unbiased)."""
    return comb(c, k) / comb(n, k)


def interval(counts: list[tuple[int, int]], k: int, n_boot: int = 1000, seed: int = 191) -> tuple[float, float]:
    """Bootstrap 95% interval for mean pass^k. Resample whole tasks, each with its own runs as recorded, and take
    the 2.5th and 97.5th percentiles of the mean pass^k. The runs are not redrawn: redrawing them from a task's pass
    rate c/n pulls pass^k toward (c/n)^k, below the unbiased point, and the interval with it (before 0.8.0)."""
    return task_interval([pass_hat_k(n, c, k) for n, c in counts], n_boot, seed)


def task_interval(values: list[float], n_boot: int = 1000, seed: int = 191) -> tuple[float, float]:
    """95% percentile interval for the mean of one value per task: resample whole tasks, seeded. The same seed and
    number of tasks draw the same tasks, so intervals of different values from one seed are paired."""
    rng = random.Random(seed)
    t = len(values)
    means = sorted(sum(values[rng.randrange(t)] for _ in range(t)) / t for _ in range(n_boot))
    return means[int(0.025 * n_boot)], means[int(0.975 * n_boot) - 1]


def passk_summary(counts: list[tuple[int, int]], k: int) -> dict:
    def mean(f) -> float:
        return sum(f(n, c) for n, c in counts) / len(counts)

    return {
        "tasks": len(counts),
        "runs": sum(n for n, _ in counts),
        "pass@1": mean(lambda n, c: c / n),
        f"pass@{k}": mean(lambda n, c: pass_at_k(n, c, k)),
        f"pass^{k}": mean(lambda n, c: pass_hat_k(n, c, k)),
        "interval": interval(counts, k),
        "never_failed": sum(n == c for n, c in counts),
        "never_passed": sum(c == 0 for _, c in counts),
    }


def passk_numbers(path: str, k: int) -> dict:
    by_task: dict[str, list[bool]] = {}
    group_of: dict[str, str] = {}
    for line, row in numbered(read_rows(path, ("task", "passed"), optional=("group",))):
        if not row["task"]:
            raise BadInput(f"{path}, row {line}: the task column is empty")
        by_task.setdefault(row["task"], []).append(as_bool(row["passed"], path, line))
        group = row.get("group", "")
        if group_of.setdefault(row["task"], group) != group:
            raise BadInput(f"{path}, row {line}: task {row['task']!r} is in two groups, "
                           f"{group_of[row['task']]!r} and {group!r}")
    short = [t for t, runs in by_task.items() if len(runs) < k]
    if short:
        raise BadInput(f"pass^{k} needs at least {k} runs of every task. "
                       f"{len(short)} task(s) have fewer, the first is {short[0]!r}.")
    result = passk_summary([(len(runs), sum(runs)) for runs in by_task.values()], k)
    names = list(dict.fromkeys(g for g in group_of.values() if g))
    if names:        # one summary per group, in the order the groups first appear
        result["groups"] = {g: passk_summary([(len(runs), sum(runs)) for t, runs in by_task.items()
                                              if group_of[t] == g], k) for g in names}
    return result


def cmd_passk(args) -> int:
    k = args.k
    r = passk_numbers(args.csv, k)
    lo, hi = r["interval"]
    ok = r[f"pass^{k}"] >= args.bar
    print(f"{r['tasks']} tasks, {r['runs']} runs")
    if "groups" in r:
        width = max(len("group"), *(len(g) for g in r["groups"])) + 2
        print(f"{'group':<{width}}{'tasks':>6}{'pass@1':>9}{f'pass@{k}':>9}{f'pass^{k}':>9}{'never failed':>15}")
        for g, x in r["groups"].items():
            print(f"{g:<{width}}{x['tasks']:>6}{x['pass@1']:>9.1%}{x[f'pass@{k}']:>9.1%}{x[f'pass^{k}']:>9.1%}"
                  f"{str(x['never_failed']) + ' of ' + str(x['tasks']):>15}")
        print("all groups together:")
    print(f"pass@1   {r['pass@1']:>6.1%}   one run works")
    if k > 1:
        print(f"pass@{k}   {r[f'pass@{k}']:>6.1%}   at least one of {k} runs works")
        print(f"pass^{k}   {r[f'pass^{k}']:>6.1%}   all {k} runs work   95% interval {lo:.0%} to {hi:.0%}")
    print(f"tasks that never failed: {r['never_failed']} of {r['tasks']}")
    print(f"tasks that never passed: {r['never_passed']} of {r['tasks']}")
    print(f"release bar: pass^{k} at least {args.bar:.0%}   verdict: {'SHIP' if ok else 'DO NOT SHIP'}")
    return 1 if args.gate and not ok else 0
