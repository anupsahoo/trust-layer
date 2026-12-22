"""What the span and run adapters share: a tree of steps, each with a parent, becomes trace events.

Every adapter turns its own export into nodes, dicts with these keys:
  trace   the trace id, used as the task when no step up the tree names one
  id      this step's id, parent  its parent's id (both within the trace)
  start   start time in nanoseconds, the order events are written in
  attrs   trustlayer.* keys and values found on the step
  tool    the tool's name when the step is a tool call, otherwise None
A step with trustlayer.type becomes that event. A tool call becomes an action, final when its name was given
with --final-tool. A step without trustlayer.task takes it from the nearest parent that has one.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from ..common import BadInput

PREFIX = "trustlayer."


def tree_events(path: str, nodes: list[dict], final_tools: tuple[str, ...], what: str,
                inherited: bool = False) -> list[dict]:
    """inherited: the export copies a parent's metadata onto its children, so a child whose trustlayer.* keys
    are the same as its parent's is not a second event."""
    by_id = {(n["trace"], n["id"]): n for n in nodes if n["id"]}

    def parent_of(n: dict):
        return by_id.get((n["trace"], n["parent"]))

    def task_of(n: dict):
        seen = set()
        while n is not None and id(n) not in seen:
            seen.add(id(n))
            a = n["attrs"]
            if PREFIX + "task" in a:
                return a[PREFIX + "task"], a.get(PREFIX + "run")
            n = parent_of(n)
        return None, None

    events = []
    for n in sorted(nodes, key=lambda n: n["start"]):
        a = n["attrs"]
        task, run = task_of(n)
        if task is None:
            task = n["trace"]
        up = parent_of(n) if inherited else None
        if PREFIX + "type" in a and not (up is not None and up["attrs"] == a):
            e = {k[len(PREFIX):]: v for k, v in a.items() if k.startswith(PREFIX)}
            if isinstance(e.get("fields"), str):
                try:
                    e["fields"] = json.loads(e["fields"])
                except ValueError:
                    raise BadInput(f"{path}: {what} {n['id']} has trustlayer.fields that is not JSON") from None
        elif n["tool"] is not None:
            e = {"type": "action", "name": n["tool"]}
            if n["tool"] in final_tools:
                e["final"] = True
        else:
            continue
        e.setdefault("task", task)
        if run is not None:
            e.setdefault("run", run)
        e = {"type": e.pop("type"), "task": e.pop("task"), **e}
        events.append(e)
    return events


def read_records(path: str, lists: tuple[str, ...]) -> list:
    """The records in a JSON export: one document or one per line. A document is a list of records,
    an object holding the list under one of the keys in lists (an API page), or one record."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
    except OSError as err:
        raise BadInput(f"cannot open {path}: {err.strerror}") from None
    try:
        docs = [json.loads(text)]
    except ValueError:
        try:
            docs = [json.loads(line) for line in text.splitlines() if line.strip()]
        except ValueError:
            raise BadInput(f"{path} is not JSON: neither one JSON document nor one per line") from None
    out = []
    for doc in docs:
        if isinstance(doc, dict):
            key = next((k for k in lists if isinstance(doc.get(k), list)), None)
            out += doc[key] if key else [doc]
        elif isinstance(doc, list):
            out += doc
        else:
            raise BadInput(f"{path}: expected JSON objects, found {type(doc).__name__}")
    return out


def iso_ns(value, path: str) -> int:
    """An ISO 8601 time as nanoseconds since 1970. A time without a zone is read as UTC; missing is 0."""
    if not value:
        return 0
    text = re.sub(r"(\.\d{1,6})\d*", lambda m: m.group(1).ljust(7, "0"), str(value).strip())
    try:
        t = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text)
    except ValueError:
        raise BadInput(f"{path}: {value!r} is not a time in ISO 8601") from None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    delta = t - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 10**9 + delta.microseconds * 1000


def trustlayer_keys(metadata) -> dict:
    """trustlayer.* keys from a metadata object, written flat ("trustlayer.task") or nested ({"trustlayer": {...}})."""
    if not isinstance(metadata, dict):
        return {}
    out = {k: v for k, v in metadata.items() if isinstance(k, str) and k.startswith(PREFIX)}
    nested = metadata.get("trustlayer")
    if isinstance(nested, dict):
        out.update({PREFIX + k: v for k, v in nested.items()})
    return out
