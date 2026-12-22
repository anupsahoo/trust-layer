"""The Trust Layer, edition 26: a handoff nobody picked up.

Two weeks of made-up support tickets for an online shop, the world of edition 25. The agent
finishes most tickets and hands the rest to a small team of people. Tickets arrive every hour,
busier in the day and on weekdays, quiet at night. The team works shifts: two early and two
late on weekdays, one on each weekend day, nobody at night. Everyone also has their own work
(email and phone tickets addressed to them), which they do first.

The same arrivals and the same luck, handed over in four ways:
  queue         the handoff goes into a shared queue with no owner and no alert. This is what
                "handed over" means today. A person takes the oldest one when their own work is done
  alert         the same, and a lead is paged when a handoff has had no owner for ALERT hours.
                The lead takes paged handoffs one at a time, day or night
  owner         each handoff is assigned when it is made to a named person on shift, round robin,
                with a pickup deadline. It sits in their own list, worked by deadline. Off shift, it
                goes to a person on the next shift, not to a pool. A person who leaves, or does not
                come in, passes theirs on
  backpressure  the shared queue, and the agent looks at it first. When more handoffs wait than the
                team can clear in the next BAR hours, it tells the customer the honest wait instead of
                handing over quietly. That ticket counts as told it stopped unless picked up in time

A handoff is picked up when a named person starts on it. A name on a ticket nobody opens is not.
The record is read BAR hours after the last arrival, so every handoff had at least BAR hours.

Every ticket and every staff shift draws its random numbers once, so the four setups face the same luck.
Standard library only. Seeded, so every machine gets the same numbers.
Run:  python handoff.py        One setup at a time:  --show queue | alert | owner | backpressure
      Other seeds:  python handoff.py --seeds 100
"""
from __future__ import annotations

import csv
import heapq
import json
import math
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).parent
SEED = 26                          # a typical seed of SEEDS, not a worst case: see typical(). --check holds it to that
SEEDS = range(1, 101)              # the 100 seeds --seeds 100 runs
DAYS = 14                          # two weeks of arrivals, Monday to Sunday twice
BAR = 24                           # hours: a person picks up a handoff within one day (see the README)
READ_AT = (DAYS * 24 + BAR) * 60   # minutes: the record is read BAR hours after the last arrival
PER_DAY = 140                      # tickets on an average day
DAY = (1.25, 1.10, 1.00, 1.00, 0.95, 0.85, 0.85)          # Monday to Sunday
HOUR = (0.25, 0.15, 0.10, 0.10, 0.10, 0.20, 0.40, 0.70, 1.00, 1.30, 1.40, 1.40, 1.40, 1.40, 1.30, 1.30, 1.30, 1.30,
        1.40, 1.50, 1.50, 1.30, 0.90, 0.50)               # 00:00 to 23:00
HANDOFF = 0.20                     # share of tickets the agent hands to a person
HANDLE = (10, 25)                  # minutes a person needs: 10, plus a random wait with mean 25
WEEKDAY = (("Asha", 7, 15), ("Ben", 7, 15), ("Carla", 14, 22), ("Dev", 14, 22))
WEEKEND = (("Esi", 9, 17),)
ABSENT = 0.04                      # chance a person does not come in for a shift
OWN = (4, 10, 25)                  # their own work per shift: 4 items on average, each 10 + a mean of 25 minutes
ALERT = 8                          # alert: hours without an owner before the lead is paged
DUE, OWN_DUE = 4, 8                # owner: hours to pick up a handoff, and their own work
NIGHT = (22, 7)                    # a page between 22:00 and 07:00 wakes the lead
SETUPS = ("queue", "alert", "owner", "backpressure")
NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
LITTLE = 1e-9                      # Little's law, relative: exact here, so any gap is a bookkeeping bug


# 1. The world, each ticket and each shift with its luck drawn once ---------------------------------
def poisson(rng: random.Random, mean: float) -> int:
    limit, n, p = math.exp(-mean), 0, rng.random()
    while p > limit:
        n += 1
        p *= rng.random()
    return n


def handle(rng: random.Random) -> int:
    return HANDLE[0] + int(rng.expovariate(1 / HANDLE[1]))


