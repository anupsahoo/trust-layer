"""OpenTelemetry spans (OTLP JSON, as a collector's file exporter writes them) to a Trust Layer trace.

A span becomes an event in two ways:
  - it has trustlayer.* attributes: trustlayer.type, trustlayer.task, trustlayer.passed and so on.
    trustlayer.fields is a JSON object written as a string, trustlayer.required a list of names.
  - it is a tool call (gen_ai.operation.name = execute_tool): an action named after gen_ai.tool.name.
    Tools named with --final-tool are marked final, the ones a customer would feel twice.
A span without trustlayer.task takes it from the nearest parent span that has one, then from its trace id.
"""
from __future__ import annotations

import json

from ..common import BadInput
from .tree import tree_events


def _value(v: dict):
    if "stringValue" in v:
        return v["stringValue"]
    if "boolValue" in v:
        return v["boolValue"]
    if "intValue" in v:
        return int(v["intValue"])
    if "doubleValue" in v:
        return v["doubleValue"]
    if "arrayValue" in v:
        return [_value(x) for x in v["arrayValue"].get("values", [])]
    return None


def _spans(path: str) -> list[dict]:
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
            raise BadInput(f"{path} is not OTLP JSON: neither one JSON document nor one per line") from None
    spans = []
    for doc in docs:
        if not isinstance(doc, dict) or "resourceSpans" not in doc:
            raise BadInput(f"{path} is not OTLP JSON: resourceSpans is missing")
        for rs in doc["resourceSpans"]:
            for ss in rs.get("scopeSpans", []):
                spans += ss.get("spans", [])
    return spans


def span_nodes(spans: list[dict], tool_name) -> list[dict]:
    """OTLP JSON spans as tree nodes (see tree.py). tool_name(span, attributes) is the tool's name or None."""
    nodes = []
    for s in spans:
        a = {x["key"]: _value(x.get("value", {})) for x in s.get("attributes", [])}
        nodes.append({"trace": s.get("traceId"), "id": s.get("spanId"), "parent": s.get("parentSpanId"),
                      "start": int(s.get("startTimeUnixNano", 0) or 0), "attrs": a, "tool": tool_name(s, a)})
    return nodes


def gen_ai_tool(s: dict, a: dict):
    if a.get("gen_ai.operation.name") == "execute_tool":
        return a.get("gen_ai.tool.name") or s.get("name", "")
    return None


def otel_events(path: str, final_tools: tuple[str, ...] = ()) -> list[dict]:
    events = tree_events(path, span_nodes(_spans(path), gen_ai_tool), final_tools, "span")
    if not events:
        raise BadInput(f"{path}: no span has trustlayer.* attributes or is a tool call, so there is nothing to write")
    return events
