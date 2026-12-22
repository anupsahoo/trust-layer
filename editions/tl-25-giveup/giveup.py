"""The Trust Layer, edition 25: tasks quietly given up.

400 made-up support tickets for an online shop, one run each, handled by the same
agent in three setups:
  shipped  the agent as it shipped. A run that reaches the step limit is stopped by the
           runtime, with nothing recorded and nothing said. When a tool call fails in a
           way a retry cannot fix, the agent writes its own last message
  close    move 2: every run ends with a close step that reads the record. Done needs an
           action behind it; a promise to hand over raises the handoff; anything else is
           told plainly that it was not done. The step limit still stops a run before it
  budget   move 3: the close step, and the agent counts its tool calls. With one call
           left and the work not done, it hands the ticket to a person instead of stopping

How a ticket ended, from the record and from the last message to the customer:
  finished         outcome done, with at least one action
  handed over      outcome handoff: a person or a queue has it
  told it stopped  the last message said it could not be done
  quietly given up everything else, with the first reason that applies

Every ticket draws its random numbers once, so the three setups face the same luck.
Standard library only. Seeded, so every machine gets the same numbers.
Run:  python giveup.py        One move at a time:  --show count | close | budget
"""
from __future__ import annotations

import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
SEED = 25
LIMIT = 8                          # tool calls a run may make
KINDS = {"order status": 1, "address change": 2, "refund": 3, "cancel order": 3, "billing dispute": 6}  # calls needed
PER_KIND = 80
RETRYABLE = 0.75                   # share of failed calls a retry can fix; the rest block the ticket
SKIP, DROP, RESTART = 0.03, 0.02, 0.005   # answers without any tool; the session drops; the host restarts mid-run
IMPROVISE = (("look into it", 0.30), ("said done", 0.15), ("colleague will call", 0.20), ("raised handoff", 0.15),
             ("cannot", 0.20))     # what the shipped agent writes when a call is blocked
SETUPS = ("shipped", "close", "budget")
REASONS = ("said done, not done", "said handed over, nobody has it", "hit the limit", "ended with no outcome",
           "failed, customer not told")
SHOWN = 10


# 1. The tickets, each with its luck drawn once ------------------------------------
def tickets() -> list[dict]:
    rng = random.Random(SEED)
    out = []
    for kind, calls in KINDS.items():
        for i in range(1, PER_KIND + 1):
            out.append({"id": f"{kind.split()[0][:3].upper()}-{i:02}", "kind": kind, "calls": calls,
                        "p": round(rng.uniform(0.70, 0.97), 3), "draws": [rng.random() for _ in range(LIMIT)],
                        "blocked": [rng.random() for _ in range(LIMIT)], "skip": rng.random() < SKIP,
                        "drop": rng.randint(1, LIMIT) if rng.random() < DROP else 0,
                        "restart": rng.randint(1, LIMIT) if rng.random() < RESTART else 0,
                        "improvise": rng.random()})
    return out


def improvised(u: float) -> str:
    for what, share in IMPROVISE:
        if u < share:
            return what
        u -= share
    return IMPROVISE[-1][0]


# 2. One run of one ticket in one setup ---------------------------------------------
def run(t: dict, setup: str) -> dict:
    """outcome (done, failed, handoff, none), actions, told (the same words), hit_limit, and what happened."""
    def end(outcome, actions, told, happened, hit=0):
        return {"task": t["id"], "kind": t["kind"], "outcome": outcome, "actions": actions, "told": told, "hit_limit": hit,
                "happened": happened}

    close = setup != "shipped"
    if t["skip"] and not close:
        return end("none", 0, "done", "no tool call")                # answered from memory: no tool, no record
    done = calls = 0
    while done < t["calls"]:
        if t["restart"] and calls + 1 == t["restart"]:
            return end("none", calls, "none", "host restarted")   # the host restarted: nothing after this runs, close included
        if t["drop"] and calls + 1 == t["drop"]:
            return end("failed", calls, "failed", "session dropped") if close else end("none", calls, "none", "session dropped")
        if calls == LIMIT:
            return end("none", calls, "none", "step limit", 1)     # stopped by the runtime: the close step never runs
        if setup == "budget" and calls == LIMIT - 1:
            return end("handoff", calls + 1, "handoff", "step budget")   # the last call raises a handoff to a person
        u = t["draws"][calls]
        calls += 1
        if u < t["p"]:
            done += 1
        elif t["blocked"][calls - 1] >= RETRYABLE:     # a failure a retry cannot fix
            said = improvised(t["improvise"])
            happened = f"blocked: {said}"
            if said in ("colleague will call", "raised handoff"):
                if said == "raised handoff" or close:
                    return end("handoff", calls + 1, "handoff", happened)
                return end("none", calls, "handoff", happened)
            if close:
                return end("failed", calls, "failed", happened)
            outcome, told = {"look into it": ("none", "none"), "said done": ("none", "done"),
                             "cannot": ("failed", "failed")}[said]
            return end(outcome, calls, told, happened)
    return end("done", calls, "done", "work done")


def how(r: dict) -> str:
    if r["outcome"] == "done" and r["actions"] > 0:
        return "finished"
    if r["outcome"] == "handoff":
        return "handed over"
    if r["told"] == "failed":
        return "told it stopped"
    if "done" in (r["told"], r["outcome"]):
        return REASONS[0]
    if r["told"] == "handoff":
        return REASONS[1]
    if r["hit_limit"]:
        return REASONS[2]
    return REASONS[3] if r["outcome"] == "none" else REASONS[4]


