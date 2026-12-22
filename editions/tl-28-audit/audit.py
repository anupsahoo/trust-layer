"""The Trust Layer, edition 28: how often the record is wrong.

Edition 25's shop: 400 made-up support tickets, 80 each of five kinds, one run each, the agent as
shipped, at most 8 tool calls. Every check so far read the system of record and took it as true.
Here the record is written by the agent's write path, and it is wrong some of the time:
  done before the tool confirmed  a write ticket is marked done as its last call is sent. When that
                                  call then fails, or the run stops, done stays
  not updated after a retry       the last call timed out and the agent wrote failed. The retry went
                                  through, and nothing wrote done again
  timed out, then stopped         the last call timed out, failed was written, and the run then stopped
                                  with nothing done: the record says failed, nothing happened at all
  duplicate                       a write to the record was retried after it timed out and opened a
                                  second record for the same ticket
An auditor samples records and checks each against the payment and order systems (the truth).

Four setups, all with the same tickets and the same luck:
  trust       the record taken as true: what the giveup check says from it, and from the truth
  sample      a random sample of records checked by hand: the error rate and its 95% interval,
              and how the number checked changes the interval
  targeted    the same number checked, more of them on the kinds with more steps (stratified by kind),
              and the estimate weighted back by how many records each kind has
  fix-writes  the write path records done only after the tool confirms; then the same sample again

Order status tickets only read, and are recorded once at the end, as in edition 25.
Standard library only. Seeded, so every machine gets the same numbers.
Run:  python audit.py        One setup at a time:  --show trust | sample | targeted | fix-writes
      Other seeds:  python audit.py --seeds 100
"""
from __future__ import annotations

import csv
import json
import math
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).parent
SEED = 28066                       # the typical seed of SEEDS for trust; --check proves it
SEEDS = [28000 + i for i in range(100)]
LIMIT = 8                          # tool calls a run may make
KINDS = {"order status": 1, "address change": 2, "refund": 3, "cancel order": 3, "billing dispute": 6}  # calls needed
READS = ("order status",)          # kinds that change nothing, so nothing is written before the end
PER_KIND = 80
RETRYABLE = 0.75                   # share of failed calls a retry can fix; the rest block the ticket
SKIP, DROP, RESTART = 0.03, 0.02, 0.005   # answers without any tool; the session drops; the host restarts mid-run
IMPROVISE = (("look into it", 0.30), ("said done", 0.15), ("colleague will call", 0.20), ("raised handoff", 0.15),
             ("cannot", 0.20))     # what the agent writes when a call is blocked
TIMEOUT = 0.40                     # share of retryable failures that are timeouts: the agent does not know if it went
DUPLICATE = 0.01                   # chance a write of done to the record times out, is retried and opens a second record
SETUPS = ("trust", "sample", "targeted", "fix-writes")
N = 100                            # records checked by hand in sample, targeted and fix-writes
SIZES = (25, 50, 100, 200, 400)    # sample sizes shown in sample
MIN = 5                            # hand checks on each kind that only reads
REPEATS = 10000                    # draws of the sample, same records, to show the weighted estimate is unbiased
BAR = 0.05                         # the check's default: the record may be wrong on at most 1 in 20
Z = 1.9599639845400543             # the 97.5% normal point, written out so every machine gets the same digits
QUIET = ("said done, not done", "said handed over, nobody has it", "hit the limit", "ended with no outcome",
         "failed, customer not told")


