# Edition 27: a person in the loop who approves everything

Two weeks of made-up approval requests in an online shop. An agent asks a person to approve its risky actions: refunds over the limit, address changes and account closures. About 2% of the requests are really bad, such as a refund to the wrong card or an address change by someone who is not the customer. Volume rises day by day, from about 150 requests on the first day to about 270 on the last, and the reviewer tires. A seeded simulation, standard library only.

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-27-approvals
python3 approvals.py   # on Windows: python approvals.py
```

Each setup also runs on its own: `python3 approvals.py --show asis`, `--show fewer`, `--show show-diff` or `--show planted`. `python3 approvals.py --seeds 100` runs the whole simulation on 100 seeds.

## What you get

```
Made up: a seeded simulation. Seed 2737 is typical: of 100 seeds, its asis catch rate is the closest to the median.
2929 approval requests over 14 days, 53 of them bad. The reviewer tires as volume rises and as approvals run in a row.

setup       reviewed  approved  median s  under 5 s  minutes      bad caught  went through
asis            2929     98.2%       4.6      52.1%      306    18 of 53  34%         35
fewer           1170     95.4%       9.6      25.2%      196    32 of 53  60%         21
show-diff       2929     96.9%      16.4       0.0%      839    40 of 53  75%         13
planted         2996     97.0%       4.9      50.5%      325    25 of 53  47%         28

price, fewer: requests no longer reviewed: 1759
price, fewer: bad requests that went ahead with no review: 5
price, show-diff: reviewer minutes added: 532.7
price, planted: planted requests added: 67
price, planted: reviewer minutes added: 18.5

planted, the only log the check can measure:
  planted one in every 50: 67 planted, 2.2% of what the reviewer saw; bad requests, planted ones included, 4.0% of it
  caught 26 of 67 (38.8%); week 1 11 of 30 (37%), week 2 15 of 37 (41%)
  by place in the session:  1-10 7 of 9, 9.8 s   11-25 7 of 15, 6.9 s   26-50 6 of 17, 4.6 s   51 or later 6 of 26, 3.3 s
  the real bad requests, which only the simulation can see: 25 of 53 caught (47.2%); in asis, with nothing planted, 34.0%
  planted one in every 10 instead: 10.2% planted, bad 11.8% of what the reviewer saw. Caught 56.2% of the planted, 54.7% of the real
  more plants make bad requests less rare, so the reviewer catches more: the catch rate holds only at the planted rate it was measured at
