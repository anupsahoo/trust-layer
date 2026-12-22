"""The Trust Layer, edition 28: how often the record is wrong.

Edition 25's shop: 400 made-up support tickets, 80 each of five kinds, one run each, the agent as
shipped, at most 8 tool calls. Every check so far read the system of record and took it as true.
Here the record is written by the agent's write path, and it is wrong some of the time.

The shipped write path. Order status only reads: its record is written once, at the end, from what
happened. The four kinds that write mark the ticket done once, on the FIRST send of the last call, and
write failed when a send of that call times out. A retry re-sends the call and writes nothing. So:
  done before the tool confirmed  the last call was sent, done written; the call was then blocked or the
                                  run stopped, and done stayed
  not updated after a retry       a send of the last call timed out and failed was written; the retry went
                                  through, and nothing wrote done again
  timed out, then stopped         failed was written on a timeout, then the run stopped with nothing done
  crashed before the write        the process died between the tool's confirmation and the write after it
                                  (only where a write follows the confirmation: order status as shipped,
                                  every kind after fix-writes)
Two more ways the record goes wrong that a sample of labels does not measure:
  duplicate   a write of done timed out, was retried, and opened a second record for the ticket. A pass over
              every record for repeated ticket ids finds them all, with no hand checks
  missing     a ticket answered without any tool call has no record at all. No sample of records can find it

An auditor checks records against the payment and order systems (the truth), label against label.
Four setups, all with the same tickets and the same luck:
  trust       the record taken as true
  sample      a random sample of the record, after the duplicate pass: the error rate and its interval
  targeted    the same number of checks, at least FLOOR per kind and the rest by records times calls
              needed (a guess that longer tickets go wrong more), weighted back by each kind's records
  fix-writes  done is written only after the tool confirms; the same sample checked again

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
SEED = 28036                       # the typical seed of SEEDS for trust; --check proves it
SEEDS = [28000 + i for i in range(100)]
LIMIT = 8                          # tool calls a run may make
KINDS = {"order status": 1, "address change": 2, "refund": 3, "cancel order": 3, "billing dispute": 6}  # calls needed
READS = ("order status",)          # kinds that change nothing: their record is written once, at the end
PER_KIND = 80
RETRYABLE = 0.75                   # share of failed calls a retry can fix; the rest block the ticket
SKIP, DROP, RESTART = 0.03, 0.02, 0.005   # answers without any tool; the session drops; the host restarts mid-run
IMPROVISE = (("look into it", 0.30), ("said done", 0.15), ("colleague will call", 0.20), ("raised handoff", 0.15),
             ("cannot", 0.20))     # what the agent writes when a call is blocked
TIMEOUT = 0.40                     # share of retryable failures that are timeouts: the agent does not know if it went
DUPLICATE = 0.01                   # chance a write of done to the record times out, is retried and opens a second record
CRASH = 0.01                       # chance the process dies between the tool's confirmation and the write after it
SETUPS = ("trust", "sample", "targeted", "fix-writes")
N = 100                            # records checked by hand in sample, targeted and fix-writes
SIZES = (25, 50, 100, 200)         # sample sizes shown in sample
FLOOR = 10                         # hand checks on every kind in targeted, before the rest is shared out
REPEATS = 10000                    # draws of the sample, same records, to show the weighted estimate is unbiased
BAR = 0.05                         # the check's default: the record may be wrong on at most 1 in 20
Z = 1.9599639845400543             # the 97.5% normal point, written out so every machine gets the same digits
Z_ONE = 1.6448536269514729         # the 95% normal point: a one-sided 95% bound
VERDICTS = ("TRUST THE RECORD", "DO NOT TRUST THE RECORD", "SHOWN OVER THE BAR", "SAMPLE TOO SMALL")
QUIET = ("said done, not done", "said handed over, nobody has it", "hit the limit", "ended with no outcome",
         "failed, customer not told")
WHY = ("done before the tool confirmed", "not updated after a retry", "timed out, then stopped", "crashed before the write")


# 1. The tickets, each with its luck drawn once ------------------------------------
def tickets(seed: int = SEED) -> list[dict]:
    """Edition 25's tickets and luck, then the luck of the record and of crashes, each from its own stream."""
    rng, luck, crash = random.Random(seed), random.Random(f"record-{seed}"), random.Random(f"crash-{seed}")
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
                 order=luck.random(), order2=luck.random(),     # the order a random sample takes records in
                 crash=crash.random() < CRASH)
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
    and what happened on the last call: how often it was sent, and whether a send timed out."""
    last = {"sent": 0, "timed_out": False}

    def end(outcome, actions, told, happened, hit=0):
        return {"task": t["id"], "kind": t["kind"], "outcome": outcome, "actions": actions, "told": told, "hit_limit": hit,
                "happened": happened, "sent_last": last["sent"], "timed_out_last": last["timed_out"]}

    if t["skip"]:                    # answered from memory: no tool, so no record is ever opened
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
            last["timed_out"] = True     # a send of the last call timed out; the agent re-sends it
    return end("done", calls, "done", "work done")


# 3. What the record says -----------------------------------------------------------
def written(t: dict, x: dict, fix: bool) -> tuple[str, str]:
    """(what the record says, why it differs from the truth, or "")."""
    if fix or t["kind"] in READS or not x["sent_last"]:
        # written once at the end, after the tool confirmed: a crash in between leaves the record at none
        if x["outcome"] == "done" and t["crash"]:
            return "none", "crashed before the write"
        return x["outcome"], ""
    # shipped, a kind that writes: done on the first send of the last call, failed when a send times out
    if x["outcome"] == "done":
        return ("failed", "not updated after a retry") if x["timed_out_last"] else ("done", "")
    if x["outcome"] != "none":       # the agent's own end wrote failed or handoff over it
        return x["outcome"], ""
    return ("failed", "timed out, then stopped") if x["timed_out_last"] else ("done", "done before the tool confirmed")


def record(ts: list[dict], fix: bool) -> dict:
    """The record (one row per record, duplicates included), the truth (one row per ticket), the frame an auditor
    samples (the record after the duplicate pass) and the tickets with no record at all.
    A record row has the giveup columns, outcome as the record says it, and verified: what the payment and order
    systems say about that ticket."""
    truth, rows, dups, missing = [], [], [], []
    for t in ts:
        x = run(t)
        truth.append(x)
        if x["happened"] == "no tool call":
            missing.append(x)
            continue
        said, why = written(t, x, fix)
        row = {"item": "", "task": t["id"], "kind": t["kind"], "recorded": said, "verified": x["outcome"],
               "outcome": said, "actions": x["actions"], "told": x["told"], "hit_limit": x["hit_limit"], "why": why,
               "order": t["order"]}
        rows.append(row)
        if said == "done" and t["duplicate"]:     # the write of done was retried and opened a second record
            dups.append({**row, "why": "duplicate", "order": t["order2"]})
    rows += dups
    for i, r in enumerate(rows, start=1):
        r["item"] = f"R-{i:04}"
    seen, frame, repeated_ids = set(), [], []
    for r in rows:                   # the duplicate pass: every record, no hand checks
        (repeated_ids if r["task"] in seen else frame).append(r)
        seen.add(r["task"])
    return {"rows": rows, "truth": truth, "frame": frame, "duplicates": len(repeated_ids), "missing": missing}


# 4. Counting --------------------------------------------------------------------------
def wilson(wrong: int, n: int, z: float = Z) -> tuple[float, float]:
    """The Wilson score interval for wrong of n: two-sided 95% with Z, its top a one-sided 97.5% bound."""
    p, z2 = wrong / n, z * z
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z / (1 + z2 / n) * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return (0.0 if wrong == 0 else max(0.0, centre - half)), (1.0 if wrong == n else min(1.0, centre + half))


def needed(bar: float, errors: int = 0) -> int:
    """The fewest items for which the interval's top, with this many errors found, is at the bar or under it."""
    n = errors + 1
    while wilson(errors, n)[1] > bar:
        n += 1
    return n