# 1. The tickets, each with its luck drawn once ------------------------------------
def tickets(seed: int = SEED) -> list[dict]:
    """Edition 25's tickets and luck, then the luck of the record, drawn from its own stream."""
    rng, luck = random.Random(seed), random.Random(f"record-{seed}")
    out = []
    for kind, calls in KINDS.items():
        for i in range(1, PER_KIND + 1):
            out.append({"id": f"{kind.split()[0][:3].upper()}-{i:02}", "kind": kind, "calls": calls,
                        "p": round(rng.uniform(0.70, 0.97), 3), "draws": [rng.random() for _ in range(LIMIT)],
                        "blocked": [rng.random() for _ in range(LIMIT)], "skip": rng.random() < SKIP,
                        "drop": rng.randint(1, LIMIT) if rng.random() < DROP else 0,
                        "restart": rng.randint(1, LIMIT) if rng.random() < RESTART else 0,
                        "improvise": rng.random()})
    for t in out:
        t.update(timeout=[luck.random() < TIMEOUT for _ in range(LIMIT)], duplicate=luck.random() < DUPLICATE,
                 order=luck.random(), order2=luck.random())     # the order a random sample takes records in
    return out


def improvised(u: float) -> str:
    for what, share in IMPROVISE:
        if u < share:
            return what
        u -= share
    return IMPROVISE[-1][0]


# 2. What really happened: edition 25's agent as shipped -----------------------------
def run(t: dict) -> dict:
    """outcome (done, failed, handoff, none), actions, told, hit_limit, as the payment and order systems show,
    and what happened on the last call: how often it was sent, and whether it timed out."""
    last = {"sent": 0, "timed_out": False}

    def end(outcome, actions, told, happened, hit=0):
        return {"task": t["id"], "kind": t["kind"], "outcome": outcome, "actions": actions, "told": told, "hit_limit": hit,
                "happened": happened, "sent_last": last["sent"], "timed_out_last": last["timed_out"]}

    if t["skip"]:                    # answered from memory: no tool, no record
        return end("none", 0, "done", "no tool call")
    done = calls = 0
    while done < t["calls"]:
        if t["restart"] and calls + 1 == t["restart"]:
            return end("none", calls, "none", "host restarted")
        if t["drop"] and calls + 1 == t["drop"]:
            return end("none", calls, "none", "session dropped")
        if calls == LIMIT:
            return end("none", calls, "none", "step limit", 1)
        u = t["draws"][calls]
        calls += 1
        if done == t["calls"] - 1:
            last["sent"] += 1
        if u < t["p"]:
            done += 1
        elif t["blocked"][calls - 1] >= RETRYABLE:     # a failure a retry cannot fix
            said = improvised(t["improvise"])
            happened = f"blocked: {said}"
            if said == "raised handoff":
                return end("handoff", calls + 1, "handoff", happened)
            outcome, told = {"look into it": ("none", "none"), "said done": ("none", "done"),
                             "colleague will call": ("none", "handoff"), "cannot": ("failed", "failed")}[said]
            return end(outcome, calls, told, happened)
        elif done == t["calls"] - 1 and t["timeout"][calls - 1]:
            last["timed_out"] = True     # the last call timed out; the agent retries it
    return end("done", calls, "done", "work done")


# 3. What the record says -----------------------------------------------------------
def written(t: dict, x: dict, fix: bool) -> tuple[str, str]:
    """(what the record says, why it differs from the truth, or "")."""
    if fix or t["kind"] in READS or not x["sent_last"]:
        return x["outcome"], ""      # written once at the end, from what happened
    # shipped: done is written as the last call is sent, and failed when that call times out
    if x["outcome"] == "done":
        return ("failed", "not updated after a retry") if x["timed_out_last"] else ("done", "")
    if x["outcome"] != "none":       # the agent's own end wrote failed or handoff over it
        return x["outcome"], ""
    return ("failed", "timed out, then stopped") if x["timed_out_last"] else ("done", "done before the tool confirmed")


def record(ts: list[dict], fix: bool) -> tuple[list[dict], list[dict]]:
    """(the record, one row per record; the truth, one row per ticket). A record row has the giveup columns,
    with outcome as the record says it, and verified, what the payment and order systems say."""
    truth, rows, dups = [], [], []
    for t in ts:
        x = run(t)
        truth.append(x)
        said, why = written(t, x, fix)
        row = {"item": "", "task": t["id"], "kind": t["kind"], "recorded": said, "verified": x["outcome"],
               "outcome": said, "actions": x["actions"], "told": x["told"], "hit_limit": x["hit_limit"], "why": why,
               "order": t["order"]}
        rows.append(row)
        if said == "done" and t["duplicate"]:     # the write of done was retried and opened a second record
            dups.append({**row, "verified": "duplicate", "why": "duplicate", "order": t["order2"]})
    rows += dups
    for i, r in enumerate(rows, start=1):
        r["item"] = f"R-{i:04}"
    return rows, truth


