# Edition 26: a handoff nobody picked up

Two weeks of made-up support tickets for an online shop, the world of edition 25. The agent finishes most tickets and hands the rest to a small team of people. Edition 25 counted a handoff as fine the moment it was raised. This edition asks whether anyone picked it up, and what changes that. A seeded simulation, standard library only.

The finding, on 100 seeds: **priority and capacity, not labels.** Doing handoffs before other work cut the quietly given up from a median of 41 to 7, at a price paid by everything else the team does. Naming an owner, on top of the same priority, did worse than priority alone on 98 seeds of 100. A lead on call cleared almost all of them by adding capacity: about 45 hours of work and 78 night pages in two weeks. Telling customers the wait changed what they knew, not how long they waited.

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-26-handoff
python3 handoff.py   # on Windows: python handoff.py
```

Each setup also runs on its own: `python3 handoff.py --show queue`, `--show first`, `--show owner`, `--show alert` or `--show backpressure`. `python3 handoff.py --seeds 100` runs the whole simulation on seeds 1 to 100.

## The world

- **Tickets.** 14 days, Monday to Sunday twice. Tickets arrive each hour at random (Poisson), about 140 on an average day: busiest in the evening, quiet from midnight to 06:00, most on Monday and fewer at the weekend. The agent hands 1 in 5 to a person. On the default seed: 1,963 tickets and 361 handoffs.
- **The team.** Five people. On weekdays two work 07:00 to 15:00 and two work 14:00 to 22:00; at the weekend one person works 09:00 to 17:00. Nobody works at night. Each shift a person may not come in (4%).
- **Their own work.** Everyone also has work addressed to them by name, such as email and phone tickets: about 4 items a shift. What comes first, own work or handoffs, is what the setups change.
- **Times.** A handoff takes a person 10 minutes plus a random wait with a mean of 25. Own items take the same.
- **Picked up** means a named person started on the handoff. A name on a ticket nobody opens is not a pickup.
- **The reading.** The record is read 24 hours after the last ticket arrives, so every handoff had at least the full bar. A handoff still open then is "never" picked up in the record. After the reading the team works on until every handoff is picked up: those pickups are not in the record, but they give every handoff its true wait.

Every ticket and every staff shift draws its random numbers once, so the five setups face the same arrivals, handling times, absences and own work. The lead's days are drawn after the team's, so adding a lead changes no one else's luck.

## The bar: 24 hours

A handoff is in time when a person starts on it within 24 hours (`trustlayer-evals giveup --handoff-age 24`). The hours are clock hours, because the customer waits in clock hours. Nobody is on shift from 22:00 to 07:00, so a bar of 8 hours would count most evening handoffs late by design, whatever the team did. 24 hours means "a person by this time tomorrow": it covers a night, and it is a promise a shop can make on its contact page. A handoff picked up at exactly 24 hours is in time.

## The five setups

1. **`queue`**: a shared queue with no owner and no alert. A person does their own work first and takes the oldest handoff when their own list is empty. This is what "handed over" means today.
2. **`first`**, the control: the same shared queue, nobody named, but a person takes the oldest handoff before their own work.
3. **`owner`**: each handoff is assigned when it is made to a named person on shift, round robin, with 4 hours to pick it up. It sits in their own list, worked by deadline (own items have 8 hours). If nobody is on shift it goes to a person on the next shift. A person who leaves with handoffs not started, or does not come in, passes them on; passing one to the same person on their next shift is not counted as a reassignment. `owner` changes two things against `queue`: a name, and handoffs ahead of own work. `first` changes only the second, so `owner` against `first` is what the name adds.
4. **`alert`**: `queue`, and a lead is paged when a handoff has had no owner for 8 hours. The lead is on the rota: a weekday shift from 09:00 to 17:00 with their own work, a 4% chance of being off sick on any day (pages then wait for the next day), and on call at every other hour, starting on a page 20 minutes after it arrives by day and 60 minutes at night. Paged handoffs come before the lead's own work. The lead's hours on handoffs are capacity the team did not have, and they are the price, with the pages.
5. **`backpressure`**: `queue`, and the agent looks at it first. When more handoffs wait than the team can clear in the next 24 hours (from the rota and the average times; it cannot know who will be off), it tells the customer the wait it expects, worked out the same way, and hands over as usual. The record keeps told `handoff` and the wait told in its own column, `told_wait_hours`. Nothing about the queue changes, so neither does the check's count.

## What you get (seed 26)

```
Made up: a seeded simulation. Seed 26 is a typical seed: of seeds 1 to 100, its queue result is the closest to their median.
1963 support tickets over 14 days; the agent handed 361 to a team of 5. A handoff counts when a person starts on it within 24 hours.

