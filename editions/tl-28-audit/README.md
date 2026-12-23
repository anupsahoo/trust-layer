# Edition 28: how often the record is wrong

Edition 25's shop again: 400 made-up support tickets (80 each of order status, address change, refund, cancel order and billing dispute), one run each, the agent as shipped, at most 8 tool calls. Every check so far read the system of record and took it as true. Here the record is written by the agent's write path, and it is wrong some of the time. An auditor samples records and checks each record's status label against the payment and order systems. A seeded simulation, standard library only.

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-28-audit
python3 audit.py   # on Windows: python audit.py
```

Each setup also runs on its own: `python3 audit.py --show trust`, `--show sample`, `--show targeted` or `--show fix-writes`. `python3 audit.py --seeds 100` runs the whole simulation on 100 seeds.

## The headline

With 100 hand checks, the audit gives the same verdict, DO NOT TRUST THE RECORD, to the shipped write path, whose labels are wrong on 5.9% of records, and to its fix, wrong on 1.0%. Over 100 seeds it does so on 92 seeds for the shipped record and 58 for the fixed one. DO NOT TRUST only means "not shown to be under the bar"; it is not "found the problem". A sample of 100 showed the shipped record over the bar on 7 seeds of 100. Showing that the fix passes took about 200 checks: TRUST THE RECORD on 92 seeds of 100 at 200, against 42 at 100.

## The seed

The seed is 28036, and it was picked, not lucky: of the 100 seeds 28000 to 28099, it is the one whose share of wrong labels as shipped (the `trust` number, 5.9%) is closest to the median of all 100. `--check` recomputes the 100 seeds and fails if that stops being true. The first line of every output says so.

## How the record goes wrong

The shipped write path, stated exactly. Order status only reads: its record is written once, at the end, from what happened. The four kinds that write mark the ticket done once, on the **first** send of the last call, and write failed when a send of that call times out. A retry re-sends the call and writes nothing. That gives four ways for a label to be wrong, all mechanical, none drawn as "an error":

- **done before the tool confirmed**: done was written as the last call went out; the call was then blocked, or the run stopped, and done stayed
- **not updated after a retry**: a send of the last call timed out and failed was written; the retry went through, and nothing wrote done again
- **timed out, then stopped**: failed was written on a timeout, then the run stopped with nothing done at all
- **crashed before the write**: the process died between the tool's confirmation and the write that follows it (1% of tickets). As shipped, only order status writes after the confirmation; after fix-writes, every kind does

And two ways the record goes wrong that a sample of labels does not measure:

- **duplicate**: a write of done timed out, was retried, and opened a second record for the ticket. A second source would say the ticket is done, so the label agrees. A pass over every record for repeated ticket ids finds them all, with no hand checks, and the sample is drawn after that pass
- **missing**: a ticket answered without a tool call has no record at all. **No sample of records can find a record that was never written.** That is a blind spot of the method, not of this simulation

## What you get

```
setup        verified by hand  record wrong   95% interval        verdict at 5.0%
trust                       0  not measured                       taken as true
sample                    100          3.0%   1.0% to 8.5%        DO NOT TRUST THE RECORD
targeted                  100          4.0%   0.7% to 7.3%        weighted by kind, normal approximation
fix-writes                100          1.0%   0.2% to 5.4%        DO NOT TRUST THE RECORD
the truth, which only a simulation knows: labels wrong on 5.9% of records as shipped, 1.0% after fix-writes
```

## The setups

1. **trust** (`--show trust`). The record is taken as true; nobody checks anything. The record has 396 rows for 400 tickets: 392 tickets with a record, 4 duplicate rows, and 8 tickets with no record at all (all 8 were quietly given up). After the duplicate pass, the label is wrong on 23 of 392 records (5.9%): 11 done before the tool confirmed, 11 not updated after a retry, 1 timed out then stopped. On the same 392 tickets, the giveup count is 38 by the record and 38 in truth, and that is the trap: 11 tickets that really were given up look finished, and 11 that were finished look given up. The total is right by accident and 22 tickets are in the wrong place. The giveup check run on the record file itself reads 396 rows (duplicates in, missing tickets out) and finds 38 quiet; on the truth it is 46 of 400, because the 8 missing tickets are quiet and the record cannot show them. Price: nothing checked.
2. **sample** (`--show sample`). 100 of the 392 records taken at random and checked by hand: 3 wrong (3.0%), 95% interval 1.0% to 8.5%: DO NOT TRUST THE RECORD. The true rate is 5.9%, over the bar, and this sample neither shows that nor rules it out. The number checked sets the width: 25 records give an interval 18.8 points wide, 50 give 10.1, 100 give 7.4, 200 give 5.9. Wilson treats the records as an endless stream; there are only 392, drawn without replacement, so the script also prints the exact one-sided 97.5% top for a finite set of records. At 100 checks the two are close (8.5% and 7.7%); at 200 of 392, Wilson is conservative (8.3% against 7.1%). Sizes beyond half the records are not shown: there the width Wilson gives overstates the uncertainty. A pass at 5% needs at least 73 checks with no errors found, 110 with 1, 142 with 2, 173 with 3. No errors is not a rate of 0: with none wrong in 100, one-sided 95% bounds are 2.6% (Wilson) and 3.0% (the rule of three), the verdict's one-sided 97.5% bound is 3.7%, and a plain normal interval says 0.0% to 0.0%. Price: 100 records checked by hand.
3. **targeted** (`--show targeted`). The same 100 hand checks: 10 on every kind, and the rest in proportion to each kind's records times the calls it needs, a guess that longer tickets go wrong more. Each kind's rate is weighted by its share of the records: 4.0%, about 0.7% to 7.3% (1.96 standard errors of the stratified estimate, with the finite population correction; a normal approximation, which collapses to 0 to 0 when no kind has an error). Each kind's own rate is a point estimate only: every kind has fewer than 73 checks. Here the guess was wrong: errors come from the last call, not from the number of calls, and billing disputes, the longest tickets, had 2 of the 23. Drawn 10,000 times on the same records, the weighted estimate averages 5.9%, the true rate, with a spread of 2.1 points against 2.0 for a random sample: no gain on this seed. Over 100 seeds, the weighted estimate minus the true rate averages -0.16 points with a spread of 2.01, against -0.02 and 2.15 for a random sample of 100: a small gain, and no bias. Targeting moves checks around; it does not buy much unless the guess about where errors are is right. The weighting is what keeps it honest when the guess is wrong. Price: 100 records checked by hand.
4. **fix-writes** (`--show fix-writes`). The write path records done only after the tool confirms. The same 100 records checked again: wrong 3 -> 1 (3.0% -> 1.0%), 95% interval 0.2% to 5.4%: DO NOT TRUST THE RECORD. Checking 200 (the same 100 and 100 more) finds 4 wrong, 0.8% to 5.0%: still DO NOT TRUST, because with 4 errors a pass needs 202 checks: the top is 5.03%, just over the bar. The true rate falls from 5.9% to 1.0%. What is left is the one failure mode the fix has in this model, a crash between the tool's confirmation and the write (1% of tickets), and **the fix's rate holds by that assumption**. Duplicates and missing records are untouched by the fix and are not in this rate. Price: 100 records checked again, and on this seed 200 was not enough.

## Other seeds

On 100 seeds (28000 to 28099), `python3 audit.py --seeds 100` prints:

```
on 100 seeds (28000 to 28099), the median and the range:
  trust, labels wrong (truth)           median   5.9%   min   3.4%   max   9.2%
  sample of 100, estimate               median   6.0%   min   0.0%   max  14.0%
  targeted 100, weighted                median   5.5%   min   0.0%   max  12.6%
  fix-writes, labels wrong (truth)      median   0.8%   min   0.0%   max   2.1%
  fix-writes, sample of 100, estimate   median   1.0%   min   0.0%   max   5.0%
  giveup by the record, same tickets    median  11.7%   min   7.9%   max  15.6%
  giveup in truth, same tickets         median  10.7%   min   6.5%   max  14.6%
  estimate minus the true rate: random 100, mean -0.02 points, spread 2.15; targeted 100 weighted, mean -0.16, spread 2.01
  verdicts at 5.0%, seeds out of 100:
                             TRUST THE RECORD  DO NOT TRUST THE RECORD       SHOWN OVER THE BAR         SAMPLE TOO SMALL
    sample 100                              1                       92                        7                        0
    sample 200                              0                       92                        8                        0
    fix-writes 100                         42                       58                        0                        0
    fix-writes 200                         92                        8                        0                        0
  the typical seed for trust, the closest to its median: 28036
