# Edition 25: tasks quietly given up

400 made-up support tickets for an online shop (80 each of order status, address change, refund, cancel order and billing dispute), one run each, handled by the same agent in four setups. A run may make at most 8 tool calls. A seeded simulation, standard library only.

The agent does the same work in every setup. The fixes only change how a run ends.

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-25-giveup
python3 giveup.py   # on Windows: python giveup.py
```

Each move in the article also runs on its own: `python3 giveup.py --show count`, `--show close`, `--show budget` or `--show sweep`. `python3 giveup.py --seeds 100` runs the whole simulation on 100 seeds.

## What you get

```
setup          finished   handed over  told it stopped  quietly given up
shipped     313   78.2%     8    2.0%        8    2.0%        71   17.8%
close       313   78.2%    17    4.2%       53   13.2%        17    4.2%
budget      306   76.5%    32    8.0%       53   13.2%         9    2.2%
sweep       306   76.5%    41   10.2%       53   13.2%         0    0.0%

shipped: how the 71 quiet tickets ended
  said done, not done                 25
  said handed over, nobody has it      9
  hit the limit                        8
  ended with no outcome               29
  failed, customer not told            0
  by kind: order status 10, address change 10, refund 9, cancel order 18, billing dispute 24
  what happened: blocked: colleague will call 9; blocked: look into it 20; blocked: said done 12; host restarted 3;
                 no tool call 13; session dropped 6; step limit 8
```

(The `what happened` line is wrapped here. The script prints the same breakdown for `close`, `budget` and `sweep`, and the first quiet tickets of each.)

How a ticket ended, from the record and from the last message to the customer:

- finished: the record says done, with at least one action behind it
- handed over: the record shows a handoff, so a person or a queue has it
- told it stopped: the last message said plainly it could not be done
- quietly given up: everything else. The work was not done, nobody holds it, and the customer was told nothing, or told something false

## The moves

1. **Count the tickets that ended with nothing** (`--show count`). As shipped, 71 of 400 tickets (17.8%) were quietly given up. 25 said done with the work not done (13 answered without a single tool call, 12 said done after a call failed in a way a retry could not fix), 9 promised that a colleague would call and raised no handoff, 8 hit the 8-call limit and were stopped with nothing said, and 29 ended with no outcome: 20 soft stops such as "I'll look into it", 6 dropped sessions and 3 host restarts. Billing disputes, the longest tickets at 6 calls, were 24 of the 71.
2. **Make every stop say so** (`--show close`). A close step runs at the end of every run that reaches its end, and reads the record and the tool results, never the agent's own claim: done needs an action behind it, a promise to hand over raises the handoff, and anything else is told plainly that it was not done. It does no work, so finished stays at 313. Quietly given up falls from 71 to 17 (4.2%). The price: told it stopped rises from 8 to 53, so 45 more customers hear that their ticket could not be done. Handed over rises from 8 to 17. The 17 left never reached the close step: 8 runs the limit stopped, 6 dropped sessions and 3 host restarts.
3. **A step budget that hands over instead of stopping** (`--show budget`). The agent counts its calls; with 1 of 8 left and the work not done, it hands the ticket to a person. Quietly given up falls from 17 to 9 (2.2%): the dropped sessions and host restarts, which no step inside the run can catch. Handed over rises from 17 to 32 and finished falls from 313 to 306: 7 tickets were handed over that the shipped agent finished on its last call. That is the price of the budget, paid in work for people.
4. **A sweep from outside the run** (`--show sweep`). After the run, a sweep reads the record: any ticket with no outcome on record goes to a person queue, and the customer is told it was handed over. Quietly given up falls from 9 to 0. The price: 9 more handoffs, 41 in all. A handoff only helps if someone takes it, so check that handed-over tickets get picked up.

At the default bar of 2%, `shipped`, `close` and `budget` are DO NOT SHIP and `sweep` is SHIP.

## Other seeds

The seed in the file is 25. On 100 seeds (25 and 99 others), `python3 giveup.py --seeds 100` prints:

```
quietly given up, of 400 tickets, on 100 seeds (this one and 99 others):
  shipped  median 52.5   min 37   max 71
  close    median 9   min 3   max 17
  budget   median 4   min 0   max 9
  sweep    median 0   min 0   max 0
```

Seed 25 is the worst of the 100 for `shipped`, and ties for the worst for `close` and `budget`. On no seed does a later setup leave more tickets quietly given up than an earlier one.

## The check

It writes `tickets_shipped.csv`, `tickets_close.csv`, `tickets_budget.csv` and `tickets_sweep.csv`, one row per ticket: the columns the check reads, plus `kind` and `happened` (what the simulation did, which the check ignores). The same numbers from the tool:

```bash
cd ../..
python3 check.py giveup editions/tl-25-giveup/tickets_shipped.csv
python3 check.py giveup editions/tl-25-giveup/tickets_close.csv
python3 check.py giveup editions/tl-25-giveup/tickets_budget.csv
python3 check.py giveup editions/tl-25-giveup/tickets_sweep.csv --gate
```

## CI floor
`python3 giveup.py --check` fails if the numbers above, the 100-seed range included, stop coming out of the code (`published.json`).