# 4. Counting --------------------------------------------------------------------------
def wilson(wrong: int, n: int) -> tuple[float, float]:
    """The 95% Wilson score interval for wrong of n."""
    p, z2 = wrong / n, Z * Z
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = Z / (1 + z2 / n) * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return (0.0 if wrong == 0 else max(0.0, centre - half)), (1.0 if wrong == n else min(1.0, centre + half))


def needed(bar: float) -> int:
    """The fewest items for which the interval's top, with no errors at all, is at the bar or under it."""
    n = max(1, math.ceil(Z * Z * (1 - bar) / bar) - 1)
    while wilson(0, n)[1] > bar:
        n += 1
    return n


def verdict(wrong: int, n: int, bar: float = BAR) -> str:
    if wilson(0, n)[1] > bar:
        return "SAMPLE TOO SMALL"
    return "TRUST THE RECORD" if wilson(wrong, n)[1] <= bar else "DO NOT TRUST THE RECORD"


def measured(rows: list[dict]) -> dict:
    n, wrong = len(rows), sum(r["recorded"] != r["verified"] for r in rows)
    lo, hi = wilson(wrong, n)
    return {"n": n, "wrong": wrong, "error_rate": wrong / n, "low": lo, "high": hi, "verdict": verdict(wrong, n)}


def how(r: dict) -> str:
    """How a ticket ended, as edition 25 and the giveup check count it."""
    if r["outcome"] == "done" and r["actions"] > 0:
        return "finished"
    if r["outcome"] == "handoff":
        return "handed over"
    if r["told"] == "failed":
        return "told it stopped"
    if "done" in (r["told"], r["outcome"]):
        return QUIET[0]
    if r["told"] == "handoff":
        return QUIET[1]
    if r["hit_limit"]:
        return QUIET[2]
    return QUIET[3] if r["outcome"] == "none" else QUIET[4]


def giveup(rows: list[dict]) -> dict:
    ends = [how(r) for r in rows]
    quiet = sum(e in QUIET for e in ends)
    return {"rows": len(rows), "finished": ends.count("finished"), "quiet": quiet, "quiet_share": quiet / len(rows)}


def moved(rows: list[dict], truth: list[dict]) -> dict:
    """Tickets the record shows as quietly given up and the truth does not, and the other way round.
    A duplicate row is a second record of a ticket, so it is left out here."""
    said = {r["task"]: how(r) in QUIET for r in rows if r["verified"] != "duplicate"}
    real = {r["task"]: how(r) in QUIET for r in truth}
    return {"hidden": sum(real[t] and not said[t] for t in real), "invented": sum(said[t] and not real[t] for t in real)}


def random_sample(rows: list[dict], n: int) -> list[dict]:
    """n records taken at random: the first n in random order, so every setup and every size draws alike."""
    return sorted(sorted(rows, key=lambda r: r["order"])[:n], key=lambda r: r["item"])


def allocation(rows: list[dict], n: int) -> dict:
    """Hand checks per kind. Kinds that only read get MIN each: nothing is written before their run ends.
    The kinds that write share the rest in proportion to their records, rounded by largest remainder."""
    size = {k: sum(r["kind"] == k for r in rows) for k in KINDS}
    writes = [k for k in KINDS if k not in READS]
    spare = n - MIN * len(READS)
    share = {k: spare * size[k] / sum(size[w] for w in writes) for k in writes}
    got = {k: MIN for k in READS} | {k: math.floor(share[k]) for k in writes}
    for k in sorted(writes, key=lambda k: -(share[k] - math.floor(share[k])))[:n - sum(got.values())]:
        got[k] += 1
    return {k: got[k] for k in KINDS}


