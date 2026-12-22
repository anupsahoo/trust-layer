"""Check: how often the record is wrong (edition 28).

Every other check reads the system of record and takes it as true. This one measures how often the record
is wrong, from a sample someone checked by hand or against another system. One row per sampled item:

  item      the record checked, named once
  recorded  what the system of record says, as a label, for example done
  verified  what the second, independent source says, as a label in the same words

Labels are compared without case or surrounding spaces. The error rate is the share of items where the two
differ, with a 95% Wilson score interval (Wilson, 1927; Brown, Cai and DasGupta, 2001). The record is trusted
when the top of that two-sided interval, which is a one-sided 97.5% upper bound, is at the bar or under it,
so a small clean sample cannot pass by luck. The one-sided 95% upper bound that audit sampling often quotes is
printed too, for reference; the verdict does not use it. With no errors, the plain normal (Wald) interval says
0 to 0; the Wilson top is z^2 / (n + z^2), close to the rule of three, 3 / n. When the sample is so small
that even no errors at all would leave the top over the bar, the check says so, gives the number of items
needed, and does not pass.
The interval assumes the items were sampled at random from the records the number is about, and that the
second source is independent of the system being checked: not its own logs, not a field it wrote itself.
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


def needed(bar: float, z: float = Z) -> int:
    """The fewest items for which the interval's top, with no errors, is at the bar or under it.
    From z^2 / (n + z^2) <= bar: n >= z^2 (1 - bar) / bar, then confirmed with the interval itself."""
    if not 0 < bar <= 1:
        raise ValueError("bar must be more than 0 and at most 1")
    n = max(1, math.ceil(z * z * (1 - bar) / bar) - 2)
    while wilson(0, n, z)[1] > bar:
        n += 1
    return n


def verdict(wrong: int, n: int, bar: float) -> str:
    if wilson(0, n)[1] > bar:
        return "SAMPLE TOO SMALL"
    return "TRUST THE RECORD" if wilson(wrong, n)[1] <= bar else "DO NOT TRUST THE RECORD"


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
    print(f"{n} records checked against a second source")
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
        three = f"; the rule of three says about {3 / n:.1%}" if n >= 30 else ""    # 3 / n holds for 30 or more
        print(f"no errors is not a rate of 0: the 95% interval still reaches {high:.1%}. A plain normal interval would say "
              f"0.0% to 0.0%{three}")
    result = verdict(wrong, n, args.bar)
    if result == "SAMPLE TOO SMALL":
        print(f"too few items for this bar: with no errors at all, the 95% interval for {n} items still reaches "
              f"{wilson(0, n)[1]:.1%}, over {args.bar:.1%}. Check at least {needed(args.bar)} items.")
    print(f"bar: the record wrong at most {args.bar:.1%}, held to the top of the two-sided 95% interval   verdict: {result}")
    return 1 if args.gate and result != "TRUST THE RECORD" else 0