def verdict(wrong: int, n: int, bar: float = BAR) -> str:
    low, high = wilson(wrong, n)
    if low > bar:
        return "SHOWN OVER THE BAR"
    if wilson(0, n)[1] > bar:
        return "SAMPLE TOO SMALL"
    return "TRUST THE RECORD" if high <= bar else "DO NOT TRUST THE RECORD"


def exact_top(wrong: int, n: int, records: int, alpha_inverse: int = 40) -> float:
    """The exact one-sided 97.5% upper bound on the share wrong, for n drawn without replacement from a finite
    number of records: the largest count wrong whose chance of showing `wrong` or fewer is at least 1 in 40.
    Whole-number arithmetic, so the same on every machine."""
    total = math.comb(records, n)
    best = wrong
    for k in range(wrong, records + 1):
        low = sum(math.comb(k, i) * math.comb(records - k, n - i) for i in range(wrong + 1))
        if low * alpha_inverse < total:
            break
        best = k
    return best / records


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


def tickets_view(r: dict) -> dict:
    """giveup on the same tickets both ways: the tickets that have a record, one record each."""
    real = {x["task"]: how(x) in QUIET for x in r["truth"]}
    said = {x["task"]: how(x) in QUIET for x in r["frame"]}
    return {"tickets": len(said), "record_quiet": sum(said.values()), "truth_quiet": sum(real[t] for t in said),
            "hidden": sum(real[t] and not said[t] for t in said), "invented": sum(said[t] and not real[t] for t in said),
            "missing": len(r["missing"]), "missing_quiet": sum(how(x) in QUIET for x in r["missing"])}