def stratified(rows: list[dict], picked: dict) -> dict:
    """The weighted estimate: each kind's error rate in its sample, weighted by the kind's share of all records.
    Unweighted: the errors found over the items checked, as if the sample were random."""
    total = len(rows)
    kinds = {}
    for k, sample in picked.items():
        size = sum(r["kind"] == k for r in rows)
        kinds[k] = {"records": size, **measured(sample)}
    weighted = sum(x["records"] / total * x["error_rate"] for x in kinds.values())
    found, n = sum(x["wrong"] for x in kinds.values()), sum(x["n"] for x in kinds.values())
    return {"n": n, "wrong": found, "weighted": weighted, "unweighted": found / n, "kinds": kinds}


def targeted_sample(rows: list[dict], n: int, rng: random.Random | None = None) -> dict:
    """Per kind, the allocated number of its records: the first in random order, or a fresh draw from rng."""
    out = {}
    for k, m in allocation(rows, n).items():
        pool = [r for r in rows if r["kind"] == k]
        pick = rng.sample(pool, m) if rng else sorted(pool, key=lambda r: r["order"])[:m]
        out[k] = sorted(pick, key=lambda r: r["item"])
    return out


def repeated(rows: list[dict], seed: int) -> dict:
    """The sample and the targeted sample drawn REPEATS times on the same records: the mean and spread of each estimate."""
    rng = random.Random(f"repeat-{seed}")
    est = {"random": [], "weighted": [], "unweighted": []}
    for _ in range(REPEATS):
        est["random"].append(measured(rng.sample(rows, N))["error_rate"])
        s = stratified(rows, targeted_sample(rows, N, rng))
        est["weighted"].append(s["weighted"])
        est["unweighted"].append(s["unweighted"])
    return {"draws": REPEATS, **{k: {"mean": statistics.fmean(v), "sd": spread(v)} for k, v in est.items()}}


def spread(values: list[float]) -> float:
    """The standard deviation, by hand: plain float arithmetic, the same on every machine and Python version."""
    m = statistics.fmean(values)
    return math.sqrt(math.fsum((x - m) ** 2 for x in values) / len(values))


def results(seed: int = SEED, deep: bool = True) -> tuple[dict, dict]:
    ts = tickets(seed)
    rows, truth = record(ts, fix=False)
    fixed, _ = record(ts, fix=True)
    whole = measured(rows)
    out = {"seed": seed, "tickets": len(ts), "records": len(rows),
           "trust": {"record": giveup(rows), "truth": giveup(truth), "whole": whole, **moved(rows, truth), "verified_by_hand": 0,
                     "why": {w: sum(r["why"] == w for r in rows) for w in WHY},
                     "by_kind": {k: sum(r["kind"] == k and r["recorded"] != r["verified"] for r in rows) for k in KINDS}},
           "sample": {**measured(random_sample(rows, N)), "verified_by_hand": N,
                      "sizes": {str(n): measured(random_sample(rows, n)) for n in SIZES if n <= len(rows)}},
           "targeted": {**stratified(rows, targeted_sample(rows, N)), "verified_by_hand": N,
                        "true_rate": whole["error_rate"]},
           "fix-writes": {**measured(random_sample(fixed, N)), "verified_by_hand": N, "whole": measured(fixed),
                          "double": measured(random_sample(fixed, 2 * N)),
                          "record": giveup(fixed),
                          "why": {w: sum(r["why"] == w for r in fixed) for w in WHY}}}
    out["targeted"]["kinds"] = {k: {key: v for key, v in x.items() if key != "verdict"}
                                for k, x in out["targeted"]["kinds"].items()}
    if deep:
        out["targeted"]["repeated"] = repeated(rows, seed)
    return out, {"trust": rows, "truth": truth, "sample": random_sample(rows, N), "targeted": targeted_sample(rows, N),
                 "fix-writes": random_sample(fixed, N)}


