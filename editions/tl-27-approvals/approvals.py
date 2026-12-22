"""The Trust Layer, edition 27: a person in the loop who approves everything.

Two weeks of made-up approval requests in an online shop. The agent asks a person to approve
risky actions: refunds over the limit, address changes and account closures. A small share of
the requests are really bad (a refund to the wrong card, an address change by someone who is
not the customer). Volume rises day by day, and the reviewer tires (MODEL below).
Four setups, all with the same requests and the same luck:
  asis       every risky action goes to the reviewer
  fewer      the agent asks only when its risk score is at least the threshold; the rest go
             ahead with no review
  show-diff  each request points at the field that changed and why it is risky, and the
             reviewer must pick the reason before deciding. The pointer is sometimes wrong
  planted    as asis, and the team plants one known-bad request in every PLANT_EVERY requests,
             at a fixed rate across the two weeks, and counts the catch rate on them. The only
             setup whose log can measure the catch rate

THE MODEL. Every number in MODEL is an assumption, not a measurement. The reviewer works in
sessions of up to session_minutes of work, with a break between them. They pay attention to a
request with chance
  attend_max - streak_drop * (approvals in a row, at most streak_cap) * (load, at most 1)
             - minute_drop * (minutes worked in this session) - load_drop * (load - 1, when above 1)
and never less than attend_min. The streak and the minutes start again after each break. Load is
the requests the reviewer gets that day divided by capacity. A reviewer who pays attention reads
the request and rejects a good one with chance false_reject, and a bad one with chance
  detect * p / (p + prevalence_half)
where p is the share of bad requests, planted ones included, among everything the reviewer sees
in the two weeks (one number per setup, not a running count): rarer targets are missed more often.
In show-diff the pointer uses detect_diff and prevalence_half_diff instead, except when it points
at the wrong field (wrong_field of bad requests): then the plain chance times misled. A reviewer
who does not pay attention approves in a glance. show-diff turns forced of the glances into reads
and adds reason seconds to every decision; the extra minutes tire the reviewer like any others.

The asis catch rate, and much of what fewer, show-diff and planting change, come out of these
assumed curves. --show prints them again under other values of the assumptions (the sweeps).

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
SEED = 2725
DAYS, FIRST_DAY, GROWTH = 14, 150, 0.06      # real requests on day d: about FIRST_DAY * (1 + GROWTH * d)
KINDS = (("refund over the limit", 0.50, 12.0), ("address change", 0.35, 14.0), ("account closure", 0.15, 18.0))
PLANT_EVERY, PLANT_MORE = 50, 10   # planted: one in every 50 requests; for comparison only, one in every 10
MIN_SECONDS = 5                    # the check's default for its decided-in-under line
SETUPS = ("asis", "fewer", "show-diff", "planted")
MODEL = {
    "bad": 0.02,                   # share of real requests that are bad
    "risk_power": 0.2,             # a bad request's risk score is u ** risk_power, a good one's u: 92% of bad score 0.6+
    "threshold": 0.60,             # fewer: the agent asks only at this risk score or above
    "capacity": 150,               # requests a reviewer handles with care in a day
    "attend_max": 0.95, "attend_min": 0.15, "streak_drop": 0.008, "streak_cap": 40, "load_drop": 0.3,
    "minute_drop": 0.015, "session_minutes": 20,
    "detect": 0.95, "prevalence_half": 0.01,     # at p = prevalence_half a reader catches half of detect
    "false_reject": 0.02, "glance": 2.5,
    "forced": 0.60, "reason": 9.0,                # show-diff: glances turned into reads; seconds to pick a reason
    "detect_diff": 0.99, "prevalence_half_diff": 0.0025, "wrong_field": 0.15, "misled": 0.5,
}
HALVES = (0.0, 0.0025, 0.01, 0.02)     # the prevalence sweep; show-diff's half is a quarter of the plain one
DIFF_INPUTS = {                         # the show-diff sweep: which of its three inputs are on
    "none: only slower": {"forced": 0.0, "detect_diff": MODEL["detect"],
                          "prevalence_half_diff": MODEL["prevalence_half"], "wrong_field": 0.0},
    "forced reason only": {"detect_diff": MODEL["detect"], "prevalence_half_diff": MODEL["prevalence_half"],
                           "wrong_field": 0.0},
    "pointer only": {"forced": 0.0},
    "all, as in the setup": {},
}
BUCKETS = ("1-10", "11-25", "26-50", "51 or later")


# 1. The requests, each with its luck drawn once ------------------------------------------
def draw(rng: random.Random, bad: bool) -> dict:
    u, kind = rng.random(), KINDS[-1][0]
    for name, share, _ in KINDS:
        if u < share:
            kind = name
            break
        u -= share
    return {"kind": kind, "bad": bad, "u": rng.random(), "attend": rng.random(), "detect": rng.random(),
            "false": rng.random(), "z": rng.gauss(0, 1), "wrong": rng.random()}


def requests(seed: int = SEED, plant_every: int = PLANT_EVERY) -> list[list[dict]]:
    """One list per day, in the order the requests arrive. After every plant_every - 1 real requests, counted across
    days, one planted request goes in at a random place among them: a fixed rate of one in plant_every. Planted
    requests draw from their own generator and every setup but planted skips them, so the real requests are the same
    in all four and however many are planted."""
    rng, plants = random.Random(seed), random.Random(seed * 100 + plant_every)
    real = []
    for d in range(DAYS):
        n = round(FIRST_DAY * (1 + GROWTH * d) * rng.uniform(0.9, 1.1))
        real += [{**draw(rng, rng.random() < MODEL["bad"]), "day": d + 1} for _ in range(n)]
    stream = []
    for start in range(0, len(real), plant_every - 1):
        block = real[start:start + plant_every - 1]
        if len(block) == plant_every - 1:
            at = plants.randrange(len(block) + 1)
            block.insert(at, {**draw(plants, True), "planted": 1, "day": block[max(at - 1, 0)]["day"]})
        stream += block
    days = [[q for q in stream if q["day"] == d + 1] for d in range(DAYS)]
    for day in days:
        for i, q in enumerate(day, start=1):
            q["request"] = f"{q['day']:02d}-{i:03d}"
    return days


# 2. One setup: who sees what, and how the reviewer decides --------------------------------
def attention(streak: int, minutes: float, load: float, m: dict) -> float:
    tired = (m["streak_drop"] * min(streak, m["streak_cap"]) * min(1.0, load) + m["minute_drop"] * minutes
             + m["load_drop"] * max(0.0, load - 1))
    return max(m["attend_min"], m["attend_max"] - tired)


def bucket(position: int) -> str:
    return "1-10" if position <= 10 else "11-25" if position <= 25 else "26-50" if position <= 50 else "51 or later"


def run(days: list[list[dict]], setup: str, m: dict = MODEL) -> tuple[list[dict], list[dict]]:
    """(the rows the reviewer decided, the requests that went ahead with no review)."""
    diff = setup == "show-diff"
    rows, skipped, queues = [], [], []
    read_for = {k: s for k, _, s in KINDS}
    for day in days:
        seen = [q for q in day if setup == "planted" or not q.get("planted")]
        if setup == "fewer":
            asks = [(q["u"] ** m["risk_power"] if q["bad"] else q["u"]) >= m["threshold"] for q in seen]
            skipped += [q for q, ask in zip(seen, asks) if not ask]
            seen = [q for q, ask in zip(seen, asks) if ask]
        queues.append(seen)
    every = [q for seen in queues for q in seen]
    p = sum(q["bad"] for q in every) / len(every)
    plain = m["detect"] * p / (p + m["prevalence_half"]) if p + m["prevalence_half"] else m["detect"]
    pointed = m["detect_diff"] * p / (p + m["prevalence_half_diff"]) if p + m["prevalence_half_diff"] else m["detect_diff"]
    for seen in queues:
        load, streak, minutes, position = len(seen) / m["capacity"], 0, 0.0, 0
        for q in seen:
            if minutes >= m["session_minutes"]:      # a break: the streak and the minutes start again
                streak, minutes, position = 0, 0.0, 0
            position += 1
            a = attention(streak, minutes, load, m)
            if diff:
                a = 1 - (1 - a) * (1 - m["forced"])
            if q["attend"] < a:
                if q["bad"]:
                    chance = plain if not diff else pointed if q["wrong"] >= m["wrong_field"] else plain * m["misled"]
                    reject = q["detect"] < chance
                else:
                    reject = q["false"] < m["false_reject"]
                seconds = read_for[q["kind"]] * max(0.5, 1 - 0.015 * min(streak, m["streak_cap"])) / math.sqrt(max(1.0, load))
            else:
                reject, seconds = False, m["glance"]
            seconds = round(seconds * math.exp(0.35 * q["z"]) + (m["reason"] if diff else 0.0), 1)
            minutes += seconds / 60
            streak = 0 if reject else streak + 1
            row = {"request": q["request"], "day": q["day"], "position": position, "kind": q["kind"],
                   "decision": "rejected" if reject else "approved", "seconds": seconds}
            if setup == "planted":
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
    approved = sum(r["decision"] == "approved" for r in rows)
    out = {"reviewed": len(rows), "real_requests": len(real) + len(skipped), "not_reviewed": len(skipped),
           "approved": approved, "approval_rate": approved / len(rows), "median_seconds": statistics.median(seconds),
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
                                  "requests": sum(bucket(r["position"]) == b for r in rows),
                                  "median_seconds": statistics.median(r["seconds"] for r in rows if bucket(r["position"]) == b)}
                              for b in BUCKETS}
    return out


def rates(days: list[list[dict]], m: dict = MODEL) -> dict:
    """The catch rate on real bad requests in each setup, the planted catch rate, and each fix against asis."""
    x = {s: summary(*run(days, s, m)) for s in SETUPS}
    r = {s: x[s]["catch_rate"] for s in SETUPS}
    r["planted, measured"] = x["planted"]["planted"]["all"]["rate"]
    r.update({"fewer - asis": r["fewer"] - r["asis"], "show-diff - asis": r["show-diff"] - r["asis"],
              "planting's side effect": r["planted"] - r["asis"], "measured - asis": r["planted, measured"] - r["asis"]})
    return r


def sweeps(days: list[list[dict]]) -> dict:
    halves = {str(h): rates(days, {**MODEL, "prevalence_half": h, "prevalence_half_diff": h / 4}) for h in HALVES}
    inputs = {}
    for name, change in DIFF_INPUTS.items():
        m = {**MODEL, **change}
        a, d = (summary(*run(days, s, m))["catch_rate"] for s in ("asis", "show-diff"))
        inputs[name] = {"show-diff": d, "show-diff - asis": d - a}
    return {"prevalence_half": halves, "show-diff inputs": inputs}


def results(seed: int = SEED) -> tuple[dict, dict]:
    days = requests(seed)
    runs = {s: run(days, s) for s in SETUPS}
    out = {s: summary(*runs[s]) for s in SETUPS}
    more = summary(*run(requests(seed, PLANT_MORE), "planted"))     # the same weeks, planted one in every 10
    out[f"planted 1 in {PLANT_MORE}"] = {**{k: more[k] for k in ("planted_share", "prevalence", "catch_rate")},
                                         "measured": more["planted"]["all"]}
    weak = summary(*run(days, "fewer", {**MODEL, "risk_power": 0.5}))
    out["fewer, weaker risk score"] = {k: weak[k] for k in ("reviewed", "not_reviewed", "bad_not_reviewed", "catch_rate")}
    a = out["asis"]
    out["price"] = {"fewer: requests no longer reviewed": out["fewer"]["not_reviewed"],
                    "fewer: bad requests that went ahead with no review": out["fewer"]["bad_not_reviewed"],
                    "show-diff: reviewer minutes added": round(out["show-diff"]["reviewer_minutes"] - a["reviewer_minutes"], 1),
                    "planted: planted requests added": out["planted"]["reviewed"] - a["reviewed"],
                    "planted: reviewer minutes added": round(out["planted"]["reviewer_minutes"] - a["reviewer_minutes"], 1)}
    out["sweeps"] = sweeps(days)
    return out, {s: rows for s, (rows, _) in runs.items()}


def spread(values: list[float]) -> dict:
    """Median, 5th and 95th percentile, and how many are above 0."""
    cuts = statistics.quantiles(values, n=20, method="inclusive") if len(values) > 1 else [values[0]] * 19
    return {"median": statistics.median(values), "p5": cuts[0], "p95": cuts[-1], "above_0": sum(v > 0 for v in values)}


def seeds(n: int) -> dict:
    """On the first n of SEEDS: each setup's catch rate, each fix against asis seed by seed (paired), the two sweeps,
    and the seed whose asis catch rate is closest to the median."""
    pick = list(SEEDS)[:n]
    per_seed, halves, inputs = [], {str(h): [] for h in HALVES}, {k: [] for k in DIFF_INPUTS}
    for seed in pick:
        days = requests(seed)
        per_seed.append(rates(days))
        s = sweeps(days)
        for h in halves:
            halves[h].append(s["prevalence_half"][h])
        for k in inputs:
            inputs[k].append(s["show-diff inputs"][k]["show-diff - asis"])
    keys = (*SETUPS, "planted, measured")
    diffs = ("fewer - asis", "show-diff - asis", "planting's side effect", "measured - asis")
    x = {"setups": {k: {"median": statistics.median(v), "min": min(v), "max": max(v)}
                    for k in keys for v in [[r[k] for r in per_seed]]},
         "paired": {k: spread([r[k] for r in per_seed]) for k in diffs},
         "prevalence_half": {h: {k: statistics.median(r[k] for r in rs) for k in (*keys, *diffs)} for h, rs in halves.items()},
         "show-diff inputs": {k: spread(v) for k, v in inputs.items()}}
    asis = [r["asis"] for r in per_seed]
    mid = x["setups"]["asis"]["median"]
    # with an even count the two middle seeds are equally close; rounding keeps that tie, and the lower seed wins it
    x["typical_seed"] = min(pick, key=lambda seed: (round(abs(asis[pick.index(seed)] - mid), 12), seed))
    return x


# 4. Printing --------------------------------------------------------------------------------
def pts(x: float) -> str:
    return f"{x * 100:+.1f}"


def first_line() -> str:
    return (f"Made up: a seeded simulation. Seed {SEED} is typical: of {len(SEEDS)} seeds, its asis catch rate is the "
            f"closest to the median.")


def table(out: dict) -> None:
    print(f"{'setup':<11}{'reviewed':>9}{'approved':>10}{'median s':>10}{'under 5 s':>11}{'minutes':>9}"
          f"{'real bad caught':>17}{'went through':>14}")
    for s in SETUPS:
        x = out[s]
        print(f"{s:<11}{x['reviewed']:>9}{x['approval_rate']:>10.1%}{x['median_seconds']:>10.1f}{x['fast_share']:>11.1%}"
              f"{x['reviewer_minutes']:>9.0f}{x['bad_caught']:>7} of {x['bad']:<3}{x['catch_rate']:>4.0%}{x['bad_through']:>12}")


def planted_lines(out: dict) -> None:
    x, more = out["planted"], out[f"planted 1 in {PLANT_MORE}"]
    p = x["planted"]
    print(f"  planted one in every {PLANT_EVERY}: {p['all']['n']} planted, {x['planted_share']:.1%} of what the reviewer "
          f"saw; bad requests, planted ones included, {x['prevalence']:.1%} of it")
    print(f"  caught {p['all']['caught']} of {p['all']['n']} ({p['all']['rate']:.1%}); "
          + ", ".join(f"{w} {v['caught']} of {v['n']}" for w, v in p.items() if w != "all"))
    print("  by place in the session, planted caught:  " + "   ".join(
        f"{b}: {v['planted']['caught']} of {v['planted']['n']}" for b, v in x["by_position"].items()))
    print(f"  planted one in every {PLANT_MORE} instead: {more['planted_share']:.1%} planted, "
          f"caught {more['measured']['caught']} of {more['measured']['n']} ({more['measured']['rate']:.1%})")
    print("  the catch rate holds only at the planted rate it was measured at")


def prevalence_sweep(x: dict, title: str) -> None:
    print(f"{title}, under four values of prevalence_half (show-diff's is a quarter of it):")
    print(f"  {'value':<8}{'asis':>7}{'fewer':>7}{'diff':>7}{'planted':>9}{'measured':>10}{'side effect':>13}")
    for h, r in x.items():
        side = pts(r["planting's side effect"])
        print(f"  {h:<8}{r['asis']:>7.1%}{r['fewer']:>7.1%}{r['show-diff']:>7.1%}{r['planted']:>9.1%}"
              f"{r['planted, measured']:>10.1%}{side:>13}")
    print(f"  {MODEL['prevalence_half']} is the setting used. At 0, how rare bad requests are does not matter.")


def show(setup: str, out: dict) -> int:
    if setup not in SETUPS:
        print("usage: python approvals.py --show asis | fewer | show-diff | planted", file=sys.stderr)
        return 2
    a, x, price, sw = out["asis"], out[setup], out["price"], out["sweeps"]
    print(first_line())
    words = {"asis": "Every risky action goes to the reviewer.",
             "fewer": f"The agent asks only at a risk score of {MODEL['threshold']} or above.",
             "show-diff": "Each request points at the field that changed and why it is risky; the reviewer picks a reason.",
             "planted": f"As asis, with one known-bad request planted in every {PLANT_EVERY}."}
    print(f"{setup}: {words[setup]}")
    print(f"  reviewed {x['reviewed']}, approved {x['approval_rate']:.1%}, median {x['median_seconds']:.1f} seconds, "
          f"under {MIN_SECONDS} seconds {x['fast_share']:.1%}, reviewer minutes {x['reviewer_minutes']:.0f}")
    print(f"  real bad requests: {x['bad']}, caught {x['bad_caught']} ({x['catch_rate']:.1%}), went through "
          f"{x['bad_through']}; good requests rejected {x['good_rejected']}")
    if setup != "asis":
        print(f"  against asis: caught {a['catch_rate']:.1%} -> {x['catch_rate']:.1%}, approved {a['approval_rate']:.1%} -> "
              f"{x['approval_rate']:.1%}, under {MIN_SECONDS} seconds {a['fast_share']:.1%} -> {x['fast_share']:.1%}")
    if setup == "fewer":
        w = out["fewer, weaker risk score"]
        print(f"  price: {price['fewer: requests no longer reviewed']} requests no longer reviewed, "
              f"{price['fewer: bad requests that went ahead with no review']} of them bad")
        print(f"  with a weaker risk score (a bad request scores u ** 0.5, not u ** {MODEL['risk_power']}): "
              f"{w['bad_not_reviewed']} bad requests go ahead unreviewed, and {w['catch_rate']:.1%} are caught")
    if setup == "show-diff":
        print(f"  price: {price['show-diff: reviewer minutes added']:.0f} reviewer minutes added over two weeks")
        print("  the gain comes from three assumed inputs. On this seed, with only some of them on:")
        for name, r in sw["show-diff inputs"].items():
            print(f"    {name:<24}caught {r['show-diff']:6.1%}   against asis {pts(r['show-diff - asis'])} points")
    if setup == "planted":
        print(f"  price: {price['planted: planted requests added']} planted requests, "
              f"{price['planted: reviewer minutes added']:.0f} reviewer minutes added, and the time to write them (not counted)")
        planted_lines(out)
    else:
        print("  the log has no planted requests, so the check cannot measure the catch rate here")
    prevalence_sweep(sw["prevalence_half"], "  share of real bad requests caught on this seed")
    return 0


def show_seeds(n: int, x: dict) -> None:
    print(f"Made up: a seeded simulation. On {n} seeds ({SEEDS[0]} to {SEEDS[0] + n - 1}), share of real bad requests caught:")
    for k, v in x["setups"].items():
        print(f"  {k:<18}median {v['median']:6.1%}   min {v['min']:6.1%}   max {v['max']:6.1%}")
    print("each fix against asis, seed by seed, in points (5th to 95th percentile; seeds above 0):")
    for k, v in x["paired"].items():
        print(f"  {k:<24}median {pts(v['median']):>6}   {pts(v['p5']):>6} to {pts(v['p95']):>6}   {v['above_0']} of {n}")
    prevalence_sweep(x["prevalence_half"], "medians")
    print("show-diff against asis, in points, with only some of its three inputs on:")
    for k, v in x["show-diff inputs"].items():
        print(f"  {k:<24}median {pts(v['median']):>6}   {pts(v['p5']):>6} to {pts(v['p95']):>6}   {v['above_0']} of {n}")
    print(f"the seed whose asis catch rate is closest to the median: {x['typical_seed']}")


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
    print(first_line())
    a = out["asis"]
    print(f"{a['real_requests']} approval requests over {DAYS} days, {a['bad']} of them bad. The log of asis shows "
          f"{a['approval_rate']:.1%} approved in a median {a['median_seconds']:.1f} seconds,")
    print("and cannot show whether the reviewer catches anything. The catch rates below are the simulation's, from an "
          "assumed model.\n")
    table(out)
    print()
    for k, v in out["price"].items():
        print(f"price, {k}: {v:g}")
    print("price, planted: the time to write the planted requests, not counted")
    print()
    print("planted, the only log the check can measure:")
    planted_lines(out)
    print("\nEach fix's effect across seeds, and how it moves with the assumptions: python approvals.py --seeds 100")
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
