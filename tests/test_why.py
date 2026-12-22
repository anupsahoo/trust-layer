"""why turns one task in a trace into a timeline and names the first thing that went wrong.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import tempfile
import unittest

from test_adapters import adapt_file, refund_export
from test_check import run
from test_trace import write_trace

SPEC_EXAMPLE = [
    {"type": "meta", "format": "trustlayer-trace", "version": 1},
    {"type": "handoff", "task": "T001", "from": "intake", "to": "policy", "fields": {"id": "T001", "amount": 40},
     "required": ["id", "amount", "refunded"]},
    {"type": "eval", "task": "T001", "agent": "intake", "passed": True},
    {"type": "action", "task": "T001", "name": "refund.pay", "final": True, "args": {"amount": 40}, "cost": 0.5},
    {"type": "action", "task": "T001", "name": "refund.pay", "final": True, "cost": 0.25},
    {"type": "reply", "task": "T001", "passed": True},
    {"type": "outcome", "task": "T001", "passed": False},
    {"type": "outcome", "task": "T001", "run": 2, "passed": True},
    {"type": "reply", "task": "T002", "passed": True},
    {"type": "outcome", "task": "T002", "passed": False},
    {"type": "outcome", "task": "T003", "passed": True},
]


def why(events, *argv):
    with tempfile.TemporaryDirectory() as d:
        return run("why", write_trace(d, "t.jsonl", events), *argv)


class Timeline(unittest.TestCase):
    def test_every_event_in_order_and_first_wrong_marked(self):
        code, out, _ = why(SPEC_EXAMPLE, "T001")
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("why T001 in "))
        self.assertEqual([x.split()[2] for x in lines if x.startswith("  line")],
                         ["handoff", "eval", "action", "action", "reply", "outcome", "outcome"])
        marked = [x for x in lines if x.endswith("<- first thing wrong")]
        self.assertEqual(len(marked), 1)
        self.assertIn("intake -> policy", marked[0])
        self.assertIn("missing refunded", marked[0])
        self.assertIn('args={"amount": 40}', out)
        self.assertIn("cost of this run: 0.75", out)
        self.assertIn("run 1: failed - the handoff from intake to policy lost refunded; refund.pay ran twice; "
                      "said it was right, the outcome failed", out)
        self.assertIn("run 2: passed\n", out)
        self.assertEqual(lines[-1], "1 of 2 runs passed. pass^2 for this task: no")

    def test_json_is_the_same_story(self):
        code, out, _ = why(SPEC_EXAMPLE, "T001", "--json")
        self.assertEqual(code, 0)
        r = json.loads(out)
        self.assertEqual(out.strip(), json.dumps(r, sort_keys=True))
        self.assertEqual((r["task"], r["passed"], r["counted"], r["pass_all"]), ("T001", 1, 2, False))
        first = r["runs"][0]
        self.assertEqual(first["first_wrong_line"], 2)
        self.assertEqual(first["problems"][1], "refund.pay ran twice")
        self.assertEqual(first["cost"], 0.75)
        self.assertIsNone(r["runs"][1]["first_wrong_line"])

    def test_only_what_the_trace_says(self):
        code, out, _ = why([{"type": "outcome", "task": "A", "passed": False}], "A")
        self.assertEqual(code, 0)
        self.assertIn("run 1: failed - the outcome failed", out)
        self.assertNotIn("cost", out)
        self.assertNotIn("handoff", out)

    def test_failed_eval_and_wrong_reply(self):
        events = [{"type": "eval", "task": "A", "agent": "payer", "passed": False},
                  {"type": "reply", "task": "A", "passed": False},
                  {"type": "outcome", "task": "A", "passed": False}]
        _, out, _ = why(events, "A")
        self.assertIn("run 1: failed - agent payer failed its own eval; the reply said the wrong thing", out)

    def test_run_without_outcome_is_not_counted(self):
        events = [{"type": "outcome", "task": "A", "passed": True}, {"type": "action", "task": "A", "run": 2, "name": "x"}]
        _, out, _ = why(events, "A")
        self.assertIn("run 2: no outcome line, not counted", out)
        self.assertIn("1 of 1 runs passed. pass^1 for this task: yes", out)


class FailingTasks(unittest.TestCase):
    def test_worst_first_with_next_command(self):
        code, out, _ = why(SPEC_EXAMPLE)
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertIn("2 of 3 tasks failed at least one run", lines[0])
        self.assertTrue(lines[1].lstrip().startswith("T002"))
        self.assertTrue(lines[2].lstrip().startswith("T001"))
        self.assertTrue(lines[-1].startswith("next: trustlayer-evals why ") and lines[-1].endswith(" T002"))

    def test_json(self):
        r = json.loads(why(SPEC_EXAMPLE, "--json")[1])
        self.assertEqual([t["task"] for t in r["failing"]], ["T002", "T001"])
        self.assertEqual(r["tasks"], 3)

    def test_nothing_failed(self):
        code, out, _ = why([{"type": "outcome", "task": "A", "passed": True}])
        self.assertEqual(code, 0)
        self.assertIn("none failed a run", out)


class Errors(unittest.TestCase):
    def test_unknown_task_lists_close_names(self):
        code, out, err = why(SPEC_EXAMPLE, "T01")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no task 'T01'", err)
        self.assertIn("T001", err)

    def test_unreadable_trace(self):
        self.assertEqual(run("why", "no-such-trace.jsonl", "A")[0], 2)
        code, _, err = why(["not json"], "A")
        self.assertEqual(code, 2)
        self.assertIn("trace validate", err)


class FromAdapt(unittest.TestCase):
    def test_otel_export(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt_file(d, "otel", refund_export(), "--final-tool", "issue_refund")
            self.assertEqual(code, 0, err)
            code, text, _ = run("why", out, "R-7")
            listing = run("why", out)[1]
        self.assertEqual(code, 0)
        self.assertIn("triage -> payer", text)
        self.assertIn("lookup_order", text)
        self.assertIn("run 1: failed - the handoff from triage to payer lost refunded; issue_refund ran twice", text)
        self.assertIn("0 of 1 runs passed. pass^1 for this task: no", text)
        self.assertIn("R-7", listing)


if __name__ == "__main__":
    unittest.main()