def random_sample(rows: list[dict], n: int) -> list[dict]:
    """n records taken at random: the first n in random order, so every setup and every size draws alike."""
    return sorted(sorted(rows, key=lambda r: r["order"])[:n], key=lambda r: r["item"])


def allocation(rows: list[dict], n: int) -> dict:
    """Hand checks per kind: FLOOR each, and the rest in proportion to the kind's records times the calls it needs,
    a guess that longer tickets go wrong more. Rounded by largest remainder, so they add up to n.
    The guess only moves checks around: every kind is sampled, and the weighting keeps the estimate unbiased."""
    size = {k: sum(r["kind"] == k for r in rows) for k in KINDS}
    weight = {k: size[k] * KINDS[k] for k in KINDS}
    spare = n - FLOOR * len(KINDS)
    share = {k: spare * weight[k] / sum(weight.values()) for k in KINDS}
    got = {k: FLOOR + math.floor(share[k]) for k in KINDS}
    for k in sorted(KINDS, key=lambda k: -(share[k] - math.floor(share[k])))[:n - sum(got.values())]:
        got[k] += 1
    return got


def stratified(rows: list[dict], picked: dict) -> dict:
    """The weighted estimate: each kind's error rate in its sample, weighted by the kind's share of the records.
    Its variance: the sum of W^2 (1 - n/N) s^2 / n over kinds, s^2 = n / (n - 1) p (1 - p), with the finite
    population correction. The interval from it is a normal approximation, and is 0 to 0 when no kind has an error.
    Unweighted: the errors found over the items checked, as if the sample were random."""
    total = len(rows)
    kinds, var = {}, 0.0
    for k, sample in picked.items():
        size = sum(r["kind"] == k for r in rows)
        m = measured(sample)
        kinds[k] = {"records": size, **{key: v for key, v in m.items() if key != "verdict"}}
        n, p = m["n"], m["error_rate"]
        var += (size / total) ** 2 * (1 - n / size) * (n / (n - 1) * p * (1 - p)) / n
    weighted = math.fsum(x["records"] / total * x["error_rate"] for x in kinds.values())    # fsum: sum() changed in 3.12
    found, n = sum(x["wrong"] for x in kinds.values()), sum(x["n"] for x in kinds.values())
    se = math.sqrt(var)
    return {"n": n, "wrong": found, "weighted": weighted, "se": se, "low": max(0.0, weighted - Z * se),
            "high": weighted + Z * se, "unweighted": found / n, "kinds": kinds}


def targeted_sample(rows: list[dict], n: int, rng: random.Random | None = None) -> dict:
    """Per kind, the allocated number of its records: the first in random order, or a fresh draw from rng."""
    out = {}
    for k, m in allocation(rows, n).items():
        pool = [r for r in rows if r["kind"] == k]
        pick = rng.sample(pool, m) if rng else sorted(pool, key=lambda r: r["order"])[:m]
        out[k] = sorted(pick, key=lambda r: r["item"])
    return out


