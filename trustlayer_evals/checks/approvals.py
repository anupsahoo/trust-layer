"""Check 9: a person in the loop who approves everything (edition 27).

One row per approval request a person was asked to decide:

  request   an id
  decision  approved or rejected
  seconds   time from the request being shown to the decision
  planted   optional. 1 if the request was a deliberately bad one planted to test the reviewer,
            0 if not, empty if unknown
  position  optional. Where the request came in the reviewer's session: 1 for the first after a
            break, 2 for the next, and so on

It reports the approval rate, the median seconds to decide, and the share decided faster than
--min-seconds, too fast to have read the request. With planted rows it reports the catch rate on
them, the share rejected, with a seeded 95% interval from compare's bootstrap, and gives a verdict
against --bar. It prints the share of requests that were planted next to it: the more bad requests
a reviewer sees, the more they catch, so a catch rate holds only at the planted rate it was measured
at. With a position column it prints the requests, the median seconds and the planted caught for
each place in the session (POSITIONS), because attention falls as a session goes on.
Without planted rows the catch rate cannot be measured, so there is no verdict: neither a pass nor
a fail, and never a silent pass. With --gate that exits 2, as cost --gate does with no bar.
"""
from __future__ import annotations

import math
import statistics
import sys

from ..common import BadInput, numbered, read_rows
from .compare import N_BOOT, change_interval

DECISIONS = ("approved", "rejected")
SHOWN = 10      # planted requests listed as approved anyway
PASS, FAIL = "THE REVIEW CATCHES ENOUGH", "THE REVIEW IS A RUBBER STAMP"
POSITIONS = ((1, 10), (11, 25), (26, 50), (51, None))    # places in the session, first and last; None is no end
MANY_PLANTED = 0.05     # above this share, planting makes bad requests less rare and flatters the catch rate


def _position(value: str, path: str, line: int) -> int:
    try:
        n = int(value)
    except ValueError:
        n = 0
    if n < 1:
        raise BadInput(f"{path}, row {line}: position must be a whole number, 1 or more, got {value!r}")
    return n


def _bucket(n: int) -> str:
    lo, hi = next(b for b in POSITIONS if b[1] is None or n <= b[1])
    return f"{lo}-{hi}" if hi else f"{lo} or later"


def _seconds(value: str, path: str, line: int) -> float:
    try:
        s = float(value)
    except ValueError:
        s = -1.0
    if not math.isfinite(s) or s < 0:
        raise BadInput(f"{path}, row {line}: seconds must be a number, 0 or more, got {value!r}")
    return s


def _planted(value: str, path: str, line: int) -> bool | None:
    if value in ("", "1", "0"):
        return None if value == "" else value == "1"
    raise BadInput(f"{path}, row {line}: planted must be 1, 0 or empty, got {value!r}")


def approvals_numbers(path: str, min_seconds: float = 5.0, seed: int = 17) -> dict:
    rows = read_rows(path, ("request", "decision", "seconds"), optional=("planted", "position"))
    decided: list[tuple[str, bool, float, bool | None]] = []
    places: list[str] = []
    for line, row in numbered(rows):
        if not row["request"]:
            raise BadInput(f"{path}, row {line}: the request column is empty")
        decision = row["decision"].lower()
        if decision not in DECISIONS:
            raise BadInput(f"{path}, row {line}: decision must be approved or rejected, got {row['decision']!r}")
        decided.append((row["request"], decision == "approved", _seconds(row["seconds"], path, line),
                        _planted(row.get("planted", ""), path, line)))
        if "position" in row:
            places.append(_bucket(_position(row["position"], path, line)))
    n = len(decided)
    approved = sum(ok for _, ok, _, _ in decided)
    fast = sum(s < min_seconds for _, _, s, _ in decided)
    planted = [(r, ok) for r, ok, _, p in decided if p]
    caught = sum(not ok for _, ok in planted)
    result = {"n": n, "approved": approved, "rejected": n - approved, "approval_rate": approved / n,
              "median_seconds": statistics.median(s for _, _, s, _ in decided), "min_seconds": min_seconds,
              "fast": fast, "fast_share": fast / n, "planted": len(planted),
              "not_planted": sum(p is False for *_, p in decided), "unknown": sum(p is None for *_, p in decided),
              "caught": caught, "catch_rate": None, "interval": None, "seed": seed, "resamples": N_BOOT,
              "missed": [r for r, ok in planted if ok][:SHOWN], "planted_share": len(planted) / n, "by_position": None}
    if planted:
        result["catch_rate"] = caught / len(planted)
        result["interval"] = list(change_interval([0.0 if ok else 1.0 for _, ok in planted], seed))
    if places:
        result["by_position"] = []
        for b in dict.fromkeys(_bucket(lo) for lo, _ in POSITIONS):
            here = [d for d, place in zip(decided, places) if place == b]
            if here:
                mine = [ok for _, ok, _, p in here if p]
                result["by_position"].append({
                    "position": b, "n": len(here), "approval_rate": sum(ok for _, ok, _, _ in here) / len(here),
                    "median_seconds": statistics.median(s for _, _, s, _ in here), "planted": len(mine),
                    "caught": sum(not ok for ok in mine), "catch_rate": sum(not ok for ok in mine) / len(mine) if mine else None})
    return result