WHY = ("done before the tool confirmed", "not updated after a retry", "timed out, then stopped", "duplicate")


def headline(out: dict) -> float:
    """The number that picks the typical seed: the share of records that are wrong, as shipped."""
    return out["trust"]["whole"]["error_rate"]


def seeds(n: int) -> dict:
    """Per setup, on the first n of SEEDS: the median and range, and which seed is typical for trust."""
    got = {"trust": [], "sample": [], "targeted": [], "fix-writes": [], "fixed_sample": [], "quiet_record": [],
           "quiet_truth": []}
    passes = {"sample": 0, "fix-writes": 0, "fix-writes, 200": 0}
    for seed in SEEDS[:n]:
        out, _ = results(seed, deep=False)
        got["trust"].append(headline(out))
        got["sample"].append(out["sample"]["error_rate"])
        got["targeted"].append(out["targeted"]["weighted"])
        got["fix-writes"].append(out["fix-writes"]["whole"]["error_rate"])
        got["quiet_record"].append(out["trust"]["record"]["quiet_share"])
        got["quiet_truth"].append(out["trust"]["truth"]["quiet_share"])
        got["fixed_sample"].append(out["fix-writes"]["error_rate"])
        for setup, x in (("sample", out["sample"]), ("fix-writes", out["fix-writes"]),
                       ("fix-writes, 200", out["fix-writes"]["double"])):
            passes[setup] += x["verdict"] == "TRUST THE RECORD"
    median = statistics.median(got["trust"])
    typical = min(range(n), key=lambda i: (abs(got["trust"][i] - median), i))
    return {"seeds": n, "typical": SEEDS[typical], "passes": passes,
            **{k: {"median": statistics.median(v), "min": min(v), "max": max(v)} for k, v in got.items()}}


# 5. Printing ---------------------------------------------------------------------------
def pc(x: float) -> str:
    return f"{x:.1%}"


def first_line(out: dict) -> str:
    return (f"Made up: a seeded simulation. {out['tickets']} support tickets from edition 25's shop, seed {out['seed']}, "
            f"the typical one of {len(SEEDS)} seeds.")


def show_trust(out: dict) -> None:
    x = out["trust"]
    w = x["whole"]
    print(f"Setup 1, trust. The record is taken as true. Verified by hand: {x['verified_by_hand']}.")
    print(f"  the record has {out['records']} rows for {out['tickets']} tickets")
    print(f"  giveup on the record: quietly given up {x['record']['quiet']} of {x['record']['rows']} "
          f"({pc(x['record']['quiet_share'])})")
    print(f"  giveup on the truth:  quietly given up {x['truth']['quiet']} of {x['truth']['rows']} "
          f"({pc(x['truth']['quiet_share'])})")
    print(f"  quiet in truth, not in the record: {x['hidden']}   quiet in the record, not in truth: {x['invented']}")
    print(f"  what nobody measured: the record is wrong on {w['wrong']} of {w['n']} rows ({pc(w['error_rate'])})")
    print("  why: " + "; ".join(f"{k} {c}" for k, c in x["why"].items()))
    print("  by kind: " + ", ".join(f"{k} {c}" for k, c in x["by_kind"].items()))


def show_sample(out: dict) -> None:
    x = out["sample"]
    print(f"Setup 2, sample. {x['n']} records taken at random, each checked against the payment and order systems. "
          f"Verified by hand: {x['verified_by_hand']}.")
    print(f"  wrong {x['wrong']} of {x['n']} ({pc(x['error_rate'])}), 95% interval {pc(x['low'])} to {pc(x['high'])}   "
          f"verdict at {pc(BAR)}: {x['verdict']}")
    print(f"  the true rate, over all {out['records']} rows: {pc(out['trust']['whole']['error_rate'])}")
    print(f"  how the number checked changes the interval (the first n of the same random order):")
    print(f"  {'checked':>9}{'wrong':>7}{'rate':>8}   {'95% interval':<16}{'width':>7}   verdict")
    for n, s in x["sizes"].items():
        print(f"  {n:>9}{s['wrong']:>7}{pc(s['error_rate']):>8}   {pc(s['low']) + ' to ' + pc(s['high']):<16}"
              f"{(s['high'] - s['low']) * 100:>6.1f}p   {s['verdict']}")
    print(f"  at the {pc(BAR)} bar, even with no errors, the interval needs {needed(BAR)} records checked")
    print(f"  no errors in {N} is not a rate of 0: the Wilson interval reaches {pc(wilson(0, N)[1])}, a plain normal "
          f"interval says 0.0% to 0.0%, the rule of three about {pc(3 / N)}")