setup         handoffs  in time  late  never  median h  p95 h  p95 all   quietly given up
queue              361      319    42      0       2.6   28.0     28.0      42   2.1% of all
first              361      360     1      0       0.6   19.7     19.7       1   0.1% of all
owner              361      338    23      0       1.4   24.7     24.7      23   1.2% of all
alert              361      361     0      0       0.8    9.6      9.6       0   0.0% of all
backpressure       361      319    42      0       2.6   28.0     28.0      42   2.1% of all

queue: late or never picked up, raised on a Saturday or Sunday: 41 of 42
```

(Shortened: the script also prints what each setup costs on this seed, and one Little's law line per setup.) One seed is one fortnight. The numbers to quote are the 100-seed ones below.

## On 100 seeds

`python3 handoff.py --seeds 100` prints the median and the min to max over seeds 1 to 100. "Against first" is the paired difference in quietly given up, seed by seed, the setup minus the control.

| setup | quietly given up | seeds over the 2% bar | against `first` | fewer / same / more than `first` | p95 of all, true waits (h) |
|---|---|---|---|---|---|
| `queue` | 41 (0 to 241) | 52 of 100 | +28.5 (+0 to +222) | 0 / 3 / 97 | 28.5 (19.5 to 50.7) |
| `first` | 7 (0 to 59) | 3 of 100 | control | | 21.3 (14.5 to 43.2) |
| `owner` | 23 (1 to 107) | 24 of 100 | +15 (-3 to +88) | 2 / 0 / 98 | 25.2 (17.7 to 44.6) |
| `alert` | 0 (0 to 8) | 0 of 100 | -7 (-59 to +3) | 71 / 27 / 2 | 10.0 (9.0 to 20.7) |
| `backpressure` | 41 (0 to 241) | 52 of 100 | +28.5 (+0 to +222) | 0 / 3 / 97 | 28.5 (19.5 to 50.7) |

The prices, 100-seed medians (min to max):

| setup | price |
|---|---|
| `queue` | own work waits 20 minutes (12 to 32) |
| `first` | own work waits 97 minutes (25 to 1,288) |
| `owner` | own work waits 199 minutes (41 to 1,307); 111 reassignments (29 to 366) |
| `alert` | 97 pages (59 to 140), 77.5 of them at night (54 to 119); the lead adds 44.6 hours of work on handoffs (23.7 to 67.6). Own work waits 15 minutes (7 to 23.5) |
| `backpressure` | 40 customers told the wait (4 to 210); on seed 26 the wait told was off by 0.72 hours on average |

What the table says:

- **`queue` misses the bar on 52 seeds of 100.** The late handoffs are the weekend's: on seed 26, 41 of the 42 were raised on a Saturday or Sunday, when one person works, and waited for Monday.
- **Priority does most of the work.** `first` only moves handoffs ahead of own work, and quietly given up falls from a median of 41 to 7. Over the bar on 3 seeds of 100. The price is the team's own work: its median wait goes from 20 minutes to 97, and on the worst seed to more than 21 hours. The handoffs were not saved; the waiting moved to other customers.
- **A name adds nothing here, and costs.** `owner` beats `queue`, but only because it also puts handoffs first. Against `first`, which does the same without names, it leaves more quietly given up on 98 seeds of 100 (median +15). A handoff named to a person waits for that person, even when someone else is free; pooled work does not. It also costs 111 reassignments and a 199-minute median wait on own work. In this model, an owner is a label: what helped was the priority that came with it.
- **Capacity clears it.** `alert` is over the bar on no seed, and fewer than `first` on 71. It does this with a lead who works 44.6 hours on handoffs in two weeks, more than a full extra week of one person, and is paged 77.5 times at night. That is a sixth person, paid for in sleep.
- **Backpressure changes what the customer knows, not the wait.** The pickups are exactly those of `queue`, so `giveup --handoff-age 24` counts the same handoffs as quietly given up. On seed 26, 20 customers were told the wait, 19 of them for handoffs that were then late, and the wait told was off by 0.72 hours on average. It is a fix for honesty, not for the queue. Whether a customer told the true wait is still "quietly" given up is a choice of definition: the check counts told `handoff` with a late pickup as quiet, and this edition does not change that.

## p95, and the handoffs never picked up

The check reports the median and p95 pickup age of the handoffs picked up by the reading, and says how many were never picked up and left out: the file has no age for them, and the check does not make one up. A p95 over the picked-up handoffs alone leaves out exactly the worst ones. The simulation knows every handoff's true wait, because the team works on until the queue is empty, so it also prints `p95 all`, over every handoff.

On seed 26 nothing was left open, so the two are the same. Across the 100 seeds the difference reaches 7.3 hours for `queue` and `backpressure` (median 0.0, min -0.9) and 1.8 hours for `owner`. It can be slightly negative because the two percentiles are taken over different sets. Read the never count next to any p95.

## Little's law

For each setup the script checks Little's law: the average number of handoffs waiting equals the rate they arrive times the average wait. The average number waiting is measured from the queue itself as the simulation runs; the rate and the wait come from each handoff's own times. The window runs from the first arrival until every handoff is picked up, so it is empty at both ends, and there the law is exact (Little, 2011). On seed 26: `average handoffs waiting 8.91 = 1.003 an hour x 8.88 hours average wait (8.91)` for `queue`. The tolerance is one part in a billion, rounding only: in this window the law is an identity, so any larger gap is a bug in the queue's bookkeeping.

## The typical seed

The default seed is a typical one, not a worst case. Seed 26 is the seed of 1 to 100 whose `queue` result, quietly given up, is closest to the median of the 100 (41; seed 26 has 42; ties go to the lowest seed). The first line of every output says so, and `--check` fails if it stops being true.

The range is wide. The team works close to what it can carry, and a queue near its limit is sensitive to luck: an absence on a Saturday, when one person is on, can leave a backlog that lasts into the week.

## The check

The script writes `tickets_queue.csv`, `tickets_first.csv`, `tickets_owner.csv`, `tickets_alert.csv` and `tickets_backpressure.csv`, one row per ticket: the columns `giveup` reads (`task`, `outcome`, `actions`, `told`, `picked_up_hours`), plus `arrived`, `picked_by`, `told_wait_hours` and `happened`, which it ignores. Tickets the agent kept are finished, so the only way to be quietly given up here is a handoff nobody picked up in time. The same numbers from the tool:

```bash
cd ../..
python3 check.py giveup editions/tl-26-handoff/tickets_queue.csv --handoff-age 24
python3 check.py giveup editions/tl-26-handoff/tickets_first.csv --handoff-age 24 --gate
python3 check.py giveup editions/tl-26-handoff/tickets_owner.csv --handoff-age 24
python3 check.py giveup editions/tl-26-handoff/tickets_alert.csv --handoff-age 24 --gate
python3 check.py giveup editions/tl-26-handoff/tickets_backpressure.csv --handoff-age 24
```

Without `--handoff-age`, every handoff in these files counts as handed over and nothing is quietly given up. That is the gap this edition is about.

## Honest limits

- The rates are made up: the arrivals, the share handed over, the handling times, the own work and the absences. So is the team: one shape, five people, fixed shifts.
- The people follow simple rules. Real people cherry-pick easy tickets, swap shifts and stay late. A real owner may also know the customer, which this model gives no credit for.
- The lead's answer times (20 minutes by day, 60 at night) are made up, and the model does not tire them.
- `backpressure` estimates from the rota and average times, as a real agent could. It cannot see who is off sick.
- Every ticket the agent keeps is finished. Edition 25's ways of failing inside a run are left out, so this edition only measures what happens after a handoff.

## CI floor

`python3 handoff.py --check` fails if the numbers above, the 100-seed table and the typical seed included, stop coming out of the code (`published.json`), or if Little's law fails for any setup.
