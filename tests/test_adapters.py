"""adapt turns OpenTelemetry, Phoenix, Langfuse, LangSmith and plain JSON-lines logs into a trace the checks read.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from test_check import run
from trustlayer_evals.adapters.tree import iso_ns
from trustlayer_evals.common import BadInput
from trustlayer_evals.trace import TEAM, rows_for

EXPORTS = Path(__file__).parent / "exports"
REFUND_ROW = {"task": "R-7", "outcome_pass": "0", "agent_evals_pass": "1", "handoff_complete": "0", "actions": "2"}


def attr(key, value):
    if isinstance(value, bool):
        v = {"boolValue": value}
    elif isinstance(value, int):
        v = {"intValue": str(value)}
    elif isinstance(value, list):
        v = {"arrayValue": {"values": [{"stringValue": x} for x in value]}}
    else:
        v = {"stringValue": value}
    return {"key": key, "value": v}


def span(sid, parent, start, name, **attrs):
    return {"traceId": "t1", "spanId": sid, "parentSpanId": parent, "name": name,
            "startTimeUnixNano": str(start), "attributes": [attr(k.replace("__", "."), v) for k, v in attrs.items()]}


def refund_export() -> dict:
    """One refund task: the payer agent passed its own eval, the handoff lost 'refunded', it paid twice."""
    spans = [
        span("a", "", 1, "task", trustlayer__task="R-7"),
        span("b", "a", 2, "eval payer", trustlayer__type="eval", trustlayer__agent="payer", trustlayer__passed=True),
        span("c", "a", 3, "handoff", trustlayer__type="handoff", trustlayer__from="triage", trustlayer__to="payer",
             trustlayer__fields='{"order": 41}', trustlayer__required=["order", "refunded"]),
        span("d", "c", 4, "lookup", gen_ai__operation__name="execute_tool", gen_ai__tool__name="lookup_order"),
        span("e", "c", 5, "pay", gen_ai__operation__name="execute_tool", gen_ai__tool__name="issue_refund"),
        span("f", "c", 6, "pay", gen_ai__operation__name="execute_tool", gen_ai__tool__name="issue_refund"),
        span("g", "a", 7, "chat", gen_ai__operation__name="chat"),
        span("h", "a", 8, "outcome", trustlayer__type="outcome", trustlayer__passed=False),
    ]
    return {"resourceSpans": [{"scopeSpans": [{"spans": spans[4:]}, {"spans": spans[:4]}]}]}


class Otel(unittest.TestCase):
    def adapt(self, d, doc, *extra):
        src, out = str(Path(d) / "export.json"), str(Path(d) / "run.jsonl")
        Path(src).write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
        return run("adapt", "otel", src, "-o", out, *extra), out

    def test_refund_paid_twice_reaches_team(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = self.adapt(d, refund_export(), "--final-tool", "issue_refund")
            self.assertEqual(code, 0, err)
            self.assertEqual(run("trace", "validate", out)[0], 0)
            [row] = rows_for(out, TEAM)
        self.assertEqual(row, {"task": "R-7", "outcome_pass": "0", "agent_evals_pass": "1",
                               "handoff_complete": "0", "actions": "2"})

    def test_events_follow_span_start_time(self):
        with tempfile.TemporaryDirectory() as d:
            _, out = self.adapt(d, refund_export())
            lines = [json.loads(x) for x in Path(out).read_text(encoding="utf-8").splitlines()]
        self.assertEqual([e["type"] for e in lines], ["meta", "eval", "handoff", "action", "action", "action", "outcome"])
        self.assertNotIn("final", lines[4])

    def test_one_export_per_line(self):
        doc = json.dumps(refund_export()) + "\n" + json.dumps({"resourceSpans": []}) + "\n"
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), _ = self.adapt(d, doc)
        self.assertEqual(code, 0, err)

    def test_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            self.adapt(d, refund_export())
            before = (Path(d) / "run.jsonl").read_text(encoding="utf-8")
            (code, _, err), _ = self.adapt(d, refund_export(), "--final-tool", "issue_refund")
            self.assertEqual(code, 2)
            self.assertIn("never overwrites", err)
            self.assertEqual((Path(d) / "run.jsonl").read_text(encoding="utf-8"), before)

    def test_not_otlp(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), _ = self.adapt(d, {"spans": []})
        self.assertEqual(code, 2)
        self.assertIn("resourceSpans", err)


class Jsonl(unittest.TestCase):
    def test_rename_and_type(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / "log.jsonl", str(Path(d) / "trace.jsonl")
            src.write_text('{"case_id": "a", "ok": true, "attempt": 1}\n{"case_id": "a", "ok": false, "attempt": 2}\n',
                           encoding="utf-8")
            code, _, err = run("adapt", "jsonl", str(src), "-o", out, "--map", "case_id=task", "--map", "ok=passed",
                               "--map", "attempt=run", "--type", "outcome")
            self.assertEqual(code, 0, err)
            code, text, _ = run("passk", out, "--k", "2")
        self.assertEqual(code, 0)
        self.assertIn("pass@1", text)

    def test_bad_map(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "log.jsonl"
            src.write_text('{"a": 1}\n', encoding="utf-8")
            code, _, err = run("adapt", "jsonl", str(src), "-o", str(Path(d) / "o.jsonl"), "--map", "a")
        self.assertEqual(code, 2)
        self.assertIn("old=new", err)

    def test_broken_output_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "log.jsonl"
            src.write_text('{"task": "a"}\n', encoding="utf-8")
            code, _, err = run("adapt", "jsonl", str(src), "-o", str(Path(d) / "o.jsonl"), "--type", "outcome")
        self.assertEqual(code, 2)
        self.assertIn("trace validate", err)


def adapt_file(d, source, doc, *extra):
    """Write doc (a fixture path, a string or a JSON value) to the temp folder and adapt it."""
    src, out = Path(d) / "export.json", str(Path(d) / "run.jsonl")
    if isinstance(doc, Path):
        doc = doc.read_text(encoding="utf-8")
    src.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
    return run("adapt", source, str(src), "-o", out, *extra), out


def lines_of(out):
    return [json.loads(x) for x in Path(out).read_text(encoding="utf-8").splitlines()]


class Phoenix(unittest.TestCase):
    def test_rest_spans_reach_team(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt_file(d, "phoenix", EXPORTS / "phoenix_spans.json", "--final-tool", "issue_refund")
            self.assertEqual(code, 0, err)
            self.assertEqual(run("trace", "validate", out)[0], 0)
            [row] = rows_for(out, TEAM)
            types = [e["type"] for e in lines_of(out)]
        self.assertEqual(row, REFUND_ROW)
        self.assertEqual(types, ["meta", "eval", "handoff", "action", "action", "action", "outcome"])

    def test_rest_otlpv1_snake_case(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt_file(d, "phoenix", EXPORTS / "phoenix_otlpv1.json", "--final-tool", "issue_refund")
            self.assertEqual(code, 0, err)
            lines = lines_of(out)
        self.assertEqual(lines[1:], [{"type": "action", "task": "R-8", "name": "issue_refund", "final": True},
                                     {"type": "outcome", "task": "R-8", "passed": True, "run": 2}])

    def test_openinference_tool_in_otlp(self):
        doc = {"resourceSpans": [{"scopeSpans": [{"spans": [
            span("a", "", 1, "agent", trustlayer__task="R-9", openinference__span__kind="AGENT"),
            span("b", "a", 2, "pay", openinference__span__kind="TOOL", tool__name="issue_refund"),
            span("c", "a", 3, "call", openinference__span__kind="TOOL"),
            span("d", "a", 4, "chat", openinference__span__kind="LLM")]}]}]}
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt_file(d, "phoenix", doc)
            self.assertEqual(code, 0, err)
            lines = lines_of(out)
        self.assertEqual([(e["task"], e["name"]) for e in lines[1:]], [("R-9", "issue_refund"), ("R-9", "call")])

    def test_otel_adapter_unchanged_by_openinference(self):
        doc = {"resourceSpans": [{"scopeSpans": [{"spans": [
            span("a", "", 1, "pay", openinference__span__kind="TOOL", tool__name="issue_refund")]}]}]}
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), _ = adapt_file(d, "otel", doc)
        self.assertEqual(code, 2)
        self.assertIn("nothing to write", err)

    def test_not_phoenix(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), _ = adapt_file(d, "phoenix", {"data": [{"name": "x"}]})
        self.assertEqual(code, 2)
        self.assertIn("not a Phoenix export", err)


class Langfuse(unittest.TestCase):
    def test_observations_reach_team(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt_file(d, "langfuse", EXPORTS / "langfuse_observations.json",
                                             "--final-tool", "issue_refund")
            self.assertEqual(code, 0, err)
            self.assertEqual(run("trace", "validate", out)[0], 0)
            [row] = rows_for(out, TEAM)
            evals = [e for e in lines_of(out) if e["type"] == "eval"]
        self.assertEqual(row, REFUND_ROW)
        self.assertEqual(len(evals), 1, "a child's copy of its parent's metadata is not a second event")

    def test_one_observation_per_line(self):
        page = json.loads((EXPORTS / "langfuse_observations.json").read_text(encoding="utf-8"))
        doc = "\n".join(json.dumps(o) for o in reversed(page["data"])) + "\n"
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt_file(d, "langfuse", doc, "--final-tool", "issue_refund")
            self.assertEqual(code, 0, err)
            [row] = rows_for(out, TEAM)
        self.assertEqual(row, REFUND_ROW)

    def test_task_falls_back_to_trace_id(self):
        doc = [{"id": "o1", "traceId": "tr-1", "type": "TOOL", "name": "search", "startTime": "2026-01-05T10:00:00Z"}]
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt_file(d, "langfuse", doc)
            self.assertEqual(code, 0, err)
            lines = lines_of(out)
        self.assertEqual(lines[1], {"type": "action", "task": "tr-1", "name": "search"})

    def test_not_langfuse(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), _ = adapt_file(d, "langfuse", {"data": [{"id": "o1"}]})
        self.assertEqual(code, 2)
        self.assertIn("not a Langfuse export", err)


class LangSmith(unittest.TestCase):
    def test_runs_reach_team(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt_file(d, "langsmith", EXPORTS / "langsmith_runs.json", "--final-tool", "issue_refund")
            self.assertEqual(code, 0, err)
            self.assertEqual(run("trace", "validate", out)[0], 0)
            [row] = rows_for(out, TEAM)
        self.assertEqual(row, REFUND_ROW)

    def test_list_of_runs_in_start_order(self):
        page = json.loads((EXPORTS / "langsmith_runs.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt_file(d, "langsmith", list(reversed(page["runs"])))
            self.assertEqual(code, 0, err)
            lines = lines_of(out)
        self.assertEqual([e["type"] for e in lines], ["meta", "eval", "handoff", "action", "action", "action", "outcome"])
        self.assertNotIn("final", lines[4])

    def test_not_langsmith(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), _ = adapt_file(d, "langsmith", {"runs": [{"id": "r1", "name": "x"}]})
        self.assertEqual(code, 2)
        self.assertIn("not a LangSmith export", err)

    def test_bad_time(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), _ = adapt_file(d, "langsmith", [{"id": "r1", "run_type": "tool", "start_time": "yesterday"}])
        self.assertEqual(code, 2)
        self.assertIn("ISO 8601", err)


class Times(unittest.TestCase):
    def test_iso_ns(self):
        self.assertEqual(iso_ns("1970-01-01T00:00:01Z", "f"), 10**9)
        self.assertEqual(iso_ns("1970-01-01T00:00:01.5", "f"), 15 * 10**8)
        self.assertEqual(iso_ns("1970-01-01T01:00:00.1234567+01:00", "f"), 123456000)
        self.assertEqual(iso_ns(None, "f"), 0)
        with self.assertRaises(BadInput):
            iso_ns("not a time", "f")


if __name__ == "__main__":
    unittest.main()
