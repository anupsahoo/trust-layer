"""The Trust Layer, edition 24: the cost of reliability.

120 made-up agent tasks that need 1, 3 or 5 tool calls in a row, run 10 times each
in two setups of the same agent:
  lean     each tool call is paid once. A failed call is retried only when the
           agent notices it failed, which it does 30% of the time
  careful  each tool call is followed by a check that costs extra. The agent
           notices a failed call 90% of the time and retries it
A retry costs the same as the first try and succeeds as often. A run passes when
every call in the chain ends up right. Every price is in rupees and made up.

Two prices for the same runs:
  cost per solved task            the average cost of one run / pass@1
  cost per reliably solved task   the average cost of one run / pass^3

Standard library only. Seeded, so every machine gets the same numbers.
Run:  python cost.py
"""
from __future__ import annotations

import math

import csv
import json
import random
import sys
from math import comb
from pathlib import Path

HERE = Path(__file__).parent
SEED = 24
RUNS, K = 10, 3
CHAINS = (1, 3, 5)                 # tool calls a task needs, in a row
TASKS_PER_CHAIN = 40
CALL, CHECK = 0.80, 0.50           # rupees per tool call, and per check after a call (careful only)
SETUPS = {"lean": {"check": False, "notice": 0.30}, "careful": {"check": True, "notice": 0.90}}
TOP = 5

# 1. The tasks: each call has its own success rate, each task its own size --------
RNG = random.Random(SEED)
TASKS = [{"id": f"T{n}-{i:02}", "group": f"{n} tool{'s' if n > 1 else ''}", "size": round(RNG.uniform(0.8, 1.4), 2),
          "p": [round(RNG.uniform(0.85, 0.99), 3) for _ in range(n)]}
         for n in CHAINS for i in range(1, TASKS_PER_CHAIN + 1)]


# 2. One run: pay for every try, stop at the first call that stays wrong ---------
def run_once(task: dict, setup: dict, rng: random.Random) -> tuple[bool, float]:
    price = task["size"] * (CALL + (CHECK if setup["check"] else 0))
    spent = 0.0
    for i, p in enumerate(task["p"]):
        spent += price
        if rng.random() < p:
            continue
        if rng.random() >= setup["notice"]:     # a failure nobody noticed: the run goes on, and is wrong
            return False, spent + price * (len(task["p"]) - i - 1)
        spent += price                          # noticed, so retried once
        if rng.random() >= p:
            return False, spent
    return True, spent


def runs(name: str) -> list[dict]:
    rng = random.Random(f"{SEED}:{name}")
    out = []
    for t in TASKS:
        for r in range(1, RUNS + 1):
            ok, spent = run_once(t, SETUPS[name], rng)
            out.append({"task": t["id"], "group": t["group"], "run": r, "passed": int(ok), "cost": round(spent, 2)})
    return out


# 3. The two prices ---------------------------------------------------------------
def pass_hat_k(n: int, c: int, k: int) -> float:      # all k runs work, unbiased
    return comb(c, k) / comb(n, k)


def summary(rows: list[dict]) -> dict:
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["task"], []).append(r)
    run = {t: math.fsum(r["cost"] for r in x) / len(x) for t, x in by.items()}
    p1 = {t: sum(r["passed"] for r in x) / len(x) for t, x in by.items()}
    pk = {t: pass_hat_k(len(x), sum(r["passed"] for r in x), K) for t, x in by.items()}
    spend = math.fsum(run.values())
    lost = {t: run[t] * (1 - pk[t]) for t in by}
    return {"tasks": len(by), "lost": math.fsum(lost.values()), "a_run": spend / len(by),
            "pass@1": math.fsum(p1.values()) / len(by), "pass^3": math.fsum(pk.values()) / len(by),
            "per_solved": spend / math.fsum(p1.values()), "per_reliable": spend / math.fsum(pk.values()),
            "not_reliable": math.fsum(lost.values()) / spend,
            "top": [[t, pk[t], lost[t] / spend] for t in sorted(by, key=lambda t: (-lost[t], t))[:TOP]]}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")       # the rupee sign, on every console
    result = {}
    print(f"{len(TASKS)} tasks, {RUNS} runs each, k = {K}. Prices in rupees, made up.\n")
    print(f"{'setup':<9}{'one run':>9}{'pass@1':>8}{'per solved':>12}{'pass^3':>8}{'per reliably solved':>21}"
          f"{'spend lost':>12}")
    for name in SETUPS:
        rows = runs(name)
        with open(HERE / f"runs_{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        s = summary(rows)
        s["groups"] = {g: summary([r for r in rows if r["group"] == g]) for g in dict.fromkeys(t["group"] for t in TASKS)}
        result[name] = s
        print(f"{name:<9}{'₹' + format(s['a_run'], '.2f'):>9}{s['pass@1']:>8.1%}{'₹' + format(s['per_solved'], '.2f'):>12}"
              f"{s['pass^3']:>8.1%}{'₹' + format(s['per_reliable'], '.2f'):>21}{s['not_reliable']:>12.1%}")
    for name, s in result.items():
        print(f"\n{name}, by tools in the chain")
        for g, x in s["groups"].items():
            print(f"  {g:<9}one run ₹{x['a_run']:.2f}   per solved ₹{x['per_solved']:.2f}   "
                  f"pass^3 {x['pass^3']:.1%}   per reliably solved ₹{x['per_reliable']:.2f}   "
                  f"share of the spend lost {x['lost'] / s['lost']:.1%}")
        print(f"  the {TOP} tasks that lose the most: "
              + ", ".join(f"{t} ({share:.1%})" for t, _, share in s["top"]))
    pub = HERE / "published.json"
    if "--publish" in sys.argv:
        pub.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if "--check" in sys.argv:     # CI floor: the published numbers must still come out of the code
        return 0 if json.loads(pub.read_text(encoding="utf-8")) == json.loads(json.dumps(result)) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
