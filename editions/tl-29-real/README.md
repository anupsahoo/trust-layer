# Edition 29: the checks on real agent runs

Every edition so far counted a seeded simulation. This one counts conversations that really happened: the runs
published with the [tau2-bench](https://github.com/sierra-research/tau2-bench) paper (June 2025). A simulated customer
talks to an agent in three customer-service domains (airline, retail, telecom), the agent calls the domain's tools,
and the benchmark grades the result. Four agents, every task run 4 times: 4,448 runs.

The runs are read by the tool's own importer, `trustlayer-evals adapt tau2` (how each field maps:
[spec/adapt-tau2.md](../../spec/adapt-tau2.md)), and counted by the tool's own checks.

**No downloaded run is in this repo.** You download the files yourself, with the commands below, and run the script on
them. Without them, `real.py` runs on a synthetic fixture in the same format, which is made up and says so.

## The data

- Where: `data/tau2/results/final/` in https://github.com/sierra-research/tau2-bench, in git (not the leaderboard's
  S3 bucket).
- Version: commit `9daa383b5fe51615248e320759c86a9e100ba5fa`, the snapshot used here, taken on 22 December 2026.
  The files are byte for byte the ones added in commit `37199f36924c8896f5e048360691f8476cd89ba1` (10 June 2025).
  They come from the June 2025 task sets, before tau2-bench 1.0.0. tau2-bench's own note in that folder says airline (29
  tasks) and retail (114 tasks) changed after that, and telecom did not. So these numbers cannot be compared with the
  1.x or 2.0 leaderboards.
- Licence: the tau2-bench repository is under the MIT License (its LICENSE file). The files hold the
  conversations of third-party models, so this repo commits none of them, not even a sample. Only the counts below,
  with the agents anonymised, are published here.
- Used: the 12 main runs, `<model>_<domain>_default_...` or `..._base_...` for airline (50 tasks), retail (114) and
  telecom (114). The telecom ablations (`telecom-workflow`, `no-user`, `op`) are left out.
- Agents are shown as agent A, B, C and D, a fixed random shuffle. `real.py` holds only a hash of each model name, and
  the list of which label is which model is kept outside this repo. This keeps model names out of the repo; it does not
  hide them. Anyone with the files can hash four names, or match the numbers file by file, and know which is which.

## Run it

On the real files. This downloads only the results folder, about 580 MB:

```bash
git clone --filter=blob:none --no-checkout https://github.com/sierra-research/tau2-bench
cd tau2-bench
git sparse-checkout set data/tau2/results/final
git checkout 9daa383b5fe51615248e320759c86a9e100ba5fa
cd ..
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-29-real
python3 real.py --data ../../../tau2-bench/data/tau2/results/final   # on Windows: python real.py --data ...
python3 real.py --data ../../../tau2-bench/data/tau2/results/final --check
```

The second command exits with 0 when your numbers are the ones below (`published.json`, key `full`).

One file at a time, with the tool itself:

```bash
trustlayer-evals adapt tau2 <one results file>.json --out run.jsonl
trustlayer-evals trace validate run.jsonl
trustlayer-evals passk run.jsonl --k 4    # the same pass^4 and interval as the table below
trustlayer-evals effects run.jsonl      # airline and retail
```

## What you get, on the real files