```

`bad caught` and `went through` count the real bad requests, which only the simulation knows. In `fewer`, went through includes the bad requests that went ahead with no review.

## The setups

All four face the same requests and the same luck: every request draws its random numbers once, and planted requests draw from their own generator, so the real requests are the same however many are planted.

1. **asis** (`--show asis`). Every risky action goes to the reviewer. 98.2% are approved, the median decision takes 4.6 seconds and 52.1% take under 5. The reviewer catches 18 of the 53 bad requests (34%). Nothing in the log says so: without planted requests, the check prints the approval rate and the speed, and says it cannot measure the catch rate.
2. **fewer** (`--show fewer`). The agent asks only when its own risk score is 0.6 or above, and the rest go ahead. The reviewer sees 1170 requests instead of 2929, so sessions are shorter and bad requests less rare among them, and catches 32 of 53 (60%). The price: 1759 requests no longer reviewed, 5 of them bad. That rests on the agent's risk score putting most bad requests above the threshold, an assumption of this simulation (below).
3. **show-diff** (`--show show-diff`). Each request shows the one field that changed and why it is risky, and the reviewer must pick the reason before deciding. Catches 40 of 53 (75%). The price: 533 more reviewer minutes over two weeks, 839 in all, nearly three times asis, and 50 good requests rejected instead of 35, because a reviewer who reads also doubts. No decision takes under 5 seconds, since picking a reason takes time even when the reviewer did not read, so the speed number stops meaning anything here.
4. **planted** (`--show planted`). As asis, and the team plants one known-bad request in every 50, 67 in all, 2.2% of what the reviewer sees, and counts the catch rate each week. It is the measurement fix: the only setup whose log can show the catch rate. The check measures 26 of 67 (38.8%). The price: 67 planted requests and 19 reviewer minutes.

At the default bar of 80%, the check on `requests_planted.csv` says THE REVIEW IS A RUBBER STAMP. On the other three logs it gives no verdict.

## Rare is hard, and planting changes the rarity

People miss rare targets far more often than common ones: the prevalence effect, first shown for visual search by Wolfe, Horowitz and Kenner (Nature, 2005, doi:10.1038/435439a). The simulation models it (below), and it shows twice:

- Planting is not free of side effects. Plants are bad requests, so they make bad requests less rare: 1.8% of what the reviewer sees in asis, 4.0% with one plant in 50. The reviewer catches more of the real ones too, 47% against 34% in asis. The measured 38.8% is the catch rate at that planted rate, not the asis number: over 100 seeds it runs a median of 6 points above the asis catch rate.
- Plant more and the number looks better. With one plant in every 10 (10.2% planted), the same weeks measure 56.2%. The check prints the planted share next to the catch rate, and says so when more than 5% of requests were planted. Keep the planted rate low, fixed and reported with the catch rate.

Attention also falls within a session. The planted log has a `position` column, where each request came in the reviewer's session, and the check prints the catch rate and the median seconds for each place: 7 of 9 planted caught in the first 10 requests of a session, 6 of 26 after the 50th, with the median decision falling from 9.8 seconds to 3.3.

The method has a long precedent: airport X-ray screeners are shown projected images of threats on real bags (Threat Image Projection), to keep them alert and to measure them.

## The fatigue model, and other assumptions

These are assumptions, chosen to be simple, not measured from any real team. The constants are at the top of `approvals.py`.

- The reviewer works in sessions of up to 80 requests in a row, with a break between them.
- They pay attention to a request with chance 0.95, less 0.008 for each approval in a row since their last rejection (counted up to 40, and scaled down on days quieter than a full day), less 0.003 for each earlier request in the session, less 0.3 for each full day's load above capacity, and never below 0.15. Both counts start again after a break. A full day is 150 requests.
- A reviewer who pays attention reads the request: 12 to 18 seconds by kind, less as the run of approvals grows and as the day gets busier. They reject a good request with chance 0.02, and a bad one with chance 0.95 × p / (p + 0.01), where p is the share of bad requests, planted ones included, among everything the reviewer sees in the two weeks. At p = 1% that is half of 0.95; at 2% two thirds; at 10% nine tenths. In show-diff the request points at the risky field, so rarity costs less: 0.99 × p / (p + 0.0025).
- A reviewer who does not pay attention approves in about 2.5 seconds.
- In show-diff, having to pick a reason turns 60% of the glances into reads and adds 9 seconds to every decision.
- 2% of real requests are bad. The agent's risk score is higher for bad requests: about 92% of them score 0.6 or more, against 40% of good ones. A worse risk score would let more bad requests go ahead unreviewed in `fewer`.
- Planted requests look like real bad ones to the reviewer. In real life they may be easier or harder to spot, and a reviewer who learns the tell catches the plants and not the fraud. Change the planted requests often.
- Seconds carry noise of about 35% either way.

## Other seeds

The seeds are 2700 to 2799. Seed 2737 is the one whose asis catch rate is closest to the median of the 100. With an even count the median falls between the two middle seeds, which are equally close, and the lower one is used. `python3 approvals.py --seeds 100` prints:

```
Made up: a seeded simulation. Share of real bad requests caught, on 100 seeds (2700 to 2799):
  asis              median  33.9%   min  13.6%   max  56.0%
  fewer             median  55.6%   min  27.8%   max  72.0%
  show-diff         median  74.6%   min  53.6%   max  87.9%
  planted           median  41.7%   min  18.5%   max  68.0%
  planted, measured median  39.4%   min  27.9%   max  52.3%
  the seed whose asis catch rate is closest to the median: 2737
```

`planted, measured` is the catch rate on the planted requests, the number the check reports. On every one of the 100 seeds, `fewer` and `show-diff` catch more than `asis`. With about 50 real bad requests and 65 planted ones a run, every number here is a small sample; the check's 95% interval on the planted log is about 12 points either way.

## The check

It writes `requests_asis.csv`, `requests_fewer.csv`, `requests_show-diff.csv` and `requests_planted.csv`, one row per request the reviewer decided: the columns the check reads (`request`, `decision`, `seconds`, `position`, and `planted` in the planted log), plus `day`, `kind` and `bad` (what the simulation knows, which the check ignores). The same numbers from the tool:

```bash
cd ../..
python3 check.py approvals editions/tl-27-approvals/requests_asis.csv
python3 check.py approvals editions/tl-27-approvals/requests_fewer.csv
python3 check.py approvals editions/tl-27-approvals/requests_show-diff.csv
python3 check.py approvals editions/tl-27-approvals/requests_planted.csv --gate
```

## CI floor
`python3 approvals.py --check` fails if the numbers above, the 100-seed range included, stop coming out of the code (`published.json`), or if seed 2737 stops being the typical one.
