"""why: the timeline of one task in a trace, and the first point where it went wrong.

It only says what the trace holds. A problem is named when the lines show it: a handoff note missing a
required field, a final action that ran more than once, an agent that failed its own eval, a reply that
was wrong, or a reply that looked right while the outcome failed.
"""
from __future__ import annotations

import difflib
import json
import shlex

from .common import BadInput
from .trace import _attempts, _passed, read_trace

KNOWN = {"type", "task", "run", "line", "name", "final", "passed", "agent", "from", "to", "fields", "required", "group"}
WIDTH = 60


def _short(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= WIDTH else text[:WIDTH - 3] + "..."


def _extras(e: dict) -> str:
    return "  ".join(f"{k}={_short(e[k])}" for k in e if k not in KNOWN)


def _times(n: int) -> str:
    return "twice" if n == 2 else f"{n} times"


def _run_story(run: int, a: dict) -> dict:
    """One run: each event as a line of text, the problems the lines show, and how it ended."""
    events = sorted((e for kind in a.values() for e in kind), key=lambda e: e["line"])
    outcome = a["outcome"][0] if "outcome" in a else None
    passed = None if outcome is None else bool(_passed(outcome["passed"]))
    said_right = [r for r in a.get("reply", []) if _passed(r["passed"])]
    finals = [x for x in a.get("action", []) if x.get("final")]
    steps, problems, first, cost = [], [], None, 0.0
    has_cost, final_seen = False, 0
    for e in events:
        kind, problem = e["type"], ""
        if kind == "handoff":
            lost = [f for f in e["required"] if f not in e["fields"]]
            text = f"{e.get('from', '?')} -> {e.get('to', '?')}  passed {_short(e['fields'])}"
            if lost:
                text += f"  missing {', '.join(lost)}"
                problem = f"the handoff from {e.get('from', '?')} to {e.get('to', '?')} lost {', '.join(lost)}"
        elif kind == "action":
            text = e["name"] + ("  (final)" if e.get("final") else "")
            if e.get("final"):
                final_seen += 1
                if final_seen == 2:
                    names = {x["name"] for x in finals}
                    what = e["name"] if len(names) == 1 else "a final action"
                    text += "  ran again"
                    problem = f"{what} ran {_times(len(finals))}"
        elif kind == "eval":
            ok = _passed(e["passed"])
            text = f"{e['agent']} {'passed' if ok else 'failed'} its own eval"
            if not ok:
                problem = f"agent {e['agent']} failed its own eval"
        elif kind == "reply":
            ok = _passed(e["passed"])
            text = f"the reply said {'the right thing' if ok else 'the wrong thing'}  (text_pass {int(bool(ok))})"
            if not ok:
                problem = "the reply said the wrong thing"
        elif kind == "outcome":
            ok = _passed(e["passed"])
            text = f"{'passed' if ok else 'failed'} for the customer  (effect_pass {int(bool(ok))})"
            if e.get("group", "") != "":
                text += f"  group {_short(e['group'])}"
            if not ok:
                problem = "said it was right, the outcome failed" if said_right else "the outcome failed"
        else:
            text = f"{'passed' if _passed(e['passed']) else 'failed'} when done the old way"
        extra = _extras(e)
        if extra:
            text += "  " + extra
        if isinstance(e.get("cost"), (int, float)) and not isinstance(e.get("cost"), bool):
            has_cost, cost = True, cost + e["cost"]
        mark = False
        if problem:
            problems.append(problem)
            if first is None:
                first, mark = e["line"], passed is False
        steps.append({"line": e["line"], "type": kind, "text": text, "problem": problem or None, "first_wrong": mark})
    if passed is None:
        summary = f"run {run}: no outcome line, not counted"
    elif passed:
        summary = f"run {run}: passed" + (f", though {'; '.join(problems)}" if problems else "")
    else:
        causes = [p for p in problems if p != "the outcome failed"] or problems
        summary = f"run {run}: failed - {'; '.join(causes)}"
    return {"run": run, "passed": passed, "events": steps, "problems": problems,
            "first_wrong_line": first if passed is False else None,
            "cost": round(cost, 10) if has_cost else None, "summary": summary}


def _load(path: str) -> dict:
    events, errors, _ = read_trace(path)
    if errors:
        raise BadInput(f"{path} is not a valid trace. {errors[0]}. Run: trustlayer-evals trace validate {path}")
    by_task: dict[str, dict[int, dict]] = {}
    for (task, run), a in _attempts(events).items():
        by_task.setdefault(task, {})[run] = a
    if not by_task:
        raise BadInput(f"{path} has no task lines, so there is no timeline to show")
    return by_task


def why_task(path: str, task: str) -> dict:
    by_task = _load(path)
    if task not in by_task:
        close = difflib.get_close_matches(task, list(by_task), n=5, cutoff=0.5)
        names = close or sorted(by_task)[:10]
        raise BadInput(f"{path} has no task {task!r}. {'Close' if close else 'Tasks it has'}: {', '.join(names)}")
    runs = [_run_story(r, a) for r, a in sorted(by_task[task].items())]
    counted = [r for r in runs if r["passed"] is not None]
    n, c = len(counted), sum(r["passed"] for r in counted)
    if n:
        line = f"{c} of {n} runs passed. pass^{n} for this task: {'yes' if c == n else 'no'}"
    else:
        line = "no run of this task has an outcome line, so nothing passed or failed"
    return {"trace": path, "task": task, "runs": runs, "passed": c, "counted": n,
            "pass_all": (c == n) if n else None, "summary": line}


def why_trace(path: str) -> dict:
    """Tasks that failed at least one run, worst first: fewest passes, then most failures, then name."""
    by_task = _load(path)
    out = []
    for task, runs in by_task.items():
        stories = [_run_story(r, a) for r, a in sorted(runs.items())]
        failed = [s for s in stories if s["passed"] is False]
        if failed:
            passed = sum(1 for s in stories if s["passed"])
            out.append({"task": task, "passed": passed, "counted": passed + len(failed),
                        "first_problem": (failed[0]["problems"] or ["the outcome failed"])[0],
                        "first_failed_run": failed[0]["run"],
                        "next": f"trustlayer-evals why {shlex.quote(path)} {shlex.quote(task)}"})
    out.sort(key=lambda t: (t["passed"], t["passed"] - t["counted"], t["task"]))
    return {"trace": path, "tasks": len(by_task), "failing": out}


def cmd_why(args) -> int:
    if args.task is None:
        r = why_trace(args.trace)
        if args.why_json:
            print(json.dumps(r, sort_keys=True))
            return 0
        if not r["failing"]:
            print(f"{args.trace}: {r['tasks']} tasks, none failed a run")
            return 0
        print(f"{args.trace}: {len(r['failing'])} of {r['tasks']} tasks failed at least one run, worst first")
        width = max(len(t["task"]) for t in r["failing"]) + 2
        for t in r["failing"]:
            print(f"  {t['task']:<{width}}{t['passed']} of {t['counted']} runs passed   "
                  f"run {t['first_failed_run']}: {t['first_problem']}")
        print(f"next: {r['failing'][0]['next']}")
        return 0
    r = why_task(args.trace, args.task)
    if args.why_json:
        print(json.dumps(r, sort_keys=True))
        return 0
    print(f"why {r['task']} in {r['trace']}: {len(r['runs'])} run{'' if len(r['runs']) == 1 else 's'}")
    for s in r["runs"]:
        print(f"run {s['run']}")
        for e in s["events"]:
            mark = "   <- first thing wrong" if e["first_wrong"] else ""
            print(f"  line {e['line']:<5}{e['type']:<9}{e['text']}{mark}")
        if s["cost"] is not None:
            print(f"  cost of this run: {s['cost']:g}")
    for s in r["runs"]:
        print(s["summary"])
    print(r["summary"])
    return 0
