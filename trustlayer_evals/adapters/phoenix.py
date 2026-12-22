"""Arize Phoenix spans, with OpenInference attributes, to a Trust Layer trace.

Reads any of:
  - OTLP JSON with resourceSpans, as a collector's file exporter writes it
  - a page from Phoenix's REST API GET /v1/projects/{project}/spans/otlpv1: {"data": [spans in OTLP JSON, snake_case]}
  - a page from GET /v1/projects/{project}/spans: {"data": [spans with context, parent_id, span_kind, attributes]}
  - the same pages one per line, or the span list alone
A span of kind TOOL (openinference.span.kind) is an action named after tool.name, as is a gen_ai execute_tool span.
trustlayer.* attributes, parents and --final-tool work as in the otel adapter.
"""
from __future__ import annotations

import re

from ..common import BadInput
from .otel import _spans, gen_ai_tool, span_nodes
from .tree import iso_ns, read_records, tree_events

KIND = "openinference.span.kind"


def _tool(s: dict, a: dict):
    if str(a.get(KIND, "")).upper() == "TOOL":
        return a.get("tool.name") or s.get("name", "")
    return gen_ai_tool(s, a)


def _camel(v):
    """OTLP JSON in snake_case (span_id, string_value) as the camelCase the otel adapter reads."""
    if isinstance(v, dict):
        return {re.sub(r"_([a-z])", lambda m: m.group(1).upper(), k): _camel(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_camel(x) for x in v]
    return v


def _flat(d: dict, top: str = "") -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, dict) and v:
            out.update(_flat(v, f"{top}{k}."))
        else:
            out[f"{top}{k}"] = v
    return out


def _native(s: dict, path: str) -> dict:
    ctx = s.get("context") if isinstance(s.get("context"), dict) else {}
    a = _flat(s.get("attributes") or {})
    if s.get("span_kind") and KIND not in a:
        a[KIND] = s["span_kind"]
    return {"trace": ctx.get("trace_id"), "id": ctx.get("span_id"), "parent": s.get("parent_id"),
            "start": iso_ns(s.get("start_time"), path), "attrs": a, "tool": _tool(s, a)}


def phoenix_events(path: str, final_tools: tuple[str, ...] = ()) -> list[dict]:
    try:
        nodes = span_nodes(_spans(path), _tool)
    except BadInput:
        nodes = []
        for s in read_records(path, ("data",)):
            if not isinstance(s, dict):
                raise BadInput(f"{path}: each span must be a JSON object")
            if "context" in s:
                nodes.append(_native(s, path))
            elif "span_id" in s or "spanId" in s:
                nodes += span_nodes([_camel(s)], _tool)
            else:
                raise BadInput(f"{path} is not a Phoenix export: a span has neither context nor span_id")
    events = tree_events(path, nodes, final_tools, "span")
    if not events:
        raise BadInput(f"{path}: no span has trustlayer.* attributes or is a tool call, so there is nothing to write")
    return events
