"""The Trust Layer, edition 25: tasks quietly given up.

400 made-up support tickets for an online shop, one run each, handled by the same
agent in four setups. The agent does the same work in every setup; the fixes only
change how a run ends.
  shipped  the agent as it shipped. A run that reaches the step limit is stopped by the
           runtime, with nothing recorded and nothing said. When a tool call fails in a
           way a retry cannot fix, the agent writes its own last message
  close    move 2: every run that reaches its end gets a close step that reads the record
           and the tool results, never the agent's own claim. Done needs an action behind
           it; a promise to hand over raises the handoff; anything else is told plainly
           that it was not done. It does no work. A run the step limit stops, a dropped
           session and a host restart never reach it
  budget   move 3: the close step, and the agent counts its tool calls. With one call
           left and the work not done, it hands the ticket to a person instead of stopping
  sweep    move 3, from outside the run: the budget, and after the run a sweep reads the
           record. Any ticket with no outcome on record is handed to a person queue, and
           the customer is told it was handed over

How a ticket ended, from the record and from the last message to the customer:
  finished         outcome done, with at least one action
  handed over      outcome handoff: a person or a queue has it
  told it stopped  the last message said it could not be done
  quietly given up everything else, with the first reason that applies

Every ticket draws its random numbers once, so the three setups face the same luck.
Standard library only. Seeded, so every machine gets the same numbers.
Run:  python giveup.py        One move at a time:  --show count | close | budget | sweep
      Other seeds:  python giveup.py --seeds 100
"""
from __future__ import annotations

import csv
import json
import random
import statistics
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
SETUPS = ("shipped", "close", "budget", "sweep")
REASONS = ("said done, not done", "said handed over, nobody has it", "hit the limit", "ended with no outcome",
           "failed, customer not told")
SHOWN = 10