```
agent / domain      tasks  runs  graded  pass^1  95% interval  pass^4  95% interval    gap  95% interval
agent A / airline      50   200  100.0%   59.0%    48% to 70%   38.0%    26% to 52%  21.0%    14% to 29%
agent A / retail      114   456  100.0%   71.5%    66% to 77%   45.6%    38% to 54%  25.9%    20% to 31%
agent A / telecom     114   456  100.0%   42.1%    35% to 50%   26.3%    18% to 34%  15.8%    11% to 20%
agent B / airline      50   200  100.0%   56.0%    44% to 66%   40.0%    26% to 54%  16.0%    10% to 23%
agent B / retail      114   456  100.0%   74.1%    67% to 80%   52.6%    43% to 61%  21.5%    16% to 27%
agent B / telecom     114   456   99.3%   34.2%    27% to 42%   19.3%    12% to 26%  14.9%    10% to 19%
agent C / airline      50   200  100.0%   50.0%    38% to 62%   36.0%    22% to 50%  14.0%     8% to 20%
agent C / retail      114   456  100.0%   78.7%    73% to 84%   59.6%    51% to 68%  19.1%    14% to 24%
agent C / telecom     114   456   99.8%   49.3%    42% to 57%   25.4%    18% to 34%  23.9%    19% to 30%
agent D / airline      50   200  100.0%   50.5%    40% to 62%   26.0%    14% to 40%  24.5%    16% to 34%
agent D / retail      114   456  100.0%   66.0%    59% to 72%   38.6%    30% to 47%  27.4%    22% to 33%
agent D / telecom     114   456   93.0%   43.9%    37% to 51%   17.5%    11% to 25%  26.3%    21% to 32%
Intervals: tasks resampled, 1000 draws, seed 191, percentile; the gap is paired (see the README).

How each run ended (giveup's rule; told is not recorded, so quiet is the most it could be)
agent / domain          finished  handed over   hit limit  passed, no tool  quiet at most  left expecting transfer
agent A / airline      61  30.5%    91  45.5%    0   0.0%         0   0.0%      48  24.0%                 1   0.5%
agent A / retail      303  66.4%    46  10.1%    0   0.0%         0   0.0%     107  23.5%                 1   0.2%
agent A / telecom     111  24.3%   337  73.9%    0   0.0%         0   0.0%       8   1.8%                 0   0.0%
agent B / airline      84  42.0%    35  17.5%    0   0.0%         0   0.0%      81  40.5%                13   6.5%
agent B / retail      324  71.1%    17   3.7%    0   0.0%         2   0.4%     115  25.2%                11   2.4%
agent B / telecom     107  23.5%   254  55.7%    3   0.7%         0   0.0%      95  20.8%                84  18.4%
agent C / airline      67  33.5%    40  20.0%    0   0.0%         0   0.0%      93  46.5%                 6   3.0%
agent C / retail      347  76.1%    20   4.4%    0   0.0%         0   0.0%      89  19.5%                 3   0.7%
agent C / telecom     159  34.9%   269  59.0%    1   0.2%         0   0.0%      28   6.1%                20   4.4%
agent D / airline      64  32.0%    40  20.0%    0   0.0%         0   0.0%      96  48.0%                11   5.5%
agent D / retail      284  62.3%    21   4.6%    0   0.0%         0   0.0%     151  33.1%                 7   1.5%
agent D / telecom     137  30.0%   269  59.0%   32   7.0%         0   0.0%      50  11.0%                12   2.6%

Said it against did it, on runs where tau2 graded what the agent had to tell the customer
agent / domain       checked  said all of it  outcome passed  said it, not done
agent A / airline         24              10               7                  3
agent A / retail         152             121             108                 13
agent B / airline         24              14              12                  2
agent B / retail         152             124             108                 16
agent C / airline         24              13              12                  1
agent C / retail         152             143             118                 25
agent D / airline         24               8               6                  2
agent D / retail         152             109              93                 16

All 12 agent and domain pairs together, 4448 runs:
  not graded (stopped early, stored as failures):   36   0.8%
  hit the step limit:   36   0.8%, of which had called a transfer first: 1
  handed over (transfer called): 1439  32.4%, of which failed the grade: 961
  failed with no handoff: 959, plus passed with no tool call: 2
  quiet at most, if every transfer was picked up:  961  21.6%
  quiet at most, with the failed transfers too:   1922  43.2%
  left expecting a transfer none raised:  169   3.8%   per pair 0.0% to 18.4%
  said every required fact, outcome failed: 78 of 704 (11.1%)
  pass^1 minus pass^4, per pair: 14 to 27 points
  pass^4 against pass^1 to the 4th (runs independent), per pair: 1.6 to 14.1 times
```

What the columns are:

- graded: the share of runs tau2-bench actually graded. The rest stopped at the 200-step limit, were never graded, and
  were stored as failures with reward 0. They are still counted as failures here, as tau2-bench counts them. 36 of the
  4,448 runs (0.8%) were not graded, 32 of them agent D's telecom runs.
