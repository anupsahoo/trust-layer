"""Did this release make it worse? Repeat runs of two releases, task by task (passk-shaped files)."""
from __future__ import annotations

import json
import random
from math import fsum

from ..common import BadInput, as_bool, numbered, read_rows
from .passk import pass_hat_k

N_BOOT = 2000


def task_runs(path: str, k: int) -> tuple[dict[str, tuple[int, int]], dict[str, str], bool]:
    """(runs, passes) per task in file order, the group of each task, and whether the file has groups.
    Read and checked exactly as passk reads a file, including the error for a task with fewer than k runs."""
    by_task: dict[str, list[bool]] = {}
    group_of: dict[str, str] = {}
    rows = read_rows(path, ("task", "passed"), optional=("group",))
    for line, row in numbered(rows):
        if not row["task"]:
            raise BadInput(f"{path}, row {line}: the task column is empty")
        by_task.setdefault(row["task"], []).append(as_bool(row["passed"], path, line))
        group = row.get("group", "")
        if group_of.setdefault(row["task"], group) != group:
            raise BadInput(f"{path}, row {line}: task {row['task']!r} is in two groups, "
                           f"{group_of[row['task']]!r} and {group!r}")
    short = [t for t, runs in by_task.items() if len(runs) < k]
    if short:
        raise BadInput(f"{path}: pass^{k} needs at least {k} runs of every task. "
                       f"{len(short)} task(s) have fewer, the first is {short[0]!r}.")
    counts = {t: (len(runs), sum(runs)) for t, runs in by_task.items()}
    return counts, group_of, any(group_of.values())


