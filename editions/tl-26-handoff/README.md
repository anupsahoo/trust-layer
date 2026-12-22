# Edition 26: a handoff nobody picked up

Two weeks of made-up support tickets for an online shop, the world of edition 25. The agent finishes most tickets and hands the rest to a small team of people. Edition 25 counted a handoff as fine the moment it was raised. This edition asks whether anyone picked it up, and what each way of making sure costs. A seeded simulation, standard library only.

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-26-handoff
python3 handoff.py   # on Windows: python handoff.py
```

Each setup also runs on its own: `python3 handoff.py --show queue`, `--show alert`, `--show owner` or `--show backpressure`. `python3 handoff.py --seeds 100` runs the whole simulation on seeds 1 to 100.

## The world

- **Tickets.** 14 days, Monday to Sunday twice. Tickets arrive each hour at random (Poisson), about 140 on an average day: busiest in the evening, quiet from midnight to 06:00, most on Monday and fewer at the weekend. The agent hands 1 in 5 to a person. On the default seed: 1,963 tickets and 361 handoffs.
- **The team.** Five people. On weekdays two work 07:00 to 15:00 and two work 14:00 to 22:00; at the weekend one person works 09:00 to 17:00. Nobody works at night. Each shift a person may not come in (4%).
- **Their own work.** Everyone also has work addressed to them by name, such as email and phone tickets: about 4 items a shift. They do their own work first and take the oldest unowned handoff when their own list is empty. This is the assumption the edition rests on: work with a name on it beats work in a pool. If your team drains the shared queue first, `queue` will look better than it does here.
- **Times.** A handoff takes a person 10 minutes plus a random wait with a mean of 25. Their own items take the same.
- **Picked up** means a named person started on the handoff. A name on a ticket nobody opens is not a pickup.
- **The reading.** The record is read 24 hours after the last ticket arrives, so every handoff had at least the full bar to be picked up. A handoff still open then is "never" picked up.

Every ticket and every staff shift draws its random numbers once, so the four setups face the same arrivals, the same handling times, the same absences and the same own work.

## The bar: 24 hours

A handoff is in time when a person starts on it within 24 hours (`trustlayer-evals giveup --handoff-age 24`). The hours are clock hours, because the customer waits in clock hours. Nobody is on shift from 22:00 to 07:00, so a bar of 8 hours would count most evening handoffs as late by design, whatever the team did. 24 hours means "a person by this time tomorrow": it covers a night, and it is a promise a shop can make on its contact page. A handoff picked up at exactly 24 hours is in time.

## The four setups

1. **`queue`**: the handoff goes into a shared queue with no owner and no alert. This is what "handed over" means today.
2. **`alert`**: the same, and a lead is paged when a handoff has had no owner for 8 hours. The lead takes paged handoffs one at a time, day or night, and does nothing else. Price: the pages, and how many came at night.
3. **`owner`**: each handoff is assigned when it is made to a named person on shift, round robin, with 4 hours to pick it up. It sits in their own list, which they work by deadline (their own items have 8 hours). If nobody is on shift, it goes to a person on the next shift, not to a pool. A person who leaves with handoffs not started, or does not come in, passes them on. Price: the reassignments, and their own work waiting longer.
4. **`backpressure`**: the shared queue, and the agent looks at it first. When more handoffs wait than the team can clear in the next 24 hours (from the rota and the average times; it cannot know who will be off), it does not hand over silently: it tells the customer the wait, worked out the same way. That ticket is recorded with told `failed` (stopped, and the customer was told) and counts as told it stopped unless it is picked up in time. Price: the customers told to wait. The simulation also checks the wait it told them against when the handoff was really picked up.

## What you get (seed 26)

```
Made up: a seeded simulation. Seed 26 is a typical seed: of seeds 1 to 100, its queue result is the closest to their median.
1963 support tickets over 14 days; the agent handed 361 to a team of 5. A handoff counts when a person starts on it within 24 hours.

setup         handoffs  in time  late  never  median h  p95 h  p95 all   quietly given up
queue              361      319    42      0       2.6   28.0     28.0      42   2.1% of all
alert              361      361     0      0       0.8    9.2      9.2       0   0.0% of all
owner              361      338    23      0       1.4   24.7     24.7      23   1.2% of all
backpressure       361      319    42      0       2.6   28.0     28.0      23   1.2% of all

the price of each fix:
  alert         79 pages to the lead, 67 of them at night
  owner         116 reassignments, a handoff passed on when its owner left or did not come in; own work waited a median 85 minutes
  backpressure  20 customers told to wait; the wait they were told was off by 0.72 hours on average