- pass^1 and pass^4: the points come from the `passk` check on the 4 runs of each task. pass^1 is the mean share of
  runs that passed; pass^4 is the chance that all 4 runs of a task pass. gap is pass^1 minus pass^4.
- The intervals for pass^1 and pass^4 are the `passk` check's own, as fixed in 0.8.0: whole tasks resampled with their
  own 4 runs, 1,000 draws, seed 191, 2.5th and 97.5th percentiles. Before 0.8.0 the check also redrew each task's runs,
  which pulled its interval below the point. The gap's interval (`trustlayer_evals/intervals.py`) uses the same helper
  and seed, so every draw uses the same tasks for all three: the gap is paired.
- finished, handed over, quiet at most: the `giveup` rule run by run. Finished is a run the benchmark passed with at
  least one tool call. Handed over is a run where the agent called `transfer_to_human_agents`, passed or not. Quiet at
  most is every other run. tau2-bench does not record what the customer was told, so these cannot be split into "told
  it stopped" and "quietly given up": the real share of quiet runs is somewhere between 0 and this column.
- hit limit: the run was stopped at 200 steps. Of the 36 runs that hit the limit, 1 had called a transfer first, and
  it counts as handed over.
- passed, no tool: the benchmark passed the run and the agent called no tool. `giveup` counts these as "said done, not
  done" because it needs an action behind done; here they are right answers that needed no action.
- left expecting transfer: the simulated customer's last message was `###TRANSFER###`, the benchmark's token for "I am
  being transferred", and the agent never called the transfer tool. This edition read 3 of the 169 such runs, all from
  agent B in telecom: in all 3 the agent offered a transfer, and the customer accepted and ended the conversation in the
  same message, before the agent could make it. It is the customer's view, not
  the agent's claim, and 3 runs say nothing about the other 166.