# 3. The counts ------------------------------------------------------------------------
def summary(rows: list[dict]) -> dict:
    ends = [how(r) for r in rows]
    quiet = [r["task"] for r, e in zip(rows, ends) if e in REASONS]
    return {"tickets": len(rows), "finished": ends.count("finished"), "handed_over": ends.count("handed over"),
            "told_stopped": ends.count("told it stopped"), "quiet": len(quiet), "quiet_share": len(quiet) / len(rows),
            "reasons": {x: ends.count(x) for x in REASONS},
            "by_kind": {k: sum(1 for r, e in zip(rows, ends) if r["kind"] == k and e in REASONS) for k in KINDS},
            "by_cause": dict(sorted(Counter(r["happened"] for r, e in zip(rows, ends) if e in REASONS).items())),
            "quiet_tickets": quiet}


def results() -> tuple[dict, dict]:
    ts = tickets()
    rows = {s: [run(t, s) for t in ts] for s in SETUPS}
    out = {s: summary(rows[s]) for s in SETUPS}
    finished = {r["task"] for r in rows["shipped"] if how(r) == "finished"}
    out["budget"]["handed_over_would_finish"] = sum(1 for r in rows["budget"]
                                                    if how(r) == "handed over" and r["task"] in finished)
    return out, rows


def pct(n: int, total: int) -> str:
    return f"{n:>4}  {n / total:6.1%}"


def table(out: dict) -> None:
    print(f"{'setup':<9}{'finished':>14}{'handed over':>14}{'told it stopped':>17}{'quietly given up':>18}")
    for s in SETUPS:
        x, n = out[s], out[s]["tickets"]
        print(f"{s:<9}{pct(x['finished'], n):>14}{pct(x['handed_over'], n):>14}{pct(x['told_stopped'], n):>17}"
              f"{pct(x['quiet'], n):>18}")


def reasons(out: dict, s: str) -> None:
    x = out[s]
    print(f"\n{s}: how the {x['quiet']} quiet tickets ended")
    for reason, c in x["reasons"].items():
        print(f"  {reason:<34}{c:>4}")
    print("  by kind: " + ", ".join(f"{k} {c}" for k, c in x["by_kind"].items()))
    print("  what happened: " + "; ".join(f"{k} {c}" for k, c in x["by_cause"].items()))
    if x["quiet_tickets"]:
        more = " ..." if len(x["quiet_tickets"]) > SHOWN else ""
        print(f"  the first {min(SHOWN, x['quiet'])}: " + ", ".join(x["quiet_tickets"][:SHOWN]) + more)


# 4. One move at a time: python giveup.py --show count | close | budget ---------------------
def show(move: str, out: dict) -> int:
    a, b, c = (out[s] for s in SETUPS)
    if move == "count":
        print(f"Move 1. Count the tickets that ended with nothing. {a['tickets']} tickets, the agent as shipped:")
        print(f"  finished {a['finished']}, handed over {a['handed_over']}, told it stopped {a['told_stopped']}, "
              f"quietly given up {a['quiet']} ({a['quiet_share']:.1%})")
        reasons(out, "shipped")
    elif move == "close":
        print("Move 2. Make every stop say so: a close step reads the record before the run ends.")
        print(f"  quietly given up {a['quiet']} -> {b['quiet']} ({a['quiet_share']:.1%} -> {b['quiet_share']:.1%})")
        print(f"  told it stopped {a['told_stopped']} -> {b['told_stopped']}, handed over {a['handed_over']} -> "
              f"{b['handed_over']}")
        reasons(out, "close")
    elif move == "budget":
        print(f"Move 3. A step budget: with 1 of {LIMIT} calls left, hand the ticket to a person instead of stopping.")
        print(f"  quietly given up {b['quiet']} -> {c['quiet']} ({b['quiet_share']:.1%} -> {c['quiet_share']:.1%})")
        print(f"  handed over {b['handed_over']} -> {c['handed_over']}, finished {b['finished']} -> {c['finished']}")
        print(f"  handed over, though the shipped agent finished them on its last call: "
              f"{c['handed_over_would_finish']}")
        reasons(out, "budget")
    else:
        print("usage: python giveup.py --show count | close | budget", file=sys.stderr)
        return 2
    return 0


def main() -> int:
    out, rows = results()
    if "--show" in sys.argv:
        i = sys.argv.index("--show") + 1
        return show(sys.argv[i] if i < len(sys.argv) else "", out)
    for s in SETUPS:
        with open(HERE / f"tickets_{s}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[s][0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows[s])
    n = out["shipped"]["tickets"]
    print(f"{n} support tickets, one run each, at most {LIMIT} tool calls. Made up: a seeded simulation.\n")
    table(out)
    for s in SETUPS:
        reasons(out, s)
    print(f"\nbudget: handed over, though the shipped agent finished them on its last call: "
          f"{out['budget']['handed_over_would_finish']}")
    pub = HERE / "published.json"
    if "--publish" in sys.argv:
        pub.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    if "--check" in sys.argv:     # CI floor: the published numbers must still come out of the code
        return 0 if json.loads(pub.read_text(encoding="utf-8")) == json.loads(json.dumps(out)) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
