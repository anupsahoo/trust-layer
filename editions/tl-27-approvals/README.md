# Edition 27: a person in the loop who approves everything

**An approval log alone cannot tell you whether the reviewer catches anything.** In this simulation, the log shows 98.7% approved in a median of 3.6 seconds. That is what a careful reviewer looks like on an honest stream, and also what a reviewer who approves everything looks like. Planting known-bad requests is the only setup here whose log measures the catch rate, and the number it gives holds only at the rate the requests were planted.

Two weeks of made-up approval requests in an online shop. An agent asks a person to approve its risky actions: refunds over the limit, address changes and account closures. About 2% of the requests are really bad, such as a refund to the wrong card or an address change by someone who is not the customer. Volume rises day by day, from about 150 requests on the first day to about 270 on the last, and the reviewer tires. A seeded simulation, standard library only.

```bash
git clone https://github.com/anupsahoo/trust-layer
cd trust-layer/editions/tl-27-approvals
python3 approvals.py   # on Windows: python approvals.py
```

Each setup also runs on its own, with the sweeps: `python3 approvals.py --show asis`, `--show fewer`, `--show show-diff` or `--show planted`. `python3 approvals.py --seeds 100` runs the whole simulation on 100 seeds and prints each fix's effect seed by seed.

## What you get

```
Made up: a seeded simulation. Seed 2725 is typical: of 100 seeds, its asis catch rate is the closest to the median.
2959 approval requests over 14 days, 60 of them bad. The log of asis shows 98.7% approved in a median 3.6 seconds,
and cannot show whether the reviewer catches anything. The catch rates below are the simulation's, from an assumed model.

setup       reviewed  approved  median s  under 5 s  minutes  real bad caught  went through
asis            2959     98.7%       3.6      63.1%      254     18 of 60  30%          42
fewer           1240     96.0%       9.1      25.2%      201     35 of 60  58%          25
show-diff       2959     97.3%      16.3       0.0%      840     39 of 60  65%          21
planted         3019     97.8%       3.8      59.1%      281     25 of 60  42%          35

price, fewer: requests no longer reviewed: 1719
price, fewer: bad requests that went ahead with no review: 3
price, show-diff: reviewer minutes added: 585.7
price, planted: planted requests added: 60
price, planted: reviewer minutes added: 27
price, planted: the time to write the planted requests, not counted

planted, the only log the check can measure:
  planted one in every 50: 60 planted, 2.0% of what the reviewer saw; bad requests, planted ones included, 4.0% of it
  caught 23 of 60 (38.3%); week 1 9 of 25, week 2 14 of 35
  by place in the session, planted caught:  1-10: 4 of 6   11-25: 3 of 4   26-50: 6 of 8   51 or later: 10 of 42
  planted one in every 10 instead: 10.0% planted, caught 153 of 328 (46.6%)
  the catch rate holds only at the planted rate it was measured at
```

`real bad caught` and `went through` count the real bad requests, which only the simulation knows. No real log has these two columns. In `fewer`, went through includes the bad requests that went ahead with no review.

## Read the catch rates as outputs of assumptions

Every catch rate on the real bad requests comes out of the model below, and two parts of it decide most of the result:

- **How much rarity hurts** (`prevalence_half`). A reviewer who reads a bad request catches it with chance 0.95 × p / (p + `prevalence_half`), where p is the share of bad requests among what they see. The asis catch rate, and how much planting lifts the real catch rate, are outputs of this assumed curve, not findings. The sweep below shows them under four values.
- **What show-diff does** (`forced`, `detect_diff`, `prevalence_half_diff`). show-diff's gain is put in through these three inputs. With all three off, show-diff is only slower, and its median gain is +1.8 points, between -4.0 and +8.9 on 90% of seeds.

The edition's lesson does not rest on these curves. On seed 2725, across the four values of `prevalence_half`, asis approves 98.4% to 98.9% in a median of 3.6 to 3.7 seconds, while its catch rate runs from 47% down to 22%. The log cannot tell those worlds apart. The planted requests can.

## Each fix, seed by seed

