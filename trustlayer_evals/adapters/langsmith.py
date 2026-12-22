"""LangSmith runs to a Trust Layer trace.

Reads a page from LangSmith's API POST /api/v1/runs/query ({"runs": [...], "cursors": {...}}), those pages one per
line, a list of runs, or one run per line. Fields read: id, trace_id, parent_run_id, start_time, run_type, name and
extra.metadata. A run with run_type tool is an action named after the run. trustlayer.* keys in its metadata,
flat ("trustlayer.task") or nested ({"trustlayer": {"task": ...}}), work as the attributes do in the otel adapter.
A child run that carries the same trustlayer.* metadata as its parent is not a second event.
"""
from __future__ import annotations

from ..common import BadInput
from .tree import iso_ns, read_records, trustlayer_keys, tree_events


def langsmith_events(path: str, final_tools: tuple[str, ...] = ()) -> list[dict]:
    nodes = []
    for r in read_records(path, ("runs",)):
        if not isinstance(r, dict) or "id" not in r or "run_type" not in r:
            raise BadInput(f"{path} is not a LangSmith export: each run needs id and run_type")
        extra = r.get("extra") if isinstance(r.get("extra"), dict) else {}
        tool = (r.get("name") or "") if r["run_type"] == "tool" else None
        nodes.append({"trace": r.get("trace_id"), "id": r["id"], "parent": r.get("parent_run_id"),
                      "start": iso_ns(r.get("start_time"), path), "attrs": trustlayer_keys(extra.get("metadata")),
                      "tool": tool})
    events = tree_events(path, nodes, final_tools, "run", inherited=True)
    if not events:
        raise BadInput(f"{path}: no run is a tool call or has trustlayer.* metadata, so there is nothing to write")
    return events
