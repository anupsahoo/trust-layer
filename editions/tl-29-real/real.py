"""The Trust Layer, edition 29: the checks on real agent runs, from tau2-bench.

No simulation of our own. Every number here comes from conversations recorded by tau2-bench, a public benchmark
for customer-service agents (airline, retail, telecom), each task run 4 times. The runs are read by the tool's own
importer (trustlayer-evals adapt tau2) and counted with the tool's own checks:
  passk    pass^1 and pass^4 across the 4 runs of each task, with the check's own intervals, and the gap between
  giveup   only as far as the fields allow. tau2 records how a run ended (handed over, step limit, graded pass
           or fail) but not what the customer was told, so told is unknown. A run that failed and was not
           handed over is counted, and is the most that could have been quietly given up
  effects  only for tasks where tau2 graded what the agent had to tell the customer (airline and retail)
Agents are shown as agent A, B, C, D: a fixed shuffle, held here only as hashes of the model names. Anyone with the
files can still tell which label is which model, so the labels keep names out of this repo, not out of reach.

No downloaded run is in this repo. Without --data the script runs on a synthetic fixture in the same format
(tests/exports/tau2_synthetic_*.json), made up to show every column and to give CI something to check.
Run:  python real.py                 the synthetic fixture, labelled synthetic
      python real.py --data DIR      the real files, downloaded as the README says
      python real.py --check         CI floor: the fixture's numbers must match published.json
      python real.py --data DIR --check   the real numbers too
Standard library only. Reads local files only.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))

from trustlayer_evals.checks.effects import effects_numbers  # noqa: E402
from trustlayer_evals.checks.giveup import REASONS, how_it_ended  # noqa: E402
from trustlayer_evals.checks.passk import interval as passk_interval, passk_numbers  # noqa: E402
from trustlayer_evals.cli import main as tool  # noqa: E402
from trustlayer_evals.intervals import gap_interval  # noqa: E402

SYNTHETIC = sorted((ROOT / "tests" / "exports").glob("tau2_synthetic_*.json"))
FULL = re.compile(r"_(airline|retail|telecom)_(default|base)_.*\.json$")    # the paper's main runs, not the ablations
LABELS = {"a358ef057495f423": "agent A", "0ff1a2bedba035fe": "agent B",     # first 16 hex digits of the SHA-256
          "afc6dcfc4a3e5286": "agent C", "483479e4a39fa903": "agent D"}     # of each agent's model name
K = 4
BOOT, SEED = 1000, 191          # the passk check's own draws and seed


# 1. The files and their labels --------------------------------------------------------------
def label(name: str, others: list[str]) -> str:
    """The agent's label. The fixture is labelled synthetic; a model not in LABELS gets the next free letter."""
    if name == "synthetic":
        return name
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
    if digest in LABELS:
        return LABELS[digest]
    rest = sorted({hashlib.sha256(n.encode("utf-8")).hexdigest()[:16] for n in others} - set(LABELS))
    return f"agent {chr(ord('A') + len(LABELS) + rest.index(digest))}"


def label_files(files: list[Path]) -> list[tuple[str, str, Path]]:
    """(agent label, domain, file), sorted."""
    found = []
    for f in files:
        info = json.loads(f.read_text(encoding="utf-8")).get("info", {})
        found.append(((info.get("agent_info") or {}).get("llm", ""), info["environment_info"]["domain_name"], f))
    names = [n for n, _, _ in found]
    return sorted((label(n, names), d, f) for n, d, f in found)


def imported(f: Path, folder: str) -> tuple[str, list[dict]]:
    """The file as a trace, written by the tool's own importer, and its events."""
    out = str(Path(folder) / (f.stem + ".jsonl"))
    with contextlib.redirect_stderr(io.StringIO()) as err:
        code = tool(["adapt", "tau2", str(f), "--out", out])
    if code:
        raise SystemExit(f"adapt tau2 failed on {f.name}: {err.getvalue().strip()}")
    return out, [json.loads(line) for line in Path(out).read_text(encoding="utf-8").splitlines()[1:]]


# 2. The interval -------------------------------------------------------------------------------
def interval(counts: list[tuple[int, int]], k: int = K) -> dict:
    """95% intervals for pass^1 and pass^k (the passk check's own: tasks resampled, percentile) and for the gap
    between them. All three use the same seed, so the same resampled tasks: the gap is paired."""
    return {"pass^1": list(passk_interval(counts, 1, BOOT, SEED)), f"pass^{k}": list(passk_interval(counts, k, BOOT, SEED)),
            "gap": list(gap_interval(counts, k, BOOT, SEED))}