# 1. The tickets, each with its luck drawn once ------------------------------------
def tickets(seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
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
    """outcome (done, failed, handoff, none), actions, told (the same words), hit_limit, and what happened.
    The sweep is not here: it runs after the run, from outside (swept below)."""
    def end(outcome, actions, told, happened, hit=0):
        return {"task": t["id"], "kind": t["kind"], "outcome": outcome, "actions": actions, "told": told, "hit_limit": hit,
                "happened": happened}

    close = setup != "shipped"       # the close step runs in close, budget and sweep
    if t["skip"]:                    # answered from memory: no tool, no record, the same in every setup
        if close:                    # the close step finds no action behind done: told plainly it was not done
            return end("failed", 0, "failed", "no tool call")
        return end("none", 0, "done", "no tool call")
    done = calls = 0
    while done < t["calls"]:
        if t["restart"] and calls + 1 == t["restart"]:
            return end("none", calls, "none", "host restarted")   # the host restarted: nothing after this runs, close included
        if t["drop"] and calls + 1 == t["drop"]:
            return end("none", calls, "none", "session dropped")  # no session, no last message: the close step never runs
        if calls == LIMIT:
            return end("none", calls, "none", "step limit", 1)     # stopped by the runtime: the close step never runs
        if setup == "budget" and calls == LIMIT - 1:
            return end("handoff", calls + 1, "handoff", "step budget")   # the last call raises a handoff to a person
        u = t["draws"][calls]
        calls += 1
        if u < t["p"]:
            done += 1
        elif t["blocked"][calls - 1] >= RETRYABLE:     # a failure a retry cannot fix
            said = improvised(t["improvise"])     # said: the agent's own last words after a blocked call
            happened = f"blocked: {said}"
            # close: True when a close step ends the run. end(outcome, actions, told, happened) records how it ended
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


def swept(r: dict) -> dict:
    """The sweep, outside the run: a ticket with no outcome on record goes to a person, and the customer is told."""
    if r["outcome"] != "none":
        return r
    return {**r, "outcome": "handoff", "told": "handoff", "happened": r["happened"] + ", swept"}


def how(r: dict) -> str:
    if r["outcome"] == "done" and r["actions"] > 0:
        return "finished"
    if r["outcome"] == "handoff":
        return "handed over"
    if r["told"] == "failed":
        return "told it stopped"
    if "done" in (r["told"], r["outcome"]):
        return "said done, not done"
    if r["told"] == "handoff":
        return "said handed over, nobody has it"
    if r["hit_limit"]:
        return "hit the limit"
    return "ended with no outcome" if r["outcome"] == "none" else "failed, customer not told"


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


def results(seed: int = SEED) -> tuple[dict, dict]:
    ts = tickets(seed)
    rows = {s: [run(t, s) for t in ts] for s in SETUPS[:3]}
    rows["sweep"] = [swept(r) for r in rows["budget"]]
    out = {s: summary(rows[s]) for s in SETUPS}
    finished = {r["task"] for r in rows["shipped"] if how(r) == "finished"}
    out["budget"]["handed_over_would_finish"] = sum(1 for r in rows["budget"]
                                                    if how(r) == "handed over" and r["task"] in finished)
    out["sweep"]["swept"] = sum(1 for r in rows["sweep"] if r["happened"].endswith(", swept"))
    return out, rows


def seeds(n: int) -> dict:
    """The quiet count per setup on n seeds: this edition's seed, then n - 1 others."""
    counts = {s: [] for s in SETUPS}
    for seed in [SEED] + [SEED * 1000 + i for i in range(1, n)]:
        out, _ = results(seed)
        for s in SETUPS:
            counts[s].append(out[s]["quiet"])
    return {s: {"median": statistics.median(c), "min": min(c), "max": max(c)} for s, c in counts.items()}


def show_seeds(n: int, x: dict) -> None:
    print(f"quietly given up, of {len(tickets())} tickets, on {n} seeds (this one and {n - 1} others):")
    for s in SETUPS:
        print(f"  {s:<9}median {x[s]['median']:g}   min {x[s]['min']}   max {x[s]['max']}")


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
    if not x["quiet"]:
        print(f"\n{s}: no ticket quietly given up")
        return
    print(f"\n{s}: how the {x['quiet']} quiet tickets ended")
    for reason, c in x["reasons"].items():
        print(f"  {reason:<34}{c:>4}")
    print("  by kind: " + ", ".join(f"{k} {c}" for k, c in x["by_kind"].items()))
    print("  what happened: " + "; ".join(f"{k} {c}" for k, c in x["by_cause"].items()))
    if x["quiet_tickets"]:
        more = " ..." if len(x["quiet_tickets"]) > SHOWN else ""
        print(f"  the first {min(SHOWN, x['quiet'])}: " + ", ".join(x["quiet_tickets"][:SHOWN]) + more)


# 4. One move at a time: python giveup.py --show count | close | budget | sweep ---------------
def show(move: str, out: dict) -> int:
    a, b, c, d = (out[s] for s in SETUPS)
    if move == "count":
        print(f"Move 1. Count the tickets that ended with nothing. {a['tickets']} tickets, the agent as shipped:")
        print(f"  finished {a['finished']}, handed over {a['handed_over']}, told it stopped {a['told_stopped']}, "
              f"quietly given up {a['quiet']} ({a['quiet_share']:.1%})")
        unfinished, said_done = a["tickets"] - a["finished"], a["reasons"]["said done, not done"]
        print(f"  not finished {unfinished}: quietly given up {a['quiet']} ({a['quiet'] / unfinished:.1%} of them), "
              f"said done {said_done} ({said_done / unfinished:.1%} of them)")
        reasons(out, "shipped")
    elif move == "close":
        print("Move 2. Make every stop say so: a close step reads the record before the run ends. Setup: close.")
        print(f"  quietly given up {a['quiet']} -> {b['quiet']} ({a['quiet_share']:.1%} -> {b['quiet_share']:.1%})")
        print(f"  told it stopped {a['told_stopped']} -> {b['told_stopped']}, handed over {a['handed_over']} -> "
              f"{b['handed_over']}, finished {a['finished']} -> {b['finished']}")
        reasons(out, "close")
    elif move == "budget":
        print(f"Move 3. A step budget: with 1 of {LIMIT} calls left, hand the ticket to a person instead of stopping. "
              f"Setup: budget.")
        print(f"  quietly given up {b['quiet']} -> {c['quiet']} ({b['quiet_share']:.1%} -> {c['quiet_share']:.1%})")
        print(f"  handed over {b['handed_over']} -> {c['handed_over']}, finished {b['finished']} -> {c['finished']}")
        print(f"  handed over, though the shipped agent finished them on its last call: "
              f"{c['handed_over_would_finish']}")
        reasons(out, "budget")
    elif move == "sweep":
        print("Move 3, from outside the run. After the run, a sweep hands every ticket with no outcome on record to a "
              "person. Setup: sweep.")
        print(f"  quietly given up {c['quiet']} -> {d['quiet']} ({c['quiet_share']:.1%} -> {d['quiet_share']:.1%})")
        print(f"  handed over {c['handed_over']} -> {d['handed_over']}, finished {c['finished']} -> {d['finished']}")
        print(f"  handoffs the sweep raised: {d['swept']}")
        reasons(out, "sweep")
    else:
        print("usage: python giveup.py --show count | close | budget | sweep", file=sys.stderr)
        return 2
    return 0


def main() -> int:
    out, rows = results()
    if "--seeds" in sys.argv:
        i = sys.argv.index("--seeds") + 1
        try:
            n = int(sys.argv[i])
        except (IndexError, ValueError):
            n = 0
        if n < 1:
            print("usage: python giveup.py --seeds N   (N is 1 or more)", file=sys.stderr)
            return 2
        show_seeds(n, seeds(n))
        return 0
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
    print(f"sweep: handoffs the sweep raised: {out['sweep']['swept']}")
    pub = HERE / "published.json"
    if "--publish" in sys.argv or "--check" in sys.argv:
        out["seeds_100"] = seeds(100)    # the range the article quotes, held to the code like every other number
    if "--publish" in sys.argv:
        pub.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    if "--check" in sys.argv:     # CI floor: the published numbers must still come out of the code
        return 0 if json.loads(pub.read_text(encoding="utf-8")) == json.loads(json.dumps(out)) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
