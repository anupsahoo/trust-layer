# Edition 28: how often the record is wrong

Edition 25's shop again: 400 made-up support tickets (80 each of order status, address change, refund, cancel order and billing dispute), one run each, the agent as shipped, at most 8 tool calls. Every check so far read the system of record and took it as true. Here the record is written by the agent's write path, and it is wrong some of the time. An auditor samples records and checks each one against the payment and order systems. A seeded simulation, standard library only.

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-28-audit
python3 audit.py   # on Windows: python audit.py
```

Each setup also runs on its own: `python3 audit.py --show trust`, `--show sample`, `--show targeted` or `--show fix-writes`. `python3 audit.py --seeds 100` runs the whole simulation on 100 seeds.

## The seed

The seed is 28066, and it was picked, not lucky: of the 100 seeds 28000 to 28099, it is the one whose share of wrong records as shipped (the `trust` number, 6.2%) is closest to the median of all 100. `--check` recomputes the 100 seeds and fails if that stops being true. The first line of every output says so.

## How the record goes wrong

Order status tickets only read, and are written to the record once, at the end. The other four kinds write, and the shipped write path marks a ticket done as its last call is sent, and failed when that call times out. That gives four ways for the record to be wrong, all mechanical, none drawn as "an error":

- **done before the tool confirmed**: done was written as the last call went out; the call was then blocked, or the run stopped, and done stayed
- **not updated after a retry**: the last call timed out and failed was written; the retry went through, and nothing wrote done again
- **timed out, then stopped**: failed was written on a timeout, then the run stopped with nothing done at all
- **duplicate**: a write of done to the record timed out, was retried, and opened a second record for the same ticket

## What you get

```
setup        verified by hand  record wrong   95% interval        verdict at 5.0%
trust                       0  not measured                       taken as true
sample                    100          4.0%   1.6% to 9.8%        DO NOT TRUST THE RECORD
targeted                  100          4.2%   per kind, weighted  see --show targeted
fix-writes                100          1.0%   0.2% to 5.4%        DO NOT TRUST THE RECORD
the truth, which only a simulation knows: 6.2% of records wrong as shipped, 0.7% after fix-writes
```

## The setups

1. **trust** (`--show trust`). The record is taken as true; nobody checks anything. The record has 403 rows for 400 tickets, and 25 of them (6.2%) are wrong: 9 done before the tool confirmed, 13 not updated after a retry, 3 duplicates. Order status, which only reads, has none; cancel order has 11. The giveup check on the record says 51 of 403 quietly given up (12.7%); on the truth it is 47 of 400 (11.8%). The two look close, and that is the trap: 9 tickets that really were given up look finished in the record (done written before the tool confirmed), and 13 that were finished look given up (failed never updated). The errors run both ways and mostly cancel in the total, so the giveup number hides 22 tickets in the wrong place. Price: nothing checked.
2. **sample** (`--show sample`). 100 records taken at random and checked by hand: 4 wrong (4.0%), 95% interval 1.6% to 9.8%. The top is over the 5% bar, so DO NOT TRUST THE RECORD. The number checked sets the width: 25 records give an interval 22.7 points wide, 50 give 14.2, 100 give 8.3, 200 give 6.2, 400 give 4.8. Below 73 records the verdict is SAMPLE TOO SMALL whatever is found, because even with no errors the top of the interval is over 5%. And no errors is not a rate of 0: with none wrong in 100, the plain normal interval says 0.0% to 0.0%, the rule of three says about 3.0%, and the Wilson interval reaches 3.7%. Price: 100 records checked by hand.
3. **targeted** (`--show targeted`). The same 100 hand checks, placed where the record is written before the run ends: 5 on order status, which only reads, and 23 or 24 on each kind that writes. Each kind's error rate is weighted by its share of all records: 4.2%. Counting errors over checks, as if the sample were random, gives 5.0%. Drawn 10,000 times on the same records, the weighted estimate averages 6.2%, the true rate, with a spread of 1.8 points against 2.1 for a random sample of 100; the unweighted count averages 7.3%, too high, because it over-counts the kinds that were checked more. Targeting buys a little precision and a rate per kind; it costs nothing extra, as long as the weights go back in. Price: 100 records checked by hand.
4. **fix-writes** (`--show fix-writes`). The write path records done only after the tool confirms. The same 100 records checked again: wrong 4 -> 1 (4.0% -> 1.0%), 95% interval 0.2% to 5.4%. Still DO NOT TRUST THE RECORD at 5%: one error in 100 leaves the top just over the bar. Checking 200 (the same 100 and 100 more) finds 1 wrong, 0.1% to 2.8%: TRUST THE RECORD. The true rate falls from 6.2% to 0.7%; what is left is the 3 duplicates, which the fix does not touch (a write that can be retried needs a key that makes the retry harmless). Price: 100 records checked again, and 200 to show the fix passes the bar.

## Other seeds

On 100 seeds (28000 to 28099), `python3 audit.py --seeds 100` prints:

```
on 100 seeds (28000 to 28099), the median and the range:
  trust, records wrong (truth)          median   6.2%   min   3.5%   max   9.4%
  sample of 100, estimate               median   6.0%   min   1.0%   max  14.0%
  targeted 100, weighted                median   5.9%   min   0.8%   max  12.6%
  fix-writes, records wrong (truth)     median   0.7%   min   0.0%   max   2.2%
  fix-writes, sample of 100, estimate   median   1.0%   min   0.0%   max   3.0%
  giveup on the record                  median  14.3%   min   9.6%   max  18.8%
  giveup on the truth                   median  13.5%   min   9.0%   max  18.0%
  verdict TRUST THE RECORD at 5.0%: sample of 100 on 0 seeds, fix-writes sample of 100 on 39, fix-writes sample of 200 on 95
  the typical seed for trust, the closest to its median: 28066
