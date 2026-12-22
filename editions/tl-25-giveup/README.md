# Edition 25: tasks quietly given up

400 made-up support tickets for an online shop (80 each of order status, address change, refund, cancel order and billing dispute), one run each, handled by the same agent in three setups. A run may make at most 8 tool calls. A seeded simulation, standard library only.

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-25-giveup
python3 giveup.py   # on Windows: python giveup.py
```

Each move in the article also runs on its own: `python3 giveup.py --show count`, `--show close` or `--show budget`.

## What you get

```
setup          finished   handed over  told it stopped  quietly given up
shipped     313   78.2%     8    2.0%        8    2.0%        71   17.8%
close       323   80.8%    18    4.5%       48   12.0%        11    2.8%
budget      316   79.0%    33    8.2%       48   12.0%         3    0.8%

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

(The `what happened` line is wrapped here. The script prints the same breakdown for `close` and `budget`, and the first quiet tickets of each.)

How a ticket ended, from the record and from the last message to the customer:

- finished: the record says done, with at least one action behind it
- handed over: the record shows a handoff, so a person or a queue has it
- told it stopped: the last message said plainly it could not be done
- quietly given up: everything else. The work was not done, nobody holds it, and the customer was not told

## The three moves

1. **Count the tickets that ended with nothing** (`--show count`). As shipped, 71 of 400 tickets (17.8%) were quietly given up. 25 said done with the work not done (13 answered without a single tool call, 12 said done after a call failed in a way a retry could not fix), 9 promised that a colleague would call and raised no handoff, 8 hit the 8-call limit and were stopped with nothing said, and 29 ended with no outcome: 20 soft stops such as "I'll look into it", 6 dropped sessions and 3 host restarts. Billing disputes, the longest tickets at 6 calls, were 24 of the 71.
2. **Make every stop say so** (`--show close`). A close step runs at the end of every run and reads the record: done needs an action behind it, a promise to hand over raises the handoff, and anything else is told plainly that it was not done. Quietly given up falls from 71 to 11 (2.8%). Told it stopped rises from 8 to 48 and handed over from 8 to 18. The 11 left are the 8 runs the limit stopped before the close step could run, and the 3 runs lost to a host restart. 10 of the 11 are billing disputes.
3. **A step budget that hands over instead of stopping** (`--show budget`). The agent counts its calls; with 1 of 8 left and the work not done, it hands the ticket to a person. Quietly given up falls from 11 to 3 (0.8%), the host restarts, which no step inside the run can catch. Handed over rises from 18 to 33 and finished falls from 323 to 316: 7 tickets were handed over that the shipped agent finished on its last call. That is the price of the budget, paid in work for people.

At the default bar of 2%, `shipped` and `close` are DO NOT SHIP and `budget` is SHIP.

It writes `tickets_shipped.csv`, `tickets_close.csv` and `tickets_budget.csv`, one row per ticket: the columns the check reads, plus `kind` and `happened` (what the simulation did, which the check ignores). The same numbers from the tool:

```bash
cd ../..
python3 check.py giveup editions/tl-25-giveup/tickets_shipped.csv
python3 check.py giveup editions/tl-25-giveup/tickets_close.csv
python3 check.py giveup editions/tl-25-giveup/tickets_budget.csv --gate
```

## CI floor
`python3 giveup.py --check` fails if the numbers above stop coming out of the code (`published.json`).
