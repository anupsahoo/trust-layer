"""The Trust Layer, edition 29: the checks on real agent runs, from tau2-bench.

No simulation of our own. Every number here comes from conversations recorded by tau2-bench, a public benchmark
for customer-service agents (airline, retail, telecom), each task run 4 times. The runs are read by the tool's own
importer (trustlayer-evals adapt tau2) and counted by the tool's own checks:
  passk    pass^1 and pass^4 across the 4 runs of each task, with the 95% interval the check prints
  giveup   only as far as the fields allow. tau2 records how a run ended (handed over, step limit, graded pass
           or fail) but not what the customer was told, so told is unknown. A run that failed and was not
           handed over is counted, and is the most that could have been quietly given up
  effects  only for tasks where tau2 graded what the agent had to tell the customer (airline and retail)
Agents are shown as agent A, B, C ...: the files name the models that produced them, and this script never prints
a model name. Labels go in sorted order of the model names, so the same files always get the same labels.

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
from trustlayer_evals.checks.passk import interval, passk_numbers  # noqa: E402
from trustlayer_evals.cli import main as tool  # noqa: E402

SYNTHETIC = sorted((ROOT / "tests" / "exports").glob("tau2_synthetic_*.json"))
FULL = re.compile(r"_(airline|retail|telecom)_(default|base)_.*\.json$")    # the paper's main runs, not the ablations
LABEL = re.compile(r"^(agent [A-Z]|synthetic)$")
K = 4


def label_files(files: list[Path]) -> list[tuple[str, str, Path]]:
    """(agent label, domain, file), sorted. A file that already carries a label (the fixture) keeps it."""
    found = []
    for f in files:
        info = json.loads(f.read_text(encoding="utf-8")).get("info", {})
        found.append(((info.get("agent_info") or {}).get("llm", ""), info["environment_info"]["domain_name"], f))
    names = sorted({n for n, _, _ in found if not LABEL.match(n)})
    letter = {n: f"agent {chr(ord('A') + i)}" for i, n in enumerate(names)}
    return sorted((n if LABEL.match(n) else letter[n], d, f) for n, d, f in found)


def imported(f: Path, folder: str) -> tuple[str, list[dict]]:
    """The file as a trace, written by the tool's own importer, and its events."""
    out = str(Path(folder) / (f.stem + ".jsonl"))
    with contextlib.redirect_stderr(io.StringIO()) as err:
        code = tool(["adapt", "tau2", str(f), "--out", out])
    if code:
        raise SystemExit(f"adapt tau2 failed on {f.name}: {err.getvalue().strip()}")
    return out, [json.loads(line) for line in Path(out).read_text(encoding="utf-8").splitlines()[1:]]


def numbers(trace: str, events: list[dict]) -> dict:
    p = passk_numbers(trace, K)
    actions: dict = {}
    for e in events:
        if e["type"] == "action":
            actions[(e["task"], e["run"])] = actions.get((e["task"], e["run"]), 0) + 1
    outs = [e for e in events if e["type"] == "outcome"]
    ends = {}
    for o in outs:     # giveup's own rule, with told unknown: counted as none, so quiet is the most it could be
        outcome = o.get("ended") or ("done" if o["passed"] else "failed")
        how = how_it_ended(outcome, actions.get((o["task"], o["run"]), 0), "none", bool(o.get("hit_limit")))
        ends[how] = ends.get(how, 0) + 1
    by_task: dict = {}
    for o in outs:
        by_task.setdefault(o["task"], []).append(bool(o["passed"]))
    counts = [(len(r), sum(r)) for r in by_task.values()]
    lo1, hi1 = interval(counts, 1)
    r = {"tasks": p["tasks"], "runs": p["runs"], "graded": sum(1 for o in outs if o.get("graded")),
         "pass^1": p["pass@1"], "pass^1_interval": [lo1, hi1],
         f"pass^{K}": p[f"pass^{K}"], f"pass^{K}_interval": list(p["interval"]),
         "never_passed": p["never_passed"], "never_failed": p["never_failed"],
         "finished": ends.get("finished", 0), "handed_over": ends.get("handed over", 0),
         "handed_over_passed": sum(1 for o in outs if o.get("ended") == "handoff" and o["passed"]),
         "hit_limit": sum(1 for o in outs if o.get("hit_limit")),
         "passed_no_tool": ends.get(REASONS[0], 0),
         "quiet_at_most": sum(ends.get(x, 0) for x in REASONS),
         "expected_transfer_none_raised": sum(1 for o in outs if o.get("user_token") == "###TRANSFER###"
                                              and o.get("ended") != "handoff")}
    if any(e["type"] == "reply" for e in events):
        x = effects_numbers(trace)
        r["effects"] = {"graded": x["n"], "said_right": x["text"], "outcome_right": x["effect"],
                        "said_it_not_done": len(x["said_not_done"])}
    return r


def results(files: list[Path]) -> dict:
    out = {}
    with tempfile.TemporaryDirectory() as folder:
        for agent, domain, f in label_files(files):
            trace, events = imported(f, folder)
            out[f"{agent} / {domain}"] = numbers(trace, events)
    return out


def pct(n: int, total: int) -> str:
    return f"{n:>4} {n / total:6.1%}"


def table(out: dict) -> None:
    w = max(len("agent / domain"), *(len(k) for k in out)) + 2
    print(f"{'agent / domain':<{w}}{'tasks':>6}{'runs':>6}{'graded':>8}{'pass^1':>8}{'95% interval':>15}{'pass^4':>8}"
          f"{'95% interval':>15}{'never passed':>14}")
    for name, x in out.items():
        i1, i4 = x["pass^1_interval"], x["pass^4_interval"]
        print(f"{name:<{w}}{x['tasks']:>6}{x['runs']:>6}{x['graded'] / x['runs']:>8.1%}{x['pass^1']:>8.1%}"
              f"{f'{i1[0]:.0%} to {i1[1]:.0%}':>15}{x['pass^4']:>8.1%}{f'{i4[0]:.0%} to {i4[1]:.0%}':>15}{x['never_passed']:>14}")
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
            print(f"{name:<{w}}{x['graded']:>9}{x['said_right']:>16}{x['outcome_right']:>16}{x['said_it_not_done']:>19}")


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
    runs = sum(x["runs"] for x in shown.values())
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
