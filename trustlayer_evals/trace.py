"""The Trust Layer trace: one JSON object per line, as written in spec/trace-v1.md.

The checks read a trace by turning it into the same rows a CSV gives them, so a check
calculates exactly the same way from either file.
"""
from __future__ import annotations

import json
import math
from collections import Counter

from .common import BadInput

TYPES = {"outcome", "reply", "eval", "handoff", "action", "baseline", "meta"}
TRACE_SUFFIXES = (".jsonl", ".ndjson")
PASSK = ("task", "passed")
EFFECTS = ("task", "text_pass", "effect_pass")
TEAM = ("task", "outcome_pass", "agent_evals_pass", "handoff_complete", "actions")
COST = ("task", "passed", "cost")
GIVEUP = ("task", "outcome", "actions", "told")
ENDS = ("done", "failed", "handoff", "none")


def is_trace(path: str) -> bool:
    """A .jsonl or .ndjson file whose first readable line is an object with a type field.
    Flat rows, with the CSV columns as keys, have none."""
    if not str(path).lower().endswith(TRACE_SUFFIXES):
        return False
    try:
        with open(path, encoding="utf-8-sig") as f:
            for text in f:
                try:
                    e = json.loads(text)
                except ValueError:
                    continue
                return isinstance(e, dict) and "type" in e
    except (OSError, UnicodeDecodeError):
        pass
    return True


def _passed(value) -> bool | None:
    if value is True or value == 1:
        return True
    if value is False or value == 0:
        return False
    return None


def read_trace(path: str) -> tuple[list[dict], list[str], Counter]:
    """The events that can be used, the broken lines with their numbers, and every type seen."""
    try:
        f = open(path, encoding="utf-8-sig")
    except OSError as err:
        raise BadInput(f"cannot open {path}: {err.strerror}") from None
    events, errors, seen, outcomes = [], [], Counter(), set()
    with f:
        for n, text in enumerate(f, start=1):
            if not text.strip():
                continue
            try:
                e = json.loads(text)
            except ValueError:
                errors.append(f"line {n}: not valid JSON")
                continue
            if not isinstance(e, dict):
                errors.append(f"line {n}: each line must be one JSON object")
                continue
            kind = e.get("type")
            seen[kind if isinstance(kind, str) else "(no type)"] += 1
            if not isinstance(kind, str):
                errors.append(f"line {n}: the type field is missing")
                continue
            if kind not in TYPES or kind == "meta":
                continue
            problem = _problem(e, kind)
            if problem:
                errors.append(f"line {n}: {problem}")
                continue
            e = {**e, "task": str(e["task"]), "run": int(e.get("run", 1)), "line": n}
            if kind == "outcome":
                key = (e["task"], e["run"])
                if key in outcomes:
                    errors.append(f"line {n}: a second outcome for task {e['task']!r} run {e['run']}")
                    continue
                outcomes.add(key)
            events.append(e)
    return events, errors, seen


def _problem(e: dict, kind: str) -> str:
    task = e.get("task")
    if not isinstance(task, (str, int)) or isinstance(task, bool) or str(task).strip() == "":
        return "the task field is missing or empty"
    run = e.get("run", 1)
    if not isinstance(run, int) or isinstance(run, bool) or run < 1:
        return "run must be a whole number, 1 or more"
    if kind in ("outcome", "reply", "eval", "baseline") and _passed(e.get("passed")) is None:
        return f"a {kind} line needs passed: true or false"
    if kind == "eval" and not isinstance(e.get("agent"), str):
        return "an eval line needs the agent it tested"
    if kind == "handoff":
        if not isinstance(e.get("fields"), dict):
            return "a handoff line needs fields, a JSON object"
        req = e.get("required")
        if not isinstance(req, list) or not all(isinstance(x, str) for x in req):
            return "a handoff line needs required, a list of field names"
    if kind == "action" and not isinstance(e.get("name"), str):
        return "an action line needs a name"
    if kind == "action" and "final" in e and not isinstance(e["final"], bool):
        return "final must be true or false"
    return ""


