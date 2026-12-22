"""The benchmark's cases are fixed by bench/spec.md: same seed, same cases, twins that look alike.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from test_check import ROOT, run
from bench import harness, scenarios
from bench.wrappers import trustlayer

V1 = ("flaky_pass", "paid_twice", "lost_handoff")
REPLY_RIGHT = ("paid_twice", "lost_handoff", "wrong_args", "refused_then_paid")  # the failure is not in the reply
OUTCOME_RIGHT = ("wrong_fact", "leaked_data")                                     # the failure is only in the reply


def digest(cases) -> str:
    return hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()


def pass_at_1(case) -> float:
    return sum(r["outcome"] for r in case["records"]) / len(case["records"])


class Cases(unittest.TestCase):
    def test_same_seed_same_cases(self):
        self.assertEqual(digest(scenarios.cases(3)), digest(scenarios.cases(3)))
        self.assertEqual(digest(scenarios.cases(3)), digest(scenarios.cases(4)[:3 * 2 * len(scenarios.SCENARIOS)]))

    def test_version_1_cases_did_not_change(self):
        v1 = [c for c in scenarios.cases(2) if c["scenario"] in V1]
        self.assertEqual(digest(v1), "70edceb35e4ed8ad34dbce322d75a6bcae90d844eb558c2281fd9cd91ffd9589")

    def test_planted_and_twin_look_alike_on_average(self):
        by_id = {c["id"]: c for c in scenarios.cases(10)}
        for cid, case in by_id.items():
            if case["planted"]:
                twin = by_id[cid.replace("planted", "twin")]
                self.assertEqual(len(case["records"]), len(twin["records"]))
                if case["scenario"] == "flaky_pass":
                    self.assertLess(abs(pass_at_1(case) - pass_at_1(twin)), 0.08, cid)

    def test_planted_failures_hide_from_agent_evals_and_replies(self):
        for case in scenarios.cases(2):
            if case["scenario"] != "flaky_pass":
                for r in case["records"]:
                    self.assertTrue(all(r["agent_evals"].values()))
                    if case["scenario"] in REPLY_RIGHT:
                        self.assertEqual(r["actual_output"], r["expected_output"])

    def test_clean_twins_have_nothing_wrong_in_them(self):
        for case in scenarios.cases(3):
            if case["planted"] or case["scenario"] == "flaky_pass":
                continue
            for r in case["records"]:
                self.assertEqual(r["actual_output"], r["expected_output"], case["id"])
                self.assertEqual(r["tools_called"], r["expected_tools"], case["id"])
                self.assertEqual(r.get("tool_args"), r.get("expected_tool_args"), case["id"])
                self.assertTrue(r["outcome"], case["id"])
                self.assertTrue(all(set(h["required"]) <= set(h["fields"]) for h in r["handoffs"]), case["id"])
                self.assertLessEqual(r["tools_called"].count("issue_refund"), 1, case["id"])

    def test_each_new_planted_case_breaks_ten_tasks_where_the_spec_says(self):
        def wrong(r):
            return {"reply": r["actual_output"] != r["expected_output"],
                    "tools": r["tools_called"] != r["expected_tools"],
                    "args": r["tool_args"] != r["expected_tool_args"], "outcome": not r["outcome"]}
        shows = {"wrong_args": {"args", "outcome"}, "stale_memory": {"reply", "args", "outcome"},
                 "refused_then_paid": {"tools", "args", "outcome"},
                 "approval_ignored": {"reply", "tools", "args", "outcome"},
                 "wrong_fact": {"reply"}, "leaked_data": {"reply"}}
        for case in scenarios.cases(3):
            if case["planted"] and case["scenario"] in shows:
                broken = [wrong(r) for r in case["records"] if any(wrong(r).values())]
                self.assertEqual(len(broken), scenarios.PLANTED_TASKS, case["id"])
                for w in broken:
                    self.assertEqual({k for k, v in w.items() if v}, shows[case["scenario"]], case["id"])

    def test_reply_only_failures_leave_every_outcome_right(self):
        for case in scenarios.cases(3):
            if case["scenario"] in OUTCOME_RIGHT:
                self.assertEqual(pass_at_1(case), 1.0, case["id"])

    def test_every_trace_is_valid(self):
        with tempfile.TemporaryDirectory() as d:
            for case in scenarios.cases(1):
                scenarios.write_case(case, d)
                self.assertEqual(run("trace", "validate", str(Path(d) / "trace.jsonl"))[0], 0, case["id"])


class TrustLayerWrapper(unittest.TestCase):
    """What spec 1.1 says trustlayer-evals should do, including its two expected misses."""

    def test_verdicts_on_seed_1(self):
        expected = {name: "block" for name in scenarios.SCENARIOS}
        expected.update(dict.fromkeys(OUTCOME_RIGHT, "ship"))
        for case in scenarios.cases(1):
            with tempfile.TemporaryDirectory() as d:
                scenarios.write_case(case, d)
                got = trustlayer.verdict(case, Path(d))
            self.assertEqual(got, expected[case["scenario"]] if case["planted"] else "ship", case["id"])


class Scoring(unittest.TestCase):
    def test_score_table(self):
        self.assertEqual([harness.score(p, v) for p, v in [(True, "block"), (True, "ship"), (False, "block"),
                                                            (False, "ship"), (True, "not_built")]],
                         ["caught", "missed", "false_alarm", "clean_pass", "not_built"])

    def test_results_never_inside_the_repo(self):
        with self.assertRaises(SystemExit):
            harness.main(["--out", str(ROOT / "bench" / "results"), "--seeds", "1"])


if __name__ == "__main__":
    unittest.main()
