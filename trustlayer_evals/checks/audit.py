"""Check: how often the record is wrong (edition 28).

Every other check reads the system of record and takes it as true. This one measures how often the record's
status label is wrong, from a sample someone checked by hand or against another system. It compares one label
per row: it measures label agreement, not that the record is right in every field (a refund for the wrong amount
still matches "done"). One row per sampled item:

  item      the record checked, named once
  recorded  what the system of record says, as a label, for example done
  verified  what the second, independent source says, as a label in the same words

Labels are compared without case or surrounding spaces, and nothing else: "complete" against "done" counts as
an error, so map synonyms to one word before running it. The error rate is the share of items where the two
differ, with a 95% Wilson score interval (Wilson, 1927; Brown, Cai and DasGupta, 2001). Verdicts:
  SHOWN OVER THE BAR       the bottom of the interval is over the bar: the record is shown to be wrong too often
  SAMPLE TOO SMALL         even no errors would leave the top over the bar; it gives the number of items needed
  TRUST THE RECORD         the top of the two-sided interval, a one-sided 97.5% upper bound, is at the bar or under
  DO NOT TRUST THE RECORD  neither: not shown to be under the bar, and not shown to be over it
Only TRUST THE RECORD passes, so a small clean sample cannot pass by luck. The one-sided 95% upper bound that audit
sampling often quotes is printed too, for reference; the verdict does not use it. With no errors, the plain normal
(Wald) interval says 0 to 0; the one-sided 95% Wilson top is close to the rule of three, 3 / n, which is also a
one-sided 95% bound.
The interval assumes the items were sampled at random from the records the number is about, and that the
second source is independent of the system being checked: not its own logs, not a field it wrote itself. It treats
the records as an endless stream; when the sample is a large share of a small set of records, drawn without
replacement, the interval is wider than it needs to be. A sample of records cannot find a record that is missing,
and duplicate records are found by a pass over every record, not by a sample.
"""
from __future__ import annotations

import math
from collections import Counter

from ..common import BadInput, numbered, read_rows

# The normal quantiles, written out: NormalDist().inv_cdf can differ in the last digit between builds, and the
# numbers must come out the same on every machine.
Z = 1.9599639845400543              # the 97.5% point: a two-sided 95% interval, its top a one-sided 97.5% bound
Z_ONE_SIDED = 1.6448536269514729    # the 95% point: a one-sided 95% upper bound, printed for reference only
COLUMNS = ("item", "recorded", "verified")


def wilson(wrong: int, n: int, z: float = Z) -> tuple[float, float]:
    """The Wilson score interval for wrong out of n (Wilson, 1927). It stays inside 0 to 1, and with no errors
    its top is z^2 / (n + z^2), not 0 as the plain normal interval would say."""
    if n < 1 or not 0 <= wrong <= n:
        raise ValueError("wrong must be from 0 to n, and n 1 or more")
    p, z2 = wrong / n, z * z
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z / (1 + z2 / n) * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return (0.0 if wrong == 0 else max(0.0, centre - half)), (1.0 if wrong == n else min(1.0, centre + half))


def needed(bar: float, errors: int = 0, z: float = Z) -> int:
    """The fewest items for which the interval's top, with this many errors found, is at the bar or under it.
    With none, from z^2 / (n + z^2) <= bar: n >= z^2 (1 - bar) / bar. Each count is confirmed with the interval."""
    if not 0 < bar <= 1:
        raise ValueError("bar must be more than 0 and at most 1")
    if errors == 0:
        n = max(1, math.ceil(z * z * (1 - bar) / bar) - 2)
    else:
        n = needed(bar, errors - 1, z)      # one more error never needs fewer items
    while wilson(errors, max(n, errors + 1), z)[1] > bar:
        n += 1
    return max(n, errors + 1)


def verdict(wrong: int, n: int, bar: float) -> str:
    low, high = wilson(wrong, n)
    if low > bar:                   # first: errors enough to show it, however small the sample
        return "SHOWN OVER THE BAR"
    if wilson(0, n)[1] > bar:
        return "SAMPLE TOO SMALL"
    return "TRUST THE RECORD" if high <= bar else "DO NOT TRUST THE RECORD"


