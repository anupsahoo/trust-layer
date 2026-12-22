"""Check 7: the cost of reliability (edition 24).

Cost per reliably solved task: the average cost of one run, divided by the share of tasks
that pass all k runs (pass^k). With k = 1 it is the usual cost per solved task.
"""
from __future__ import annotations

import math

from ..common import BadInput, as_bool, read_rows
from .passk import pass_hat_k

TOP = 5     # tasks listed as losing the most


def as_cost(value: str, path: str, line: int) -> float:
    try:
        c = float(value)
    except ValueError:
        raise BadInput(f"{path}, row {line}: cannot read {value!r} as a cost. "
                       "Use a plain number with no currency sign, for example 4.50") from None
    if not math.isfinite(c) or c < 0:
        raise BadInput(f"{path}, row {line}: cost must be a number, 0 or more, got {value!r}")
    return c


def cost_summary(tasks: dict[str, tuple[int, int, float]], k: int) -> dict:
    """tasks: name -> (runs, passes, total cost of those runs)."""
    run = {t: s / n for t, (n, _, s) in tasks.items()}                       # average cost of one run
    reliable = {t: pass_hat_k(n, c, k) for t, (n, c, _) in tasks.items()}
    solved = sum(c / n for n, c, _ in tasks.values())
    spend = sum(run.values())
    wasted = {t: run[t] * (1 - reliable[t]) for t in tasks}                 # run cost that bought no reliable result
    count = len(tasks)
    return {
        "tasks": count,
        "runs": sum(n for n, _, _ in tasks.values()),
        "spent": sum(s for _, _, s in tasks.values()),
        "a_run": spend / count,
        "pass@1": solved / count,
        f"pass^{k}": sum(reliable.values()) / count,
        "per_solved": spend / solved if solved else None,
        "per_reliable": spend / sum(reliable.values()) if sum(reliable.values()) else None,
        "lost": sum(wasted.values()),
        "not_reliable": sum(wasted.values()) / spend if spend else 0.0,
        "top": [(t, reliable[t], run[t], wasted[t] / spend)
                for t in sorted(tasks, key=lambda t: (-wasted[t], t))[:TOP] if wasted[t] > 0],
    }


def cost_numbers(path: str, k: int) -> dict:
    tasks: dict[str, list[tuple[bool, float]]] = {}
    group_of: dict[str, str] = {}
    for line, row in enumerate(read_rows(path, ("task", "passed", "cost"), optional=("group",)), start=2):
        if not row["task"]:
            raise BadInput(f"{path}, row {line}: the task column is empty")
        tasks.setdefault(row["task"], []).append((as_bool(row["passed"], path, line), as_cost(row["cost"], path, line)))
        group = row.get("group", "")
        if group_of.setdefault(row["task"], group) != group:
            raise BadInput(f"{path}, row {line}: task {row['task']!r} is in two groups, "
                           f"{group_of[row['task']]!r} and {group!r}")
    short = [t for t, runs in tasks.items() if len(runs) < k]
    if short:
        raise BadInput(f"pass^{k} needs at least {k} runs of every task. "
                       f"{len(short)} task(s) have fewer, the first is {short[0]!r}.")
    counts = {t: (len(runs), sum(ok for ok, _ in runs), sum(c for _, c in runs)) for t, runs in tasks.items()}
    result = cost_summary(counts, k)
    names = list(dict.fromkeys(g for g in group_of.values() if g))
    if names:        # one summary per group, in the order the groups first appear
        result["groups"] = {g: cost_summary({t: x for t, x in counts.items() if group_of[t] == g}, k) for g in names}
    return result


def money(value: float | None) -> str:
    return "none" if value is None else f"{value:,.2f}"


def cmd_cost(args) -> int:
    k = args.k
    if args.bar is not None and args.bar < 0:
        raise BadInput("--bar is the most one reliably solved task may cost, so it must be 0 or more")
    if args.gate and args.bar is None:
        raise BadInput("cost --gate needs --bar, the most one reliably solved task may cost, in your cost unit")
    r = cost_numbers(args.csv, k)
    print(f"{r['tasks']} tasks, {r['runs']} runs, {money(r['spent'])} spent. Costs are in the unit of your cost column.")
    if "groups" in r:
        width = max(len("group"), *(len(g) for g in r["groups"])) + 2
        print(f"{'group':<{width}}{'tasks':>6}{'a run':>10}{'pass@1':>9}{'per solved':>12}{f'pass^{k}':>9}"
              f"{'per reliable':>14}{'of spend lost':>15}")
        for g, x in r["groups"].items():
            share = x["lost"] / r["lost"] if r["lost"] else 0.0
            print(f"{g:<{width}}{x['tasks']:>6}{money(x['a_run']):>10}{x['pass@1']:>9.1%}{money(x['per_solved']):>12}"
                  f"{x[f'pass^{k}']:>9.1%}{money(x['per_reliable']):>14}{share:>15.1%}")
        print("all groups together:")
    print(f"cost of one run                {money(r['a_run']):>10}   average over tasks")
    print(f"cost per solved task           {money(r['per_solved']):>10}   pass@1 {r['pass@1']:.1%}, one run works")
    print(f"cost per reliably solved task  {money(r['per_reliable']):>10}   pass^{k} {r[f'pass^{k}']:.1%}, "
          f"all {k} runs work")
    if r["per_solved"] and r["per_reliable"] is not None:
        print(f"a reliable result costs {r['per_reliable'] / r['per_solved']:.2f} times what one passing run suggests")
    print(f"spend on runs that bought no reliable result: {r['not_reliable']:.1%} of the total")
    if r["top"]:
        print(f"the {len(r['top'])} tasks that lost the most, as a share of all spend:")
        width = max(len("task"), *(len(t) for t, *_ in r["top"])) + 2
        print(f"  {'task':<{width}}{f'pass^{k}':>8}{'a run':>10}{'lost':>8}")
        for t, rel, run, share in r["top"]:
            print(f"  {t:<{width}}{rel:>8.1%}{money(run):>10}{share:>8.1%}")
    else:
        print(f"every task passed all {k} runs, so no spend was lost")
    if args.bar is None:
        print("no bar set. Add --bar with the most one reliably solved task may cost, for a verdict")
        return 0
    ok = r["per_reliable"] is not None and r["per_reliable"] <= args.bar
    print(f"bar: cost per reliably solved task at most {money(args.bar)}   "
          f"verdict: {'WITHIN BUDGET' if ok else 'OVER BUDGET'}")
    return 1 if args.gate and not ok else 0