```

(Lines shortened here; the script prints a note under the table and one Little's law line per setup.)

- **`queue`**: 42 of 361 handoffs (11.6%) waited more than a day, which is 2.1% of all tickets quietly given up: over the 2% bar of `giveup`, DO NOT SHIP. The median handoff is picked up in 2.6 hours. The median hides it: 41 of the 42 late ones were raised on a Saturday or Sunday, when one person works, and waited for Monday.
- **`alert`**: every handoff in time, and the p95 falls from 28.0 to 9.2 hours. The price is 79 pages in two weeks, 67 of them between 22:00 and 07:00. The lead here is generous: always free, with no other work.
- **`owner`**: a name and a deadline halve the late handoffs, 42 to 23, with no new person. The price is 116 reassignments, and the team's own work waits a median 85 minutes instead of 17. An owner does not add hands; it moves handoffs ahead of other work.
- **`backpressure`**: the queue is exactly as slow as `queue`, and the same 42 handoffs are late. 20 customers were told the wait instead (off by 0.72 hours on average), and 19 of them were not picked up in time: they count as told it stopped, not quietly given up. Quietly given up falls from 42 to 23. It makes the wait honest, not shorter.

## p95, and the handoffs never picked up

The check reports the median and p95 pickup age of the handoffs that were picked up, and says how many were never picked up and left out: the file has no age for them, and the check does not make one up. A p95 over the picked-up handoffs alone leaves out exactly the worst ones. The simulation knows every open handoff's age when the record was read, so it also prints `p95 all`: every handoff, the open ones counted at their age at the reading. That is a lower bound, since they go on waiting.

On seed 26 no handoff was left open, so the two are the same. Across the 100 seeds, `queue` leaves up to 23 handoffs open, and the gap stays between -1.0 and 1.2 hours: because the record is read a full day after the last arrival, the open handoffs are ones that have waited about a day or two, the same as the late ones that were picked up. The gap is small here because of how this simulation reads the record. A record read while handoffs are still arriving, as a live dashboard is, would leave out younger and older ones alike, and the gap could be much larger. Read the never count next to any p95.

## Little's law

For each setup the script checks Little's law: the average number of handoffs waiting equals the rate they arrive times the average wait. The average number waiting is measured from the queue itself as the simulation runs; the rate and the wait come from each handoff's own times. After the last arrival, the team works on until every handoff is picked up, so the window is empty at both ends and the law is exact there (Little, 2011). Pickups after the reading close the window; they are not in the record. On seed 26: `average handoffs waiting 8.91 = 1.003 an hour x 8.88 hours average wait (8.91)` for `queue`. The tolerance is one part in a billion, rounding only: in this window the law is an identity, so any larger gap is a bug in the queue's bookkeeping.

## Other seeds

`python3 handoff.py --seeds 100` prints the median and, in brackets, the min to max:

```
setup          quietly given up         in time           late        never           p95 all h         p95 gap h   price
queue                41 (0-241) 346.5 (162-399)   39.5 (0-218)     0 (0-23)    28.1 (19.5-50.5)    0.0 (-1.0-1.2)
alert                   0 (0-0) 391.5 (346-433)        0 (0-0)      0 (0-0)      9.3 (8.3-11.4)     0.0 (0.0-0.0)   pages 93.5 (58-140)
owner                23 (1-107)   365 (301-414)     23 (1-102)      0 (0-6)    25.2 (17.7-44.6)    0.0 (-2.3-0.4)   reassignments 120 (30-396)
backpressure           9 (0-73) 346.5 (162-399)   39.5 (0-218)     0 (0-23)    28.1 (19.5-50.5)    0.0 (-1.0-1.2)   told to wait 40 (4-210)
```

The default seed is a typical one, not a worst case. Seed 26 is the seed of 1 to 100 whose `queue` result, quietly given up, is closest to the median of the 100 (41; seed 26 has 42; ties go to the lowest seed). The first line of every output says so, and `--check` fails if it stops being true.

The range is wide. The team works close to what it can carry, and a queue near its limit is sensitive to luck: an absence on a Saturday, when one person is on, can leave a backlog that lasts into the week. On the worst seed, `queue` leaves 241 tickets quietly given up.

## The check

The script writes `tickets_queue.csv`, `tickets_alert.csv`, `tickets_owner.csv` and `tickets_backpressure.csv`, one row per ticket: the columns `giveup` reads (`task`, `outcome`, `actions`, `told`, `picked_up_hours`), plus `arrived`, `picked_by` and `happened`, which it ignores. Tickets the agent kept are finished, so the only way to be quietly given up here is a handoff nobody picked up in time. The same numbers from the tool:

```bash
cd ../..
python3 check.py giveup editions/tl-26-handoff/tickets_queue.csv --handoff-age 24
python3 check.py giveup editions/tl-26-handoff/tickets_alert.csv --handoff-age 24 --gate
python3 check.py giveup editions/tl-26-handoff/tickets_owner.csv --handoff-age 24
python3 check.py giveup editions/tl-26-handoff/tickets_backpressure.csv --handoff-age 24
```

Without `--handoff-age`, every handoff in these files counts as handed over and nothing is quietly given up. That is the gap this edition is about.

## Honest limits

- The rates are made up: the arrivals, the share handed over, the handling times, the own work and the absences. So is the team: one shape, five people, fixed shifts.
- The people follow simple rules. Real people cherry-pick easy tickets, swap shifts and stay late.
- The lead in `alert` is always free and does nothing else; a real lead paged 67 times at night in two weeks would not stay that way.
- `backpressure` estimates from the rota and average times, as a real agent could. It cannot see who is off sick.
- Every ticket the agent keeps is finished. Edition 25's ways of failing inside a run are left out, so this edition only measures what happens after a handoff.

## CI floor

`python3 handoff.py --check` fails if the numbers above, the 100-seed range and the typical seed included, stop coming out of the code (`published.json`), or if Little's law fails for any setup.
