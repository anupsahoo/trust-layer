"""scan: point it at a file or a folder of logs. It works out what each file is, runs every check that can run
on it with the default bars, and prints one line per file and check, then one verdict.

A file is read as one of:
  a CSV, or flat JSON Lines, whose columns name the checks it can feed (task and passed: passk, and so on)
  a trace (spec/trace-v1.md): passk, effects and team, as far as its events allow
  an OpenTelemetry, Phoenix, Langfuse or LangSmith export: turned into a trace in a temporary folder by the
  adapter for it, then read as a trace. Nothing is written next to the user's files.
Each check runs through the command line itself, with --json, so it prints and counts exactly as it does alone.
Bars come from each check's own defaults, or from a policy (--policy, or ./trustlayer.json when it exists),
passed through to every check as its own --policy. A check this version does not have is left out.
A check that cannot run is never counted as a pass, and with --gate it counts as a fail, as in gate:
a missing log is never a pass.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import tempfile
from pathlib import Path

from .common import BadInput, read_json_lines, read_rows
from .policy import FILE, load
from .trace import TRACE_SUFFIXES, _attempts, is_trace, read_trace

# The checks scan tries, in the order it prints them, and the columns that tell it a file can feed one.
CHECK_COLUMNS = (
    ("passk", ("task", "passed")),
    ("judge", ("human", "judge")),
    ("effects", ("task", "text_pass", "effect_pass")),
    ("team", ("task", "outcome_pass", "agent_evals_pass", "handoff_complete", "actions")),
    ("drift", ("week", "slice", "passed")),
    ("calibrate", ("confidence", "passed")),
    ("cost", ("task", "passed", "cost")),
    ("giveup", ("task", "outcome", "actions", "told")),
    ("approvals", ("request", "decision", "seconds")),
    ("audit", ("item", "recorded", "verified")),
)
ORDER = [c for c, _ in CHECK_COLUMNS]
ALL_COLUMNS = tuple(dict.fromkeys(col for _, cols in CHECK_COLUMNS for col in cols))
SUFFIXES = (".csv", ".json") + TRACE_SUFFIXES

# What a file is ----------------------------------------------------------------------------
def export_kind(path: str) -> str | None:
    """The adapter for a vendor export, from the first record's keys, or None. Parsing is the adapters' own."""
    from .adapters.tree import read_records
    records = [r for r in read_records(path, ("data", "runs")) if isinstance(r, dict)]
    if not records:
        return None
    r = records[0]
    if "resourceSpans" in r:
        return "otel"
    if "context" in r or "span_id" in r or "spanId" in r:
        return "phoenix"
    if "run_type" in r:
        return "langsmith"
    if {"id", "traceId", "type"} <= set(r):
        return "langfuse"
    if {"item", "run"} <= set(r):
        return "gate"
    if "version" in r and ("bars" in r or "items" in r):
        return "policy"
    return None


def trace_checks(path: str) -> list[str]:
    """The checks a trace can feed, as trace validate lists them."""
    events, errors, _ = read_trace(path)
    if errors:
        raise BadInput(f"not a valid trace. {errors[0]}. Run: trustlayer-evals trace validate {path}")
    attempts = _attempts(events).values()
    fits = {"passk": any("outcome" in a for a in attempts),
            "effects": any("outcome" in a and "reply" in a for a in attempts),
            "team": any("outcome" in a and "eval" in a for a in attempts),
            # giveup reads fields a trace adds on purpose; without them every run would look given up
            "giveup": any("told" in e or "ended" in e for a in attempts for es in a.values() for e in es)}
    return [c for c in ORDER if fits.get(c)]


def column_checks(columns) -> list[str]:
    have = set(columns)
    return [check for check, needed in CHECK_COLUMNS if set(needed) <= have]


def to_trace(source: str, path: str, folder: str) -> str:
    """The export as a trace in folder, written by adapt itself."""
    from .adapters import cmd_adapt
    out = str(Path(folder) / f"{len(list(Path(folder).iterdir()))}.jsonl")
    args = argparse.Namespace(source=source, file=path, out=out, final_tool=None, map=None, type=None)
    with contextlib.redirect_stderr(io.StringIO()):
        code = cmd_adapt(args)
    if code:
        raise BadInput(f"the {source} adapter wrote events that break the trace format")
    return out


def classify(path: str, folder: str) -> tuple[str, str, list[str]]:
    """(kind, the path the checks read, the checks to run). Raises BadInput when the file cannot be read."""
    suffix = Path(path).suffix.lower()
    if suffix not in SUFFIXES:
        raise BadInput(f"skipped, scan reads {', '.join(SUFFIXES)} files")
    if suffix != ".csv":
        try:
            source = export_kind(path)
        except BadInput:
            if suffix == ".json":
                raise
            source = None
        if source == "gate":
            raise BadInput(f"a gate checklist, which scan does not run. Run: trustlayer-evals gate {path}")
        if source == "policy":
            raise BadInput(f"a release policy. Scan takes its bars with --policy; to run its items: trustlayer-evals gate {path}")
        if source:
            trace = to_trace(source, path, folder)
            return f"{source} export", trace, trace_checks(trace)
        if suffix == ".json":
            raise BadInput("a JSON file scan does not recognise. It reads OpenTelemetry, Phoenix, Langfuse "
                           "and LangSmith exports")
        if is_trace(path):
            return "trace", path, trace_checks(path)
        rows = read_json_lines(path, (), ALL_COLUMNS)
        return "json lines", path, column_checks(rows[0])
    rows = read_rows(path, (), ALL_COLUMNS)
    return "csv", path, column_checks(rows[0])


# Running one check -------------------------------------------------------------------------
def headline(check: str, r: dict) -> str:
    """The one number that says how the check went."""
    if check == "passk":
        k = r["k"]
        return f"pass^{k} {r[f'pass^{k}']:.1%}"
    if check == "judge":
        return "kappa not defined" if r["kappa"] is None else f"kappa {r['kappa']:.2f}"
    if check == "effects":
        return f"said it, did not do it: {r['said_not_done_count']} of {r['n']}"
    if check == "team":
        return f"right for the customer {r['right_rate']:.1%}"
    if check == "drift":
        worse = sum(1 for s in r["slices"].values() if s["flag"] and s["flag"]["direction"] == "down")
        return f"{worse} of {len(r['slices'])} slices got worse"
    if check == "calibrate":
        gaps = [b["said"] - b["right"] for b in r["buckets"] if b["n"] >= r["min_bucket"]]
        return f"most oversure group {max(gaps):+.0f} points" if gaps else f"no group has {r['min_bucket']} answers yet"
    if check == "cost":
        k, per = r["k"], r["per_reliable"]
        return f"cost per reliably solved task {'none' if per is None else f'{per:,.2f}'} (pass^{k} {r[f'pass^{k}']:.1%})"
    if check == "giveup":
        return f"quietly given up {r['quiet']} of {r['n']} ({r['quiet_share']:.1%})"
    if check == "approvals":
        caught = "not measured, no planted rows" if r["catch_rate"] is None else \
            f"{r['caught']} of {r['planted']} planted caught ({r['catch_rate']:.1%})"
        return f"approved {r['approval_rate']:.1%}, catch rate {caught}"
    if check == "audit":
        low, high = r["interval"]
        return f"record wrong {r['wrong']} of {r['n']} ({r['error_rate']:.1%}, 95% interval {low:.1%} to {high:.1%})"
    return ""


def run_check(check: str, path: str, shown: str, policy: str | None = None) -> dict | None:
    """The check's own --json result on path, or None when this version has no such check.
    With a policy the check takes its bars from it, as --policy does when the check runs alone."""
    from .cli import main
    argv = [check, path] + (["--policy", policy] if policy else [])
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv + ["--json"])
    except SystemExit:
        return None
    except Exception as e:  # a check must never stop the scan
        return {"check": check, "status": "could not run", "reason": f"{type(e).__name__}: {e}".replace(path, shown)}
    if code != 0:
        lines = [x.removeprefix("trustlayer-evals: ") for x in err.getvalue().splitlines() if x.strip()]
        reason = next((x for x in lines if not x.startswith("to see a file")), "it stopped with no message")
        return {"check": check, "status": "could not run", "reason": reason.replace(path, shown)}
    result = json.loads(out.getvalue())
    if "bar" in result and result["bar"] is None:
        status = "no bar"           # numbers only: a check run without a bar neither passes nor fails
    else:
        status = "passed" if result["ok"] else "did not pass"
    return {"check": check, "status": status, "verdict": result.get("verdict"),
            "headline": headline(check, result), "result": result}


# The scan ----------------------------------------------------------------------------------
def files_in(path: Path, recursive: bool) -> list[tuple[str, Path]]:
    """(name to show, file), sorted by name."""
    if path.is_file():
        return [(str(path), path)]
    if not path.is_dir():
        raise BadInput(f"cannot open {path}: no such file or folder")
    found = path.rglob("*") if recursive else path.iterdir()
    files = [(p.relative_to(path).as_posix(), p) for p in found if p.is_file() and not p.name.startswith(".")]
    return sorted(files)


def scan_numbers(path: str, recursive: bool = False, policy: str | None = None) -> dict:
    """Every file under path and every check run on it. policy: a trustlayer.json for the bars, or None for
    each check's own defaults."""
    bars = load(policy).bars if policy else {}
    out = []
    with tempfile.TemporaryDirectory(prefix="trustlayer-scan-") as folder:
        for shown, p in files_in(Path(path), recursive):
            entry = {"file": shown, "kind": None, "note": None, "checks": []}
            out.append(entry)
            try:
                entry["kind"], target, checks = classify(str(p), folder)
            except BadInput as e:
                entry["note"] = str(e).replace(str(p), shown)
                continue
            except Exception as e:  # an unreadable file is one line, never a crash
                entry["note"] = f"cannot read it: {type(e).__name__}: {e}".replace(str(p), shown)
                continue
            for check in checks:
                r = run_check(check, target, shown, policy)
                if r is not None:
                    entry["checks"].append(r)
            if not entry["checks"]:
                entry["note"] = "no check fits its columns" if entry["kind"] in ("csv", "json lines") else \
                    "no check can run on its events"
    results = [r for f in out for r in f["checks"]]
    ran = [r for r in results if r["status"] != "could not run"]
    failed = sum(r["status"] == "did not pass" for r in ran)
    stopped = len(results) - len(ran)
    no_bar = sum(r["status"] == "no bar" for r in ran)
    if not ran:
        verdict = "NOTHING COULD BE CHECKED"
    elif failed:
        verdict = f"{failed} OF {len(ran)} CHECKS DID NOT PASS"
    elif no_bar:
        verdict = f"{len(ran) - no_bar} OF {len(ran)} CHECKS PASSED, {no_bar} HAD NO BAR"
    else:
        verdict = "THE 1 CHECK THAT RAN PASSED" if len(ran) == 1 else f"ALL {len(ran)} CHECKS THAT RAN PASSED"
    if stopped:
        verdict += f", {stopped} COULD NOT RUN"
    return {"path": path, "files": out, "ran": len(ran), "failed": failed, "no_bar": no_bar,
            "could_not_run": stopped, "verdict": verdict, "ok": bool(ran) and not failed and not stopped,
            "policy": policy, "bars": bars}


