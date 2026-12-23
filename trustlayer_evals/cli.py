"""The trustlayer-evals command: one subcommand per check, plus gate, trend, demo and init."""
from __future__ import annotations

import argparse
import sys

from ._version import __version__
from .adapters import cmd_adapt
from .checks.approvals import cmd_approvals
from .checks.audit import cmd_audit
from .checks.calibrate import cmd_calibrate
from .checks.compare import cmd_compare
from .checks.cost import cmd_cost
from .checks.drift import cmd_drift
from .checks.effects import cmd_effects
from .checks.giveup import cmd_giveup
from .checks.judge import cmd_judge
from .checks.passk import cmd_passk
from .checks.team import cmd_team
from .common import BadInput, MissingColumns
from .gate import cmd_gate
from .history import cmd_trend, save_history
from .policy import bars_for, load, subparsers
from .report import run_with_json, run_with_report
from .scan import cmd_scan
from .start import EXAMPLES, cmd_demo, cmd_init, welcome
from .trace import cmd_trace
from .why import cmd_why


def build_parser() -> argparse.ArgumentParser:
    """Every subcommand and its options. policy.py reads the checks and their flags from here."""
    parser = argparse.ArgumentParser(prog="trustlayer-evals", description="Run The Trust Layer checks on your own agent's logs.")
    parser.add_argument("--version", action="version", version=f"trustlayer-evals {__version__}")
    sub = parser.add_subparsers(dest="check", required=True)

    p = sub.add_parser("passk", help="pass@1, pass@k and pass^k. CSV columns: task, passed (one row per run), optional group")
    p.add_argument("csv")
    p.add_argument("--k", type=int, default=3, help="runs that must all pass (default 3)")
    p.add_argument("--bar", type=float, default=0.70, help="pass^k a release must reach (default 0.70)")
    p.set_defaults(run=cmd_passk)

    p = sub.add_parser("judge", help="agreement and Cohen's kappa. CSV columns: human, judge")
    p.add_argument("csv")
    p.add_argument("--bar", type=float, default=0.70, help="kappa the judge must reach (default 0.70)")
    p.add_argument("--interval", action="store_true", help="also print a seeded 95%% bootstrap interval for kappa")
    p.add_argument("--seed", type=int, default=17, help="seed for --interval (default 17, as in edition 17)")
    p.set_defaults(run=cmd_judge)

    p = sub.add_parser("effects", help="said it against did it. CSV columns: task, text_pass, effect_pass")
    p.add_argument("csv")
    p.set_defaults(run=cmd_effects)

    p = sub.add_parser("team", help="agents passed against customer right. CSV columns: task, outcome_pass, "
                                    "agent_evals_pass, handoff_complete, actions, optional baseline_pass")
    p.add_argument("csv")
    p.add_argument("--bar", type=float, default=0.90, help="share right for the customer (default 0.90)")
    p.set_defaults(run=cmd_team)

    p = sub.add_parser("drift", help="lab control rules per topic. CSV columns: week, slice, passed")
    p.add_argument("csv")
    p.set_defaults(run=cmd_drift)

    p = sub.add_parser("calibrate", help="how sure it said against how often it was right. "
                                         "CSV columns: confidence (0 to 100), passed")
    p.add_argument("csv")
    p.add_argument("--bar", type=float, default=10, help="points a group may be oversure (default 10)")
    p.set_defaults(run=cmd_calibrate)

    p = sub.add_parser("cost", help="cost per reliably solved task. CSV columns: task, passed, cost (one row per run), "
                                    "optional group")
    p.add_argument("csv")
    p.add_argument("--k", type=int, default=3, help="runs that must all pass (default 3)")
    p.add_argument("--bar", type=float, default=None, help="the most one reliably solved task may cost (no default)")
    p.set_defaults(run=cmd_cost)

    p = sub.add_parser("giveup", help="tasks quietly given up: no result, nobody holding it, the customer not told. "
                                      "CSV columns: task, outcome, actions, told, optional hit_limit")
    p.add_argument("csv")
    p.add_argument("--bar", type=float, default=0.02, help="the most share of tasks quietly given up (default 0.02)")
    p.add_argument("--handoff-age", type=float, default=None, metavar="HOURS",
                   help="a handoff counts as handed over only when a named person picked it up within HOURS. "
                        "Reads the picked_up_hours column")
    p.set_defaults(run=cmd_giveup)

    p = sub.add_parser("approvals", help="a person in the loop who approves everything. "
                                         "CSV columns: request, decision, seconds, optional planted")
    p.add_argument("csv")
    p.add_argument("--bar", type=float, default=0.80, help="the least catch rate on planted bad requests (default 0.80)")
    p.add_argument("--min-seconds", type=float, default=5.0, help="count decisions made in under this many seconds (default 5)")
    p.add_argument("--real-bad", type=float, default=None, metavar="SHARE",
                   help="your estimate of the share of real requests that are bad; warns when plants are comparable")
    p.add_argument("--seed", type=int, default=17, help="seed for the catch rate's bootstrap interval (default 17)")
    p.set_defaults(run=cmd_approvals)
    p = sub.add_parser("audit", help="how often the record is wrong, from a sample checked against a second source. "
                                     "CSV columns: item, recorded, verified")
    p.add_argument("csv")
    p.add_argument("--bar", type=float, default=0.05,
                   help="the most share of records that may be wrong, held to the top of the 95%% interval (default 0.05)")
    p.set_defaults(run=cmd_audit)

    p = sub.add_parser("gate", help="run every check on a JSON list or a trustlayer.json policy. "
                                    "Always exits 1 when one fails or cannot run")
    p.add_argument("list", nargs="?", help="the list or policy file (default ./trustlayer.json)")
    p.set_defaults(run=cmd_gate)

    for s in sub.choices.values():
        s.add_argument("--gate", action="store_true", help="exit with code 1 when the bar is missed")
        s.add_argument("--report", metavar="FILE.html", help="also save the result as one HTML page")
        s.add_argument("--json", action="store_true", help="print the numbers as one JSON object instead of text")
        s.add_argument("--save", action="store_true", help="also add this run to the history (.trustlayer/history.jsonl)")
        s.add_argument("--history", metavar="FILE", help="the history file --save adds to")
        s.add_argument("--label", default="", metavar="TEXT", help="a name for this run in the history, such as a release")
        s.add_argument("--policy", metavar="FILE", help="take the bars from this trustlayer.json; flags given here still win")

    p = sub.add_parser("trend", help="how each check's numbers moved across the runs saved with --save")
    p.add_argument("--history", metavar="FILE", help="the history file to read (default .trustlayer/history.jsonl)")
    p.add_argument("--check", dest="only", metavar="NAME", help="only this check")
    p.add_argument("--last", type=int, metavar="N", help="only the last N runs of each check")
    p.add_argument("--json", dest="as_json", action="store_true", help="print one JSON object instead of text")
    p.set_defaults(run=cmd_trend)

    p = sub.add_parser("compare", help="did this release make it worse? Two passk files, old then new, task by task")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--k", type=int, default=3, help="runs that must all pass, as in passk (default 3)")
    p.add_argument("--seed", type=int, default=17, help="seed for the bootstrap interval (default 17)")
    p.add_argument("--top", type=int, default=10, metavar="N", help="tasks that got worse to print (default 10)")
    p.add_argument("--gate", action="store_true", help="exit with code 1 when the release is clearly worse")
    p.add_argument("--strict", action="store_true", help="with --gate, also exit 1 when a reliable task is not any more")
    p.add_argument("--json", action="store_true", help="print the numbers as one JSON object instead of text")
    p.add_argument("--policy", metavar="FILE", help="take k, seed, top and strict from this trustlayer.json; flags here win")
    p.set_defaults(run=cmd_compare)

    p = sub.add_parser("demo", help="the team check on a sample built into the tool. Needs no files")
    p.set_defaults(run=cmd_demo)

    p = sub.add_parser("init", help="write an example file for a check, or print example trace JSONL")
    examples = [*EXAMPLES, "trace"]
    p.add_argument("example", metavar="check", choices=examples, help=", ".join(examples))
    p.set_defaults(run=cmd_init)

    p = sub.add_parser("trace", help="check a trace file (.jsonl) and show which checks it can feed")
    p.add_argument("action", choices=["validate"])
    p.add_argument("file")
    p.set_defaults(run=cmd_trace)

    p = sub.add_parser("adapt", help="turn an OpenTelemetry, Phoenix, Langfuse or LangSmith export, "
                                     "tau2-bench results, or any JSON-lines log, into a trace")
    p.add_argument("source", choices=["otel", "phoenix", "langfuse", "langsmith", "tau2", "jsonl"])
    p.add_argument("file")
    p.add_argument("-o", "--out", required=True, help="the trace to write. An existing file is never overwritten")
    p.add_argument("--final-tool", action="append", metavar="NAME",
                   help="otel, phoenix, langfuse, langsmith, tau2: a tool whose call is final (repeat it)")
    p.add_argument("--map", action="append", metavar="OLD=NEW", help="jsonl: rename a key on every line (repeat it)")
    p.add_argument("--type", help="jsonl: the type for lines that have none, such as outcome")
    p.set_defaults(run=cmd_adapt)

    p = sub.add_parser("why", help="the timeline of one task in a trace, and where it went wrong. "
                                   "With no task, the tasks that failed a run, worst first")
    p.add_argument("trace")
    p.add_argument("task", nargs="?")
    p.add_argument("--json", dest="why_json", action="store_true", help="print the timeline as one JSON object")
    p.set_defaults(run=cmd_why)

    p = sub.add_parser("scan", help="point it at a file or a folder of logs: it finds what each file is, "
                                    "runs every check that can run on it, and prints one verdict")
    p.add_argument("path", help="a file, or a folder of .csv, .jsonl, .ndjson and .json files")
    p.add_argument("--recursive", action="store_true", help="also read the folders inside the folder")
    p.add_argument("--json", dest="as_json", action="store_true", help="print every result as one JSON object")
    p.add_argument("--gate", action="store_true", help="exit with code 1 when a check did not pass or could not run")
    p.add_argument("--policy", metavar="FILE", help="take every check's bars from this trustlayer.json "
                                                     "(default ./trustlayer.json when it exists)")
    p.set_defaults(run=cmd_scan)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv:
        print(welcome())
        return 0
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "policy", None) and args.check != "gate":
        try:
            bars = bars_for(load(args.policy), args.check)
        except BadInput as err:
            print(f"trustlayer-evals: {err}", file=sys.stderr)
            return 2
        subparsers(parser)[args.check].set_defaults(**bars)    # defaults only: a flag on the command line still wins
        args = parser.parse_args(argv)
    if args.check == "gate" and not args.list:
        args.list = "trustlayer.json"
    if args.check in ("passk", "cost") and args.k < 1:
        parser.error("--k must be 1 or more")
    if args.check == "trend" and args.last is not None and args.last < 1:
        parser.error("--last must be 1 or more")
    if args.check == "compare" and (args.k < 1 or args.top < 0):
        parser.error("--k must be 1 or more, and --top 0 or more")
    if args.check == "cost" and args.gate and args.bar is None:
        parser.error("cost --gate needs --bar, the most one reliably solved task may cost, in your cost unit")
    try:
        if args.check == "compare":     # prints its own text or JSON
            return args.run(args)
        if getattr(args, "json", False):
            code = run_with_json(args)
        else:
            code = run_with_report(args) if getattr(args, "report", None) else args.run(args)
        if getattr(args, "save", False):
            sys.stdout.flush()
            save_history(args)
        return code
    except MissingColumns as err:
        print(f"trustlayer-evals: {err}", file=sys.stderr)
        print(f"trustlayer-evals: to see a file with the right columns, run: trustlayer-evals init "
              f"{'passk' if args.check == 'compare' else args.check}",
              file=sys.stderr)
        return 2
    except BadInput as err:
        print(f"trustlayer-evals: {err}", file=sys.stderr)
        return 2
