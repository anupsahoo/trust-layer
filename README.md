# The Trust Layer

[![CI](https://github.com/anupsahoo/trust-layer/actions/workflows/ci.yml/badge.svg)](https://github.com/anupsahoo/trust-layer/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/trustlayer-evals.svg?color=14213d)](https://pypi.org/project/trustlayer-evals/)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-14213d.svg)](https://github.com/anupsahoo/trust-layer/blob/main/LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-fca311.svg)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-14213d.svg)

**Your agent passed once. Would it pass five times in a row?**

Runnable checks for agent reliability. Every number in every edition of [The Trust Layer](https://www.linkedin.com/newsletters/the-trust-layer-7470785250013388800/) comes out of a script in this repo, and the same checks run on your own agent's logs.

## Try it in one minute

```bash
pip install trustlayer-evals

# 1. the team check on sample data built into the tool, no files needed
trustlayer-evals demo

# 2. an example team.csv to fill in, with every column explained
trustlayer-evals init team

# 3. your result, plus one page to share
trustlayer-evals team team.csv --report team.html
```

![trustlayer-evals demo](https://raw.githubusercontent.com/anupsahoo/trust-layer/main/assets/check_demo.svg)

The demo is sample data, not your agent. It shows the trap the `team` check catches: every agent's own test passed, and the customer still got the wrong result. Type `trustlayer-evals` on its own to see every check, and `trustlayer-evals --version` to see which version you have.

## Scan a folder

Point it at a log file or a folder of logs. It works out what each file is, runs every check that can run on it with the default bars, and prints one line per file and check, then one verdict.

```bash
trustlayer-evals scan logs/
```

```
scan of samples: 15 files
answers.csv              csv         calibrate  did not pass    most oversure group +43 points   DO NOT TRUST THE NUMBER YET
approvals.csv            csv         approvals  did not pass    approved 97.8%, catch rate 23 of 60 planted caught (38.3%)   THE REVIEW IS A RUBBER STAMP
audit.csv                csv         audit      did not pass    record wrong 3 of 100 (3.0%, 95% interval 1.0% to 8.5%)   DO NOT TRUST THE RECORD
build_samples.py         -           -          skipped, scan reads .csv, .json, .jsonl, .ndjson files
cost.csv                 csv         passk      did not pass    pass^3 62.6%   DO NOT SHIP
cost.csv                 csv         cost       no bar          cost per reliably solved task 4.42 (pass^3 62.6%)
...
14 checks ran, 12 did not pass
1 ran with no bar: numbers only, neither a pass nor a fail
verdict: 12 OF 14 CHECKS DID NOT PASS
```

- A CSV, or flat JSON Lines, feeds every check whose columns it has (see the table below).
- A trace feeds `passk`, `effects` and `team`, as far as its events allow. It feeds `giveup` only when its lines say how runs ended (`told` or `ended`), because without them every run would look given up.
- An OpenTelemetry, Phoenix, Langfuse or LangSmith export is turned into a trace in a temporary folder, as `adapt` would, and read as a trace. Nothing is written next to your files.
- A file it cannot read gets one line saying why. A check that cannot run says why too, is never counted as a pass, and the verdict line says how many could not run.
- Each check prints the same numbers it prints when run on its own. Files are read in name order.
- `cost` has no default bar, so without a policy bar scan runs it without one: it reports the numbers and is neither a pass nor a fail.
- `approvals` on a log with no planted rows is the same: no bar can apply, so it is numbers only, neither a pass nor a fail.

`--policy trustlayer.json` takes every check's bars from a release policy, passed to each check as its own `--policy`, so a check prints the verdict it would print alone with that policy. With no flag, scan uses `trustlayer.json` in the current folder when there is one, and says so in one line: `bars from trustlayer.json`. A policy that cannot be read stops the scan with its error and exit code 2. With a policy bar for `cost`, cost gets a real verdict instead of numbers only.

`--recursive` also reads the folders inside the folder. `--json` prints every result as one JSON object, keys sorted, with each check's own `--json` object under `result`. `--gate` exits with code 1 when a check did not pass or could not run, as in `gate`: a missing log is never a pass. Without it the exit code is 0. Either way it is 2 when no check could run at all.

## Check your own agent

`trustlayer-evals init <check>` writes an example file for any check below, explains each column in plain words, and prints the command to run next. It never overwrites a file you already have.

Or clone it and try the samples first:

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer
python3 check.py passk samples/runs.csv   # on Windows: python check.py ...
```

`python3 check.py` and `trustlayer-evals` are the same tool. It reads logs you already have, from any framework or language. Python 3.10 or newer, no dependencies, no API key, and the checks open no network connection. (A separate, opt-in [usage sharing](https://github.com/anupsahoo/trust-layer/blob/main/TELEMETRY.md) exists; it is off by default and the checks never use it.)

| Check | The question | Columns your CSV needs | From edition |
| --- | --- | --- | --- |
| `passk` | Does the agent pass every time, or only once? | `task`, `passed`, one row per run. Optional `group` | 19 |
| `judge` | Does the judge agree with a human, beyond luck? | `human`, `judge`, one row per graded item | 17 |
| `effects` | Did the agent do it, or only say it? | `task`, `text_pass`, `effect_pass` | 18 |
| `team` | Every agent passed. Was the customer right? | `task`, `outcome_pass`, `agent_evals_pass`, `handoff_complete`, `actions`. Optional `baseline_pass` | 20 |
| `drift` | Did one topic get worse while the average held? | `week`, `slice`, `passed`, one row per question per week | 21 |
| `calibrate` | When it says it is sure, is it right? | `confidence` (0 to 100), `passed` | 22 |
| `cost` | What does one reliably solved task cost, and which tasks eat the spend? | `task`, `passed`, `cost`, one row per run. Optional `group` | 24 |
| `giveup` | Which tasks ended with nothing done, and nobody told the customer? | `task`, `outcome`, `actions`, `told`, one row per task or per run. Optional `hit_limit`, and `picked_up_hours` for `--handoff-age` | 25, 26 |
| `approvals` | Does the person who approves read the request, or approve everything? | `request`, `decision`, `seconds`, one row per approval request. Optional `planted`, `position` | 27 |
| `audit` | How often is the record's status label wrong? | `item`, `recorded`, `verified`, one row per item checked by hand or against another system | 28 |
| `gate` | Can we ship? Runs every check on your list | A JSON list, see [`samples/release.json`](https://github.com/anupsahoo/trust-layer/blob/main/samples/release.json) | 23 |

Extra columns are ignored. Pass columns take 1 or 0, true or false, pass or fail. Each check has a working sample in [`samples/`](https://github.com/anupsahoo/trust-layer/tree/main/samples).

### What each one prints

![python3 check.py passk samples/runs.csv](https://raw.githubusercontent.com/anupsahoo/trust-layer/main/assets/check_passk.svg)

**passk** counts the same runs three ways. pass@1 is the chance one run works. pass@k is the chance at least one of k runs works. pass^k is the chance all k runs work, which is what a customer who comes back feels. `--k 5` changes k, `--bar 0.80` changes the release bar. Add a `group` column, for example the number of tools a task needs, and it prints one line per group before the total. The 95% interval on pass^k resamples whole tasks, each with its own runs, 1,000 times (seed 191, so it prints the same on every machine), and reads the 2.5th and 97.5th percentiles.

**judge** prints the table of human against judge, the agreement, the agreement luck alone would give, and Cohen's kappa. A judge that says "good" to everything can agree with the human 80% of the time and still have a kappa of 0.00:

![python3 check.py judge samples/labels_tone_judge.csv](https://raw.githubusercontent.com/anupsahoo/trust-layer/main/assets/check_judge.svg)

Add `--interval` to also see how much kappa could move if the labelled items were drawn again: a 95% percentile bootstrap interval from 2,000 resamples of whole items, as in edition 17. Resamples where kappa is undefined are skipped. It is seeded, so it prints the same on every machine; `--seed 17` is the default. The bar and `--gate` still use kappa itself. On the rubric sample the line reads `kappa 0.93   95% interval 0.72 to 1.00`.

**effects** counts the tasks where the reply looked right and the system of record says nothing happened.

**team** shows how many wrong results passed every agent's own test, and whether they had a repeated action or a gap in a handoff.

**drift** compares each topic with its own first three weeks, using the control rules hospital labs use. It flags a pattern, not one bad week.

**calibrate** groups answers by how sure the agent said it was. A group under 30 answers is shown but not judged.

**cost** puts a price on pass^k. Cost per reliably solved task is the average cost of one run divided by the share of tasks that pass all k runs, so failed runs and retries are paid for by the tasks that come out right every time. It prints that next to the usual cost per solved task (the same sum with pass@1), the share of the spend that bought no reliable result, and the tasks that lost the most. The `cost` column is what one run cost, retries included, as a plain number in one unit, for example rupees. `--k 5` changes k (default 3). `--bar 5.00` sets the most one reliably solved task may cost and prints a verdict; there is no default bar, because only you know your prices, so `--gate` needs `--bar`. Add a `group` column and it prints one line per group, with each group's share of the spend lost. The sample [`samples/cost.csv`](https://github.com/anupsahoo/trust-layer/blob/main/samples/cost.csv) is made up: 120 tasks from the seeded simulation in edition 24, with prices in rupees.

```bash
python3 check.py cost samples/cost.csv --k 3 --bar 5.00
```

**giveup** counts the tasks an agent quietly gave up: the work was not done, nobody holds it, and the customer was not told it stopped. Each row says how a task ended in two places. `outcome` is what the system of record shows: `done`, `failed`, `handoff` (a person or a queue has it) or `none` (nothing was recorded). `told` is what the last message told the customer, in the same words: `done`, `failed` (it cannot be done), `handoff` (someone else will take it) or `none` (no closing message, or a soft stop such as "I'll look into it"). `actions` is how many things the agent did for the task: tool calls, records written, a handoff raised. An empty `outcome` or `told` is `none`. A task is fine when it finished (outcome `done` with at least one action), was handed over (outcome `handoff`), or stopped and said so (told `failed`). Every other task is quietly given up, with the first reason that applies: said done, not done; said handed over, nobody has it; hit the limit (the optional `hit_limit` column is 1 when a step, turn or time limit stopped the run); ended with no outcome; failed, customer not told. It prints how many tasks ended each way, the reasons, and the quiet tasks, worst first when a task has more than one run. `--bar 0.02` is the most share of tasks that may be quietly given up (default 0.02, one task in 50). The bar is low because an honest failure reaches a person and a quiet one reaches nobody: the customer waits for something that will never come, and the team does not know to look. The sample [`samples/giveup.csv`](https://github.com/anupsahoo/trust-layer/blob/main/samples/giveup.csv) is made up: 400 support tickets from the seeded simulation in edition 25, the agent as shipped.

```bash
python3 check.py giveup samples/giveup.csv --bar 0.02
```

**A handoff nobody picked up.** By default a handoff counts as handed over the moment it is raised. A handoff in a queue nobody drains is the same failure, so `--handoff-age 24` counts one only when a named person took ownership of it within 24 hours. It reads the optional column `picked_up_hours`: hours from the handoff until a named person took it, empty if nobody did. The column is read only with the flag; without the column the flag stops with exit code 2 and says so, and a cell that is not a number of 0 or more stops it with the row number. A handoff picked up at exactly the limit is in time. A handoff picked up later, or never, goes through the usual reasons (told `failed` is still told it stopped, told `done` is still said done, not done, and a run that hit the limit says so); if none applies it is quietly given up with one more reason: handed over, nobody picked it up. With the flag it also prints the handoffs picked up in time, late and never, and the median and 95th percentile pickup age of the ones that were picked up. The 95th percentile is the nearest rank: sorted, the value at rank ceil(0.95 n). Both leave out the handoffs never picked up, because the file has no age for them and the check does not make one up; the output says how many were left out, so read the never count next to them. `--json` adds `handoff_age`, `handoffs`, `handoffs_in_time`, `handoffs_late`, `handoffs_never`, `picked_up_median_hours` and `picked_up_p95_hours`, only when the flag is used. In a policy the flag is `"handoff-age"` under `giveup`. `trend` keeps runs with a different `--handoff-age`, or none, apart. `trustlayer-evals init giveup-handoff` writes an example. The files in [`editions/tl-26-handoff`](editions/tl-26-handoff) are made up: two weeks of handoffs from the seeded simulation in edition 26.

```bash
python3 check.py giveup editions/tl-26-handoff/tickets_queue.csv --handoff-age 24
```

In a trace, a task run with no `outcome` line is outcome `none`; an outcome's optional `ended` field (`done`, `failed` or `handoff`) says how it ended, and without it `passed` true is `done` and false is `failed`. `told` comes from the optional `told` field of the run's last `reply` line (no reply line is `none`), `actions` counts every `action` line, and any line with `"hit_limit": true` sets `hit_limit`. With `--handoff-age`, every outcome with `ended` `handoff` needs `picked_up_hours`, a number or `null` for never. See [spec/trace-v1.md](spec/trace-v1.md).

**approvals** asks whether a person in the loop is a control or a rubber stamp. An approval log alone cannot tell: a reviewer who approves 98% in a median of 4 seconds may be careful with an honest stream, or may approve everything. Each row is one approval request the person decided: `request` (an id), `decision` (`approved` or `rejected`), `seconds` (from the request being shown to the decision), an optional `planted` column (`1` for a known-bad request planted on purpose to test the reviewer, `0` for a real one, empty if unknown) and an optional `position` column (where the request came in the reviewer's session, 1 for the first after a break). It prints the approval rate, the median seconds to decide, and the share decided in under `--min-seconds` (default 5, about the time it takes to read the 20 to 30 words of a refund or address change). That share is a proxy, not a measure: a forced step, such as picking a reason, pushes every decision over it whether the reviewer read or not. With planted rows it prints the catch rate, the share of planted requests rejected, with a 95% interval from the same seeded bootstrap `compare` uses (2000 resamples, `--seed 17` by default; it takes the planted requests as independent of each other, so plants that cluster on one bad day make it too narrow), and the planted requests that were approved anyway. It always prints the share of requests that were planted next to the catch rate. People miss rare targets more often than common ones (the prevalence effect), and plants make bad requests less rare, so a catch rate holds only at the planted share it was measured at: keep that share low and fixed, and report the two together. `--real-bad 0.02` takes your estimate of the share of real requests that are bad and warns when the plants are at least half as common as that. With a `position` column it prints the requests, approval rate, median seconds and planted caught for places 1-10, 11-25, 26-50 and 51 or later in the session, because attention falls as a session goes on. `--bar 0.80` is the least catch rate (default 0.80): planted requests are bad on purpose and clear once read, so a reviewer who lets more than 1 in 5 through is not a control. Without planted rows the check says it cannot measure the catch rate and gives no verdict, neither a pass nor a fail; `--gate` then exits with code 2, as `cost --gate` does with no bar. The sample [`samples/approvals.csv`](https://github.com/anupsahoo/trust-layer/blob/main/samples/approvals.csv) is made up: two weeks of requests from the seeded simulation in edition 27, with one known-bad request planted in every 50. Planting known-bad items to test the people who screen is old practice: airport X-ray screeners are shown projected threat images (Threat Image Projection).

```bash
python3 check.py approvals samples/approvals.csv --bar 0.80 --min-seconds 5
```

`approvals` reads a CSV, or flat JSON Lines with its columns as keys, not a trace. Planting only works blind: the reviewer, and the tool that shows the request, must not know which requests are planted, so the flag lives with the team that planted them, not in the agent's trace.

**audit** measures how often the record's status label is wrong. Every other check reads the system of record and takes it as true; this one needs a sample of items that someone checked against a second, independent source, by hand or against another system such as payments or orders. `recorded` is what the record says, as a label (`done`, `failed`, `paid`, any words you use), and `verified` is what the second source says, in the same words. It compares one label per row: it measures label agreement, not that the record is right in every field (a refund for the wrong amount still matches `done`). Labels are compared without case and nothing else, so `complete` against `done` counts as an error: map synonyms to one word first. Each `item` is checked once; an empty or repeated cell stops the check with the row number. It prints the share of items where the two differ, with a 95% Wilson score interval (Wilson 1927; Brown, Cai and DasGupta 2001 compare it with the plain normal interval), the one-sided 95% upper bound for reference, the error rate by what the record says, and every pair that disagreed, such as how often the record said done when the check found failed. `--bar 0.05` is the most share of records that may be wrong (default 0.05, one record in 20). There are four verdicts. TRUST THE RECORD, the only pass: the one-sided 97.5% upper bound (the top of the two-sided 95% interval) is at the bar or under it, so a small clean sample cannot pass by luck. SHOWN OVER THE BAR: the bottom of the interval is over the bar. DO NOT TRUST THE RECORD: neither; the record is not shown to be under the bar, which is not the same as shown to be over it. SAMPLE TOO SMALL: even no errors would leave the top over the bar. A pass at 5% needs at least 73 items with no errors found, 110 with 1, 142 with 2 and 173 with 3, and the check prints these numbers for your bar. No errors is not a rate of 0: with none wrong in 100, the plain normal interval says 0.0% to 0.0%; one-sided 95% bounds are 2.6% (Wilson) and 3.0% (the rule of three); the verdict uses the one-sided 97.5% bound, 3.7%. One in 20 is the same order as the tolerable deviation rates auditors use when they test a control by sampling. If you then use the record to measure something smaller, such as the 2% bar of `giveup`, a record wrong 5% of the time can move that number by more than the bar: set a lower `--bar` and check more items. The interval assumes the items were taken at random from the records the number is about, and treats the records as an endless stream: when the sample is a large share of a small set of records, it is wider than it needs to be. The second source must be independent of the system being checked: the payment processor, the order system, a person looking at the account. The system's own logs, or a status field it wrote itself, share its mistakes and are not a check. Two blind spots: a sample of records cannot find a record that was never written, and duplicate records are found by a pass over every record for repeated ids, not by a sample. The sample [`samples/audit.csv`](https://github.com/anupsahoo/trust-layer/blob/main/samples/audit.csv) is made up: 100 records from the seeded simulation in edition 28, checked against the payment and order systems.

```bash
python3 check.py audit samples/audit.csv --bar 0.05
```

**gate** runs your whole list. A check that cannot run counts as a fail, because a missing log is never a pass.

### Share the result

Add `--report result.html` to any check, or to `gate`, and it also saves one page: the check, the file, the date, the version, the bar it used, the verdict and the full output. It works offline, reads well on a phone, prints on one page, and loads nothing from outside. What the check prints and its exit code stay the same.

![The page --report saves for the team check](https://raw.githubusercontent.com/anupsahoo/trust-layer/main/assets/report_team.png)

### Machine-readable output

Add `--json` to any check, or to `gate`, and it prints one JSON object instead of the text, for a CI step or a dashboard: `trustlayer-evals passk runs.csv --json`

The object holds the numbers the check already computes, plus `check`, the `bar` it used, `ok` (the bar was met) and `verdict` (the verdict line, or `null` when the check prints none). Rates are fractions from 0 to 1; calibrate's are points from 0 to 100, as it prints them. An undefined kappa is `null`. The judge table has human labels as outer keys and judge labels as inner keys. `gate` lists every item with its `result` and exit `code`. Keys are sorted, so the output is stable.

The exit code is the same as without `--json`, with or without `--gate`. A file that cannot be read still prints the error on stderr and exits with code 2. With `--report`, the page still shows the text.

### Keep a history, see the trend

Add `--save` to any check, or to `gate`, and it also adds one line to `.trustlayer/history.jsonl` in the current folder: when it ran, the file, the same numbers `--json` prints, the verdict and the tool version. `--history FILE` saves to another file, and `--label TEXT` names the run, for example after a release. What the check prints and its exit code stay the same; the only extra is one line on stderr saying where it saved.

```bash
trustlayer-evals judge labels_tone_judge.csv --save --label 25.8
trustlayer-evals judge labels_rubric_judge.csv --save --label 25.9
trustlayer-evals trend
```

```
judge: kappa over 2 runs
  when              label          file                        value  verdict
  2026-12-15 09:30  25.8           labels_tone_judge.csv        0.00  DO NOT TRUST THE JUDGE YET
  2026-12-22 09:30  25.9           labels_rubric_judge.csv      0.93  TRUST THE JUDGE
  trend: [_#]
  since last: better, 0.00 -> 0.93 (+0.93)
```

`trend` shows each check in the history: one row per run with its file, a plain-text line of the runs (`_` lowest to `#` highest), and whether the last run was better or worse than the one before. Only comparable runs share a table: passk and cost runs are grouped by their `--k`, so pass^3 and pass^5 are shown apart, and giveup runs by their `--handoff-age`. With `--policy`, the saved numbers hold the bars the policy set. It follows one number per check: pass^k for passk, kappa for judge, `effect_rate` for effects, `right_rate` for team, slices flagged for drift (lower is better), `right` for calibrate, `per_reliable` for cost (lower is better), `catch_rate` for approvals and the share of items ok for gate. `--check NAME` shows one check, `--last N` only its last N runs, `--history FILE` reads another file and `--json` prints one JSON object. With no history it exits with code 2 and says how to start one. The line format is written down in [spec/history-v1.md](spec/history-v1.md); newer versions still read older lines.

### Read a trace instead of a CSV

`passk`, `effects`, `team`, `cost` and `giveup` also read a trace: a `.jsonl` file with one event per line (an outcome, a reply, an agent's eval, a handoff, an action). The format is open and written down in [spec/trace-v1.md](spec/trace-v1.md). A trace gives a check exactly the rows the matching CSV would, so the numbers are the same.

```bash
trustlayer-evals trace validate run.jsonl   # broken lines by number, and which checks it can feed
trustlayer-evals team run.jsonl
```

To start with a small trace rather than a real log, print the built-in example to a file.
It has two tasks with three runs each, actions and outcomes, so it is ready for `passk`:

```bash
trustlayer-evals init trace > example.jsonl  # use a new filename; the shell writes the file
trustlayer-evals trace validate example.jsonl
trustlayer-evals passk example.jsonl
```

Already have logs? `adapt` writes a trace from them and never overwrites a file.

```bash
# OpenTelemetry spans from a collector's file exporter. Tool calls become actions;
# --final-tool marks the ones a customer would feel twice. Spans can also carry trustlayer.* attributes.
trustlayer-evals adapt otel export.json --out run.jsonl --final-tool issue_refund

# Arize Phoenix: OTLP JSON, or a page from its REST API (/v1/projects/{project}/spans or .../spans/otlpv1).
# Spans of OpenInference kind TOOL become actions named after tool.name.
trustlayer-evals adapt phoenix spans.json --out run.jsonl --final-tool issue_refund

# Langfuse: observations from /api/public/v2/observations (ask for the metadata field group).
# Observations of type TOOL become actions; trustlayer.* keys in metadata work like the span attributes above.
trustlayer-evals adapt langfuse observations.json --out run.jsonl --final-tool issue_refund

# LangSmith: runs from /api/v1/runs/query, a list of runs, or one run per line.
# Runs with run_type tool become actions; trustlayer.* keys go in the run's metadata (extra.metadata).
trustlayer-evals adapt langsmith runs.json --out run.jsonl --final-tool issue_refund

# tau2-bench: a results file from the public benchmark. One run per simulation, actions from the agent's tool calls,
# the outcome from the benchmark's grade. How each field maps, and what it cannot say: spec/adapt-tau2.md.
trustlayer-evals adapt tau2 results.json --out run.jsonl

# any JSON-lines log: --map renames keys, --type sets the event type
trustlayer-evals adapt jsonl log.jsonl --out run.jsonl --map case_id=task --map ok=passed --type outcome
```

### Why did this task fail?

A number says how many runs failed. `why` tells the story of one task in a trace: every line of every run in order,
the actions with any extra fields the trace has (such as `args` or `cost`), each handoff with what it passed and which
required fields it lost, what the reply said against the outcome, and the first line where the trace shows something
went wrong. It only says what the trace holds and never guesses.

```bash
trustlayer-evals why run.jsonl          # the tasks that failed at least one run, worst first, and the next command
trustlayer-evals why run.jsonl R-7      # the timeline of task R-7
```

```
why R-7 in run.jsonl: 1 run
run 1
  line 2    eval     payer passed its own eval
  line 3    handoff  triage -> payer  passed {"order": 41}  missing refunded   <- first thing wrong
  line 4    action   lookup_order
  line 5    action   issue_refund  (final)
  line 6    action   issue_refund  (final)  ran again
  line 7    outcome  failed for the customer  (effect_pass 0)
run 1: failed - the handoff from triage to payer lost refunded; issue_refund ran twice
0 of 1 runs passed. pass^1 for this task: no
```

It names a problem when the lines show one: a handoff missing a required field, a final action that ran more than
once, an agent that failed its own eval, a wrong reply, or a reply that looked right while the outcome failed.
`--json` prints the same as one JSON object with sorted keys. It exits with 0, or with 2 when the trace cannot be read
or has no such task; then it lists the task names closest to the one you typed. It reads any trace `adapt` writes.

### Or JSON Lines

Every check also reads flat JSON Lines: a `.jsonl` or `.ndjson` file with one JSON object per line and the CSV's columns as keys. Keys match without case, extra keys are ignored, and pass or fail can be `true` or `false`. A file whose first line has a `type` key is read as a trace.

```bash
python3 check.py passk samples/runs.jsonl
```

```json
{"human": "good", "judge": "bad"}
```

A line that is not a JSON object stops the check with its line number.

### Block a release in CI

`--gate` makes the check exit with code 1 when the bar is missed.

```yaml
- name: Release gate, the agent must pass three runs in a row on 70% of tasks
  run: python3 check.py passk runs.csv --k 3 --bar 0.70 --gate
```

Or use it as a GitHub Action, with nothing to copy into your repo. The result is also written to the job summary.

```yaml
- uses: actions/checkout@v4
- uses: anupsahoo/trust-layer@v0.8.0
  with:
    check: passk        # or any check above, or gate with a JSON list
    file: runs.csv
    k: 3
    bar: "0.70"
```

### Did this release make it worse?

`compare` reads two `passk` files, the old release first and the new one second, and answers task by task. Each file takes the
same columns as `passk` (`task`, `passed`, one row per run, optional `group`) as a CSV, flat JSON Lines or a trace.

```bash
trustlayer-evals compare runs_old.csv runs_new.csv
```

For every task in both files it counts runs and passes on each side. A task got worse when its pass rate dropped (a task that
passed every run before and not now is marked "was reliable, now not"), better when it rose, and is the same otherwise. Tasks
in only one file are listed apart and left out of the numbers. Then it prints pass@1 and pass^k, old to new, on the tasks in
both files, and a 95% interval for the change in pass^k: a paired bootstrap that resamples whole tasks 2,000 times, each with
its old and new runs. The verdict is one sentence: "worse" when the interval is entirely below 0, "better" when it is entirely
above 0, and "no clear change" when it includes 0. With a `group` column in both files it also prints one line per group.

- `--k 3` the runs that must all pass, as in `passk`. A task with fewer than k runs stops the check, as in `passk`
- `--seed 17` the seed for the interval, so it prints the same on every machine
- `--top 10` how many of the tasks that got worse to print, biggest drop first
- `--json` print the numbers as one JSON object instead of the text, keys sorted
- `--gate` exit with code 1 when the release is clearly worse (the interval is entirely below 0)
- `--strict` with `--gate`, also exit with code 1 when any task passed every run before and not now
- `--policy trustlayer.json` take `k`, `seed`, `top` and `strict` from `bars.compare` in a policy file; flags given here
  still win. A policy's `items` can run `compare` too, for example `"run": ["compare", "runs_old.csv", "runs_new.csv"]`

A file that cannot be read, or two files with no task in common, exits with code 2.

On the repo's samples: [`samples/runs_new.csv`](https://github.com/anupsahoo/trust-layer/blob/main/samples/runs_new.csv)
is made up, not from an edition. It is the 200 tasks of `samples/runs.csv` run 5 times each, drawn at each task's old
pass rate, with the 3 tool tasks made 25 points worse on purpose.

```
$ python3 check.py compare samples/runs.csv samples/runs_new.csv --top 5
200 tasks in both files
tasks that got worse: 88, the 5 biggest drops first
task         old      new
L3-01      14/20      0/5
L3-21      14/20      0/5
L3-37      17/20      1/5
L3-03      12/20      0/5
L3-49      12/20      0/5
tasks that got better: 73   the same: 39   reliable before, not now: 1
group     tasks  pass@1 old     new  pass^3 old     new  worse
1 tool       50       92.0%   93.6%       78.0%   84.8%      9
2 tools      50       85.1%   79.2%       63.5%   55.2%     21
3 tools      50       75.2%   50.8%       43.6%   14.6%     40
5 tools      50       67.0%   70.0%       30.2%   38.4%     18
all groups together:
pass@1    79.8% ->  73.4%   -6.4 points
pass^3    53.8% ->  48.2%   -5.6 points
change in pass^3: 95% interval -10.4 points to -1.3 points (paired bootstrap over tasks, 2000 resamples, seed 17)
verdict: worse. On the tasks in both files, the interval is entirely below 0, so this release is worse.
```

### One policy file for the whole release

Put every bar and the release checklist in one file, `trustlayer.json`, at the top of your repo. The team reviews the bars in pull requests like any other code, and every check and every CI job reads the same numbers. The format is written down in [spec/policy-v1.md](spec/policy-v1.md).

```json
{
  "version": 1,
  "bars": {
    "passk": {"k": 3, "bar": 0.80},
    "judge": {"bar": 0.70},
    "team": {"bar": 0.90},
    "calibrate": {"bar": 10}
  },
  "items": [
    {"item": "passes every time",         "run": ["passk", "runs.csv"]},
    {"item": "judge agrees with a human", "run": ["judge", "labels.csv"]}
  ]
}
```

`bars` holds, for each check, its flags without the dashes and the value to use. `items` is the release checklist, the same as a `gate` list. `trustlayer-evals init policy` writes this example; like every `init`, it never overwrites a file.

```bash
trustlayer-evals passk runs.csv --policy trustlayer.json            # k 3 and bar 0.80 from the policy
trustlayer-evals passk runs.csv --policy trustlayer.json --k 5      # a flag you type still wins
trustlayer-evals gate                                               # reads ./trustlayer.json
trustlayer-evals gate release.json --policy trustlayer.json         # a plain list, with the policy's bars
```

- `--policy FILE` works on every check and on `gate`. The policy's bars become the defaults; a flag on the command line still wins. Without `--policy` nothing changes: a check never looks for the file on its own.
- `gate` reads either a JSON list, exactly as before, or a policy. With a policy it runs the items and gives each one the policy's bars, unless the item's own `run` sets the flag. With no file named, `gate` reads `./trustlayer.json`.
- A policy is checked before anything runs. An unknown check, an unknown flag, a wrong type or an unknown key stops with code 2 and names the key, for example `trustlayer.json (line 4): bars.passk.kk is not a flag of passk. It has: k, bar`.

In the GitHub Action, run the whole checklist with `check: gate` and `file: trustlayer.json`, or give any single check `policy: trustlayer.json`. `k` and `bar`, when set, still win.

## The editions

Each folder is one script, its data and a README. Run it, read it, change a number and run it again.

| # | Edition | Folder | What came out |
| --- | --- | --- | --- |
| 16 | [One Paragraph. That Is All It Took to Hack My Agent.](https://anupsahoo.github.io/trust-layer/16) | [`tl-16-tool-attack`](https://github.com/anupsahoo/trust-layer/tree/main/editions/tl-16-tool-attack) | Instructions hidden in tool output changed something in 5 of 5 tuning attacks and 10 of 10 held out attacks. With a guard on every write, 0 of 15. The guard also blocked 4 of 50 clean tickets. |
| 17 | [I Trusted My Agent Judge. It Was Guessing the Whole Time.](https://anupsahoo.github.io/trust-layer/17) | [`tl-17-judge`](https://github.com/anupsahoo/trust-layer/tree/main/editions/tl-17-judge) | A tone judge agreed with the human on 80% of 40 replies with a kappa of 0.00. A rubric judge reached 97.5% and 0.93, then 0.67 on replies it had never seen. |
| 18 | [My Agent Did Nothing and Scored 100%.](https://anupsahoo.github.io/trust-layer/18) | [`tl-18-effects`](https://github.com/anupsahoo/trust-layer/tree/main/editions/tl-18-effects) | An agent that changed nothing scored 12 of 12 on its replies and 3 of 12 on effects. 550 in refunds was owed. One agent paid 0 and another paid 1,100. |
| 19 | [Passed Once. Failed Forever.](https://anupsahoo.github.io/trust-layer/19) | [`tl-19-pass-k`](https://github.com/anupsahoo/trust-layer/tree/main/editions/tl-19-pass-k) | 200 tasks, 20 runs each. pass@1 80%, pass^3 54%, pass^5 39%. With five tools in a chain, pass^5 is 14%. |
| 20 | Every Agent Passed. The Team Failed. | [`tl-20-team`](https://github.com/anupsahoo/trust-layer/tree/main/editions/tl-20-team) | Three agents scored 99.5%, 94.5% and 99.1%. The customer got the right refund 150 times in 200. 38 of the 50 wrong ones passed every agent's test. |
| 21 | My Agent Got Worse. My Score Did Not. | [`tl-21-drift`](https://github.com/anupsahoo/trust-layer/tree/main/editions/tl-21-drift) | The score was 92.8% in week 1 and week 10. Refund answers fell from 94% to 52%. |
| 22 | My Agent Was Sure. It Was Wrong. | [`tl-22-sure`](https://github.com/anupsahoo/trust-layer/tree/main/editions/tl-22-sure) | The agent said 85 to 89% sure 100 times and was right 49 times. |
| 23 | The Checklist That Stopped 3 Launches. | [`tl-23-checklist`](https://github.com/anupsahoo/trust-layer/tree/main/editions/tl-23-checklist) | The same five items let 3 of 3 bad releases out when ticked by hand, and none when each item ran. |

```bash
cd editions/tl-19-pass-k
python3 pass_k.py
```

## How the numbers stay honest

- Every edition script has a `--check` that fails when the numbers printed in the article stop coming out of the code.
- CI runs every edition and every test on Windows, Mac and Linux, on Python 3.10, 3.12 and 3.13, from a fresh checkout.
- The samples in `samples/` are rebuilt from the editions' own results in CI, so `check.py` on a sample prints the edition's number.
- The agents and judges inside the editions are stand ins written in plain Python and seeded, so every machine gets the same result. `check.py` has no stand in. It only counts what is in your log.
- The output images on this page are made by [`tools/terminal_svg.py`](https://github.com/anupsahoo/trust-layer/blob/main/tools/terminal_svg.py), which runs the command and saves what the terminal showed.

## Found a number that does not reproduce?

[Open an issue](https://github.com/anupsahoo/trust-layer/issues/new/choose) with the command and the output. I read every one. Ideas for a new check are welcome too, see [CONTRIBUTING.md](https://github.com/anupsahoo/trust-layer/blob/main/CONTRIBUTING.md).

If one of these checks saved you a bad release, a star helps the next person find it.

## Thank you

These checks are better because three people outside the project sent pull requests:

- [@HarshavardhanreddyR](https://github.com/HarshavardhanreddyR): JSON Lines input for agent logs ([#6](https://github.com/anupsahoo/trust-layer/pull/6)) and `--json` output on every check ([#7](https://github.com/anupsahoo/trust-layer/pull/7)).
- [@atom2558](https://github.com/atom2558): the pass^3 release gate example for GitHub Actions ([#8](https://github.com/anupsahoo/trust-layer/pull/8)) and a seeded 95% interval next to the judge's kappa ([#9](https://github.com/anupsahoo/trust-layer/pull/9)).
- [@AnkitPorwal04](https://github.com/AnkitPorwal04): `init trace`, a small example trace to start from ([#20](https://github.com/anupsahoo/trust-layer/pull/20)).

## Read the editions

- Blog, where every step runs live in the browser: [anupsahoo.github.io](https://anupsahoo.github.io)
- Newsletter: [The Trust Layer on LinkedIn](https://www.linkedin.com/newsletters/the-trust-layer-7470785250013388800/)
- All 19 editions, with links: [github.com/anupsahoo](https://github.com/anupsahoo#everything-i-have-written)
- Author: [Anup Sahoo](https://www.linkedin.com/in/sahooanup/)

## License

The code is [Apache 2.0](https://github.com/anupsahoo/trust-layer/blob/main/LICENSE). The written editions, images and the name "The Trust Layer" are the author's, all rights reserved (see [NOTICE](https://github.com/anupsahoo/trust-layer/blob/main/NOTICE)).