def world(seed: int = SEED) -> tuple[list[dict], list[dict]]:
    """The tickets in order of arrival, and every staff shift up to the time the record is read."""
    rng = random.Random(seed)
    raw = []
    for hour in range(DAYS * 24):
        mean = PER_DAY * DAY[hour // 24 % 7] * HOUR[hour % 24] / sum(HOUR)
        for _ in range(poisson(rng, mean)):
            raw.append((hour * 60 + rng.randrange(60), rng.random() < HANDOFF, handle(rng)))
    tickets = [{"id": f"T{i:04}", "at": at, "handoff": h, "minutes": m}
               for i, (at, h, m) in enumerate(sorted(raw, key=lambda x: x[0]), start=1)]
    shifts = []
    for day in range(DAYS + 14):     # shifts go on after the reading, so the queue can drain (Little's law below)
        for name, start, end in (WEEKDAY if day % 7 < 5 else WEEKEND):
            s, e = (day * 24 + start) * 60, (day * 24 + end) * 60
            own = sorted((s + rng.randrange(e - s), OWN[1] + int(rng.expovariate(1 / OWN[2])))
                         for _ in range(poisson(rng, OWN[0])))
            shifts.append({"name": name, "start": s, "end": e, "absent": rng.random() < ABSENT, "own": own})
    return tickets, shifts


def clock(minute: int) -> str:
    day, rest = divmod(minute, 1440)
    return f"{NAMES[day % 7]} w{day // 7 + 1} {rest // 60:02}:{rest % 60:02}"


def night(minute: int) -> bool:
    h = minute // 60 % 24
    return h >= NIGHT[0] or h < NIGHT[1]


# 2. One setup: who starts on each handoff, and when ----------------------------------------------
def simulate(tickets: list[dict], shifts: list[dict], setup: str) -> dict:
    """Pickup minute and person for every handoff, the price of the setup up to the reading, and the time-average
    number of handoffs waiting, measured from the queue itself. After the reading no ticket arrives and the team
    works on until every handoff is picked up, so the queue is empty at both ends of the window Little's law uses.
    Pickups after the reading are not in the record; they only close the window."""
    people = {n: {"on": False, "until": 0, "busy": 0, "own": [], "mine": []} for n, *_ in WEEKDAY + WEEKEND}
    lead = {"busy": 0, "paged": []}
    pool: list[dict] = []          # unowned handoffs, oldest first (queue, alert, backpressure)
    picked: dict[str, tuple[int, str]] = {}
    price = {"pages": 0, "night_pages": 0, "reassigned": 0, "told_wait": 0, "own_waits": []}
    told_wait: dict[str, float] = {}   # backpressure: ticket, the wait in hours the customer was told
    state = {"waiting": 0, "area": 0, "last": 0, "rr": 0}
    events: list = []
    order = 0

    def push(t: int, kind: str, *what) -> None:
        nonlocal order
        order += 1
        heapq.heappush(events, (t, order, kind, what))

    def pick(t: int, ticket: dict, who: str) -> None:
        picked[ticket["id"]] = (t, who)
        state["waiting"] -= 1

    def next_shift(t: int) -> list[str]:
        start = min(s["start"] for s in shifts if s["start"] > t)
        return [s["name"] for s in shifts if s["start"] == start]

    def assign(t: int, ticket: dict, leaving: str = "") -> None:
        """owner: to a person on shift, round robin, else to a person on the next shift."""
        here = [n for n, p in people.items() if p["on"] and p["until"] > t and n != leaving]
        names = here or next_shift(t)
        name = names[state["rr"] % len(names)]
        state["rr"] += 1
        people[name]["mine"].append((ticket["at"] + DUE * 60, ticket["at"], ticket))
        if here:
            work(t, name)

    def work(t: int, name: str) -> None:
        p = people[name]
        if not p["on"] or p["busy"] > t:
            return
        if setup == "owner":
            items = [(due, at, 0, x) for due, at, x in p["mine"]] + [(at + OWN_DUE * 60, at, 1, m) for at, m in p["own"]
                                                                     if at <= t]
            if not items:
                return
            due, at, own, x = min(items, key=lambda i: (i[0], i[1], i[2]))
            if own:
                p["own"].remove((at, x))
                if counted:
                    price["own_waits"].append(t - at)
                minutes = x
            else:
                p["mine"] = [i for i in p["mine"] if i[2] is not x]
                pick(t, x, name)
                minutes = x["minutes"]
        else:
            ready = [o for o in p["own"] if o[0] <= t]
            if ready:
                at, minutes = ready[0]
                p["own"].remove(ready[0])
                if counted:
                    price["own_waits"].append(t - at)
            elif pool:
                x = pool.pop(0)
                pick(t, x, name)
                minutes = x["minutes"]
            else:
                return
        p["busy"] = t + minutes
        push(p["busy"], "free", name)

    def lead_work(t: int) -> None:
        while lead["paged"] and lead["busy"] <= t:
            x = lead["paged"].pop(0)
            if x["id"] in picked:
                continue
            pool.remove(x)
            pick(t, x, "lead")
            lead["busy"] = t + x["minutes"]
            push(lead["busy"], "lead free")

    def estimate(t: int, n: int) -> float:
        """backpressure: hours until the team, by the rota and average times, has cleared n handoffs."""
        free = 1 - OWN[0] * (OWN[1] + OWN[2]) / (8 * 60)
        done, h = 0.0, 0
        while done < n:
            start, end = t + h * 60, t + (h + 1) * 60
            done += sum(max(0, min(s["end"], end) - max(s["start"], start)) for s in shifts) * free / sum(HANDLE)
            h += 1
        return float(h)

    def capacity(t: int) -> float:
        """backpressure: handoffs the team can clear in the next BAR hours, from the rota and average times.
        The agent cannot know who will be off sick, so it counts every rostered shift."""
        free = 1 - OWN[0] * (OWN[1] + OWN[2]) / (8 * 60)
        minutes = sum(max(0, min(s["end"], t + BAR * 60) - max(s["start"], t)) for s in shifts)
        return minutes * free / (HANDLE[0] + HANDLE[1])

    for s in shifts:
        push(s["start"], "start", s)
        push(s["end"], "end", s)
        if not s["absent"]:
            for at, minutes in s["own"]:
                push(at, "own", s["name"], at, minutes)
    for t in tickets:
        if t["handoff"]:
            push(t["at"], "handoff", t)
    while events and (events[0][0] <= READ_AT or state["waiting"] > 0):
        t, _, kind, what = heapq.heappop(events)
        counted = t <= READ_AT          # the price is counted up to the reading, like everything else
        state["area"] += state["waiting"] * (t - state["last"])
        state["last"] = t
        if kind == "handoff":
            x = what[0]
            state["waiting"] += 1
            if setup == "owner":
                assign(t, x)
                continue
            if setup == "backpressure" and len(pool) >= capacity(t):
                told_wait[x["id"]] = estimate(t, len(pool) + 1)
            pool.append(x)
            if setup == "alert":
                push(t + ALERT * 60, "page", x)
            for name in people:
                work(t, name)
        elif kind == "own":
            people[what[0]]["own"].append((what[1], what[2]))
            work(t, what[0])
        elif kind == "free":
            work(t, what[0])
        elif kind == "start":
            s = what[0]
            if s["absent"]:      # nobody to start on theirs: pass them on
                mine, people[s["name"]]["mine"] = people[s["name"]]["mine"], []
                for _, _, x in sorted(mine, key=lambda i: i[1]):
                    price["reassigned"] += counted
                    assign(t, x, leaving=s["name"])
                continue
            people[s["name"]].update(on=True, until=s["end"])
            work(t, s["name"])
        elif kind == "end":
            s = what[0]
            p = people[s["name"]]
            if s["absent"]:
                continue
            p["on"] = False
            mine, p["mine"] = p["mine"], []
            for _, _, x in sorted(mine, key=lambda i: i[1]):
                price["reassigned"] += counted
                assign(t, x, leaving=s["name"])
        elif kind == "page":
            x = what[0]
            if x["id"] not in picked:
                price["pages"] += counted
                price["night_pages"] += counted and night(t)
                lead["paged"].append(x)
                lead_work(t)
        elif kind == "lead free":
            lead_work(t)
    assert state["waiting"] == 0 and len(picked) == sum(t["handoff"] for t in tickets), "the queue did not drain"
    price["told_wait"] = len(told_wait)
    return {"picked": picked, "told_wait": told_wait, "price": price, "waiting_area": state["area"],
            "drained": max(state["last"], READ_AT)}


# 3. The record, and the counts ---------------------------------------------------------------------
def hours(minutes: int) -> float:
    return round(minutes / 60, 2)


def rows(tickets: list[dict], sim: dict) -> list[dict]:
    """One row per ticket, with the columns trustlayer-evals giveup --handoff-age reads."""
    out = []
    for t in tickets:
        row = {"task": t["id"], "arrived": clock(t["at"]), "outcome": "done", "actions": 2, "told": "done",
               "picked_up_hours": "", "picked_by": "", "happened": "agent finished"}
        if t["handoff"]:
            told = "failed" if t["id"] in sim["told_wait"] else "handoff"
            row.update({"outcome": "handoff", "actions": 1, "told": told,
                        "happened": f"told a wait of {sim['told_wait'][t['id']]:g} hours" if told == "failed"
                        else "handed over"})
            at, who = sim["picked"][t["id"]]
            if at <= READ_AT:            # picked up after the record was read: not in the record
                row.update({"picked_up_hours": hours(at - t["at"]), "picked_by": who})
        out.append(row)
    return out


def p95(values: list[float]) -> float:
    """Nearest rank: sorted ascending, the value at rank ceil(0.95 n), counting from 1."""
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def summary(tickets: list[dict], sim: dict) -> dict:
    hand = [r for r in rows(tickets, sim) if r["outcome"] == "handoff"]
    ages = [r["picked_up_hours"] for r in hand if r["picked_up_hours"] != ""]
    open_ages = [hours(READ_AT - t["at"]) for t in tickets if t["handoff"] and sim["picked"][t["id"]][0] > READ_AT]
    in_time = sum(1 for a in ages if a <= BAR)
    late_or_never = [r for r in hand if r["picked_up_hours"] == "" or r["picked_up_hours"] > BAR]
    quiet = sum(1 for r in late_or_never if r["told"] != "failed")
    # Little's law over the whole window, arrivals and the drain after them: empty at both ends, so it is exact
    span = sim["drained"]
    waits = [sim["picked"][t["id"]][0] - t["at"] for t in tickets if t["handoff"]]
    length, rate, wait = sim["waiting_area"] / span, len(waits) / (span / 60), sum(waits) / len(waits) / 60
    told = sim["told_wait"]
    by_id = {t["id"]: t for t in tickets}
    errors = [abs(h - (sim["picked"][i][0] - by_id[i]["at"]) / 60) for i, h in told.items()]
    price = sim["price"]
    return {"tickets": len(tickets), "handoffs": len(hand), "in_time": in_time, "late": len(ages) - in_time,
            "never": len(open_ages), "median_hours": statistics.median(ages), "p95_hours": p95(ages),
            "p95_all_hours": p95(ages + open_ages), "p95_gap_hours": round(p95(ages + open_ages) - p95(ages), 2),
            "oldest_open_hours": max(open_ages, default=0.0),
            "quiet": quiet, "quiet_share": quiet / len(tickets),
            "told_stopped": len(late_or_never) - quiet, "pages": price["pages"], "night_pages": price["night_pages"],
            "reassigned": price["reassigned"], "told_wait": price["told_wait"],
            "told_wait_error_hours": round(sum(errors) / len(errors), 2) if errors else None,
            "own_wait_median_minutes": statistics.median(price["own_waits"]),
            "little": {"hours": round(span / 60, 2), "queue_length": round(length, 6), "arrival_rate": round(rate, 6),
                       "wait_hours": round(wait, 6), "holds": abs(length - rate * wait) <= LITTLE * rate * wait}}


def results(seed: int = SEED) -> tuple[dict, dict]:
    tickets, shifts = world(seed)
    sims = {s: simulate(tickets, shifts, s) for s in SETUPS}
    return {s: summary(tickets, sims[s]) for s in SETUPS}, {s: rows(tickets, sims[s]) for s in SETUPS}


def seeds(n: int) -> dict:
    """Per setup, on the first n of SEEDS: the median, min and max of each count."""
    keys = ("quiet", "in_time", "late", "never", "p95_hours", "p95_all_hours", "p95_gap_hours", "pages", "reassigned",
            "told_wait")
    got = {s: {k: [] for k in keys} for s in SETUPS}
    queue = {}
    for seed in list(SEEDS)[:n]:
        out, _ = results(seed)
        queue[seed] = out["queue"]["quiet"]
        for s in SETUPS:
            for k in keys:
                got[s][k].append(out[s][k])
    return {**{s: {k: {"median": statistics.median(v), "min": min(v), "max": max(v)} for k, v in got[s].items()}
               for s in SETUPS}, "typical_seed": typical(queue)}


def typical(quiet: dict[int, int]) -> int:
    """The seed whose queue result (quietly given up) is closest to the median of all of them; ties go to the lowest."""
    mid = statistics.median(quiet.values())
    return min(quiet, key=lambda s: (abs(quiet[s] - mid), s))


# 4. Printing ----------------------------------------------------------------------------------------
def first_line(seed: int) -> str:
    return (f"Made up: a seeded simulation. Seed {seed} is a typical seed: of seeds {SEEDS[0]} to {SEEDS[-1]}, "
            "its queue result is the closest to their median.")


def table(out: dict) -> None:
    print(f"{'setup':<13}{'handoffs':>9}{'in time':>9}{'late':>6}{'never':>7}{'median h':>10}{'p95 h':>7}{'p95 all':>9}"
          f"{'quietly given up':>19}")
    for s in SETUPS:
        x = out[s]
        print(f"{s:<13}{x['handoffs']:>9}{x['in_time']:>9}{x['late']:>6}{x['never']:>7}{x['median_hours']:>10.1f}"
              f"{x['p95_hours']:>7.1f}{x['p95_all_hours']:>9.1f}{x['quiet']:>8} {x['quiet_share']:>6.1%} of all")
    print(f"(median and p95 h: the handoffs picked up by the reading. p95 all: every handoff, the ones still open\n"
          f" counted at their age when the record was read, so it is a lower bound.)")
    print("\nthe price of each fix:")
    for s in SETUPS[1:]:
        print(f"  {s:<14}{cost(s, out[s])}")


def cost(s: str, x: dict) -> str:
    return {"queue": "none",
            "alert": f"{x['pages']} pages to the lead, {x['night_pages']} of them at night",
            "owner": f"{x['reassigned']} reassignments, a handoff passed on when its owner left or did not come in; "
                     f"own work waited a median {x['own_wait_median_minutes']:g} minutes",
            "backpressure": f"{x['told_wait']} customers told to wait; the wait they were told was off by "
                            f"{x['told_wait_error_hours']} hours on average"}[s]


def little(s: str, x: dict) -> str:
    q = x["little"]
    return (f"Little's law, {s}, over {q['hours']:g} hours (arrivals, then the drain): average handoffs waiting "
            f"{q['queue_length']:.2f} = {q['arrival_rate']:.3f} an hour x {q['wait_hours']:.2f} hours average wait "
            f"({q['arrival_rate'] * q['wait_hours']:.2f}): {'holds' if q['holds'] else 'DOES NOT HOLD'}")


def show_seeds(n: int, x: dict) -> None:
    print(f"on {n} seeds ({SEEDS[0]} to {list(SEEDS)[:n][-1]}): median (min to max)")
    print(f"{'setup':<13}{'quietly given up':>18}{'in time':>16}{'late':>15}{'never':>13}{'p95 all h':>20}"
          f"{'p95 gap h':>18}   price")
    for s in SETUPS:
        def m(k: str) -> str:
            v = x[s][k]
            f = ".1f" if k.endswith("hours") else "g"
            return f"{v['median']:{f}} ({v['min']:{f}}-{v['max']:{f}})"
        price = {"queue": "", "alert": f"pages {m('pages')}", "owner": f"reassignments {m('reassigned')}",
                 "backpressure": f"told to wait {m('told_wait')}"}[s]
        print(f"{s:<13}{m('quiet'):>18}{m('in_time'):>16}{m('late'):>15}{m('never'):>13}{m('p95_all_hours'):>20}"
              f"{m('p95_gap_hours'):>18}   {price}".rstrip())
    print(f"typical seed, the queue result closest to the median: {x['typical_seed']}")


EXPLAIN = {
    "queue": "The handoff goes into a shared queue with no owner and no alert: \"handed over\" as it is counted today.",
    "alert": f"The shared queue, and a lead is paged when a handoff has had no owner for {ALERT} hours.",
    "owner": f"Each handoff has a named owner on shift from the start, and {DUE} hours to pick it up.",
    "backpressure": f"When more handoffs wait than the team can clear in {BAR} hours, the customer is told the wait.",
}


def show(setup: str, out: dict) -> int:
    if setup not in SETUPS:
        print("usage: python handoff.py --show queue | alert | owner | backpressure", file=sys.stderr)
        return 2
    x, q = out[setup], out["queue"]
    print(f"{setup}. {EXPLAIN[setup]}")
    print(f"  {x['handoffs']} handoffs of {x['tickets']} tickets. Picked up within {BAR} hours {x['in_time']}, "
          f"late {x['late']}, never {x['never']}")
    gap = x["p95_all_hours"] - x["p95_hours"]
    print(f"  p95 pickup age of the {x['in_time'] + x['late']} picked up: {x['p95_hours']:.1f} hours. Of all {x['handoffs']}, "
          f"the {x['never']} open ones at their age when read: {x['p95_all_hours']:.1f} hours or more")
    print(f"  p95 of all minus p95 of the picked up: {gap:.1f} hours" +
          (f". The oldest open handoff had waited {x['oldest_open_hours']:.1f} hours" if x["never"] else
           ", as none was left open on this seed"))
    print(f"  median pickup age, picked up only: {x['median_hours']:.1f} hours")
    print(f"  quietly given up under --handoff-age {BAR}: {x['quiet']} ({x['quiet_share']:.1%} of all tickets)"
          + ("" if setup == "queue" else f"; queue {q['quiet']}"))
    if setup == "backpressure":
        print(f"  told the wait and not picked up in time, so told it stopped: {x['told_stopped']}")
    if setup != "queue":
        print(f"  price: {cost(setup, x)}")
    print(f"  own work waited a median {x['own_wait_median_minutes']:g} minutes"
          + ("" if setup == "queue" else f" (queue {q['own_wait_median_minutes']:g})"))
    print(f"  {little(setup, x)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--seeds" in argv:
        i = argv.index("--seeds") + 1
        try:
            n = int(argv[i])
        except (IndexError, ValueError):
            n = 0
        if not 1 <= n <= len(SEEDS):
            print(f"usage: python handoff.py --seeds N   (N from 1 to {len(SEEDS)})", file=sys.stderr)
            return 2
        print(first_line(SEED))
        show_seeds(n, seeds(n))
        return 0
    out, record = results()
    if "--show" in argv:
        i = argv.index("--show") + 1
        print(first_line(SEED))
        return show(argv[i] if i < len(argv) else "", out)
    for s in SETUPS:
        with open(HERE / f"tickets_{s}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(record[s][0]), lineterminator="\n")
            w.writeheader()
            w.writerows(record[s])
    x = out["queue"]
    print(first_line(SEED))
    print(f"{x['tickets']} support tickets over {DAYS} days; the agent handed {x['handoffs']} to a team of "
          f"{len(WEEKDAY) + len(WEEKEND)}. A handoff counts when a person starts on it within {BAR} hours.\n")
    table(out)
    print()
    for s in SETUPS:
        print(little(s, out[s]))
    pub = HERE / "published.json"
    if "--publish" in argv or "--check" in argv:
        out["seeds_100"] = seeds(len(SEEDS))    # the range the article quotes, held to the code like every other number
    if "--publish" in argv:
        pub.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    if "--check" in argv:     # CI floor: the published numbers must still come out of the code
        same = json.loads(pub.read_text(encoding="utf-8")) == json.loads(json.dumps(out))
        holds = all(out[s]["little"]["holds"] for s in SETUPS)
        return 0 if same and holds and out["seeds_100"]["typical_seed"] == SEED else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