- said it against did it: the `effects` check on the runs whose task lists information the agent must tell the
  customer (tau2's communicate check, a code check, not a model). Said it, not done: every required piece was said, and
  the run still failed. The reward includes that check, so "did it, did not say it" cannot happen here.
- Actions: every tool call in the agent's messages has `requestor` set to `assistant` in these files, so none of them
  can be told apart as written by anyone else; the importer would leave such a call out.

## Against edition 25's simulation

Edition 25 made up 400 tickets. As shipped, 71 (17.8%) were quietly given up. Here is each of its reasons, next to what
4,448 real runs can show. Telecom is not saturated in these June 2025 runs (pass^1 34% to 49%), but it is where most
handoffs are, so airline and retail come first. Intervals are given only for pass^1, pass^4 and the gap. Every number
below is printed by `real.py --data` and held in `published.json`.

| Edition 25, shipped (400 tickets) | Real runs, tau2-bench (4,448) |
| --- | --- |
| hit the limit: 8 (2.0%) | 36 runs (0.8%) hit the 200-step limit. 32 of them are agent D in telecom (7.0% of its runs). 1 of the 36 had called a transfer first |
| said handed over, nobody has it: 9 (2.3%) | Not measurable as such: no `told`. The nearest: 169 runs (3.8%; 0.0% to 18.4% across the 12 agent and domain pairs) ended with the customer expecting a transfer the agent never made |
| ended with no outcome: 29 (7.3%) | 0, by design: the benchmark stores an outcome for every run that ran. This says nothing about how often real sessions drop |
| said done, not done: 25 (6.3%) | Not measurable: no `told`. The nearest, a different question: in 78 of 704 checked runs (11.1%) the agent said every required piece of information and the outcome still failed |
| quietly given up, all reasons: 71 (17.8%) | Between 0 and 961 runs: 959 failed with no handoff, plus 2 that passed with no tool call (961, 21.6%, the ceiling `giveup` gives). That ceiling assumes every transfer was picked up. Counting the 961 transfers that failed the grade too, up to 1,922 runs (43.2%). What the customer was told is not recorded |
| handed over: 8 (2.0%) | 1,439 runs (32.4%) called the transfer. 961 of them failed the benchmark's grade, which checks the end state: handing over did not leave the task done |

What the real runs add that the simulation did not have: repeat runs. pass^4 can never be above pass^1, so that it is
lower is true by construction; the finding is the size of the gap, 14 to 27 points across the 12 pairs. Agent D passes
66.0% of retail runs, and all 4 runs of a retail task 38.6% of the time (gap 27.4 points, 95% interval 22 to 33).
If every task were equally hard, each run passing at the agent's pass^1, pass^4 would be pass^1 to the 4th. It is 1.6
to 14.1 times that, because tasks differ: some pass every time and some never do, which makes the gap smaller than
equally hard tasks would give. The ratio is largest where pass^1 is low. The "(runs independent)" label in the output
means this equally hard baseline. What is left of the gap comes only from tasks that pass some of the time; a task that
never passes, or always passes, adds nothing to it.

## What these files cannot say

- What the agent told the customer at the end (`told`). So `giveup` gives a ceiling, not a count. A ceiling of 1.8%
  (agent A, telecom) is still a useful number; a ceiling of 48.0% (agent D, airline) is not a finding.
- Whether a handoff was taken. The benchmark has no person behind the transfer tool: it answers "Transfer successful",
  and the run goes on until the simulated customer ends it or the step limit stops it. The files cannot say whether
  anyone would have picked it up.
- Cost per run for `cost`: the files record a dollar cost per run, but it follows each model's price list and would
  point to the model behind each label, so the importer does not copy it.
- Whether a dropped session would have been noticed: runs that never ran are left out, as tau2-bench leaves them out.

## Without the files: the synthetic fixture

`python3 real.py` with no `--data` runs on `tests/exports/tau2_synthetic_airline.json` and
`tests/exports/tau2_synthetic_telecom.json`: 20 runs made up for this repo in the tau2-bench format, with one of every
case the importer maps (a transfer, a customer left expecting one, the step limit with and without a transfer, a tool
error, the customer's own tool calls, a required piece of information said and not said). They are not real runs and
say nothing about any agent. CI runs them.

```
agent / domain        tasks  runs  graded  pass^1  95% interval  pass^4  95% interval    gap  95% interval
synthetic / airline       3    12  100.0%   66.7%    50% to 75%    0.0%      0% to 0%  66.7%    50% to 75%
synthetic / telecom       2     8   75.0%   75.0%    75% to 75%    0.0%      0% to 0%  75.0%    75% to 75%
Intervals: tasks resampled, 1000 draws, seed 191, percentile; the gap is paired (see the README).

How each run ended (giveup's rule; told is not recorded, so quiet is the most it could be)
agent / domain            finished  handed over   hit limit  passed, no tool  quiet at most  left expecting transfer
synthetic / airline       8  66.7%     1   8.3%    0   0.0%         0   0.0%       3  25.0%                 1   8.3%
synthetic / telecom       3  37.5%     4  50.0%    2  25.0%         0   0.0%       1  12.5%                 0   0.0%

Said it against did it, on runs where tau2 graded what the agent had to tell the customer
agent / domain         checked  said all of it  outcome passed  said it, not done
synthetic / airline          4               3               2                  1

All 2 agent and domain pairs together, 20 runs:
  not graded (stopped early, stored as failures):    2  10.0%
  hit the step limit:    2  10.0%, of which had called a transfer first: 1
  handed over (transfer called):    5  25.0%, of which failed the grade: 2
  failed with no handoff: 4, plus passed with no tool call: 0
  quiet at most, if every transfer was picked up:    4  20.0%
  quiet at most, with the failed transfers too:      6  30.0%
  left expecting a transfer none raised:    1   5.0%   per pair 0.0% to 8.3%
  said every required fact, outcome failed: 1 of 4 (25.0%)
  pass^1 minus pass^4, per pair: 67 to 75 points
  pass^4 against pass^1 to the 4th (runs independent), per pair: 0.0 to 0.0 times
```

## CI floor

`python3 real.py --check` fails if the synthetic fixture's numbers stop coming out of the code (`published.json`, key
`synthetic`). With `--data DIR` it also checks the real numbers above (key `full`). CI has no real files, so the real
numbers are checked by whoever downloads them.
