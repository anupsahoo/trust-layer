# Edition 24: the cost of reliability

120 made-up tasks that need 1, 3 or 5 tool calls in a row, 10 runs each, in two setups of the same agent. Prices in rupees, made up. A seeded simulation, standard library only.

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-24-cost
python3 cost.py   # on Windows: python cost.py
```

## What you get

```
120 tasks, 10 runs each, k = 3. Prices in rupees, made up.

setup      one run  pass@1  per solved  pass^3  per reliably solved  spend lost
lean         ₹2.77   84.7%       ₹3.27   62.6%                ₹4.42       48.8%
careful      ₹4.61   96.3%       ₹4.79   89.3%                ₹5.16       14.2%

lean, by tools in the chain
  1 tool   one run ₹0.90   per solved ₹0.93   pass^3 89.2%   per reliably solved ₹1.01   share of the spend lost 2.4%
  3 tools  one run ₹2.82   per solved ₹3.36   pass^3 60.2%   per reliably solved ₹4.69   share of the spend lost 28.4%
  5 tools  one run ₹4.58   per solved ₹6.21   pass^3 38.3%   per reliably solved ₹11.97   share of the spend lost 69.2%
  the 5 tasks that lose the most: T5-16 (1.5%), T5-08 (1.3%), T5-27 (1.3%), T5-39 (1.2%), T5-18 (1.2%)

careful, by tools in the chain
  1 tool   one run ₹1.49   per solved ₹1.50   pass^3 97.0%   per reliably solved ₹1.54   share of the spend lost 2.2%
  3 tools  one run ₹4.75   per solved ₹4.96   pass^3 88.1%   per reliably solved ₹5.39   share of the spend lost 29.3%
  5 tools  one run ₹7.60   per solved ₹8.08   pass^3 83.0%   per reliably solved ₹9.16   share of the spend lost 68.5%
  the 5 tasks that lose the most: T5-32 (1.1%), T5-40 (0.9%), T5-38 (0.8%), T3-12 (0.7%), T5-02 (0.6%)
```

- cost per solved task = the average cost of one run / pass@1
- cost per reliably solved task = the average cost of one run / pass^3
- spend lost = the share of the spend that bought no reliable result, sum over tasks of (cost of one run x (1 - pass^3)) / sum of (cost of one run)

It writes `runs_lean.csv` and `runs_careful.csv`, one row per run. The same numbers from the tool:

```bash
cd ../..
python3 check.py cost editions/tl-24-cost/runs_lean.csv --k 3 --bar 5.00
python3 check.py cost editions/tl-24-cost/runs_careful.csv --k 3 --bar 5.00
```

## CI floor
`python3 cost.py --check` fails if the numbers above stop coming out of the code (`published.json`).