```

The shipped record is wrong on about 6% of labels, close enough to the 5% bar that neither 100 nor 200 checks can show it over the bar on most seeds; on one seed in 100, a sample of 100 trusted it, correctly, because on that seed the true rate was under the bar. The fixed record passes at 100 checks on 42 seeds and at 200 on 92. The giveup count from the record and from the truth differ by about a point in the median, smaller than the share of labels that are wrong, because the errors run both ways.

## The check

It writes, one row per record or ticket:

- `records.csv`: every record as shipped, duplicates included, with `verified` from the truth (a full audit nobody does; the simulation knows) and the giveup columns, `outcome` as the record says it
- `truth.csv`: every ticket as the payment and order systems show it, for the giveup check
- `sample.csv`: the 100 records of `sample`
- `targeted_order.csv`, `targeted_address.csv`, `targeted_refund.csv`, `targeted_cancel.csv`, `targeted_billing.csv`: the records of `targeted`, one file per kind
- `sample_fixed.csv`: the 100 records of `fix-writes`

The same numbers from the tool:

```bash
cd ../..
python3 check.py audit editions/tl-28-audit/sample.csv
python3 check.py audit editions/tl-28-audit/sample_fixed.csv
python3 check.py audit editions/tl-28-audit/targeted_cancel.csv
python3 check.py giveup editions/tl-28-audit/records.csv
python3 check.py giveup editions/tl-28-audit/truth.csv
```

The check takes one simple random sample. For a targeted sample, run it once per kind for each kind's rate, and weight the rates by each kind's share of the records, as above. The tests in `tests/test_audit.py` rebuild the weighted rate and its standard error from the check's own numbers.

## The method

The interval is the Wilson score interval (Wilson EB, 1927, Journal of the American Statistical Association 22(158):209-212, doi:10.1080/01621459.1927.10502953). It stays inside 0 to 1 and does not collapse to 0 to 0 when nothing is wrong, which the plain normal interval does; Brown, Cai and DasGupta (2001, Statistical Science 16(2):101-133, doi:10.1214/ss/1009213286) compare the two and recommend Wilson for small samples. The verdict holds the one-sided 97.5% upper bound (the top of the two-sided 95% interval) to the bar, and calls the record SHOWN OVER THE BAR when the bottom of the interval is over it. The check also prints the one-sided 95% bound that audit sampling usually quotes, for reference.

The check measures status-label agreement: one label per record against one label from the second source. A refund for the wrong amount still matches `done`. Labels are compared without case and nothing else, so map synonyms (`complete`, `completed`, `done`) to one word before running it.

The second source must be independent of the system being checked. Here it is the payment and order systems, not the agent's record. The system's own logs, or a status field it wrote itself, would repeat its mistakes and agree with it.

## Honest limits

- The world is made up. The ways the record goes wrong are plausible, not measured, and their rates (a timeout is 40% of retryable failures, a duplicate 1% of done writes, a crash 1% of tickets) are chosen, not observed.
- The fix is only as good as the model of it: its rate holds by the assumption that a crash between confirmation and write is its only failure.
- The auditor here is perfect: a record checked against the payment and order systems is always judged right. A real second source has its own errors, and the check cannot see them.
- The interval assumes a random sample from the records the number is about. A sample of the easy cases, or of last week only, gives a narrow interval around the wrong number.
- A sample of records cannot find a record that is missing; duplicates need a pass over every record.
- Wilson treats the records as endless. When the sample is a large share of a small set of records it is conservative; the exact finite bound in `--show sample` counts that.
- One error rate does not say which way the errors push another number. That is why the check does not re-score other checks from its rate: it prints the pairs that disagree, and the honest next step is to re-run the other check on verified labels.
- The targeted interval is a normal approximation, and each kind's rate is a point estimate.

## CI floor

`python3 audit.py --check` fails if the numbers above, the 100-seed range and the choice of seed included, stop coming out of the code (`published.json`).
