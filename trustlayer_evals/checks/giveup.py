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
  picked_up_hours  optional, read only with --handoff-age. Hours from the handoff until a named person
           took ownership of it. Empty if nobody did

Not quiet: finished (outcome done with at least one action), handed over (outcome handoff), or stopped
and said so (told failed). Every other row is quiet, with one reason, the first that applies:
said done, not done / said handed over, nobody has it / hit the limit / ended with no outcome /
failed, customer not told.

With --handoff-age HOURS, a handoff counts as handed over only when a named person picked it up within
HOURS. Any other handoff goes through the same reasons; when none applies (said done, not done, or hit
the limit), it is quiet with one more reason: handed over, nobody picked it up.
"""
from __future__ import annotations

import math
from collections import Counter

from ..common import BadInput, as_bool, numbered, read_rows

ENDS = ("done", "failed", "handoff", "none")
REASONS = ("said done, not done", "said handed over, nobody has it", "hit the limit", "ended with no outcome",
           "failed, customer not told")
NOBODY = "handed over, nobody picked it up"     # only with --handoff-age, after the reasons above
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


def _hours(value: str, path: str, line: int) -> float | None:
    """picked_up_hours: a number of hours, 0 or more. Empty is None: nobody picked it up."""
    if value == "":
        return None
    try:
        h = float(value)
    except ValueError:
        h = -1.0
    if not math.isfinite(h) or h < 0:
        raise BadInput(f"{path}, row {line}: picked_up_hours must be a number of hours, 0 or more, "
                       f"or empty if nobody picked it up, got {value!r}")
    return h


def p95(values: list[float]) -> float:
    """The 95th percentile by nearest rank: sorted ascending, the value at rank ceil(0.95 n), counting from 1."""
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def median(values: list[float]) -> float:
    """The middle value, or the mean of the two middle values when there are an even number."""
    ordered, mid = sorted(values), len(values) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def how_it_ended(outcome: str, actions: int, told: str, hit_limit: bool, picked_up: bool = True) -> str:
    """finished, handed over, told it stopped, or the reason it was quietly given up.
    picked_up is False only for a handoff nobody picked up in time (--handoff-age)."""
    if outcome == "done" and actions > 0:
        return "finished"
    if outcome == "handoff" and picked_up:
        return "handed over"
    if told == "failed":
        return "told it stopped"
    if told == "done" or outcome == "done":
        return REASONS[0]
    if told == "handoff" and outcome != "handoff":
        return REASONS[1]
    if hit_limit:
        return REASONS[2]
    if outcome == "handoff":
        return NOBODY
    return REASONS[3] if outcome == "none" else REASONS[4]


def giveup_numbers(path: str, handoff_age: float | None = None) -> dict:
    """The counts. With handoff_age, a handoff counts as handed over only when picked up within that many hours,
    and the result also has the handoff counts and the pickup ages."""
    aged = handoff_age is not None
    rows = read_rows(path, ("task", "outcome", "actions", "told"),
                     optional=("hit_limit", "picked_up_hours") if aged else ("hit_limit",))
    if aged and "picked_up_hours" not in rows[0]:
        raise BadInput(f"{path} has no picked_up_hours column, and --handoff-age needs it: the hours from the handoff "
                       "until a named person took it, empty if nobody did")
    reasons = REASONS + (NOBODY,) if aged else REASONS
    ends: list[tuple[str, str]] = []
    ages: list[float] = []
    in_time = late = never = 0
    for line, row in numbered(rows):
        if not row["task"]:
            raise BadInput(f"{path}, row {line}: the task column is empty")
        limit = row.get("hit_limit", "")
        outcome = _end(row["outcome"], path, line, "outcome")
        picked_up = True
        if aged:
            hours = _hours(row["picked_up_hours"], path, line)
            if outcome == "handoff":
                if hours is not None:
                    ages.append(hours)
                picked_up = hours is not None and hours <= handoff_age
                in_time += picked_up
                late += hours is not None and not picked_up
                never += hours is None
        ends.append((row["task"], how_it_ended(outcome, _actions(row["actions"], path, line),
                                               _end(row["told"], path, line, "told"),
                                               as_bool(limit, path, line) if limit else False, picked_up)))
    count = Counter(how for _, how in ends)
    runs = Counter(t for t, _ in ends)
    quiet: dict[str, Counter] = {}
    for t, how in ends:
        if how in reasons:
            quiet.setdefault(t, Counter())[how] += 1
    worst = sorted(quiet, key=lambda t: -sum(quiet[t].values()))[:TOP]     # ties stay in file order
    n = len(ends)
    gave_up = sum(count[r] for r in reasons)
    out = {"n": n, "tasks": len(runs), "finished": count["finished"], "handed_over": count["handed over"],
           "told_stopped": count["told it stopped"], "quiet": gave_up, "quiet_share": gave_up / n,
           "reasons": {r: count[r] for r in reasons},
           "top": [(t, sum(quiet[t].values()), runs[t], quiet[t].most_common(1)[0][0]) for t in worst]}
    if aged:
        out.update({"handoff_age": handoff_age, "handoffs": in_time + late + never, "handoffs_in_time": in_time,
                    "handoffs_late": late, "handoffs_never": never, "picked_up_median_hours": median(ages) if ages else None,
                    "picked_up_p95_hours": p95(ages) if ages else None})     # never picked up: not in these, no age made up
    return out


def check_handoff_age(value: float | None) -> None:
    if value is not None and not (math.isfinite(value) and value > 0):
        raise BadInput("--handoff-age is the most hours a handoff may wait for a named person to pick it up, "
                       "a number above 0")


def cmd_giveup(args) -> int:
    if not 0 <= args.bar <= 1:
        raise BadInput("--bar is the most share of tasks that may be quietly given up, a number from 0 to 1")
    age = getattr(args, "handoff_age", None)
    check_handoff_age(age)
    r = giveup_numbers(args.csv, age)
    n = r["n"]
    print(f"{n} tasks" if n == r["tasks"] else f"{n} task runs of {r['tasks']} tasks")
    for label, key in (("finished, with at least one action", "finished"),
                       ("handed over to a person or queue" if age is None else "handed over, picked up in time",
                        "handed_over"),
                       ("stopped and told the customer", "told_stopped"), ("quietly given up", "quiet")):
        print(f"{label + ':':<37}{r[key]:>6}   {r[key] / n:6.1%}")
    if age is not None:
        picked = r["handoffs_in_time"] + r["handoffs_late"]
        print(f"handoffs: {r['handoffs']}, picked up within {age:g} hours {r['handoffs_in_time']}, "
              f"late {r['handoffs_late']}, never {r['handoffs_never']}")
        left_out = f"; the {r['handoffs_never']} never picked up are not in it" if r["handoffs_never"] else ""
        print(f"pickup age of the {picked} picked up{left_out}: median {r['picked_up_median_hours']:.1f} hours, "
              f"p95 {r['picked_up_p95_hours']:.1f} hours (nearest rank)" if picked else "no handoff was picked up")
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