def print_scan(r: dict, gate: bool = False) -> None:
    files = r["files"]
    width = max([len(f["file"]) for f in files] + [4]) + 2
    kinds = max([len(f["kind"] or "") for f in files] + [1]) + 2
    print(f"scan of {r['path']}: {len(files)} file{'' if len(files) == 1 else 's'}")
    if r["policy"]:
        print(f"bars from {r['policy']}")
    for f in files:
        for c in f["checks"]:
            if c["status"] == "could not run":
                print(f"{f['file']:<{width}}{f['kind']:<{kinds}}{c['check']:<11}could not run   {c['reason']}")
                continue
            verdict = f"   {c['verdict']}" if c["verdict"] else ""
            print(f"{f['file']:<{width}}{f['kind']:<{kinds}}{c['check']:<11}{c['status']:<16}{c['headline']}{verdict}".rstrip())
        if f["note"]:
            print(f"{f['file']:<{width}}{f['kind'] or '-':<{kinds}}{'-':<11}{f['note']}")
    print(f"{r['ran']} check{'' if r['ran'] == 1 else 's'} ran, {r['failed']} did not pass")
    if r["no_bar"]:
        print(f"{r['no_bar']} ran with no bar: numbers only, neither a pass nor a fail")
    if r["could_not_run"]:
        print(f"{r['could_not_run']} could not run, and none of them counts as a pass"
              f"{'. With --gate each one counts as a fail' if gate else ''}")
    print(f"verdict: {r['verdict']}")


def cmd_scan(args) -> int:
    policy = args.policy or (FILE if Path(FILE).is_file() else None)
    r = scan_numbers(args.path, args.recursive, policy)
    if args.as_json:
        print(json.dumps(r, sort_keys=True))
    else:
        print_scan(r, args.gate)
    if not r["ran"]:
        return 2
    return 1 if args.gate and (r["failed"] or r["could_not_run"]) else 0