def cmd_approvals(args) -> int:
    if not 0 <= args.bar <= 1:
        raise BadInput("--bar is the least share of planted bad requests the reviewer must reject, a number from 0 to 1")
    if not 0 <= args.min_seconds < math.inf:
        raise BadInput("--min-seconds is the fewest seconds needed to read a request, a number 0 or more")
    r = approvals_numbers(args.csv, args.min_seconds, args.seed)
    n = r["n"]
    print(f"{n} approval requests")
    print(f"{'approved:':<34}{r['approved']:>6}   {r['approval_rate']:6.1%}")
    print(f"{'median seconds to decide:':<34}{r['median_seconds']:>6.1f}")
    print(f"{f'decided in under {args.min_seconds:g} seconds:':<34}{r['fast']:>6}   {r['fast_share']:6.1%}"
          "   too fast to have read the request")
    if r["by_position"]:
        print("by place in the reviewer's session:")
        print(f"  {'position':<13}{'requests':>9}{'approved':>10}{'median s':>10}{'planted caught':>18}")
        for b in r["by_position"]:
            got = "-" if not b["planted"] else f"{b['caught']} of {b['planted']}  {b['catch_rate']:4.0%}"
            print(f"  {b['position']:<13}{b['n']:>9}{b['approval_rate']:>10.1%}{b['median_seconds']:>10.1f}{got:>18}")
    if r["catch_rate"] is None:
        print("no planted bad requests (no row with planted 1), so the catch rate cannot be measured.")
        print(f"An approval rate of {r['approval_rate']:.1%} cannot say whether the reviewer reads: plant known-bad "
              "requests, mark them planted 1, and run it again.")
        print("no verdict, neither a pass nor a fail")
        if args.gate:
            if not getattr(args, "json", False):
                print("trustlayer-evals: approvals --gate needs planted rows; without them there is nothing to pass",
                      file=sys.stderr)
            return 2
        return 0
    lo, hi = r["interval"]
    print(f"{'planted bad requests:':<34}{r['planted']:>6}   {r['planted_share']:6.1%}   of all requests")
    print(f"{'  caught (rejected):':<34}{r['caught']:>6}   {r['catch_rate']:6.1%}   95% interval {lo:.1%} to {hi:.1%} "
          f"(bootstrap over planted requests, {r['resamples']} resamples, seed {r['seed']})")
    if r["caught"] in (0, r["planted"]):
        print(f"  every planted request ended the same way, so the interval cannot show the doubt. With {r['planted']}, "
              f"the true rate may still be up to {3 / r['planted']:.1%} from it (the rule of three)")
    if r["planted_share"] > MANY_PLANTED:
        print(f"  over {MANY_PLANTED:.0%} planted: bad requests are less rare than in real use, and reviewers catch more of "
              "what is common, so this catch rate is likely too high")
    if r["missed"]:
        more = " ..." if r["planted"] - r["caught"] > len(r["missed"]) else ""
        print(f"  approved anyway: {', '.join(r['missed'])}{more}")
    ok = r["catch_rate"] >= args.bar
    print(f"bar: catch rate on planted bad requests at least {args.bar:.1%}   verdict: {PASS if ok else FAIL}")
    return 1 if args.gate and not ok else 0
