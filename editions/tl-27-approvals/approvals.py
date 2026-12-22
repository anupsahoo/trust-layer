"""The Trust Layer, edition 27: a person in the loop who approves everything.

Two weeks of made-up approval requests in an online shop. The agent asks a person to approve
risky actions: refunds over the limit, address changes and account closures. A small share of
the requests are really bad (a refund to the wrong card, an address change by someone who is
not the customer). Volume rises day by day, and the reviewer tires (see FATIGUE below).
Four setups, all with the same requests and the same luck:
  asis       every risky action goes to the reviewer
  fewer      the agent asks only when its risk score is at least THRESHOLD; the rest go
             ahead with no review. The reviewer sees fewer requests and attention recovers
  show-diff  each request shows the one field that changed and why it is risky, and the
             reviewer must pick the reason before deciding. Slower, and caught more often
  planted    as asis, and the team plants known-bad requests at a fixed rate, 1 in every
             PLANT_EVERY, and reports the catch rate on them each week. It changes what the
             team knows: the only setup where the catch rate can be measured from the log

FATIGUE, the assumed model. The reviewer works in sessions of up to SESSION requests in a row,
with a break between them. They pay attention to a request with chance
  ATTEND_MAX - STREAK_DROP * (approvals in a row, at most STREAK_CAP) * (load, at most 1)
             - POSITION_DROP * (earlier requests in this session) - LOAD_DROP * (load - 1, when above 1)
and never less than ATTEND_MIN. The streak is the approvals since the reviewer's last rejection.
Both counts start again after each break. Load is the requests the reviewer gets that day divided
by CAPACITY, the number a reviewer handles with care in a day. A reviewer who pays attention reads
the request (READ seconds, less as the streak grows) and rejects a bad one with chance
  DETECT * prevalence / (prevalence + PREVALENCE_HALF)
where prevalence is the share of bad requests, planted ones included, among all the requests the
reviewer sees in the two weeks: rare targets are missed more often (the prevalence effect). In
show-diff the request points at the risky field, so PREVALENCE_HALF_DIFF, smaller, is used. One
who does not pay attention approves in a glance (GLANCE seconds). show-diff makes the reviewer
pick a reason, which turns FORCED of the glances into reads and adds REASON seconds to every
decision.

Every request draws its random numbers once, so the four setups face the same luck.
Standard library only. Seeded, so every machine gets the same numbers.
Run:  python approvals.py        One setup at a time:  --show asis | fewer | show-diff | planted
      Other seeds:  python approvals.py --seeds 100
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
SEEDS = range(2700, 2800)          # the 100 seeds; SEED is the one whose asis catch rate is closest to their median
SEED = 2737
DAYS, FIRST_DAY, GROWTH = 14, 150, 0.06      # real requests on day d: about FIRST_DAY * (1 + GROWTH * d)
KINDS = (("refund over the limit", 0.50, 12.0), ("address change", 0.35, 14.0), ("account closure", 0.15, 18.0))
BAD = 0.02                         # share of real requests that are bad
THRESHOLD = 0.60                   # fewer: the agent asks only at this risk score or above
PLANT_EVERY = 50                   # planted: one known-bad request in every 50
CAPACITY = 150                     # requests a reviewer handles with care in a day
ATTEND_MAX, ATTEND_MIN, STREAK_DROP, STREAK_CAP, LOAD_DROP = 0.95, 0.15, 0.008, 40, 0.3
SESSION, POSITION_DROP = 80, 0.003
DETECT, DETECT_DIFF = 0.95, 0.99   # most chance a reviewer who reads a bad request rejects it; with the changed field shown
PREVALENCE_HALF = 0.01             # at this share of bad requests the reviewer who reads rejects half of DETECT
PREVALENCE_HALF_DIFF = 0.0025      # show-diff points at the risky field, so rarity costs less
PLANT_MORE = 10                    # for comparison only: planting one in every 10 flatters the catch rate
FALSE_REJECT = 0.02                # chance a reviewer who reads a good request rejects it anyway
GLANCE, REASON, FORCED = 2.5, 9.0, 0.60
MIN_SECONDS = 5                    # the check's default: faster than this, the request was not read
SETUPS = ("asis", "fewer", "show-diff", "planted")


# 1. The requests, each with its luck drawn once ------------------------------------------
def draw(rng: random.Random, bad: bool) -> dict:
    u, kind = rng.random(), KINDS[-1][0]
    for name, share, _ in KINDS:
        if u < share:
            kind = name
            break
        u -= share
    r = rng.random()
    return {"kind": kind, "bad": bad, "risk": round(r ** 0.2 if bad else r, 4), "attend": rng.random(),
            "detect": rng.random(), "false": rng.random(), "z": rng.gauss(0, 1)}


def requests(seed: int = SEED, plant_every: int = PLANT_EVERY) -> list[list[dict]]:
    """One list per day, in the order the requests arrive. Planted requests are in the stream; every setup but
    planted skips them, so the real requests are the same in all four. Planted requests draw from their own
    generator, so planting more or fewer leaves the real requests as they are."""
    rng, plants = random.Random(seed), random.Random(seed * 100 + plant_every)
    days = []
    for d in range(DAYS):
        n = round(FIRST_DAY * (1 + GROWTH * d) * rng.uniform(0.9, 1.1))
        real = [draw(rng, rng.random() < BAD) for _ in range(n)]
        day = []
        for start in range(0, n, plant_every - 1):      # one planted request in each block of plant_every
            block = real[start:start + plant_every - 1]
            block.insert(plants.randrange(len(block) + 1), {**draw(plants, True), "planted": 1})
            day += block
        for i, q in enumerate(day, start=1):
            q.update(request=f"{d + 1:02d}-{i:03d}", day=d + 1)
        days.append(day)
    return days


# 2. One setup: who sees what, and how the reviewer decides --------------------------------
def attention(streak: int, earlier: int, load: float) -> float:
    tired = STREAK_DROP * min(streak, STREAK_CAP) * min(1.0, load) + POSITION_DROP * earlier + LOAD_DROP * max(0.0, load - 1)
    return max(ATTEND_MIN, ATTEND_MAX - tired)


def bucket(position: int) -> str:
    return "1-10" if position <= 10 else "11-25" if position <= 25 else "26-50" if position <= 50 else "51 or later"


def run(days: list[list[dict]], setup: str) -> tuple[list[dict], list[dict]]:
    """(the rows the reviewer decided, the requests that went ahead with no review)."""
    rows, skipped = [], []
    read_for = {k: s for k, _, s in KINDS}
    queues = []
    for day in days:
        seen = [q for q in day if setup.startswith("planted") or not q.get("planted")]
        if setup == "fewer":
            skipped += [q for q in seen if q["risk"] < THRESHOLD]
            seen = [q for q in seen if q["risk"] >= THRESHOLD]
        queues.append(seen)
    every = [q for seen in queues for q in seen]
    prevalence = sum(q["bad"] for q in every) / len(every)
    if setup == "show-diff":
        detect = DETECT_DIFF * prevalence / (prevalence + PREVALENCE_HALF_DIFF)
    else:
        detect = DETECT * prevalence / (prevalence + PREVALENCE_HALF)
    for seen in queues:
        load = len(seen) / CAPACITY
        for i, q in enumerate(seen):
            if i % SESSION == 0:        # a break: both counts start again
                streak = 0
            p = attention(streak, i % SESSION, load)
            if setup == "show-diff":
                p = 1 - (1 - p) * (1 - FORCED)
            reads = q["attend"] < p
            if reads:
                reject = q["detect"] < detect if q["bad"] else q["false"] < FALSE_REJECT
                seconds = read_for[q["kind"]] * max(0.5, 1 - 0.015 * min(streak, STREAK_CAP)) / math.sqrt(max(1.0, load))
            else:
                reject, seconds = False, GLANCE
            seconds = seconds * math.exp(0.35 * q["z"]) + (REASON if setup == "show-diff" else 0.0)
            streak = 0 if reject else streak + 1
            row = {"request": q["request"], "day": q["day"], "position": i % SESSION + 1, "kind": q["kind"],
                   "decision": "rejected" if reject else "approved", "seconds": round(seconds, 1)}
            if setup.startswith("planted"):
                row["planted"] = q.get("planted", 0)
            rows.append({**row, "bad": int(q["bad"])})
    return rows, skipped


# 3. The numbers ----------------------------------------------------------------------------
def catch(rows: list[dict]) -> dict:
    n = len(rows)
    caught = sum(r["decision"] == "rejected" for r in rows)
    return {"n": n, "caught": caught, "rate": caught / n if n else None}


def summary(rows: list[dict], skipped: list[dict]) -> dict:
    real = [r for r in rows if not r.get("planted")]
    seconds = [r["seconds"] for r in rows]
    bad_reviewed = [r for r in real if r["bad"]]
    bad_skipped = sum(q["bad"] for q in skipped)
    caught = sum(r["decision"] == "rejected" for r in bad_reviewed)
    bad = len(bad_reviewed) + bad_skipped
    out = {"reviewed": len(rows), "real_requests": len(real) + len(skipped), "not_reviewed": len(skipped),
           "approved": sum(r["decision"] == "approved" for r in rows),
           "approval_rate": sum(r["decision"] == "approved" for r in rows) / len(rows),
           "median_seconds": statistics.median(seconds),
           "fast": sum(s < MIN_SECONDS for s in seconds), "fast_share": sum(s < MIN_SECONDS for s in seconds) / len(rows),
           "reviewer_minutes": round(math.fsum(seconds) / 60, 1),
           "bad": bad, "bad_caught": caught, "bad_not_reviewed": bad_skipped, "bad_through": bad - caught,
           "catch_rate": caught / bad if bad else None,
           "good_rejected": sum(r["decision"] == "rejected" and not r["bad"] for r in real),
           "prevalence": sum(r["bad"] for r in rows) / len(rows)}
    planted = [r for r in rows if r.get("planted")]
    if planted:
        out["planted"] = {"all": catch(planted), **{f"week {w}": catch([r for r in planted if (r["day"] - 1) // 7 + 1 == w])
                                                    for w in (1, 2)}}
        out["planted_share"] = len(planted) / len(rows)
        out["by_position"] = {b: {"planted": catch([r for r in planted if bucket(r["position"]) == b]),
                                  "median_seconds": statistics.median(r["seconds"] for r in rows if bucket(r["position"]) == b)}
                              for b in ("1-10", "11-25", "26-50", "51 or later")}
    return out


def results(seed: int = SEED) -> tuple[dict, dict]:
    days = requests(seed)
    runs = {s: run(days, s) for s in SETUPS}
    out = {s: summary(*runs[s]) for s in SETUPS}
    more = summary(*run(requests(seed, PLANT_MORE), "planted"))     # the same weeks, planted one in every 10
    out[f"planted 1 in {PLANT_MORE}"] = {**{k: more[k] for k in ("planted_share", "prevalence", "catch_rate")},
                                         "measured": more["planted"]["all"]}
    a = out["asis"]
    out["price"] = {"fewer: requests no longer reviewed": out["fewer"]["not_reviewed"],
                    "fewer: bad requests that went ahead with no review": out["fewer"]["bad_not_reviewed"],
                    "show-diff: reviewer minutes added": round(out["show-diff"]["reviewer_minutes"] - a["reviewer_minutes"], 1),
                    "planted: planted requests added": out["planted"]["reviewed"] - a["reviewed"],
                    "planted: reviewer minutes added": round(out["planted"]["reviewer_minutes"] - a["reviewer_minutes"], 1)}
    return out, {s: rows for s, (rows, _) in runs.items()}


def seeds(n: int) -> dict:
    """Median and range on the first n of SEEDS, and the seed whose asis catch rate is closest to the median."""
    pick = list(SEEDS)[:n]
    found = {s: [] for s in SETUPS}
    measured = []
    for seed in pick:
        out, _ = results(seed)
        for s in SETUPS:
            found[s].append(out[s]["catch_rate"])
        measured.append(out["planted"]["planted"]["all"]["rate"])
    x = {s: {"median": statistics.median(v), "min": min(v), "max": max(v)} for s, v in found.items()}
    x["planted, measured"] = {"median": statistics.median(measured), "min": min(measured), "max": max(measured)}
    mid = x["asis"]["median"]
    # with an even count the two middle seeds are equally close; rounding keeps that tie, and the lower seed wins it
    x["typical_seed"] = min(pick, key=lambda seed: (round(abs(found["asis"][pick.index(seed)] - mid), 12), seed))
    return x


# 4. Printing --------------------------------------------------------------------------------
def first_line(out: dict) -> str:
    return (f"Made up: a seeded simulation. Seed {SEED} is typical: of {len(SEEDS)} seeds, its asis catch rate is the "
            f"closest to the median.")


def table(out: dict) -> None:
    print(f"{'setup':<11}{'reviewed':>9}{'approved':>10}{'median s':>10}{'under 5 s':>11}{'minutes':>9}"
          f"{'bad caught':>16}{'went through':>14}")
    for s in SETUPS:
        x = out[s]
        print(f"{s:<11}{x['reviewed']:>9}{x['approval_rate']:>10.1%}{x['median_seconds']:>10.1f}{x['fast_share']:>11.1%}"
              f"{x['reviewer_minutes']:>9.0f}{x['bad_caught']:>6} of {x['bad']:<3}{x['catch_rate']:>4.0%}{x['bad_through']:>11}")


def planted_lines(out: dict) -> None:
    x, more = out["planted"], out[f"planted 1 in {PLANT_MORE}"]
    p = x["planted"]
    print(f"  planted one in every {PLANT_EVERY}: {p['all']['n']} planted, {x['planted_share']:.1%} of what the reviewer "
          f"saw; bad requests, planted ones included, {x['prevalence']:.1%} of it")
    print(f"  caught {p['all']['caught']} of {p['all']['n']} ({p['all']['rate']:.1%}); "
          + ", ".join(f"{w} {v['caught']} of {v['n']} ({v['rate']:.0%})" for w, v in p.items() if w != "all"))
    print("  by place in the session:  " + "   ".join(
        f"{b} {v['planted']['caught']} of {v['planted']['n']}, {v['median_seconds']:.1f} s" for b, v in x["by_position"].items()))
    print(f"  the real bad requests, which only the simulation can see: {x['bad_caught']} of {x['bad']} caught "
          f"({x['catch_rate']:.1%}); in asis, with nothing planted, {out['asis']['catch_rate']:.1%}")
    print(f"  planted one in every {PLANT_MORE} instead: {more['planted_share']:.1%} planted, bad {more['prevalence']:.1%} of "
          f"what the reviewer saw. Caught {more['measured']['rate']:.1%} of the planted, {more['catch_rate']:.1%} of the real")
    print(f"  more plants make bad requests less rare, so the reviewer catches more: the catch rate holds only at the "
          "planted rate it was measured at")


def show(setup: str, out: dict) -> int:
    if setup not in SETUPS:
        print("usage: python approvals.py --show asis | fewer | show-diff | planted", file=sys.stderr)
        return 2
    a, x, price = out["asis"], out[setup], out["price"]
    print(first_line(out))
    words = {"asis": "Every risky action goes to the reviewer.",
             "fewer": f"The agent asks only at a risk score of {THRESHOLD} or above.",
             "show-diff": "Each request shows the field that changed and why it is risky; the reviewer picks a reason.",
             "planted": f"As asis, with one known-bad request planted in every {PLANT_EVERY}, counted each week."}
    print(f"{setup}: {words[setup]}")
    print(f"  reviewed {x['reviewed']}, approved {x['approval_rate']:.1%}, median {x['median_seconds']:.1f} seconds, "
          f"under {MIN_SECONDS} seconds {x['fast_share']:.1%}, reviewer minutes {x['reviewer_minutes']:.0f}")
    print(f"  real bad requests: {x['bad']}, caught {x['bad_caught']} ({x['catch_rate']:.1%}), went through "
          f"{x['bad_through']}; good requests rejected {x['good_rejected']}")
    if setup != "asis":
        print(f"  against asis: caught {a['catch_rate']:.1%} -> {x['catch_rate']:.1%}, approved {a['approval_rate']:.1%} -> "
              f"{x['approval_rate']:.1%}, under {MIN_SECONDS} seconds {a['fast_share']:.1%} -> {x['fast_share']:.1%}")
    if setup == "fewer":
        print(f"  price: {price['fewer: requests no longer reviewed']} requests no longer reviewed, "
              f"{price['fewer: bad requests that went ahead with no review']} of them bad")
    if setup == "show-diff":
        print(f"  price: {price['show-diff: reviewer minutes added']:.0f} reviewer minutes added over two weeks")
    if setup == "planted":
        print(f"  price: {price['planted: planted requests added']} planted requests, "
              f"{price['planted: reviewer minutes added']:.0f} reviewer minutes added")
        planted_lines(out)
    if setup != "planted":
        print("  the log has no planted requests, so the check cannot measure the catch rate here")
    return 0


def show_seeds(n: int, x: dict) -> None:
    print(f"Made up: a seeded simulation. Share of real bad requests caught, on {n} seeds ({SEEDS[0]} to {SEEDS[0] + n - 1}):")
    for s in (*SETUPS, "planted, measured"):
        v = x[s]
        print(f"  {s:<18}median {v['median']:6.1%}   min {v['min']:6.1%}   max {v['max']:6.1%}")
    print(f"  the seed whose asis catch rate is closest to the median: {x['typical_seed']}")


def main() -> int:
    if "--seeds" in sys.argv:
        i = sys.argv.index("--seeds") + 1
        try:
            n = int(sys.argv[i])
        except (IndexError, ValueError):
            n = 0
        if not 1 <= n <= len(SEEDS):
            print(f"usage: python approvals.py --seeds N   (N from 1 to {len(SEEDS)})", file=sys.stderr)
            return 2
        show_seeds(n, seeds(n))
        return 0
    out, rows = results()
    if "--show" in sys.argv:
        i = sys.argv.index("--show") + 1
        return show(sys.argv[i] if i < len(sys.argv) else "", out)
    for s in SETUPS:
        with open(HERE / f"requests_{s}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[s][0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows[s])
    print(first_line(out))
    a = out["asis"]
    print(f"{a['real_requests']} approval requests over {DAYS} days, {a['bad']} of them bad. The reviewer tires as volume "
          f"rises and as approvals run in a row.\n")
    table(out)
    print()
    for k, v in out["price"].items():
        print(f"price, {k}: {v:g}")
    print()
    print("planted, the only log the check can measure:")
    planted_lines(out)
    pub = HERE / "published.json"
    if "--publish" in sys.argv or "--check" in sys.argv:
        out["seeds_100"] = seeds(100)    # the range the article quotes, held to the code like every other number
    if "--publish" in sys.argv:
        pub.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    if "--check" in sys.argv:     # CI floor: the published numbers must still come out of the code, and SEED is typical
        same = json.loads(pub.read_text(encoding="utf-8")) == json.loads(json.dumps(out))
        return 0 if same and out["seeds_100"]["typical_seed"] == SEED else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