The default seed is typical for asis, but its differences are not all typical: planting's side effect is +11.7 points on seed 2725 and +6.0 at the median. So the effects quoted are paired: each fix minus asis on the same seed, over 100 seeds. `python3 approvals.py --seeds 100` prints:

```
Made up: a seeded simulation. On 100 seeds (2700 to 2799), share of real bad requests caught:
  asis              median  29.9%   min  14.6%   max  50.8%
  fewer             median  55.0%   min  37.0%   max  69.8%
  show-diff         median  64.3%   min  47.4%   max  76.2%
  planted           median  35.7%   min  18.8%   max  53.8%
  planted, measured median  33.6%   min  20.0%   max  52.5%
each fix against asis, seed by seed, in points (5th to 95th percentile; seeds above 0):
  fewer - asis            median  +25.0    +15.5 to  +36.4   100 of 100
  show-diff - asis        median  +34.3    +22.4 to  +43.6   100 of 100
  planting's side effect  median   +6.0     +0.0 to  +16.0   94 of 100
  measured - asis         median   +4.6    -10.6 to  +16.3   71 of 100
medians, under four values of prevalence_half (show-diff's is a quarter of it):
  value      asis  fewer   diff  planted  measured  side effect
  0.0       44.8%  67.4%  74.2%    46.7%     43.3%         +1.7
  0.0025    39.5%  64.5%  71.3%    44.0%     40.7%         +3.8
  0.01      29.9%  55.0%  64.3%    35.7%     33.6%         +6.0
  0.02      21.2%  47.3%  57.4%    29.7%     27.1%         +8.9
  0.01 is the setting used. At 0, how rare bad requests are does not matter.
show-diff against asis, in points, with only some of its three inputs on:
  none: only slower       median   +1.8     -4.0 to   +8.9   61 of 100
  forced reason only      median  +22.4    +16.0 to  +30.9   100 of 100
  pointer only            median   +8.9     +1.7 to  +20.0   96 of 100
  all, as in the setup    median  +34.3    +22.4 to  +43.6   100 of 100
the seed whose asis catch rate is closest to the median: 2725
```

`planting's side effect` is the planted setup's catch rate on real bad requests minus asis: plants make bad requests less rare, so the reviewer catches more of the real ones too. `measured - asis` is the planted catch rate, the number the check reports, minus the asis catch rate. The 100 seeds are 2700 to 2799. Seed 2725 is the one whose asis catch rate is closest to the median. With an even count the median falls between the two middle seeds, which are equally close, and the lower one is used.

## The setups

All four face the same requests and the same luck: every request draws its random numbers once, and planted requests draw from their own generator, so the real requests are the same however many are planted.

1. **asis** (`--show asis`). Every risky action goes to the reviewer. 98.7% are approved, the median decision takes 3.6 seconds and 63.1% take under 5. Without planted requests, the check prints the approval rate and the speed, and says it cannot measure the catch rate.
2. **fewer** (`--show fewer`). The agent asks only when its own risk score is 0.6 or above, and the rest go ahead. The reviewer sees 1240 requests instead of 2959, so sessions are shorter and bad requests less rare among them. Median effect over 100 seeds: +25.0 points against asis. The price: 1719 requests no longer reviewed, 3 of them bad. That rests on the risk score putting about 92% of bad requests above the threshold, an assumption. With a weaker score (a bad request scores u^0.5, so about 64% clear 0.6), 21 bad requests go ahead unreviewed and the catch rate falls from 58.3% to 35.0%, near asis.
3. **show-diff** (`--show show-diff`). Each request points at the field that changed and why it is risky, and the reviewer must pick the reason before deciding. In 15% of bad requests the pointer is on the wrong field, and a reviewer who reads it is misled: half the plain chance of catching it. Median effect: +34.3 points, conditional on the three inputs above. The price: 586 more reviewer minutes over two weeks, 840 in all, 3.3 times asis, and 40 good requests rejected instead of 19. The extra minutes tire the reviewer like any others. No decision takes under 5 seconds, because picking a reason takes time even without reading, so the speed number stops meaning anything here.
4. **planted** (`--show planted`). As asis, and the team plants one known-bad request in every 50 requests, at a fixed rate across the two weeks: 60 in all, 2.0% of what the reviewer sees. It is the measurement fix: the only setup whose log can show the catch rate. The check measures 23 of 60 (38.3%). The price: 60 planted requests, 27 reviewer minutes, and the time to write good plants, which is not counted here.

