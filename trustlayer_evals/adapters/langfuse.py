"""Langfuse observations to a Trust Layer trace.

Reads a page from Langfuse's public API GET /api/public/v2/observations ({"data": [...], "meta": {...}}),
those pages one per line, a list of observations, or one observation per line. Fields read:
id, traceId, parentObservationId, startTime, type, name and metadata (request the metadata field group).
An observation of type TOOL is an action named after the observation. trustlayer.* keys in its metadata,
flat ("trustlayer.task") or nested ({"trustlayer": {"task": ...}}), work as the attributes do in the otel adapter.
Langfuse copies trace metadata onto every observation, so a copy that matches the parent's is not a second event.
"""
from __future__ import annotations

from ..common import BadInput
from .tree import iso_ns, read_records, trustlayer_keys, tree_events


def langfuse_events(path: str, final_tools: tuple[str, ...] = ()) -> list[dict]:
    nodes = []
    for o in read_records(path, ("data",)):
        if not isinstance(o, dict) or "id" not in o or "type" not in o:
            raise BadInput(f"{path} is not a Langfuse export: each observation needs id and type")
        tool = (o.get("name") or "") if str(o["type"]).upper() == "TOOL" else None
        nodes.append({"trace": o.get("traceId"), "id": o["id"], "parent": o.get("parentObservationId"),
                      "start": iso_ns(o.get("startTime"), path), "attrs": trustlayer_keys(o.get("metadata")), "tool": tool})
    events = tree_events(path, nodes, final_tools, "observation", inherited=True)
    if not events:
        raise BadInput(f"{path}: no observation is a tool call or has trustlayer.* metadata, so there is nothing to write")
    return events