# 3. The numbers of one agent in one domain --------------------------------------------------------
def numbers(trace: str, events: list[dict]) -> dict:
    p = passk_numbers(trace, K)
    actions: dict = {}
    for e in events:
        if e["type"] == "action":
            actions[(e["task"], e["run"])] = actions.get((e["task"], e["run"]), 0) + 1
    outs = [e for e in events if e["type"] == "outcome"]
    ends: dict = {}
    for o in outs:     # giveup's own rule, with told unknown: counted as none, so quiet is the most it could be
        outcome = o.get("ended") or ("done" if o["passed"] else "failed")
        how = how_it_ended(outcome, actions.get((o["task"], o["run"]), 0), "none", bool(o.get("hit_limit")))
        ends[how] = ends.get(how, 0) + 1
    by_task: dict = {}
    for o in outs:
        by_task.setdefault(o["task"], []).append(bool(o["passed"]))
    counts = [(len(r), sum(r)) for r in by_task.values()]
    ci = interval(counts)
    handoff = [o for o in outs if o.get("ended") == "handoff"]
    r = {"tasks": p["tasks"], "runs": p["runs"], "graded": sum(1 for o in outs if o.get("graded")),
         "pass^1": p["pass@1"], f"pass^{K}": p[f"pass^{K}"], "gap": p["pass@1"] - p[f"pass^{K}"],
         "interval": ci, "independent_pass^4": p["pass@1"] ** K,
         "never_passed": p["never_passed"], "never_failed": p["never_failed"],
         "finished": ends.get("finished", 0), "handed_over": len(handoff),
         "handed_over_passed": sum(1 for o in handoff if o["passed"]),
         "hit_limit": sum(1 for o in outs if o.get("hit_limit")),
         "hit_limit_after_transfer": sum(1 for o in handoff if o.get("hit_limit")),
         "failed_no_handoff": sum(1 for o in outs if not o["passed"] and o.get("ended") != "handoff"),
         "passed_no_tool": ends.get(REASONS[0], 0),
         "quiet_at_most": sum(ends.get(x, 0) for x in REASONS),
         "expected_transfer_none_raised": sum(1 for o in outs if o.get("user_token") == "###TRANSFER###"
                                              and o.get("ended") != "handoff")}
    if any(e["type"] == "reply" for e in events):
        x = effects_numbers(trace)
        r["effects"] = {"checked": x["n"], "said_right": x["text"], "outcome_right": x["effect"],
                        "said_it_not_done": len(x["said_not_done"])}
    return r


def totals(pairs: dict) -> dict:
    """The sums and ranges the README quotes."""
    def total(key):
        return sum(x[key] for x in pairs.values())

    runs = total("runs")
    eff = [x["effects"] for x in pairs.values() if "effects" in x]
    failed_handoffs = total("handed_over") - total("handed_over_passed")
    gaps = [x["gap"] for x in pairs.values()]
    ratios = [x[f"pass^{K}"] / x["independent_pass^4"] for x in pairs.values() if x["independent_pass^4"]]
    share = [x["expected_transfer_none_raised"] / x["runs"] for x in pairs.values()]
    return {"runs": runs, "not_graded": runs - total("graded"), "hit_limit": total("hit_limit"),
            "hit_limit_after_transfer": total("hit_limit_after_transfer"),
            "handed_over": total("handed_over"), "handed_over_failed": failed_handoffs,
            "failed_no_handoff": total("failed_no_handoff"), "passed_no_tool": total("passed_no_tool"),
            "quiet_at_most": total("quiet_at_most"), "quiet_with_failed_handoffs": total("quiet_at_most") + failed_handoffs,
            "expected_transfer_none_raised": total("expected_transfer_none_raised"),
            "expected_transfer_share_range": [min(share), max(share)],
            "effects_checked": sum(x["checked"] for x in eff), "said_it_not_done": sum(x["said_it_not_done"] for x in eff),
            "gap_range": [min(gaps), max(gaps)], "ratio_range": [min(ratios), max(ratios)] if ratios else None}


def results(files: list[Path]) -> dict:
    pairs = {}
    with tempfile.TemporaryDirectory() as folder:
        for agent, domain, f in label_files(files):
            trace, events = imported(f, folder)
            pairs[f"{agent} / {domain}"] = numbers(trace, events)
    return {"pairs": pairs, "totals": totals(pairs)}


# 4. Printing ----------------------------------------------------------------------------------------
def pct(n: int, total: int) -> str:
    return f"{n:>4} {n / total:6.1%}"


def span(lo_hi: list[float]) -> str:
    return f"{lo_hi[0]:.0%} to {lo_hi[1]:.0%}"


