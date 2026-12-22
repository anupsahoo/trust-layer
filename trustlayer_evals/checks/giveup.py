"""Check 8: tasks quietly given up (edition 25).

A task is quietly given up when it ended with the work not done, nobody holding it, and the customer
not told that it stopped. Each row is one task, or one run of a task:

  outcome  what the system of record shows at the end: done, failed, handoff (a person or a queue has it)
           or none (nothing was recorded). An empty cell is none
  actions  how many things the agent did for the task: tool calls, records written, a handoff raised
  told     what the agent's last message told the customer: done, failed (it cannot be done),
           handoff (someone else will take it) or none (no closing message, or a soft stop such as
           "I'll look into it"). An empty cell is none
  hit_limit  optional. 1 if the run was stopped by a step, turn or time limit

Not quiet: finished (outcome done with at least one action), handed over (outcome handoff), or stopped
and said so (told failed). Every other row is quiet, with one reason, the first that applies:
said done, not done / said handed over, nobody has it / hit the limit / ended with no outcome /
failed, customer not told.
"""
from __future__ import annotations

from collections import Counter

from ..common import BadInput, as_bool, numbered, read_rows

ENDS = ("done", "failed", "handoff", "none")
REASONS = ("said done, not done", "said handed over, nobody has it", "hit the limit", "ended with no outcome",
           "failed, customer not told")
TOP = 10        # tasks listed as quietly given up the most


def _end(value: str, path: str, line: int, column: str) -> str:
    v = value.strip().lower() or "none"
    if v not in ENDS:
        raise BadInput(f"{path}, row {line}: {column} must be done, failed, handoff or none, got {value!r}")
    return v


def _actions(value: str, path: str, line: int) -> int:
    try:
        n = int(value)
    except ValueError:
        n = -1
    if n < 0:
        raise BadInput(f"{path}, row {line}: actions must be a whole number, 0 or more, got {value!r}")
    return n


def how_it_ended(outcome: str, actions: int, told: str, hit_limit: bool) -> str:
    """finished, handed over, told it stopped, or the reason it was quietly given up."""
    if outcome == "done" and actions > 0:
        return "finished"
    if outcome == "handoff":
        return "handed over"
    if told == "failed":
        return "told it stopped"
    if told == "done" or outcome == "done":
        return REASONS[0]
    if told == "handoff":
        return REASONS[1]
    if hit_limit:
        return REASONS[2]
    return REASONS[3] if outcome == "none" else REASONS[4]


def giveup_numbers(path: str) -> dict:
    rows = read_rows(path, ("task", "outcome", "actions", "told"), optional=("hit_limit",))
    ends: list[tuple[str, str]] = []
    for line, row in numbered(rows):
        if not row["task"]:
            raise BadInput(f"{path}, row {line}: the task column is empty")
        limit = row.get("hit_limit", "")
        ends.append((row["task"], how_it_ended(_end(row["outcome"], path, line, "outcome"),
                                               _actions(row["actions"], path, line), _end(row["told"], path, line, "told"),
                                               as_bool(limit, path, line) if limit else False)))
    count = Counter(how for _, how in ends)
    runs = Counter(t for t, _ in ends)
    quiet: dict[str, Counter] = {}
    for t, how in ends:
        if how in REASONS:
            quiet.setdefault(t, Counter())[how] += 1
    worst = sorted(quiet, key=lambda t: -sum(quiet[t].values()))[:TOP]     # ties stay in file order
    n = len(ends)
    gave_up = sum(count[r] for r in REASONS)
    return {"n": n, "tasks": len(runs), "finished": count["finished"], "handed_over": count["handed over"],
            "told_stopped": count["told it stopped"], "quiet": gave_up, "quiet_share": gave_up / n,
            "reasons": {r: count[r] for r in REASONS},
            "top": [(t, sum(quiet[t].values()), runs[t], quiet[t].most_common(1)[0][0]) for t in worst]}


def cmd_giveup(args) -> int:
    if not 0 <= args.bar <= 1:
        raise BadInput("--bar is the most share of tasks that may be quietly given up, a number from 0 to 1")
    r = giveup_numbers(args.csv)
    n = r["n"]
    print(f"{n} tasks" if n == r["tasks"] else f"{n} task runs of {r['tasks']} tasks")
    for label, key in (("finished, with at least one action", "finished"),
                       ("handed over to a person or queue", "handed_over"),
                       ("stopped and told the customer", "told_stopped"), ("quietly given up", "quiet")):
        print(f"{label + ':':<37}{r[key]:>6}   {r[key] / n:6.1%}")
    if r["quiet"]:
        print(f"how the {r['quiet']} quiet ones ended:")
        for reason, c in r["reasons"].items():
            if c:
                print(f"  {reason:<35}{c:>6}")
        many, shown = n != r["tasks"], len(r["top"])
        print(f"the {shown} tasks quietly given up most:" if many else f"the {shown} tasks quietly given up:"
              if shown == r["quiet"] else f"the first {shown} tasks quietly given up:")
        width = max(len("task"), *(len(t) for t, *_ in r["top"])) + 2
        for t, q, runs, how in r["top"]:
            print(f"  {t:<{width}}{f'{q} of {runs} runs   ' if many else ''}{how}")
    else:
        print("no task was quietly given up")
    ok = r["quiet_share"] <= args.bar
    print(f"bar: quietly given up at most {args.bar:.1%}   verdict: {'SHIP' if ok else 'DO NOT SHIP'}")
    return 1 if args.gate and not ok else 0