def change_interval(diffs: list[float], seed: int, n_boot: int = N_BOOT) -> tuple[float, float]:
    """Paired bootstrap 95% percentile interval for the mean change: resample whole tasks, each with its old and new."""
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(fsum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return means[int(0.025 * n_boot)], means[int(0.975 * n_boot) - 1]


def _side(counts: list[tuple[int, int]], k: int) -> dict:
    return {"pass@1": fsum(c / n for n, c in counts) / len(counts),
            f"pass^{k}": fsum(pass_hat_k(n, c, k) for n, c in counts) / len(counts)}


def _summary(tasks: list[dict], k: int) -> dict:
    old = _side([(t["old_runs"], t["old_passes"]) for t in tasks], k)
    new = _side([(t["new_runs"], t["new_passes"]) for t in tasks], k)
    return {"tasks": len(tasks), "old": old, "new": new,
            "change": {m: new[m] - old[m] for m in old},
            "worse": sum(t["status"] == "worse" for t in tasks),
            "better": sum(t["status"] == "better" for t in tasks),
            "same": sum(t["status"] == "same" for t in tasks),
            "no_longer_reliable": sum(t["was_reliable"] and not t["now_reliable"] for t in tasks)}


def compare_numbers(old_path: str, new_path: str, k: int = 3, seed: int = 17) -> dict:
    old, old_groups, old_has = task_runs(old_path, k)
    new, new_groups, new_has = task_runs(new_path, k)
    both = [t for t in old if t in new]
    if not both:
        raise BadInput(f"no task is in both {old_path} and {new_path}, so there is nothing to compare")
    tasks = []
    for t in both:
        (n0, c0), (n1, c1) = old[t], new[t]
        r0, r1 = c0 / n0, c1 / n1
        status = "worse" if r1 < r0 else "better" if r1 > r0 else "same"
        tasks.append({"task": t, "group": new_groups[t] if new_has else "", "status": status,
                      "old_runs": n0, "old_passes": c0, "new_runs": n1, "new_passes": c1,
                      "was_reliable": c0 == n0, "now_reliable": c1 == n1,
                      f"pass^{k}_change": pass_hat_k(n1, c1, k) - pass_hat_k(n0, c0, k)})
    lo, hi = change_interval([t[f"pass^{k}_change"] for t in tasks], seed)
    result = _summary(tasks, k)
    result.update({"k": k, "seed": seed, "resamples": N_BOOT, "interval": [lo, hi],
                   "verdict": "worse" if hi < 0 else "better" if lo > 0 else "no clear change",
                   "tasks_compared": tasks,
                   "only_in_old": [t for t in old if t not in new], "only_in_new": [t for t in new if t not in old]})
    if old_has and new_has:     # one summary per group, in the order the groups first appear in the new file
        names = list(dict.fromkeys(t["group"] for t in tasks if t["group"]))
        result["groups"] = {g: _summary([t for t in tasks if t["group"] == g], k) for g in names}
    return result


def _pts(x: float) -> str:
    return f"{x * 100:+.1f} points"


def _listed(names: list[str]) -> str:
    return ", ".join(names[:10]) + (" ..." if len(names) > 10 else "")


def cmd_compare(args) -> int:
    k = args.k
    r = compare_numbers(args.old, args.new, k, args.seed)
    clearly_worse = r["verdict"] == "worse"
    code = 1 if args.gate and (clearly_worse or (args.strict and r["no_longer_reliable"])) else 0
    if args.json:
        print(json.dumps({**r, "check": "compare", "ok": code == 0}, sort_keys=True))
        return code
    worse = sorted((t for t in r["tasks_compared"] if t["status"] == "worse"),
                   key=lambda t: t["new_passes"] / t["new_runs"] - t["old_passes"] / t["old_runs"])
    print(f"{r['tasks']} tasks in both files")
    if worse:
        shown = worse[:args.top]
        width = max(len("task"), *(len(t["task"]) for t in shown)) + 2
        print(f"tasks that got worse: {len(worse)}" + (f", the {len(shown)} biggest drops first" if len(shown) < len(worse)
                                                       else ", biggest drop first"))
        print(f"{'task':<{width}}{'old':>9}{'new':>9}")
        for t in shown:
            note = "   was reliable, now not" if t["was_reliable"] else ""
            print(f"{t['task']:<{width}}{str(t['old_passes']) + '/' + str(t['old_runs']):>9}"
                  f"{str(t['new_passes']) + '/' + str(t['new_runs']):>9}{note}")
    else:
        print("tasks that got worse: 0")
    print(f"tasks that got better: {r['better']}   the same: {r['same']}   "
          f"reliable before, not now: {r['no_longer_reliable']}")
    if r["only_in_old"]:
        print(f"only in {args.old}: {len(r['only_in_old'])}   ({_listed(r['only_in_old'])})")
    if r["only_in_new"]:
        print(f"only in {args.new}: {len(r['only_in_new'])}   ({_listed(r['only_in_new'])})")
    if "groups" in r:
        width = max(len("group"), *(len(g) for g in r["groups"])) + 2
        print(f"{'group':<{width}}{'tasks':>6}{'pass@1 old':>12}{'new':>8}{f'pass^{k} old':>12}{'new':>8}{'worse':>7}")
        for g, x in r["groups"].items():
            print(f"{g:<{width}}{x['tasks']:>6}{x['old']['pass@1']:>12.1%}{x['new']['pass@1']:>8.1%}"
                  f"{x['old'][f'pass^{k}']:>12.1%}{x['new'][f'pass^{k}']:>8.1%}{x['worse']:>7}")
        print("all groups together:")
    for m in ("pass@1", f"pass^{k}"):
        print(f"{m:<8} {r['old'][m]:>6.1%} -> {r['new'][m]:>6.1%}   {_pts(r['change'][m])}")
    lo, hi = r["interval"]
    print(f"change in pass^{k}: 95% interval {_pts(lo)} to {_pts(hi)} "
          f"(paired bootstrap over tasks, {r['resamples']} resamples, seed {r['seed']})")
    sentence = {"worse": "the interval is entirely below 0, so this release is worse",
                "better": "the interval is entirely above 0, so this release is better",
                "no clear change": "the interval includes 0, so these runs show no clear change"}[r["verdict"]]
    print(f"verdict: {r['verdict']}. On the tasks in both files, {sentence}.")
    return code