def show_targeted(out: dict) -> None:
    x = out["targeted"]
    print(f"Setup 3, targeted. The same {x['n']} hand checks, more of them where the record is written "
          f"before the run ends: {MIN} per kind that only reads, the rest spread over the kinds that write. "
          f"Verified by hand: {x['verified_by_hand']}.")
    print(f"  {'kind':<17}{'records':>8}{'checked':>9}{'wrong':>7}{'rate':>8}   95% interval")
    for k, s in x["kinds"].items():
        print(f"  {k:<17}{s['records']:>8}{s['n']:>9}{s['wrong']:>7}{pc(s['error_rate']):>8}   "
              f"{pc(s['low'])} to {pc(s['high'])}")
    print(f"  weighted by each kind's share of the records: {pc(x['weighted'])}   unweighted, errors over checks: "
          f"{pc(x['unweighted'])}   the true rate: {pc(x['true_rate'])}")
    if "repeated" in x:
        r = x["repeated"]
        print(f"  drawn {REPEATS} times on the same records, the average estimate (spread, one standard deviation):")
        for k, label in (("random", "random sample"), ("weighted", "targeted, weighted"),
                         ("unweighted", "targeted, unweighted")):
            print(f"    {label:<22}{pc(r[k]['mean']):>7}   ({r[k]['sd'] * 100:.1f} points)")


def show_fix(out: dict) -> None:
    x, before = out["fix-writes"], out["sample"]
    print(f"Setup 4, fix-writes. Done is written only after the tool confirms. The same {x['n']} records checked "
          f"again. Verified by hand: {x['verified_by_hand']}.")
    print(f"  wrong {before['wrong']} -> {x['wrong']} of {x['n']} ({pc(before['error_rate'])} -> {pc(x['error_rate'])}), "
          f"95% interval {pc(x['low'])} to {pc(x['high'])}   verdict at {pc(BAR)}: {x['verdict']}")
    d = x["double"]
    print(f"  checked {d['n']} (the same {x['n']} and {d['n'] - x['n']} more): wrong {d['wrong']} ({pc(d['error_rate'])}), "
          f"95% interval {pc(d['low'])} to {pc(d['high'])}   verdict: {d['verdict']}")
    w = x["whole"]
    print(f"  the true rate, over all {w['n']} rows: {pc(out['trust']['whole']['error_rate'])} -> {pc(w['error_rate'])}")
    print("  why, what is left: " + "; ".join(f"{k} {c}" for k, c in x["why"].items()))
    print(f"  giveup on the record now: quietly given up {x['record']['quiet']} of {x['record']['rows']} "
          f"({pc(x['record']['quiet_share'])}); on the truth {out['trust']['truth']['quiet']}")


SHOW = {"trust": show_trust, "sample": show_sample, "targeted": show_targeted, "fix-writes": show_fix}


def table(out: dict) -> None:
    print(f"{'setup':<12}{'verified by hand':>17}{'record wrong':>14}   {'95% interval':<20}verdict at {pc(BAR)}")
    print(f"{'trust':<12}{0:>17}{'not measured':>14}   {'':<20}taken as true")
    for s in SETUPS[1:]:
        x = out[s]
        if s == "targeted":
            print(f"{s:<12}{x['verified_by_hand']:>17}{pc(x['weighted']):>14}   {'per kind, weighted':<20}"
                  f"see --show targeted")
            continue
        print(f"{s:<12}{x['verified_by_hand']:>17}{pc(x['error_rate']):>14}   {pc(x['low']) + ' to ' + pc(x['high']):<20}"
              f"{x['verdict']}")
    print(f"the truth, which only a simulation knows: {pc(out['trust']['whole']['error_rate'])} of records wrong as "
          f"shipped, {pc(out['fix-writes']['whole']['error_rate'])} after fix-writes")


