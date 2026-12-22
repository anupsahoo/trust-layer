"""--save keeps one line per run in a history file, and trend shows how the numbers moved.
The line format is written down in spec/history-v1.md."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from ._version import __version__
from .common import BadInput
from .report import run_with_json

DEFAULT_HISTORY = ".trustlayer/history.jsonl"

# The one number trend follows for each check: (name, how to read it from the --json object, higher is better, format).
# Formats: rate (a fraction from 0 to 1, shown as a percent), points (0 to 100), plain (two decimals), count.
HEADLINE = {
    "passk": ("pass^k", lambda n: n.get(f"pass^{n.get('k')}"), True, "rate"),
    "judge": ("kappa", lambda n: n.get("kappa"), True, "plain"),
    "effects": ("effect_rate", lambda n: n.get("effect_rate"), True, "rate"),
    "team": ("right_rate", lambda n: n.get("right_rate"), True, "rate"),
    "drift": ("slices flagged", lambda n: sum(1 for s in (n.get("slices") or {}).values() if s.get("flag")), False, "count"),
    "calibrate": ("right", lambda n: n.get("right"), True, "points"),
    "cost": ("per_reliable", lambda n: n.get("per_reliable"), False, "plain"),
    "giveup": ("quiet_share", lambda n: n.get("quiet_share"), False, "rate"),
    "approvals": ("catch_rate", lambda n: n.get("catch_rate"), True, "rate"),
    "audit": ("error_rate", lambda n: n.get("error_rate"), False, "rate"),
    "gate": ("items ok", lambda n: n["passed"] / n["total"] if n.get("total") else None, True, "rate"),
}
BY_K = ("passk", "cost")    # their headline depends on k, so runs with another k are not compared
SPARK = "_.-=#"


# --save -------------------------------------------------------------------------------
def numbers_of(args) -> dict:
    """The object --json would print, from a quiet second run. What the user sees comes from the first run."""
    quiet = argparse.Namespace(**{**vars(args), "json": True, "report": None, "gate": False, "save": False})
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        run_with_json(quiet)
    return json.loads(out.getvalue())


def save_history(args) -> None:
    numbers = numbers_of(args)
    no_bar = args.check == "cost" and numbers.get("bar") is None    # cost with no bar gives numbers, not a verdict
    no_bar = no_bar or args.check == "approvals" and numbers.get("bar") is None    # and approvals with no planted rows
    line = {"when": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "label": args.label or "",
            "check": args.check, "file": args.list if args.check == "gate" else args.csv, "numbers": numbers,
            "ok": None if no_bar else numbers.get("ok"), "verdict": numbers.get("verdict"), "version": __version__}
    path = Path(args.history or DEFAULT_HISTORY)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(line, sort_keys=True) + "\n")
    except OSError as err:
        raise BadInput(f"cannot write the history {path}: {err.strerror}") from None
    print(f"trustlayer-evals: saved to {path}", file=sys.stderr)


# trend --------------------------------------------------------------------------------
def read_one(line: dict) -> dict:
    """The keys of history v1 that trend uses. Any other key is ignored, so newer lines still read."""
    numbers = line.get("numbers") if isinstance(line.get("numbers"), dict) else {}
    return {"when": str(line.get("when") or ""), "label": str(line.get("label") or ""), "check": line["check"],
            "file": str(line.get("file") or ""), "numbers": numbers, "ok": line.get("ok"),
            "verdict": line.get("verdict"), "version": line.get("version")}


def read_history(path: Path) -> list[dict]:
    """Every readable run, in the order saved. A line that is not a run is skipped."""
    runs = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict) and isinstance(line.get("check"), str):
            runs.append(read_one(line))
    return runs


def headline(check: str, numbers: dict) -> float | None:
    if check not in HEADLINE:
        return None
    try:
        value = HEADLINE[check][1](numbers)
    except (TypeError, KeyError, ZeroDivisionError, AttributeError):
        return None
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def show(value: float | None, fmt: str) -> str:
    if value is None:
        return "n/a"
    return {"rate": f"{value:.1%}", "points": f"{value:.1f}", "count": f"{value:.0f}"}.get(fmt, f"{value:.2f}")


def change_text(before: float, after: float, fmt: str) -> str:
    if fmt == "rate":
        return f"{(after - before) * 100:+.1f} points"
    if fmt == "count":
        return f"{after - before:+.0f}"
    return f"{after - before:+.1f}" if fmt == "points" else f"{after - before:+.2f}"


def sparkline(values: list[float | None]) -> str:
    known = [v for v in values if v is not None]
    if not known:
        return ""
    low, high = min(known), max(known)
    if high == low:
        return "".join("-" if v is not None else " " for v in values)
    return "".join(" " if v is None else SPARK[round((v - low) / (high - low) * (len(SPARK) - 1))] for v in values)


def group_of(run: dict) -> tuple[str, str]:
    """Only comparable runs share a line: passk and cost by their k, giveup by its --handoff-age when it has one,
    every other check by name.
    Gives (key, headline name)."""
    check = run["check"]
    name = HEADLINE.get(check, ("",))[0]
    k = run["numbers"].get("k")
    if check in BY_K and isinstance(k, int) and not isinstance(k, bool):
        return f"{check} k={k}", f"pass^{k}" if check == "passk" else f"{name} at pass^{k}"
    age = run["numbers"].get("handoff_age")
    if check == "giveup" and isinstance(age, (int, float)) and not isinstance(age, bool):
        return f"giveup handoff-age={age:g}", f"{name}, handoffs picked up within {age:g} hours"
    return check, name


def short_file(path: str, width: int = 24) -> str:
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    return name if len(name) <= width else name[:width - 3] + "..."


def trend_numbers(runs: list[dict]) -> dict:
    groups: dict[str, list[dict]] = {}
    for r in runs:
        groups.setdefault(group_of(r)[0], []).append(r)
    out = {}
    for key, rs in groups.items():
        check = rs[0]["check"]
        name = group_of(rs[0])[1]
        _, _, higher, fmt = HEADLINE.get(check, ("", None, True, "plain"))
        rows = [{"when": r["when"], "label": r["label"], "file": r["file"], "value": headline(check, r["numbers"]),
                 "verdict": r["verdict"], "ok": r["ok"], "version": r["version"]} for r in rs]
        change, direction = None, None
        if len(rows) > 1 and rows[-1]["value"] is not None and rows[-2]["value"] is not None:
            change = rows[-1]["value"] - rows[-2]["value"]
            direction = "same" if abs(change) < 1e-12 else "better" if (change > 0) == higher else "worse"
        out[key] = {"check": check, "k": rs[0]["numbers"].get("k") if check in BY_K else None, "headline": name,
                    "higher_is_better": higher, "format": fmt, "runs": rows, "change": change, "direction": direction}
    return out


def trend_text(result: dict) -> str:
    lines = []
    for t in result.values():
        fmt, rows = t["format"], t["runs"]
        lines.append(f"{t['check']}: {t['headline'] or 'no headline number'} over {len(rows)} run{'s' * (len(rows) != 1)}")
        lines.append(f"  {'when':<17} {'label':<14} {'file':<24} {'value':>8}  verdict")
        for r in rows:
            when = r["when"].replace("T", " ").rstrip("Z")[:16]
            lines.append(f"  {when:<17} {r['label'][:14]:<14} {short_file(r['file']):<24} {show(r['value'], fmt):>8}  "
                         f"{r['verdict'] or '-'}")
        lines.append(f"  trend: [{sparkline([r['value'] for r in rows])}]")
        if t["direction"] is None:
            lines.append("  since last: nothing to compare yet")
        else:
            a, b = rows[-2]["value"], rows[-1]["value"]
            lines.append(f"  since last: {t['direction']}, {show(a, fmt)} -> {show(b, fmt)} ({change_text(a, b, fmt)})")
        lines.append("")
    return "\n".join(lines).rstrip("\n")


def cmd_trend(args) -> int:
    path = Path(args.history or DEFAULT_HISTORY)
    hint = "run any check with --save to start one, for example: trustlayer-evals passk runs.csv --save"
    if not path.is_file():
        print(f"trustlayer-evals: no history at {path}. {hint}", file=sys.stderr)
        return 2
    try:
        runs = read_history(path)
    except (OSError, UnicodeDecodeError) as err:
        raise BadInput(f"cannot read the history {path}: {err}") from None
    if args.only:
        runs = [r for r in runs if r["check"] == args.only]
    if not runs:
        what = f"no {args.only} runs" if args.only else "no runs"
        print(f"trustlayer-evals: {what} in {path}. {hint}", file=sys.stderr)
        return 2
    if args.last is not None:
        kept: dict[str, list[dict]] = {}
        for r in runs:
            kept.setdefault(group_of(r)[0], []).append(r)
        runs = [r for rs in kept.values() for r in rs[-args.last:]]
    result = trend_numbers(runs)
    if args.as_json:
        print(json.dumps({"history": str(path), "checks": result}, sort_keys=True))
    else:
        print(trend_text(result))
    return 0