def _cost(a: dict, path: str, task: str, run: int) -> str:
    """The cost of one task run: the sum of the optional cost field on its lines (spec/trace-v1.md).
    Only the cost check reads it, so a trace without costs stays valid for every other check."""
    total, found = 0.0, False
    for e in sorted((e for kind in a.values() for e in kind), key=lambda e: e["line"]):
        if "cost" not in e:
            continue
        c = e["cost"]
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c) or c < 0:
            raise BadInput(f"{path}, line {e['line']}: cost must be a number, 0 or more, got {c!r}")
        total, found = total + c, True
    if not found:
        raise BadInput(f"{path}: task {task!r} run {run} has no cost on any of its lines, and the cost check needs one")
    return repr(total)


def _picked_up(a: dict, path: str) -> str:
    """picked_up_hours from the outcome line, for giveup --handoff-age only: hours from the handoff until a named
    person took it, or null when nobody did. An outcome with ended handoff must have it; a run with no outcome has none."""
    if "outcome" not in a:
        return ""
    o = a["outcome"][0]
    if "picked_up_hours" not in o:
        if o.get("ended") == "handoff":
            raise BadInput(f"{path}, line {o['line']}: giveup --handoff-age reads picked_up_hours from every outcome "
                           "with ended handoff: the hours until a named person took it, or null if nobody did")
        return ""
    h = o["picked_up_hours"]
    if h is None:
        return ""
    if isinstance(h, bool) or not isinstance(h, (int, float)) or not math.isfinite(h) or h < 0:
        raise BadInput(f"{path}, line {o['line']}: picked_up_hours must be a number of hours, 0 or more, or null, got {h!r}")
    return repr(float(h))


def _giveup_row(a: dict, path: str) -> dict:
    """How one task run ended, for the giveup check. No outcome line is outcome none. An outcome's optional ended
    (done, failed or handoff) says how it ended; without it, passed true is done and false is failed. Told comes
    from the optional told field of the last reply line; no reply line is told none. Actions counts every action
    line. hit_limit is 1 when any line has hit_limit true. Only this check reads ended, told and hit_limit."""
    def field(e: dict, key: str, allowed: tuple[str, ...]) -> str:
        v = e.get(key)
        if v not in allowed:
            raise BadInput(f"{path}, line {e['line']}: {key} must be {', '.join(allowed[:-1])} or {allowed[-1]}, got {v!r}")
        return v

    outcome = "none"
    if "outcome" in a:
        o = a["outcome"][0]
        outcome = field(o, "ended", ENDS[:3]) if "ended" in o else "done" if _passed(o["passed"]) else "failed"
    told = "none"
    if "reply" in a:
        last = a["reply"][-1]
        if "told" not in last:
            raise BadInput(f"{path}, line {last['line']}: giveup reads told from the last reply line of each task run: "
                           "done, failed, handoff or none")
        told = field(last, "told", ENDS)
    lines = [e for kind in a.values() for e in kind]
    for e in lines:
        if "hit_limit" in e and not isinstance(e["hit_limit"], bool):
            raise BadInput(f"{path}, line {e['line']}: hit_limit must be true or false")
    return {"outcome": outcome, "actions": str(len(a.get("action", []))), "told": told,
            "hit_limit": "1" if any(e.get("hit_limit") for e in lines) else "0"}


def _attempts(events: list[dict]) -> dict:
    """Events grouped by (task, run), in the order each attempt first appears."""
    out: dict[tuple[str, int], dict[str, list[dict]]] = {}
    for e in events:
        out.setdefault((e["task"], e["run"]), {}).setdefault(e["type"], []).append(e)
    return out