def show_seeds(x: dict) -> None:
    n = x["seeds"]
    print(f"on {n} seeds ({SEEDS[0]} to {SEEDS[n - 1]}), the median and the range:")
    for k, label in (("trust", "trust, records wrong (truth)"), ("sample", f"sample of {N}, estimate"),
                     ("targeted", f"targeted {N}, weighted"), ("fix-writes", "fix-writes, records wrong (truth)"),
                     ("fixed_sample", f"fix-writes, sample of {N}, estimate"),
                     ("quiet_record", "giveup on the record"), ("quiet_truth", "giveup on the truth")):
        print(f"  {label:<38}median {pc(x[k]['median']):>6}   min {pc(x[k]['min']):>6}   max {pc(x[k]['max']):>6}")
    t = x["passes"]
    print(f"  verdict TRUST THE RECORD at {pc(BAR)}: sample of {N} on {t['sample']} seeds, fix-writes sample of {N} on "
          f"{t['fix-writes']}, fix-writes sample of {2 * N} on {t['fix-writes, 200']}")
    print(f"  the typical seed for trust, the closest to its median: {x['typical']}")


CSVS = {"trust": ("records.csv", ("item", "task", "kind", "recorded", "verified", "outcome", "actions", "told", "hit_limit")),
        "truth": ("truth.csv", ("task", "kind", "outcome", "actions", "told", "hit_limit")),
        "sample": ("sample.csv", ("item", "task", "kind", "recorded", "verified")),
        "fix-writes": ("sample_fixed.csv", ("item", "task", "kind", "recorded", "verified"))}


def write_csvs(rows: dict) -> None:
    def write(name, columns, data):
        with open(HERE / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(columns)
            w.writerows([[r[c] for c in columns] for r in data])
    for key, (name, columns) in CSVS.items():
        write(name, columns, rows[key])
    for k, sample in rows["targeted"].items():
        write(f"targeted_{k.split()[0]}.csv", CSVS["sample"][1], sample)


def main() -> int:
    if "--seeds" in sys.argv:
        i = sys.argv.index("--seeds") + 1
        try:
            n = int(sys.argv[i])
        except (IndexError, ValueError):
            n = 0
        if not 1 <= n <= len(SEEDS):
            print(f"usage: python audit.py --seeds N   (N from 1 to {len(SEEDS)})", file=sys.stderr)
            return 2
        out, _ = results(deep=False)
        print(first_line(out))
        show_seeds(seeds(n))
        return 0
    out, rows = results()
    if "--show" in sys.argv:
        i = sys.argv.index("--show") + 1
        move = sys.argv[i] if i < len(sys.argv) else ""
        if move not in SHOW:
            print("usage: python audit.py --show trust | sample | targeted | fix-writes", file=sys.stderr)
            return 2
        print(first_line(out))
        SHOW[move](out)
        return 0
    write_csvs(rows)
    print(first_line(out))
    print()
    table(out)
    for s in SETUPS:
        print()
        SHOW[s](out)
    pub = HERE / "published.json"
    if "--publish" in sys.argv or "--check" in sys.argv:
        out["seeds_100"] = seeds(100)    # the range the article quotes, and the typical seed, held to the code
    if "--publish" in sys.argv:
        pub.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    if "--check" in sys.argv:     # CI floor: the published numbers must still come out of the code
        same = json.loads(pub.read_text(encoding="utf-8")) == json.loads(json.dumps(out))
        return 0 if same and out["seeds_100"]["typical"] == SEED else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
