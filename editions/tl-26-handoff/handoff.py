"""The Trust Layer, edition 26: a handoff nobody picked up.

Two weeks of made-up support tickets for an online shop, the world of edition 25. The agent
finishes most tickets and hands the rest to a small team of people. Tickets arrive every hour,
busier in the day and on weekdays, quiet at night. The team works shifts: two early and two
late on weekdays, one on each weekend day, nobody at night. Everyone also has their own work
(email and phone tickets addressed to them).

The same arrivals and the same luck, handed over in five ways:
  queue         a shared queue, no owner, no alert. A person does their own work first and takes the
                oldest handoff when their own list is empty. This is what "handed over" means today
  first         the control: the same shared queue, nobody named, but a person takes the oldest
                handoff before their own work
  owner         each handoff is assigned when it is made to a named person on shift, round robin,
                with a pickup deadline, and sits in their own list, worked by deadline. Off shift, it
                goes to a person on the next shift. A person who leaves, or does not come in, passes
                theirs on. It changes two things against queue: a name, and handoffs ahead of own work.
                first changes only the second, so owner against first is what the name adds
  alert         queue, and a lead is paged when a handoff has had no owner for ALERT hours. The lead is
                on the rota: a weekday day shift with their own work, days off sick, and on call
                otherwise, answering a page after a delay (longer at night). The lead's hours on
                handoffs are capacity the team did not have
  backpressure  queue, and the agent looks at it first. When more handoffs wait than the team can clear
                in the next BAR hours, it tells the customer the wait it expects. The handoff is the
                same; only what the customer knows changes. The record keeps told handoff and the wait
                told, so the check counts it exactly as in queue

A handoff is picked up when a named person starts on it. A name on a ticket nobody opens is not.
The record is read BAR hours after the last arrival, so every handoff had at least BAR hours.
After that no ticket arrives and the team works on until every handoff is picked up: those pickups
are not in the record, but they give every handoff its true wait, and they close Little's law.

Every ticket and every staff shift draws its random numbers once, so the five setups face the same luck.
Standard library only. Seeded, so every machine gets the same numbers.
Run:  python handoff.py        One setup at a time:  --show queue | first | owner | alert | backpressure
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
QUIET_BAR = 0.02                   # giveup's default bar: at most 2% of tickets quietly given up
PER_DAY = 140                      # tickets on an average day
DAY = (1.25, 1.10, 1.00, 1.00, 0.95, 0.85, 0.85)          # Monday to Sunday
HOUR = (0.25, 0.15, 0.10, 0.10, 0.10, 0.20, 0.40, 0.70, 1.00, 1.30, 1.40, 1.40, 1.40, 1.40, 1.30, 1.30, 1.30, 1.30,
        1.40, 1.50, 1.50, 1.30, 0.90, 0.50)               # 00:00 to 23:00
HANDOFF = 0.20                     # share of tickets the agent hands to a person
HANDLE = (10, 25)                  # minutes a person needs: 10, plus a random wait with mean 25
WEEKDAY = (("Asha", 7, 15), ("Ben", 7, 15), ("Carla", 14, 22), ("Dev", 14, 22))
WEEKEND = (("Esi", 9, 17),)
LEAD = ("Lead", 9, 17)             # alert: the lead's weekday shift; on call at every other hour
ABSENT = 0.04                      # chance a person does not come in for a shift (the lead: for a day)
OWN = (4, 10, 25)                  # their own work per shift: 4 items on average, each 10 + a mean of 25 minutes
ALERT = 8                          # alert: hours without an owner before the lead is paged
ANSWER = (20, 60)                  # alert: minutes before an off-shift lead starts on a page, by day and at night
DUE, OWN_DUE = 4, 8                # owner: hours to pick up a handoff, and their own work
NIGHT = (22, 7)                    # a page between 22:00 and 07:00 is a night page
SETUPS = ("queue", "first", "owner", "alert", "backpressure")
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


def own_work(rng: random.Random, s: int, e: int) -> list[tuple[int, int]]:
    return sorted((s + rng.randrange(e - s), OWN[1] + int(rng.expovariate(1 / OWN[2]))) for _ in range(poisson(rng, OWN[0])))


def world(seed: int = SEED) -> tuple[list[dict], list[dict], list[dict]]:
    """The tickets in order of arrival, every team shift, and the lead's days (only alert uses them).
    Shifts go on after the reading, so the queue can drain."""
    rng = random.Random(seed)
    raw = []
    for hour in range(DAYS * 24):
        mean = PER_DAY * DAY[hour // 24 % 7] * HOUR[hour % 24] / sum(HOUR)
        for _ in range(poisson(rng, mean)):
            raw.append((hour * 60 + rng.randrange(60), rng.random() < HANDOFF, handle(rng)))
    tickets = [{"id": f"T{i:04}", "at": at, "handoff": h, "minutes": m}
               for i, (at, h, m) in enumerate(sorted(raw, key=lambda x: x[0]), start=1)]
    shifts = []
    for day in range(DAYS + 14):
        for name, start, end in (WEEKDAY if day % 7 < 5 else WEEKEND):
            s, e = (day * 24 + start) * 60, (day * 24 + end) * 60
            own = own_work(rng, s, e)
            shifts.append({"name": name, "start": s, "end": e, "absent": rng.random() < ABSENT, "own": own})
    lead = []                       # drawn after the team, so the team's luck is the same as without a lead
    for day in range(DAYS + 14):
        s, e = (day * 24 + LEAD[1]) * 60, (day * 24 + LEAD[2]) * 60
        weekday = day % 7 < 5
        lead.append({"away": rng.random() < ABSENT, "shift": (s, e) if weekday else None,
                     "own": own_work(rng, s, e) if weekday else []})
    return tickets, shifts, lead


def clock(minute: int) -> str:
    day, rest = divmod(minute, 1440)
    return f"{NAMES[day % 7]} w{day // 7 + 1} {rest // 60:02}:{rest % 60:02}"


def night(minute: int) -> bool:
    h = minute // 60 % 24
    return h >= NIGHT[0] or h < NIGHT[1]


def weekend(minute: int) -> bool:
    return minute // 1440 % 7 >= 5


# 2. One setup: who starts on each handoff, and when ----------------------------------------------
def simulate(tickets: list[dict], shifts: list[dict], lead_days: list[dict], setup: str) -> dict:
    """Pickup minute and person for every handoff, the price of the setup up to the reading, and the time-average
    number of handoffs waiting, measured from the queue itself. After the reading no ticket arrives and the team
    works on until every handoff is picked up, so the queue is empty at both ends of the window Little's law uses."""
    people = {n: {"on": False, "until": 0, "busy": 0, "own": [], "mine": []} for n, *_ in WEEKDAY + WEEKEND}
    lead = {"busy": 0, "paged": [], "own": [], "pending": False, "answering": False}
    pool: list[dict] = []          # unowned handoffs, oldest first (queue, first, alert, backpressure)
    picked: dict[str, tuple[int, str]] = {}
    price = {"pages": 0, "night_pages": 0, "reassigned": 0, "lead_minutes": 0, "own_waits": []}
    told_wait: dict[str, float] = {}   # backpressure: ticket, the wait in hours the customer was told
    state = {"waiting": 0, "area": 0, "last": 0, "rr": 0, "counted": True}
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
        """owner: to a person on shift, round robin, else to a person on the next shift. Passing a handoff on
        counts as a reassignment only when it goes to someone else."""
        here = [n for n, p in people.items() if p["on"] and p["until"] > t and n != leaving]
        names = here or next_shift(t)
        name = names[state["rr"] % len(names)]
        state["rr"] += 1
        if leaving and name != leaving:
            price["reassigned"] += state["counted"]
        people[name]["mine"].append((ticket["at"] + DUE * 60, ticket["at"], ticket))
        if here:
            work(t, name)

    def own_item(t: int, p: dict, team: bool = True) -> int | None:
        ready = [o for o in p["own"] if o[0] <= t]
        if not ready:
            return None
        p["own"].remove(ready[0])
        if team and state["counted"]:       # the team's own work; the lead's is not in this price
            price["own_waits"].append(t - ready[0][0])
        return ready[0][1]

    def from_pool(t: int, name: str) -> int | None:
        if not pool:
            return None
        x = pool.pop(0)
        pick(t, x, name)
        return x["minutes"]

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
                minutes = own_item(t, p)
            else:
                p["mine"] = [i for i in p["mine"] if i[2] is not x]
                pick(t, x, name)
                minutes = x["minutes"]
        elif setup == "first":
            minutes = from_pool(t, name)
            if minutes is None:
                minutes = own_item(t, p)
        else:
            minutes = own_item(t, p)
            if minutes is None:
                minutes = from_pool(t, name)
        if minutes is None:
            return
        p["busy"] = t + minutes
        push(p["busy"], "free", name)

    # alert: the lead -------------------------------------------------------------------------------
    def lead_day(t: int) -> dict:
        return lead_days[t // 1440]

    def lead_on_shift(t: int) -> bool:
        d = lead_day(t)
        return not d["away"] and d["shift"] is not None and d["shift"][0] <= t < d["shift"][1]

    def lead_work(t: int) -> None:
        if lead["busy"] > t:
            return
        lead["paged"] = [x for x in lead["paged"] if x["id"] not in picked]
        if lead["paged"]:
            if lead_day(t)["away"]:                      # off sick: pages wait for the next day
                if not lead["pending"]:
                    lead["pending"] = True
                    push((t // 1440 + 1) * 1440, "lead try")
                return
            if lead_on_shift(t) or lead["answering"]:
                x = lead["paged"].pop(0)
                pool.remove(x)
                pick(t, x, "Lead")
                lead["answering"] = True
                lead["busy"] = t + x["minutes"]
                price["lead_minutes"] += x["minutes"] * state["counted"]
                push(lead["busy"], "lead try")
            elif not lead["pending"]:                    # off shift: answers after a delay, longer at night
                lead["pending"] = True
                push(t + ANSWER[night(t)], "lead go")
            return
        lead["answering"] = False
        if lead_on_shift(t):
            minutes = own_item(t, lead, team=False)
            if minutes is not None:
                lead["busy"] = t + minutes
                push(lead["busy"], "lead try")

    def capacity(t: int) -> float:
        """backpressure: handoffs the team can clear in the next BAR hours, from the rota and average times.
        The agent cannot know who will be off sick, so it counts every rostered shift."""
        free = 1 - OWN[0] * (OWN[1] + OWN[2]) / (8 * 60)
        minutes = sum(max(0, min(s["end"], t + BAR * 60) - max(s["start"], t)) for s in shifts)
        return minutes * free / sum(HANDLE)

    def estimate(t: int, n: int) -> float:
        """backpressure: hours until the team, by the rota and average times, has cleared n handoffs."""
        free = 1 - OWN[0] * (OWN[1] + OWN[2]) / (8 * 60)
        done, h = 0.0, 0
        while done < n:
            start, end = t + h * 60, t + (h + 1) * 60
            done += sum(max(0, min(s["end"], end) - max(s["start"], start)) for s in shifts) * free / sum(HANDLE)
            h += 1
        return float(h)

    for s in shifts:
        push(s["start"], "start", s)
        push(s["end"], "end", s)
        if not s["absent"]:
            for at, minutes in s["own"]:
                push(at, "own", s["name"], at, minutes)
    if setup == "alert":
        for d in lead_days:
            if not d["away"] and d["shift"]:
                push(d["shift"][0], "lead try")
                for at, minutes in d["own"]:
                    push(at, "lead own", at, minutes)
    for t in tickets:
        if t["handoff"]:
            push(t["at"], "handoff", t)
    while events and (events[0][0] <= READ_AT or state["waiting"] > 0):
        t, _, kind, what = heapq.heappop(events)
        state["area"] += state["waiting"] * (t - state["last"])
        state["last"] = t
        state["counted"] = t <= READ_AT          # the price is counted up to the reading, like everything else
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
        elif kind in ("start", "end"):
            s = what[0]
            p = people[s["name"]]
            if kind == "start" and not s["absent"]:
                p.update(on=True, until=s["end"])
                work(t, s["name"])
                continue
            if kind == "end" and s["absent"]:
                continue
            p["on"] = False      # the end of a shift, or a shift nobody came in for: pass theirs on (owner)
            mine, p["mine"] = p["mine"], []
            for _, _, x in sorted(mine, key=lambda i: i[1]):
                assign(t, x, leaving=s["name"])
        elif kind == "page":
            x = what[0]
            if x["id"] not in picked:
                price["pages"] += state["counted"]
                price["night_pages"] += state["counted"] and night(t)
                lead["paged"].append(x)
                lead_work(t)
        elif kind == "lead own":
            lead["own"].append(what)
            lead_work(t)
        elif kind == "lead go":
            lead["pending"] = False
            if not lead_day(t)["away"]:
                lead["answering"] = True
            lead_work(t)
        elif kind == "lead try":
            if t % 1440 == 0:
                lead["pending"] = False
            lead_work(t)
    assert state["waiting"] == 0 and len(picked) == sum(t["handoff"] for t in tickets), "the queue did not drain"
    return {"picked": picked, "told_wait": told_wait, "price": price, "waiting_area": state["area"],
            "drained": max(state["last"], READ_AT)}


# 3. The record, and the counts ---------------------------------------------------------------------
def hours(minutes: int) -> float:
    return round(minutes / 60, 2)


def rows(tickets: list[dict], sim: dict) -> list[dict]:
    """One row per ticket, with the columns trustlayer-evals giveup --handoff-age reads. A customer told the wait
    was still handed over: told stays handoff, and the wait told is kept in its own column."""
    out = []
    for t in tickets:
        row = {"task": t["id"], "arrived": clock(t["at"]), "outcome": "done", "actions": 2, "told": "done",
               "picked_up_hours": "", "picked_by": "", "told_wait_hours": "", "happened": "agent finished"}
        if t["handoff"]:
            row.update({"outcome": "handoff", "actions": 1, "told": "handoff", "happened": "handed over"})
            if t["id"] in sim["told_wait"]:
                row.update({"told_wait_hours": sim["told_wait"][t["id"]], "happened": "handed over, told the wait"})
            at, who = sim["picked"][t["id"]]
            if at <= READ_AT:            # picked up by the time the record was read: in it; a later pickup is not
                row.update({"picked_up_hours": hours(at - t["at"]), "picked_by": who})
        out.append(row)
    return out


def p95(values: list[float]) -> float:
    """Nearest rank: sorted ascending, the value at rank ceil(0.95 n), counting from 1."""
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def summary(tickets: list[dict], sim: dict) -> dict:
    hand = [r for r in rows(tickets, sim) if r["outcome"] == "handoff"]
    ages = [r["picked_up_hours"] for r in hand if r["picked_up_hours"] != ""]
    handed = [t for t in tickets if t["handoff"]]
    true = [hours(sim["picked"][t["id"]][0] - t["at"]) for t in handed]     # every wait, the drain's pickups included
    open_ages = [hours(READ_AT - t["at"]) for t in handed if sim["picked"][t["id"]][0] > READ_AT]
    in_time = sum(1 for a in ages if a <= BAR)
    late = [r for r in hand if r["picked_up_hours"] == "" or r["picked_up_hours"] > BAR]
    quiet = len(late)          # every ticket the agent kept was finished, and nobody is told it stopped
    weekend_late = sum(1 for t, r in zip(handed, hand) if weekend(t["at"]) and (r["picked_up_hours"] == ""
                                                                               or r["picked_up_hours"] > BAR))
    span = sim["drained"]      # Little's law over arrivals and the drain: empty at both ends, so it is exact
    waits = [sim["picked"][t["id"]][0] - t["at"] for t in handed]
    length, rate, wait = sim["waiting_area"] / span, len(waits) / (span / 60), sum(waits) / len(waits) / 60
    told = sim["told_wait"]
    by_id = {t["id"]: t for t in tickets}
    errors = [abs(h - (sim["picked"][i][0] - by_id[i]["at"]) / 60) for i, h in told.items()]
    warned_late = sum(1 for r in late if r["told_wait_hours"] != "")
    price = sim["price"]
    return {"tickets": len(tickets), "handoffs": len(hand), "in_time": in_time, "late": len(ages) - in_time,
            "never": len(open_ages), "median_hours": statistics.median(ages), "p95_hours": p95(ages),
            "p95_all_hours": p95(true), "p95_gap_hours": round(p95(true) - p95(ages), 2),
            "oldest_open_hours": max(open_ages, default=0.0), "late_at_weekend": weekend_late,
            "quiet": quiet, "quiet_share": quiet / len(tickets), "over_bar": quiet / len(tickets) > QUIET_BAR,
            "pages": price["pages"], "night_pages": price["night_pages"], "lead_hours": round(price["lead_minutes"] / 60, 2),
            "reassigned": price["reassigned"], "told_wait": len(told), "told_wait_late": warned_late,
            "told_wait_error_hours": round(sum(errors) / len(errors), 2) if errors else None,
            "own_wait_median_minutes": statistics.median(price["own_waits"]),
            "little": {"hours": round(span / 60, 2), "queue_length": round(length, 6), "arrival_rate": round(rate, 6),
                       "wait_hours": round(wait, 6), "holds": abs(length - rate * wait) <= LITTLE * rate * wait}}


def results(seed: int = SEED) -> tuple[dict, dict]:
    tickets, shifts, lead = world(seed)
    sims = {s: simulate(tickets, shifts, lead, s) for s in SETUPS}
    return {s: summary(tickets, sims[s]) for s in SETUPS}, {s: rows(tickets, sims[s]) for s in SETUPS}


KEYS = ("quiet", "in_time", "late", "never", "p95_hours", "p95_all_hours", "p95_gap_hours", "pages", "night_pages",
        "lead_hours", "reassigned", "told_wait", "own_wait_median_minutes")


def spread(values: list) -> dict:
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def seeds(n: int) -> dict:
    """Per setup, on the first n of SEEDS: the median, min and max of each count, how many seeds miss giveup's 2% bar,
    and the paired difference in quietly given up against first, the control, seed by seed."""
    got = {s: {k: [] for k in KEYS + ("over_bar",)} for s in SETUPS}
    queue = {}
    for seed in list(SEEDS)[:n]:
        out, _ = results(seed)
        queue[seed] = out["queue"]["quiet"]
        for s in SETUPS:
            for k in KEYS + ("over_bar",):
                got[s][k].append(out[s][k])
    x = {}
    for s in SETUPS:
        diff = [a - b for a, b in zip(got[s]["quiet"], got["first"]["quiet"])]
        x[s] = {**{k: spread(got[s][k]) for k in KEYS}, "seeds_over_bar": sum(got[s]["over_bar"]),
                "vs_first": {**spread(diff), "better": sum(d < 0 for d in diff), "same": sum(d == 0 for d in diff),
                             "worse": sum(d > 0 for d in diff)}}
    return {**x, "seeds": n, "typical_seed": typical(queue)}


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
    print("(median and p95 h: the handoffs picked up by the reading, as the check sees them. p95 all: every handoff,\n"
          " with its true wait, the ones picked up after the reading included.)")
    print("\nwhat each setup costs or changes:")
    for s in SETUPS[1:]:
        print(f"  {s:<14}{cost(s, out[s])}")
    x = out["queue"]
    print(f"\nqueue: late or never picked up, raised on a Saturday or Sunday: {x['late_at_weekend']} of "
          f"{x['late'] + x['never']}")


def cost(s: str, x: dict) -> str:
    return {"queue": "",
            "first": f"handoffs ahead of own work: own work waited a median {x['own_wait_median_minutes']:g} minutes",
            "owner": f"{x['reassigned']} reassignments; own work waited a median {x['own_wait_median_minutes']:g} minutes",
            "alert": f"{x['pages']} pages, {x['night_pages']} at night; the lead added {x['lead_hours']:g} hours of work on "
                     "handoffs",
            "backpressure": f"{x['told_wait']} customers told the wait, off by {x['told_wait_error_hours']} hours on average;"
                            f" {x['told_wait_late']} of them were late. Pickups are the same as queue"}[s]


def little(s: str, x: dict) -> str:
    q = x["little"]
    return (f"Little's law, {s}, over {q['hours']:g} hours (arrivals, then the drain): average handoffs waiting "
            f"{q['queue_length']:.2f} = {q['arrival_rate']:.3f} an hour x {q['wait_hours']:.2f} hours average wait "
            f"({q['arrival_rate'] * q['wait_hours']:.2f}): {'holds' if q['holds'] else 'DOES NOT HOLD'}")


def show_seeds(x: dict) -> None:
    n = x["seeds"]

    def m(s: str, k: str) -> str:
        v = x[s][k]
        f = ".1f" if k.endswith("hours") else "g"
        return f"{v['median']:{f}} ({v['min']:{f}} to {v['max']:{f}})"
    print(f"on {n} seeds ({SEEDS[0]} to {list(SEEDS)[:n][-1]}): median (min to max)")
    print(f"{'setup':<13}{'quietly given up':>20}{'over 2% bar':>13}{'against first':>21}{'p95 all h':>22}"
          f"{'p95 all - p95 h':>20}")
    for s in SETUPS:
        d = x[s]["vs_first"]
        vs = "control" if s == "first" else f"{d['median']:+g} ({d['min']:+g} to {d['max']:+g})"
        print(f"{s:<13}{m(s, 'quiet'):>20}{x[s]['seeds_over_bar']:>8} of {n:<3}{vs:>21}{m(s, 'p95_all_hours'):>22}"
              f"{m(s, 'p95_gap_hours'):>20}")
    print("against first, seed by seed: fewer, as many, or more quietly given up")
    for s in SETUPS:
        if s != "first":
            d = x[s]["vs_first"]
            print(f"  {s:<13}fewer on {d['better']}, the same on {d['same']}, more on {d['worse']}")
    print("prices:")
    print(f"  own work, median wait in minutes: " + ", ".join(f"{s} {m(s, 'own_wait_median_minutes')}" for s in SETUPS))
    print(f"  owner: reassignments {m('owner', 'reassigned')}")
    print(f"  alert: pages {m('alert', 'pages')}, at night {m('alert', 'night_pages')}, "
          f"lead hours on handoffs {m('alert', 'lead_hours')}")
    print(f"  backpressure: customers told the wait {m('backpressure', 'told_wait')}")
    print(f"typical seed, the queue result closest to the median: {x['typical_seed']}")


EXPLAIN = {
    "queue": "A shared queue with no owner and no alert, own work first: \"handed over\" as it is counted today.",
    "first": "The control: the same shared queue and nobody named, but handoffs before own work.",
    "owner": f"Each handoff has a named owner from the start and {DUE} hours to pick it up, worked by deadline.",
    "alert": f"The queue, and a lead on the rota is paged when a handoff has had no owner for {ALERT} hours.",
    "backpressure": f"The queue, and when more handoffs wait than the team can clear in {BAR} hours, the customer is "
                    "told the wait.",
}


def show(setup: str, out: dict) -> int:
    if setup not in SETUPS:
        print("usage: python handoff.py --show queue | first | owner | alert | backpressure", file=sys.stderr)
        return 2
    x, q, f = out[setup], out["queue"], out["first"]
    print(f"{setup}. {EXPLAIN[setup]}")
    print(f"  {x['handoffs']} handoffs of {x['tickets']} tickets. Picked up within {BAR} hours {x['in_time']}, "
          f"late {x['late']}, never {x['never']}; raised at the weekend: {x['late_at_weekend']} of the late and never")
    print(f"  p95 pickup age of the {x['in_time'] + x['late']} picked up by the reading: {x['p95_hours']:.1f} hours. "
          f"Of all {x['handoffs']}, with true waits: {x['p95_all_hours']:.1f} hours")
    if x["never"]:
        print(f"  the oldest handoff still open when the record was read had waited {x['oldest_open_hours']:.1f} hours")
    print(f"  median pickup age, picked up only: {x['median_hours']:.1f} hours")
    print(f"  quietly given up under --handoff-age {BAR}: {x['quiet']} ({x['quiet_share']:.1%} of all tickets)"
          + ("" if setup == "queue" else f"; queue {q['quiet']}") + ("" if setup in ("queue", "first") else
                                                                    f", first {f['quiet']}"))
    if setup != "queue":
        print(f"  {cost(setup, x)}")
    if setup == "queue":
        print(f"  own work waited a median {x['own_wait_median_minutes']:g} minutes")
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
        show_seeds(seeds(n))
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