def rows_for(path: str, needed: tuple[str, ...], optional: tuple[str, ...] = ()) -> list[dict]:
    """The rows a check would read from a CSV, made from a trace. Of the optional columns, only giveup's
    picked_up_hours is read here, and only when asked for."""
    events, errors, _ = read_trace(path)
    if errors:
        raise BadInput(f"{path} is not a valid trace. {errors[0]}. Run: trustlayer-evals trace validate {path}")
    attempts = _attempts(events)
    many = any(run > 1 for _, run in attempts)

    def name(task: str, run: int) -> str:
        return f"{task}#{run}" if many else task

    def flag(ok: bool) -> str:
        return "1" if ok else "0"

    rows: list[dict] = []
    if needed == PASSK:
        for (task, run), a in attempts.items():
            if "outcome" in a:
                o = a["outcome"][0]
                rows.append({"task": task, "passed": flag(_passed(o["passed"])), "group": str(o.get("group", ""))})
        if not any(r["group"] for r in rows):
            rows = [{k: v for k, v in r.items() if k != "group"} for r in rows]
    elif needed == COST:
        for (task, run), a in attempts.items():
            if "outcome" in a:
                o = a["outcome"][0]
                rows.append({"task": task, "passed": flag(_passed(o["passed"])), "cost": _cost(a, path, task, run),
                             "group": str(o.get("group", ""))})
        if not any(r["group"] for r in rows):
            rows = [{k: v for k, v in r.items() if k != "group"} for r in rows]
    elif needed == EFFECTS:
        for (task, run), a in attempts.items():
            if "outcome" in a and "reply" in a:
                rows.append({"task": name(task, run), "text_pass": flag(all(_passed(r["passed"]) for r in a["reply"])),
                             "effect_pass": flag(_passed(a["outcome"][0]["passed"]))})
        if not rows:
            raise BadInput(f"{path}: effects needs reply and outcome lines for the same task")
    elif needed == TEAM:
        with_baseline = any("baseline" in a for a in attempts.values())
        for (task, run), a in attempts.items():
            if "outcome" not in a:
                continue
            if "eval" not in a:
                raise BadInput(f"{path}: task {task!r} run {run} has an outcome and no eval lines. team needs both")
            if with_baseline and "baseline" not in a:
                raise BadInput(f"{path}: task {task!r} run {run} has no baseline line, and other tasks do")
            row = {"task": name(task, run),
                   "outcome_pass": flag(_passed(a["outcome"][0]["passed"])),
                   "agent_evals_pass": flag(all(_passed(e["passed"]) for e in a["eval"])),
                   "handoff_complete": flag(all(set(h["required"]) <= set(h["fields"]) for h in a.get("handoff", []))),
                   "actions": str(sum(1 for x in a.get("action", []) if x.get("final")))}
            if with_baseline:
                row["baseline_pass"] = flag(all(_passed(b["passed"]) for b in a["baseline"]))
            rows.append(row)
    elif needed == GIVEUP:      # every task run, with or without an outcome line
        rows = [{"task": name(task, run), **_giveup_row(a, path)} for (task, run), a in attempts.items()]
        if "picked_up_hours" in optional:
            for row, a in zip(rows, attempts.values()):
                row["picked_up_hours"] = _picked_up(a, path)
    else:
        raise BadInput(f"{path}: this check reads a CSV file for now, not a trace. "
                       "Flat JSON Lines with its columns as keys work too")
    if not rows:
        raise BadInput(f"{path} has no outcome lines, so there is nothing to count")
    return rows


def cmd_trace(args) -> int:
    events, errors, seen = read_trace(args.file)
    attempts = _attempts(events)
    tasks = {t for t, _ in attempts}
    counted = ", ".join(f"{n} {t}" for t, n in seen.most_common() if t in TYPES and t != "meta")
    unknown = sorted(t for t in seen if t not in TYPES)
    print(f"{args.file}: {sum(seen.values())} lines read")
    if counted:
        print(f"  {counted}")
    if unknown:
        print(f"  skipped, type not in version 1: {', '.join(unknown)}")
    print(f"  {len(tasks)} tasks, {len(attempts)} task runs")
    no_outcome = sum(1 for a in attempts.values() if "outcome" not in a)
    if no_outcome:
        print(f"  {no_outcome} task runs have no outcome line and are left out of every check")
    if errors:
        for e in errors[:20]:
            print(f"trustlayer-evals: {e}")
        more = f" (showing the first 20)" if len(errors) > 20 else ""
        print(f"trustlayer-evals: {len(errors)} broken lines{more}. Fix them and run trace validate again.")
        return 2
    print("checks it can feed:")
    runs = Counter(t for t, _ in attempts if "outcome" in attempts[(t, _)])
    fewest = min(runs.values()) if runs else 0
    both = any("outcome" in a and "reply" in a for a in attempts.values())
    team = any("outcome" in a and "eval" in a for a in attempts.values())
    for check, ok, why in (
            ("passk", bool(runs), f"--k up to {fewest}, the fewest runs of any task" if runs else "needs outcome lines"),
            ("effects", both, "" if both else "needs reply and outcome lines for the same task"),
            ("team", team, "" if team else "needs outcome and eval lines for the same task")):
        print(f"  {check:<9} {'yes' if ok else 'no':<3}   {why}".rstrip())
    print("valid trace, version 1")
    return 0