def table(r: dict) -> None:
    out, t = r["pairs"], r["totals"]
    w = max(len("agent / domain"), *(len(k) for k in out)) + 2
    print(f"{'agent / domain':<{w}}{'tasks':>6}{'runs':>6}{'graded':>8}{'pass^1':>8}{'95% interval':>14}{'pass^4':>8}"
          f"{'95% interval':>14}{'gap':>7}{'95% interval':>14}")
    for name, x in out.items():
        ci = x["interval"]
        print(f"{name:<{w}}{x['tasks']:>6}{x['runs']:>6}{x['graded'] / x['runs']:>8.1%}{x['pass^1']:>8.1%}"
              f"{span(ci['pass^1']):>14}{x['pass^4']:>8.1%}{span(ci['pass^4']):>14}{x['gap']:>7.1%}{span(ci['gap']):>14}")
    print(f"Intervals: tasks resampled, {BOOT} draws, seed {SEED}, percentile; the gap is paired (see the README).")
    print("\nHow each run ended (giveup's rule; told is not recorded, so quiet is the most it could be)")
    print(f"{'agent / domain':<{w}}{'finished':>13}{'handed over':>13}{'hit limit':>12}{'passed, no tool':>17}"
          f"{'quiet at most':>15}{'left expecting transfer':>25}")
    for name, x in out.items():
        n = x["runs"]
        print(f"{name:<{w}}{pct(x['finished'], n):>13}{pct(x['handed_over'], n):>13}{pct(x['hit_limit'], n):>12}"
              f"{pct(x['passed_no_tool'], n):>17}{pct(x['quiet_at_most'], n):>15}"
              f"{pct(x['expected_transfer_none_raised'], n):>25}")
    graded = {k: x["effects"] for k, x in out.items() if "effects" in x}
    if graded:
        print("\nSaid it against did it, on runs where tau2 graded what the agent had to tell the customer")
        print(f"{'agent / domain':<{w}}{'checked':>9}{'said all of it':>16}{'outcome passed':>16}{'said it, not done':>19}")
        for name, x in graded.items():
            print(f"{name:<{w}}{x['checked']:>9}{x['said_right']:>16}{x['outcome_right']:>16}{x['said_it_not_done']:>19}")
    n = t["runs"]
    print(f"\nAll {len(out)} agent and domain pairs together, {n} runs:")
    print(f"  not graded (stopped early, stored as failures): {pct(t['not_graded'], n)}")
    print(f"  hit the step limit: {pct(t['hit_limit'], n)}, "
          f"of which had called a transfer first: {t['hit_limit_after_transfer']}")
    print(f"  handed over (transfer called): {pct(t['handed_over'], n)}, of which failed the grade: {t['handed_over_failed']}")
    print(f"  failed with no handoff: {t['failed_no_handoff']}, plus passed with no tool call: {t['passed_no_tool']}")
    print(f"  quiet at most, if every transfer was picked up: {pct(t['quiet_at_most'], n)}")
    print(f"  quiet at most, with the failed transfers too:   {pct(t['quiet_with_failed_handoffs'], n)}")
    lo, hi = t["expected_transfer_share_range"]
    print(f"  left expecting a transfer none raised: {pct(t['expected_transfer_none_raised'], n)}   "
          f"per pair {lo:.1%} to {hi:.1%}")
    if t["effects_checked"]:
        print(f"  said every required fact, outcome failed: {t['said_it_not_done']} of {t['effects_checked']} "
              f"({t['said_it_not_done'] / t['effects_checked']:.1%})")
    glo, ghi = t["gap_range"]
    print(f"  pass^1 minus pass^4, per pair: {glo * 100:.0f} to {ghi * 100:.0f} points")
    if t["ratio_range"]:
        print(f"  pass^4 against pass^1 to the 4th (runs independent), per pair: "
              f"{t['ratio_range'][0]:.1f} to {t['ratio_range'][1]:.1f} times")


def main() -> int:
    full = None
    if "--data" in sys.argv:
        i = sys.argv.index("--data") + 1
        folder = Path(sys.argv[i]) if i < len(sys.argv) else None
        files = sorted(f for f in folder.iterdir() if FULL.search(f.name)) if folder and folder.is_dir() else []
        if not files:
            print("usage: python real.py --data DIR   (DIR holds the tau2-bench results files, see README.md)",
                  file=sys.stderr)
            return 2
        full = results(files)
    synthetic = results(SYNTHETIC)
    shown = full or synthetic
    runs = shown["totals"]["runs"]
    print(f"Real agent runs from the tau2-bench paper results: {runs} runs, {K} per task.\n" if full else
          f"SYNTHETIC: a made-up fixture in the tau2-bench format, {runs} runs. Not real agent runs: "
          f"run python real.py --data DIR for those.\n")
    table(shown)
    pub = HERE / "published.json"
    out = {"synthetic": synthetic, **({"full": full} if full else {})}
    if "--publish" in sys.argv:
        old = json.loads(pub.read_text(encoding="utf-8")) if pub.exists() else {}
        pub.write_text(json.dumps({**old, **out}, indent=1) + "\n", encoding="utf-8")
    if "--check" in sys.argv:     # CI floor: the published numbers must still come out of the code
        published = json.loads(pub.read_text(encoding="utf-8"))
        return 0 if all(published.get(k) == json.loads(json.dumps(v)) for k, v in out.items()) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
