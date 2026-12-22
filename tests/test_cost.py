"""The cost check: cost per reliably solved task, from a CSV or a trace.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from test_check import ROOT, S, check, run
from test_trace import rows, write_trace

PUBLISHED = json.loads((ROOT / "editions" / "tl-24-cost" / "published.json").read_text(encoding="utf-8"))


def write_csv(folder: str, text: str) -> str:
    path = Path(folder) / "cost.csv"
    path.write_text(text, encoding="utf-8")
    return str(path)


class Cost(unittest.TestCase):
    def test_edition_24_numbers(self):
        want = PUBLISHED["lean"]
        r = check.cost_numbers(str(S / "cost.csv"), 3)
        self.assertEqual((r["tasks"], r["runs"]), (120, 1200))
        for key in ("a_run", "pass@1", "pass^3", "per_solved", "per_reliable", "not_reliable", "lost"):
            self.assertAlmostEqual(r[key], want[key], places=9, msg=key)
        self.assertEqual([t for t, *_ in r["top"]], [t for t, *_ in want["top"]])
        for g, x in want["groups"].items():
            self.assertAlmostEqual(r["groups"][g]["per_reliable"], x["per_reliable"], places=9, msg=g)
            self.assertAlmostEqual(r["groups"][g]["lost"], x["lost"], places=9, msg=g)

    def test_printed_numbers(self):
        code, out, _ = run("cost", str(S / "cost.csv"))
        self.assertEqual(code, 0)
        for part in ("120 tasks, 1200 runs", "cost per solved task                 3.27",
                     "cost per reliably solved task        4.42", "pass^3 62.6%", "48.8% of the total",
                     "5 tools      40      4.58    73.8%        6.21    38.3%         11.97          69.2%",
                     "  T5-16     16.7%      6.00    1.5%", "no bar set"):
            self.assertIn(part, out)

    def test_by_hand(self):
        # a: 3 of 3 pass at 2 each. b: 1 of 3 pass at 4 each. pass^3 is 1 and 0, pass@1 is 1 and 1/3.
        with tempfile.TemporaryDirectory() as d:
            path = write_csv(d, "task,passed,cost\na,1,2\na,1,2\na,1,2\nb,1,4\nb,0,4\nb,0,4\n")
            r = check.cost_numbers(path, 3)
        self.assertAlmostEqual(r["a_run"], 3.0)
        self.assertAlmostEqual(r["per_solved"], 6 / (4 / 3))
        self.assertAlmostEqual(r["per_reliable"], 6.0)
        self.assertAlmostEqual(r["not_reliable"], 4 / 6)
        self.assertEqual(r["top"], [("b", 0.0, 4.0, 4 / 6)])
        self.assertNotIn("groups", r)

    def test_k_1_is_cost_per_solved_task(self):
        r = check.cost_numbers(str(S / "cost.csv"), 1)
        self.assertAlmostEqual(r["per_reliable"], r["per_solved"])

    def test_bar_and_gate(self):
        f = str(S / "cost.csv")
        self.assertEqual(run("cost", f, "--bar", "5", "--gate")[0], 0)
        code, out, _ = run("cost", f, "--bar", "4", "--gate")
        self.assertEqual(code, 1)
        self.assertIn("at most 4.00   verdict: OVER BUDGET", out)
        self.assertEqual(run("cost", f, "--bar", "4")[0], 0)
        err = io.StringIO()
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(err):
            check.main(["cost", f, "--gate"])
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("needs --bar", err.getvalue())

    def test_nothing_reliable_is_over_any_bar(self):
        with tempfile.TemporaryDirectory() as d:
            path = write_csv(d, "task,passed,cost\na,0,1\na,1,1\na,0,1\n")
            code, out, _ = run("cost", path, "--bar", "1000", "--gate")
        self.assertEqual(code, 1)
        self.assertIn("cost per reliably solved task        none", out)

    def test_bad_costs_and_too_few_runs(self):
        with tempfile.TemporaryDirectory() as d:
            for value in ("", "₹4", "-1", "nan", "inf"):
                code, _, err = run("cost", write_csv(d, f"task,passed,cost\na,1,{value}\n"), "--k", "1")
                self.assertEqual(code, 2, value)
                self.assertIn("row 2", err)
            code, _, err = run("cost", write_csv(d, "task,passed,cost\na,1,1\na,1,1\n"))
            self.assertEqual(code, 2)
            self.assertIn("at least 3 runs", err)
            code, _, err = run("cost", write_csv(d, "task,passed\na,1\n"))
            self.assertIn("trustlayer-evals init cost", err)

    def test_report_and_gate_list(self):
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "cost.html"
            self.assertEqual(run("cost", str(S / "cost.csv"), "--bar", "5", "--report", str(page))[0], 0)
            text = page.read_text(encoding="utf-8")
            self.assertIn("cost per reliably solved task (pass^3) at most 5.00", text)
            self.assertIn('class="verdict ok"', text)
            listing = Path(d) / "list.json"
            listing.write_text(json.dumps([{"item": "affordable", "run": ["cost", str(S / "cost.csv"), "--bar", "4"]},
                                           {"item": "no bar", "run": ["cost", str(S / "cost.csv")]}]), encoding="utf-8")
            code, out, _ = run("gate", str(listing))
        self.assertEqual(code, 1)
        self.assertIn("FAIL         affordable", out)
        self.assertIn("DID NOT RUN  no bar", out)


class CostJson(unittest.TestCase):
    def test_json(self):
        code, out, err = run("cost", str(S / "cost.csv"), "--bar", "4", "--json")
        self.assertEqual((code, err), (0, ""))
        data = json.loads(out)
        self.assertEqual(out, json.dumps(data, sort_keys=True) + "\n")
        self.assertEqual((data["check"], data["k"], data["bar"], data["ok"], data["verdict"]),
                         ("cost", 3, 4.0, False, "OVER BUDGET"))
        self.assertAlmostEqual(data["per_reliable"], PUBLISHED["lean"]["per_reliable"], places=9)
        self.assertEqual(data["top"][0]["task"], "T5-16")
        self.assertEqual(set(data["top"][0]), {"task", "pass^3", "a_run", "lost_share"})
        self.assertEqual(list(data["groups"]), ["1 tool", "3 tools", "5 tools"])
        self.assertEqual(run("cost", str(S / "cost.csv"), "--bar", "4", "--json", "--gate")[0], 1)

    def test_json_without_a_bar_has_no_verdict(self):
        data = json.loads(run("cost", str(S / "cost.csv"), "--json")[1])
        self.assertEqual((data["bar"], data["verdict"]), (None, None))

    def test_flat_json_lines_same_as_csv(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "cost.jsonl"
            with open(path, "w", encoding="utf-8") as f:
                for r in rows("cost.csv"):
                    f.write(json.dumps({"task": r["task"], "group": r["group"], "passed": r["passed"] == "1",
                                        "cost": float(r["cost"])}) + "\n")
            self.assertEqual(run("cost", str(path), "--bar", "5"), run("cost", str(S / "cost.csv"), "--bar", "5"))
            path.write_text('{"task": "a", "passed": true, "cost": 1}\n\n{"task": "a", "passed": true, "cost": "x"}\n',
                            encoding="utf-8")
            code, _, err = run("cost", str(path), "--k", "1")
        self.assertEqual(code, 2)
        self.assertIn("row 3", err)


class CostTrace(unittest.TestCase):
    def events(self) -> list[dict]:
        """samples/cost.csv as a trace: the cost of each run split over its tool calls and its outcome."""
        out = [{"type": "meta", "format": "trustlayer-trace", "version": 1}]
        for r in rows("cost.csv"):
            t, n, c = r["task"], int(r["run"]), float(r["cost"])
            out.append({"type": "action", "task": t, "run": n, "name": "lookup", "cost": c})
            out.append({"type": "outcome", "task": t, "run": n, "group": r["group"], "passed": r["passed"] == "1",
                        "cost": 0})
        return out

    def test_same_as_csv(self):
        with tempfile.TemporaryDirectory() as d:
            path = write_trace(d, "cost.jsonl", self.events())
            self.assertEqual(run("cost", path, "--bar", "5"), run("cost", str(S / "cost.csv"), "--bar", "5"))

    def test_costs_on_many_lines_add_up(self):
        events = [{"type": "action", "task": "a", "name": "x", "cost": 1.5},
                  {"type": "eval", "task": "a", "agent": "x", "passed": True, "cost": 0.25},
                  {"type": "outcome", "task": "a", "passed": True}]
        from trustlayer_evals.trace import COST, rows_for
        with tempfile.TemporaryDirectory() as d:
            got = rows_for(write_trace(d, "t.jsonl", events), COST)
        self.assertEqual(got, [{"task": "a", "passed": "1", "cost": "1.75"}])

    def test_a_trace_without_cost(self):
        events = [{"type": "outcome", "task": "a", "passed": True}]
        with tempfile.TemporaryDirectory() as d:
            path = write_trace(d, "t.jsonl", events)
            code, _, err = run("cost", path, "--k", "1")
            self.assertEqual(code, 2)
            self.assertIn("no cost", err)
            self.assertEqual(run("passk", path, "--k", "1")[0], 0)        # every other check reads it as before
            self.assertEqual(run("trace", "validate", path)[0], 0)

    def test_a_bad_cost_is_named_by_line(self):
        for bad in ("4", True, -1, None):
            events = [{"type": "action", "task": "a", "name": "x", "cost": bad},
                      {"type": "outcome", "task": "a", "passed": True}]
            with tempfile.TemporaryDirectory() as d:
                path = write_trace(d, "t.jsonl", events)
                code, _, err = run("cost", path, "--k", "1")
                self.assertEqual(code, 2, bad)
                self.assertIn("line 1: cost must be a number", err)
                self.assertEqual(run("trace", "validate", path)[0], 0)       # cost is optional in version 1


class Edition(unittest.TestCase):
    def test_published_shape(self):
        self.assertEqual(set(PUBLISHED), {"lean", "careful"})
        self.assertLess(PUBLISHED["lean"]["per_solved"], PUBLISHED["careful"]["per_solved"])
        self.assertEqual(list(PUBLISHED["lean"]["groups"]), ["1 tool", "3 tools", "5 tools"])


if __name__ == "__main__":
    unittest.main()