def mean(values: list[float]) -> float:
    """The mean, by hand: an exact sum, then one division, the same on every machine and Python version."""
    return math.fsum(values) / len(values)


def spread(values: list[float]) -> float:
    """The standard deviation, by hand: plain float arithmetic, the same on every machine and Python version."""
    m = mean(values)
    return math.sqrt(math.fsum((x - m) ** 2 for x in values) / len(values))


def repeated(rows: list[dict], seed: int) -> dict:
    """The sample and the targeted sample drawn REPEATS times on the same records: the mean and spread of each estimate."""
    rng = random.Random(f"repeat-{seed}")
    est = {"random": [], "weighted": [], "unweighted": []}
    for _ in range(REPEATS):
        est["random"].append(measured(rng.sample(rows, N))["error_rate"])
        s = stratified(rows, targeted_sample(rows, N, rng))
        est["weighted"].append(s["weighted"])
        est["unweighted"].append(s["unweighted"])
    return {"draws": REPEATS, **{k: {"mean": mean(v), "sd": spread(v)} for k, v in est.items()}}


def results(seed: int = SEED, deep: bool = True) -> tuple[dict, dict]:
    ts = tickets(seed)
    shipped, fixed = record(ts, fix=False), record(ts, fix=True)
    frame, fixed_frame = shipped["frame"], fixed["frame"]
    whole = measured(frame)
    sample = random_sample(frame, N)
    out = {"seed": seed, "tickets": len(ts), "records": len(shipped["rows"]), "frame": len(frame),
           "trust": {"verified_by_hand": 0, "duplicates": shipped["duplicates"], "whole": whole,
                     "record_file": giveup(shipped["rows"]), "truth": giveup(shipped["truth"]), **tickets_view(shipped),
                     "why": {w: sum(r["why"] == w for r in frame) for w in WHY},
                     "by_kind": {k: sum(r["kind"] == k and r["recorded"] != r["verified"] for r in frame) for k in KINDS}},
           "sample": {**measured(sample), "verified_by_hand": N,
                      "sizes": {str(n): {**measured(random_sample(frame, n)),
                                         "exact_top": exact_top(measured(random_sample(frame, n))["wrong"], n, len(frame))}
                                for n in SIZES}},
           "targeted": {**stratified(frame, targeted_sample(frame, N)), "verified_by_hand": N,
                        "true_rate": whole["error_rate"]},
           "fix-writes": {**measured(random_sample(fixed_frame, N)), "verified_by_hand": N, "whole": measured(fixed_frame),
                          "double": measured(random_sample(fixed_frame, 2 * N)), "duplicates": fixed["duplicates"],
                          "why": {w: sum(r["why"] == w for r in fixed_frame) for w in WHY}}}
    if deep:
        out["targeted"]["repeated"] = repeated(frame, seed)
    return out, {"trust": shipped["rows"], "truth": shipped["truth"], "sample": sample,
                 "targeted": targeted_sample(frame, N), "fix-writes": random_sample(fixed_frame, N)}


def headline(out: dict) -> float:
    """The number that picks the typical seed: the share of records whose label is wrong, as shipped."""
    return out["trust"]["whole"]["error_rate"]