At the default bar of 80%, the check on `requests_planted.csv` says THE REVIEW IS A RUBBER STAMP. On the other three logs it gives no verdict.

## The planted rate is part of the number

People miss rare targets far more often than common ones: the prevalence effect, first shown for visual search by Wolfe, Horowitz and Kenner (Nature, 2005, doi:10.1038/435439a). Plants are bad requests, so they make bad requests less rare: 2.0% of what the reviewer sees in asis, 4.0% with one plant in 50. In this model the reviewer then catches more of everything bad. Plant one in every 10 instead and the same weeks measure 46.6% instead of 38.3%. So the check prints the planted share next to every catch rate, and with `--real-bad` it warns when plants are at least half as common as your estimate of real bad requests. Here they are as common, so the measured rate is likely above what the reviewer catches with nothing planted: a median of +4.6 points above asis over 100 seeds. There is no safe planted share, only a reported one. Keep it low and fixed, and quote it with the catch rate.

Attention also falls within a session. The logs have a `position` column, where each request came in the reviewer's session, and the check prints the planted caught and the median seconds for each place. On this seed: 4 of 6 planted caught in the first 10 requests of a session, 10 of 42 after the 50th.

The method has a long precedent: airport X-ray screeners are shown projected images of threats on real bags (Threat Image Projection), to keep them alert and to measure them.

## The model, and other assumptions

These are assumptions, chosen to be simple, not measured from any real team. They are all in `MODEL` at the top of `approvals.py`.

- The reviewer works in sessions of up to 20 minutes of work, with a break between them.
- They pay attention to a request with chance 0.95, less 0.008 for each approval in a row since their last rejection (counted up to 40, and scaled down on days quieter than a full day), less 0.015 for each minute worked in the session, less 0.3 for each full day's load above capacity, and never below 0.15. Both the run of approvals and the minutes start again after a break. A full day is 150 requests. Because tiredness counts minutes, slower decisions tire the reviewer too.
- A reviewer who pays attention reads the request: 12 to 18 seconds by kind, less as the run of approvals grows and as the day gets busier. They reject a good request with chance 0.02, and a bad one with chance 0.95 × p / (p + 0.01). In show-diff the pointer uses 0.99 × p / (p + 0.0025), except when it is on the wrong field.
- p is the share of bad requests, planted ones included, over the whole two weeks of what the reviewer sees in that setup, one number per setup. A real reviewer's sense of how rare bad requests are builds up as they go; this model takes it as already settled.
- A reviewer who does not pay attention approves in about 2.5 seconds.
- In show-diff, having to pick a reason turns 60% of the glances into reads and adds 9 seconds to every decision.
- 2% of real requests are bad. A bad request's risk score is u^0.2 for a uniform u, a good one's is u.
- Planted requests look like real bad ones to the reviewer. In real life they may be easier or harder to spot, and a reviewer who learns the tell catches the plants and not the fraud. Change the planted requests often.
- The check's interval takes the planted requests as independent. If plants cluster, such as several on a bad day, the interval is too narrow.
- Seconds carry noise of about 35% either way.

## The check

It writes `requests_asis.csv`, `requests_fewer.csv`, `requests_show-diff.csv` and `requests_planted.csv`, one row per request the reviewer decided: the columns the check reads (`request`, `decision`, `seconds`, `position`, and `planted` in the planted log), plus `day`, `kind` and `bad` (what the simulation knows, which the check ignores). The same numbers from the tool:

```bash
cd ../..
python3 check.py approvals editions/tl-27-approvals/requests_asis.csv
python3 check.py approvals editions/tl-27-approvals/requests_fewer.csv
python3 check.py approvals editions/tl-27-approvals/requests_show-diff.csv
python3 check.py approvals editions/tl-27-approvals/requests_planted.csv --real-bad 0.02 --gate
```

## CI floor
`python3 approvals.py --check` fails if the numbers above, the paired effects and both sweeps included, stop coming out of the code (`published.json`), or if seed 2725 stops being the typical one.