def audit_numbers(path: str) -> dict:
    rows = read_rows(path, COLUMNS)
    seen: dict[str, int] = {}
    pairs: list[tuple[str, str]] = []
    for line, row in numbered(rows):
        item = row["item"]
        if not item:
            raise BadInput(f"{path}, row {line}: the item column is empty")
        if item in seen:
            raise BadInput(f"{path}, row {line}: item {item!r} is also on row {seen[item]}. Check each item once")
        seen[item] = line
        recorded, verified = row["recorded"].lower(), row["verified"].lower()
        if not recorded:
            raise BadInput(f"{path}, row {line}: recorded is empty. Write what the record says, for example done")
        if not verified:
            raise BadInput(f"{path}, row {line}: verified is empty. Leave out the items nobody checked")
        pairs.append((recorded, verified))
    n = len(pairs)
    table = Counter(pairs)
    wrong = sum(c for (r, v), c in table.items() if r != v)
    low, high = wilson(wrong, n)
    said = Counter(r for r, _ in pairs)
    return {"n": n, "wrong": wrong, "error_rate": wrong / n, "interval": [low, high],
            "upper_one_sided_95": wilson(wrong, n, Z_ONE_SIDED)[1],
            "by_recorded": {r: {"n": said[r], "wrong": sum(c for (x, v), c in table.items() if x == r and v != r)}
                            for r in sorted(said, key=lambda r: (-said[r], r))},
            "mismatches": [{"recorded": r, "verified": v, "count": c}
                           for (r, v), c in sorted(table.items(), key=lambda x: (-x[1], x[0])) if r != v]}


def cmd_audit(args) -> int:
    if not 0 < args.bar <= 1:
        raise BadInput("--bar is the most share of records that may be wrong, a number more than 0 and at most 1")
    r = audit_numbers(args.csv)
    n, wrong = r["n"], r["wrong"]
    low, high = r["interval"]
    print(f"{n} records: the record's label checked against a second source's")
    print(f"the record was wrong on {wrong} of {n} ({r['error_rate']:.1%})   95% interval {low:.1%} to {high:.1%}   "
          f"one-sided 95% upper bound {r['upper_one_sided_95']:.1%}")
    width = max(len("record says"), *(len(x) for x in r["by_recorded"])) + 2
    print("by what the record says:")
    print(f"  {'record says':<{width}}{'checked':>8}{'wrong':>8}{'share wrong':>13}")
    for label, x in r["by_recorded"].items():
        print(f"  {label:<{width}}{x['n']:>8}{x['wrong']:>8}{x['wrong'] / x['n']:>13.1%}")
    if r["mismatches"]:
        print("where the record was wrong:")
        texts = [f"record says {m['recorded']}, check found {m['verified']}" for m in r["mismatches"]]
        width = max(len(t) for t in texts) + 2
        for t, m in zip(texts, r["mismatches"]):
            print(f"  {t:<{width}}{m['count']:>6}")
    else:
        print("the record matched the check on every item")
        three = f", the rule of three {3 / n:.1%}" if n >= 30 else ""    # 3 / n holds for 30 or more
        print(f"no errors is not a rate of 0. The verdict's one-sided 97.5% bound still reaches {high:.1%}. One-sided 95%: "
              f"Wilson {r['upper_one_sided_95']:.1%}{three}. A plain normal interval would say 0.0% to 0.0%")
    result = verdict(wrong, n, args.bar)
    if result == "SAMPLE TOO SMALL":
        print(f"too few items for this bar: with no errors at all, the 95% interval for {n} items still reaches "
              f"{wilson(0, n)[1]:.1%}, over {args.bar:.1%}. Check at least {needed(args.bar)} items.")
    elif result == "SHOWN OVER THE BAR":
        print(f"the bottom of the 95% interval, {low:.1%}, is over {args.bar:.1%}: the record is wrong too often")
    elif result == "DO NOT TRUST THE RECORD":
        print(f"not shown to be under {args.bar:.1%}, and not shown to be over it. Check more items, or fix the record")
    if result != "TRUST THE RECORD":
        print(f"a pass needs at least {needed(args.bar)} items with no errors found, " +
              ", ".join(f"{needed(args.bar, e)} with {e}" for e in range(1, 4)))
    print(f"bar: the record wrong at most {args.bar:.1%}, held to the one-sided 97.5% upper bound (the top of the "
          f"95% interval)   verdict: {result}")
    return 1 if args.gate and result != "TRUST THE RECORD" else 0
