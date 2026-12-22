"""tau2-bench simulations to a Trust Layer trace.

Reads a tau2-bench results file ({"info": ..., "tasks": [...], "simulations": [...]}), a list of simulations,
one simulation, or one simulation per line. Only local files: the adapter never downloads anything.
Each simulation is one run of one task:
  task, run       task_id, and trial + 1 (tau2 counts trials from 0)
  action          every tool call the agent made, in order. The user's own tool calls (the telecom domain gives
                  the simulated customer a phone) are not the agent's and are left out, and so is a call in an agent
                  message whose requestor names someone else. error: true when the tool answered with an error.
                  Tools named with --final-tool are marked final
  reply           one per run, only when tau2 graded what the agent told the customer (communicate_checks):
                  passed when every piece of information it had to say was said. No told: see spec/trace-v1.md
  outcome         passed by tau2's own rule: reward within 1e-6 of 1. ended and hit_limit from how it stopped.
                  graded: false when tau2 never ran its grader (the run stopped early, or has no reward_basis)
                  and stored reward 0 or 1 by rule
Runs that ended in an infrastructure error never ran, and are left out, as tau2's own metrics leave them out.
No model name is written: the adapter copies no message text and none of the run's settings.
"""
from __future__ import annotations

import json

from ..common import BadInput

TRANSFER_TOOL = "transfer_to_human_agents"
STOPS = ("user_stop", "agent_stop")             # the conversation reached its end; tau2 grades the run
CUT = {"max_steps": True, "timeout": True,      # stopped early: tau2 gives reward 0. True: a step or time limit
       "too_many_errors": False, "agent_error": False, "user_error": False,
       "context_window_exceeded": False, "unexpected_error": False}
SKIPPED = "infrastructure_error"
TOKENS = ("###TRANSFER###", "###STOP###", "###OUT-OF-SCOPE###")     # how the simulated customer ends a conversation


def _documents(path: str) -> list:
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
    except OSError as err:
        raise BadInput(f"cannot open {path}: {err.strerror}") from None
    except UnicodeDecodeError:
        raise BadInput(f"{path} is not a tau2-bench results file: it is not text") from None
    try:
        return [json.loads(text)]
    except ValueError:
        try:
            return [json.loads(line) for line in text.splitlines() if line.strip()]
        except ValueError:
            raise BadInput(f"{path} is not JSON: neither one JSON document nor one per line") from None


def simulations(path: str) -> tuple[list[dict], list[str]]:
    """The simulations in a file, and the model names its settings give (to keep them out of the trace)."""
    sims, names = [], []
    for doc in _documents(path):
        if isinstance(doc, dict) and isinstance(doc.get("simulations"), list):
            info = doc.get("info") if isinstance(doc.get("info"), dict) else {}
            for who in ("agent_info", "user_info"):
                llm = (info.get(who) or {}).get("llm") if isinstance(info.get(who), dict) else None
                if isinstance(llm, str) and llm.strip():
                    names.append(llm.strip())
            sims += doc["simulations"]
        elif isinstance(doc, list):
            sims += doc
        else:
            sims.append(doc)
    if not sims:
        raise BadInput(f"{path} has no simulations, so there is nothing to write")
    for i, s in enumerate(sims, start=1):
        if not isinstance(s, dict) or not {"task_id", "termination_reason", "messages"} <= set(s):
            raise BadInput(f"{path} is not a tau2-bench results file: simulation {i} needs task_id, "
                           "termination_reason and messages")
    return sims, names


def _reward(s: dict, path: str, i: int) -> float:
    info = s.get("reward_info")
    r = info.get("reward") if isinstance(info, dict) else None
    if isinstance(r, bool) or not isinstance(r, (int, float)):
        raise BadInput(f"{path}: simulation {i} (task {s['task_id']}) has no reward_info.reward. "
                       "Evaluate the run with tau2 first")
    return float(r)