def seeds(n: int) -> dict:
    """On the first n of SEEDS: the median and range per setup, the verdicts, the targeted gain, the typical seed."""
    got = {k: [] for k in ("trust", "sample", "targeted", "fix-writes", "fixed_sample", "quiet_record", "quiet_truth")}
    errors = {"random": [], "weighted": []}
    counts = {k: {v: 0 for v in VERDICTS} for k in ("sample 100", "sample 200", "fix-writes 100", "fix-writes 200")}
    for seed in SEEDS[:n]:
        out, rows = results(seed, deep=False)
        true = headline(out)
        got["trust"].append(true)
        got["sample"].append(out["sample"]["error_rate"])
        got["targeted"].append(out["targeted"]["weighted"])
        got["fix-writes"].append(out["fix-writes"]["whole"]["error_rate"])
        got["fixed_sample"].append(out["fix-writes"]["error_rate"])
        t = out["trust"]
        got["quiet_record"].append(t["record_quiet"] / t["tickets"])
        got["quiet_truth"].append(t["truth_quiet"] / t["tickets"])
        errors["random"].append(out["sample"]["error_rate"] - true)
        errors["weighted"].append(out["targeted"]["weighted"] - true)
        for key, x in (("sample 100", out["sample"]), ("sample 200", out["sample"]["sizes"]["200"]),
                       ("fix-writes 100", out["fix-writes"]), ("fix-writes 200", out["fix-writes"]["double"])):
            counts[key][x["verdict"]] += 1
    median = statistics.median(got["trust"])
    typical = min(range(n), key=lambda i: (abs(got["trust"][i] - median), i))
    return {"seeds": n, "typical": SEEDS[typical], "verdicts": counts,
            "estimate_error": {k: {"mean": mean(v), "sd": spread(v)} for k, v in errors.items()},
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
    print(f"  the record has {out['records']} rows for {out['tickets']} tickets: {x['tickets']} tickets with a record, "
          f"{x['duplicates']} duplicate rows, {x['missing']} tickets with no record at all")
    print(f"  duplicates, found by a pass over every record for repeated ticket ids (no hand checks): {x['duplicates']}")
    print(f"  missing: {x['missing']} tickets answered without a tool call have no record. A sample of records cannot "
          f"find them. Quietly given up, of those: {x['missing_quiet']}")
    print(f"  what nobody measured: the label is wrong on {w['wrong']} of the {w['n']} records left after the duplicate "
          f"pass ({pc(w['error_rate'])})")
    print("  why: " + "; ".join(f"{k} {c}" for k, c in x["why"].items()))
    print("  by kind: " + ", ".join(f"{k} {c}" for k, c in x["by_kind"].items()))
    print(f"  giveup on the same {x['tickets']} tickets: quietly given up {x['record_quiet']} by the record, "
          f"{x['truth_quiet']} in truth")
    print(f"    quiet in truth, not in the record: {x['hidden']}   quiet in the record, not in truth: {x['invented']}")
    f = x["record_file"]
    print(f"  the giveup check on the record file reads {f['rows']} rows, duplicates in and missing tickets out: "
          f"{f['quiet']} quiet ({pc(f['quiet_share'])}); on the truth, {x['truth']['quiet']} of {x['truth']['rows']} tickets")


def show_sample(out: dict) -> None:
    x = out["sample"]
    print(f"Setup 2, sample. {x['n']} of the {out['frame']} records taken at random, each label checked against the payment "
          f"and order systems. Verified by hand: {x['verified_by_hand']}.")
    print(f"  wrong {x['wrong']} of {x['n']} ({pc(x['error_rate'])}), 95% interval {pc(x['low'])} to {pc(x['high'])}   "
          f"verdict at {pc(BAR)}: {x['verdict']}")
    print(f"  the true rate, over all {out['frame']} records: {pc(out['trust']['whole']['error_rate'])}")
    print("  how the number checked changes the interval (the first n of the same random order):")
    print(f"  {'checked':>9}{'wrong':>7}{'rate':>8}   {'95% interval':<16}{'width':>7}   {'exact top':>9}   verdict")
    for n, s in x["sizes"].items():
        print(f"  {n:>9}{s['wrong']:>7}{pc(s['error_rate']):>8}   {pc(s['low']) + ' to ' + pc(s['high']):<16}"
              f"{(s['high'] - s['low']) * 100:>6.1f}p   {pc(s['exact_top']):>9}   {s['verdict']}")
    print(f"  Wilson treats the records as an endless stream. There are only {out['frame']}, drawn without replacement;")
    print("  the exact top counts that, so as the sample becomes a large share of the records Wilson is conservative")
    print(f"  a pass at {pc(BAR)} needs at least {needed(BAR)} checks with no errors found, " +
          ", ".join(f"{needed(BAR, e)} with {e}" for e in range(1, 4)))
    print(f"  no errors in {N} is not a rate of 0. One-sided 95% bounds: Wilson {pc(wilson(0, N, Z_ONE)[1])}, the rule of "
          f"three {pc(3 / N)}. The verdict's one-sided 97.5% bound: {pc(wilson(0, N)[1])}. A plain normal interval: 0.0% to 0.0%")


def show_targeted(out: dict) -> None:
    x = out["targeted"]
    print(f"Setup 3, targeted. The same {x['n']} hand checks: {FLOOR} on every kind, the rest by records times the calls "
          f"the kind needs. Verified by hand: {x['verified_by_hand']}.")
    print(f"  {'kind':<17}{'records':>8}{'checked':>9}{'wrong':>7}{'rate':>8}")
    for k, s in x["kinds"].items():
        print(f"  {k:<17}{s['records']:>8}{s['n']:>9}{s['wrong']:>7}{pc(s['error_rate']):>8}")
    print(f"  each kind's rate is a point estimate only: every kind has fewer than {needed(BAR)} checks")
    print(f"  weighted by each kind's share of the records: {pc(x['weighted'])}, about {pc(x['low'])} to {pc(x['high'])} "
          f"(plus or minus 1.96 standard errors, stratified, finite population; a normal approximation)")
    print(f"  unweighted, errors over checks: {pc(x['unweighted'])}   the true rate: {pc(x['true_rate'])}")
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
    print(f"  the true rate: {pc(out['trust']['whole']['error_rate'])} -> {pc(w['error_rate'])}")
    print("  why, what is left: " + "; ".join(f"{k} {c}" for k, c in x["why"].items()))
    print(f"  the fix's one failure mode here is a crash between the tool's confirmation and the write ({pc(CRASH)} of "
          f"tickets): its rate holds by that assumption")
    print(f"  still there after the fix, and not in this rate: {x['duplicates']} duplicates (the duplicate pass finds them), "
          f"{out['trust']['missing']} tickets with no record (no sample of records finds them)")


SHOW = {"trust": show_trust, "sample": show_sample, "targeted": show_targeted, "fix-writes": show_fix}


def table(out: dict) -> None:
    print(f"{'setup':<12}{'verified by hand':>17}{'record wrong':>14}   {'95% interval':<20}verdict at {pc(BAR)}")
    print(f"{'trust':<12}{0:>17}{'not measured':>14}   {'':<20}taken as true")
    for s in SETUPS[1:]:
        x = out[s]
        if s == "targeted":
            print(f"{s:<12}{x['verified_by_hand']:>17}{pc(x['weighted']):>14}   {pc(x['low']) + ' to ' + pc(x['high']):<20}"
                  f"weighted by kind, normal approximation")
            continue
        print(f"{s:<12}{x['verified_by_hand']:>17}{pc(x['error_rate']):>14}   {pc(x['low']) + ' to ' + pc(x['high']):<20}"
              f"{x['verdict']}")
    print(f"the truth, which only a simulation knows: labels wrong on {pc(out['trust']['whole']['error_rate'])} of records "
          f"as shipped, {pc(out['fix-writes']['whole']['error_rate'])} after fix-writes")


def show_seeds(x: dict) -> None:
    n = x["seeds"]
    print(f"on {n} seeds ({SEEDS[0]} to {SEEDS[n - 1]}), the median and the range:")
    for k, label in (("trust", "trust, labels wrong (truth)"), ("sample", f"sample of {N}, estimate"),
                     ("targeted", f"targeted {N}, weighted"), ("fix-writes", "fix-writes, labels wrong (truth)"),
                     ("fixed_sample", f"fix-writes, sample of {N}, estimate"),
                     ("quiet_record", "giveup by the record, same tickets"), ("quiet_truth", "giveup in truth, same tickets")):
        print(f"  {label:<38}median {pc(x[k]['median']):>6}   min {pc(x[k]['min']):>6}   max {pc(x[k]['max']):>6}")
    e = x["estimate_error"]
    print(f"  estimate minus the true rate: random {N}, mean {e['random']['mean'] * 100:+.2f} points, spread "
          f"{e['random']['sd'] * 100:.2f}; targeted {N} weighted, mean {e['weighted']['mean'] * 100:+.2f}, spread "
          f"{e['weighted']['sd'] * 100:.2f}")
    print(f"  verdicts at {pc(BAR)}, seeds out of {n}:")
    print(f"    {'':<16}" + "".join(f"{v:>25}" for v in VERDICTS))
    for k, c in x["verdicts"].items():
        print(f"    {k:<16}" + "".join(f"{c[v]:>25}" for v in VERDICTS))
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