```

A sample of 100 never trusts the shipped record. After the fix, 100 checks are enough on 39 seeds of 100, and 200 checks on 95. The price of proving a fix is usually more hand checks than finding the problem took.

## The check

It writes, one row per record or ticket:

- `records.csv`: every record as shipped, with `verified` from the truth (a full audit nobody does; the simulation knows) and the giveup columns, `outcome` as the record says it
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

The check takes one simple random sample. For a targeted sample, run it once per kind: each kind's interval is valid for that kind, and the overall rate is each kind's rate weighted by its share of the records, as above. The tests in `tests/test_audit.py` rebuild that weighted rate from the check's own numbers.

## The method

The interval is the Wilson score interval (Wilson EB, 1927, Journal of the American Statistical Association 22(158):209-212, doi:10.1080/01621459.1927.10502953). It stays inside 0 to 1 and does not collapse to 0 to 0 when nothing is wrong, which the plain normal interval does; Brown, Cai and DasGupta (2001, Statistical Science 16(2):101-133, doi:10.1214/ss/1009213286) compare the two and recommend Wilson for small samples. The verdict holds the top of the two-sided 95% interval, which is a one-sided 97.5% bound, to the bar. The check also prints the one-sided 95% bound that audit sampling usually quotes, for reference.

The second source must be independent of the system being checked. Here it is the payment and order systems, not the agent's record. The system's own logs, or a status field it wrote itself, would repeat its mistakes and agree with it.

## Honest limits

- The world is made up. The four ways the record goes wrong are plausible, not measured, and their rates (a timeout is 40% of retryable failures, a duplicate 1% of done writes) are chosen, not observed.
- The auditor here is perfect: a record checked against the payment and order systems is always judged right. A real second source has its own errors, and the check cannot see them.
- The interval assumes a random sample from the records the number is about. A sample of the easy cases, or of last week only, gives a narrow interval around the wrong number.
- One error rate does not say which way the errors push another number. Here 6.2% of records are wrong and the giveup share moves by less than a point, because the errors cancel. That is why the check does not re-score other checks from its rate: it prints the pairs that disagree, and the honest next step is to re-run the other check on verified labels.
- The targeted setup uses a simple stratified estimator. It gives each kind its own interval, but no single interval for the weighted rate.

## CI floor

`python3 audit.py --check` fails if the numbers above, the 100-seed range and the choice of seed included, stop coming out of the code (`published.json`).