def passed(reward: float) -> bool:
    """tau2-bench's own pass rule (tau2.metrics.agent_metrics.is_successful)."""
    return 1 - 1e-6 <= reward <= 1 + 1e-6


def user_token(messages: list) -> str | None:
    """The token the simulated customer ended on, read from its last message, or None."""
    said = [m.get("content") for m in messages if isinstance(m, dict) and m.get("role") == "user"]
    last = next((c for c in reversed(said) if isinstance(c, str) and c.strip()), "")
    return next((t for t in TOKENS if t in last), None)


def run_events(s: dict, path: str, i: int, final_tools: tuple[str, ...] = ()) -> list[dict]:
    """The trace events of one simulation. Empty for a run tau2 itself leaves out."""
    end = s["termination_reason"]
    if end == SKIPPED:
        return []
    if end not in STOPS and end not in CUT:
        raise BadInput(f"{path}: simulation {i} ended with {end!r}, a termination reason this adapter does not know. "
                       f"Known: {', '.join(STOPS + tuple(CUT) + (SKIPPED,))}")
    task, trial = s["task_id"], s.get("trial", 0)
    if not isinstance(task, (str, int)) or isinstance(task, bool) or str(task).strip() == "":
        raise BadInput(f"{path}: simulation {i} has an empty task_id")
    if not isinstance(trial, int) or isinstance(trial, bool) or trial < 0:
        raise BadInput(f"{path}: simulation {i} has trial {trial!r}; tau2 counts trials 0, 1, 2 ...")
    if not isinstance(s["messages"], list):
        raise BadInput(f"{path}: simulation {i} has messages that are not a list")
    task, run = str(task), trial + 1
    errors = {m.get("id") for m in s["messages"] if isinstance(m, dict) and m.get("role") == "tool" and m.get("error")}
    events, handed = [], False
    for m in s["messages"]:
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        for call in m.get("tool_calls") or []:
            if not isinstance(call, dict):
                raise BadInput(f"{path}: simulation {i} has a tool call that is not an object")
            if call.get("requestor", "assistant") != "assistant":
                continue        # in an agent message, but recorded as someone else's call
            name = call.get("name")
            if not isinstance(name, str):
                raise BadInput(f"{path}: simulation {i} has a tool call without a name")
            e = {"type": "action", "task": task, "run": run, "name": name}
            if name in final_tools:
                e["final"] = True
            if call.get("id") is not None and call["id"] in errors:
                e["error"] = True
            elif name == TRANSFER_TOOL:
                handed = True
            events.append(e)
    reward = _reward(s, path, i)
    checks = s["reward_info"].get("communicate_checks")
    if isinstance(checks, list) and checks:
        events.append({"type": "reply", "task": task, "run": run,
                       "passed": all(isinstance(c, dict) and c.get("met") is True for c in checks)})
    o = {"type": "outcome", "task": task, "run": run, "passed": passed(reward)}
    if handed:
        o["ended"] = "handoff"
    elif end in CUT:
        o["ended"] = "failed"
    if CUT.get(end):
        o["hit_limit"] = True
    o.update({"reward": reward, "termination": end,
              "graded": end in STOPS and s["reward_info"].get("reward_basis") is not None})
    token = user_token(s["messages"])
    if token:
        o["user_token"] = token
    return events + [o]


def _scrub(value, names: list[str]):
    if isinstance(value, str):
        for n in names:
            value = value.replace(n, "model")
        return value
    if isinstance(value, dict):
        return {_scrub(k, names): _scrub(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v, names) for v in value]
    return value


def tau2_events(path: str, final_tools: tuple[str, ...] = ()) -> list[dict]:
    sims, names = simulations(path)
    events = [e for i, s in enumerate(sims, start=1) for e in run_events(s, path, i, final_tools)]
    if not events:
        raise BadInput(f"{path}: every simulation ended in an infrastructure error, so there is nothing to write")
    names = sorted(set(names), key=len, reverse=True)
    return [_scrub(e, names) for e in events] if names else events
