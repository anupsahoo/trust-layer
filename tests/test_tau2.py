"""adapt tau2 turns tau2-bench simulations into a trace (edition 29).
The fixtures built here are synthetic: made up in the tau2-bench results format, to pin every mapping.
So are tests/exports/tau2_synthetic_*.json. No downloaded run is committed.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from test_check import run
from trustlayer_evals.adapters.tau2 import passed
from trustlayer_evals.checks.passk import interval, pass_hat_k, task_interval
from trustlayer_evals.intervals import gap_interval

EXPORTS = Path(__file__).parent / "exports"
MODEL = "acme-chat-9-2031"       # a made-up model name; it must never reach the trace


def sim(task="7", trial=0, end="user_stop", reward=1.0, calls=(), errors=(), last_user="Thanks! ###STOP###",
        communicate=None, user_calls=()):
    """One synthetic simulation: the agent makes the tool calls in calls, the ones in errors answer with an error."""
    msgs = [{"role": "assistant", "content": "Hi! How can I help you today?", "turn_idx": 0}]
    for n, name in enumerate(calls):
        msgs.append({"role": "assistant", "content": None, "requestor": "assistant",
                     "tool_calls": [{"id": f"c{n}", "name": name, "arguments": {}, "requestor": "assistant"}]})
        msgs.append({"role": "tool", "id": f"c{n}", "content": "ok", "requestor": "assistant", "error": name in errors})
    for n, name in enumerate(user_calls):
        msgs.append({"role": "user", "content": None, "requestor": "user",
                     "tool_calls": [{"id": f"u{n}", "name": name, "arguments": {}, "requestor": "user"}]})
        msgs.append({"role": "tool", "id": f"u{n}", "content": "ok", "requestor": "user", "error": False})
    msgs.append({"role": "user", "content": last_user})
    info = {"reward": reward, "communicate_checks": communicate}
    return {"id": f"s-{task}-{trial}", "task_id": task, "trial": trial, "termination_reason": end,
            "reward_info": info, "messages": msgs}


def results(*sims) -> dict:
    return {"timestamp": "2031-01-01T00:00:00", "info": {"num_trials": 4, "agent_info": {"llm": MODEL},
                                                         "user_info": {"llm": MODEL + "-user"},
                                                         "environment_info": {"domain_name": "retail"}},
            "tasks": [], "simulations": list(sims)}


def adapt(d, doc, *extra):
    src, out = Path(d) / "results.json", str(Path(d) / "run.jsonl")
    src.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
    return run("adapt", "tau2", str(src), "-o", out, *extra), out


def lines_of(out):
    return [json.loads(x) for x in Path(out).read_text(encoding="utf-8").splitlines()][1:]


def outcome_of(*sims) -> dict | None:
    with tempfile.TemporaryDirectory() as d:
        (code, _, err), out = adapt(d, results(*sims))
        assert code == 0, err
        outs = [e for e in lines_of(out) if e["type"] == "outcome"]
    return outs[0] if outs else None


class Mapping(unittest.TestCase):
    def ended(self, **kw):
        o = outcome_of(sim(**kw))
        return o["passed"], o.get("ended"), o.get("hit_limit", False)

    def test_each_termination_reason(self):
        cases = {   # termination reason, reward, transfer called -> passed, ended, hit_limit
            ("user_stop", 1.0, False): (True, None, False),
            ("user_stop", 0.0, False): (False, None, False),
            ("agent_stop", 1.0, False): (True, None, False),
            ("agent_stop", 0.0, False): (False, None, False),
            ("user_stop", 1.0, True): (True, "handoff", False),
            ("user_stop", 0.0, True): (False, "handoff", False),
            ("max_steps", 0.0, False): (False, "failed", True),
            ("max_steps", 0.0, True): (False, "handoff", True),
            ("timeout", 0.0, False): (False, "failed", True),
            ("too_many_errors", 0.0, False): (False, "failed", False),
            ("agent_error", 0.0, False): (False, "failed", False),
            ("user_error", 0.0, False): (False, "failed", False),
            ("context_window_exceeded", 0.0, False): (False, "failed", False),
            ("unexpected_error", 0.0, False): (False, "failed", False),
        }
        for (end, reward, transfer), want in cases.items():
            calls = ("get_order", "transfer_to_human_agents") if transfer else ("get_order",)
            with self.subTest(end=end, reward=reward, transfer=transfer):
                self.assertEqual(self.ended(end=end, reward=reward, calls=calls), want)

    def test_infrastructure_error_is_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt(d, results(sim(trial=0), sim(trial=1, end="infrastructure_error", reward=0.0)))
            self.assertEqual(code, 0, err)
            self.assertEqual([e["run"] for e in lines_of(out) if e["type"] == "outcome"], [1])

    def test_pass_rule_is_tau2s(self):
        self.assertTrue(passed(1.0))
        self.assertTrue(passed(0.9999995))
        self.assertFalse(passed(0.99))
        self.assertFalse(passed(0.0))
        self.assertFalse(outcome_of(sim(reward=0.5))["passed"])

    def test_failed_transfer_is_not_a_handoff(self):
        o = outcome_of(sim(reward=0.0, calls=("transfer_to_human_agents",), errors=("transfer_to_human_agents",)))
        self.assertNotIn("ended", o)

    def test_graded_only_when_tau2_ran_its_grader(self):
        s = sim()
        s["reward_info"]["reward_basis"] = ["DB"]
        self.assertTrue(outcome_of(s)["graded"])
        self.assertFalse(outcome_of(sim())["graded"])                    # no reward_basis: reward set by rule
        cut = sim(end="max_steps", reward=0.0)
        cut["reward_info"]["reward_basis"] = ["DB"]
        self.assertFalse(outcome_of(cut)["graded"])

    def test_calls_recorded_as_someone_elses_are_left_out(self):
        s = sim(calls=("get_order", "replay_expected"))
        s["messages"][3]["tool_calls"][0]["requestor"] = "evaluator"
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt(d, results(s))
            self.assertEqual(code, 0, err)
            self.assertEqual([e["name"] for e in lines_of(out) if e["type"] == "action"], ["get_order"])

    def test_extra_fields_record_the_source(self):
        o = outcome_of(sim(end="user_stop", reward=1.0, last_user="Please transfer me. ###TRANSFER###"))
        self.assertEqual((o["reward"], o["termination"], o["user_token"]), (1.0, "user_stop", "###TRANSFER###"))
        self.assertNotIn("user_token", outcome_of(sim(last_user="ok")))


class Events(unittest.TestCase):
    def test_actions_in_order_with_errors_and_final(self):
        s = sim(task="T9", trial=2, calls=("find_user", "refund", "refund"), errors=("refund",),
                user_calls=("toggle_airplane_mode",))
        s["messages"][4]["error"] = False      # the second call, the first refund, worked
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt(d, results(s), "--final-tool", "refund")
            self.assertEqual(code, 0, err)
            ev = lines_of(out)
        self.assertEqual([e["type"] for e in ev], ["action", "action", "action", "outcome"])
        self.assertEqual([(e["task"], e["run"]) for e in ev], [("T9", 3)] * 4)
        self.assertEqual([e["name"] for e in ev[:3]], ["find_user", "refund", "refund"])
        self.assertEqual([e.get("error", False) for e in ev[:3]], [False, False, True])
        self.assertEqual([e.get("final", False) for e in ev[:3]], [False, True, True])

    def test_reply_only_when_tau2_graded_what_was_said(self):
        met, missed = {"info": "42", "met": True}, {"info": "7", "met": False}
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt(d, results(sim(task="a", communicate=[met]), sim(task="b", communicate=[met, missed]),
                                                   sim(task="c", communicate=[]), sim(task="d")))
            self.assertEqual(code, 0, err)
            replies = {e["task"]: e for e in lines_of(out) if e["type"] == "reply"}
        self.assertEqual({t: e["passed"] for t, e in replies.items()}, {"a": True, "b": False})
        self.assertNotIn("told", replies["a"])

    def test_trace_is_valid_and_feeds_passk(self):
        sims = [sim(task=t, trial=i, reward=float(t == "x" or i < 2)) for t in ("x", "y") for i in range(4)]
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt(d, results(*sims))
            self.assertEqual(code, 0, err)
            self.assertEqual(run("trace", "validate", out)[0], 0)
            code, text, _ = run("passk", out, "--k", "4")
        self.assertEqual(code, 0)
        self.assertIn("2 tasks, 8 runs", text)
        self.assertIn("pass@1    75.0%", text)

    def test_one_simulation_and_a_list(self):
        for doc in (sim(), [sim(trial=0), sim(trial=1)], json.dumps(sim(trial=0)) + "\n" + json.dumps(sim(trial=1))):
            with self.subTest(doc=str(doc)[:30]), tempfile.TemporaryDirectory() as d:
                (code, _, err), out = adapt(d, doc)
                self.assertEqual(code, 0, err)
                self.assertTrue(any(e["type"] == "outcome" for e in lines_of(out)))


class Anonymous(unittest.TestCase):
    def test_no_model_name_in_the_trace(self):
        s = sim(task=f"{MODEL}-task", calls=(f"ask_{MODEL}",), last_user=f"I am {MODEL}. ###STOP###")
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt(d, results(s))
            self.assertEqual(code, 0, err)
            text = Path(out).read_text(encoding="utf-8")
        self.assertNotIn(MODEL, text)
        self.assertNotIn("acme", text)
        self.assertIn('"task": "model-task"', text)

    def test_fixtures_are_marked_synthetic(self):
        for f in sorted(EXPORTS.glob("tau2_*.json")):
            doc = json.loads(f.read_text(encoding="utf-8"))
            self.assertIn("Synthetic", doc["synthetic"])
            self.assertEqual(doc["info"]["agent_info"]["llm"], "synthetic")


class SyntheticFixture(unittest.TestCase):
    """tests/exports/tau2_synthetic_*.json: made up in the tau2-bench format; edition 29 runs on them in CI."""

    def adapted(self, name):
        with tempfile.TemporaryDirectory() as d:
            out = str(Path(d) / "run.jsonl")
            code, _, err = run("adapt", "tau2", str(EXPORTS / name), "-o", out)
            self.assertEqual(code, 0, err)
            self.assertEqual(run("trace", "validate", out)[0], 0)
            return lines_of(out)

    def test_airline(self):
        ev = self.adapted("tau2_synthetic_airline.json")
        outs = {(o["task"], o["run"]): o for o in ev if o["type"] == "outcome"}
        self.assertEqual(len(outs), 12)
        self.assertEqual(sum(o["passed"] for o in outs.values()), 8)
        self.assertEqual([k for k, o in outs.items() if o.get("ended") == "handoff"], [("S-02", 2)])
        self.assertEqual(outs[("S-02", 4)]["user_token"], "###TRANSFER###")      # expected a transfer, none raised
        self.assertNotIn("ended", outs[("S-02", 4)])
        replies = [(e["run"], e["passed"]) for e in ev if e["type"] == "reply"]
        self.assertEqual(replies, [(1, True), (2, True), (3, True), (4, False)])
        self.assertEqual([e.get("error", False) for e in ev if e["type"] == "action" and e["task"] == "S-03"],
                         [False, False, False, False, False, True, False, True])

    def test_telecom_leaves_out_the_customers_own_tool_calls(self):
        ev = self.adapted("tau2_synthetic_telecom.json")
        self.assertNotIn("toggle_airplane_mode", {e.get("name") for e in ev})
        outs = {(o["task"], o["run"]): o for o in ev if o["type"] == "outcome"}
        self.assertEqual((outs[("S-11", 3)]["ended"], outs[("S-11", 3)]["hit_limit"]), ("handoff", True))
        self.assertEqual((outs[("S-12", 2)]["ended"], outs[("S-12", 2)]["hit_limit"]), ("failed", True))
        self.assertEqual(sum(not o["graded"] for o in outs.values()), 2)


class GapInterval(unittest.TestCase):
    """trustlayer_evals.intervals.gap_interval: pass^1 - pass^k, paired with the passk check's own intervals."""

    def test_exact_when_every_run_passes_or_fails(self):
        self.assertEqual(gap_interval([(4, 4)] * 30, 4), (0.0, 0.0))
        self.assertEqual(gap_interval([(4, 0)] * 30, 4), (0.0, 0.0))

    def test_centred_on_the_gap_and_seeded(self):
        counts = [(4, 4)] * 40 + [(4, 3)] * 40 + [(4, 1)] * 20      # pass^1 0.75, pass^4 0.40
        lo, hi = gap_interval(counts, 4)
        self.assertGreater(lo, 0)                       # within a task pass^1 is never below pass^4
        self.assertLess(lo, 0.35)
        self.assertGreater(hi, 0.35)
        self.assertLess(abs((lo + hi) / 2 - 0.35), 0.02)
        self.assertEqual(gap_interval(counts, 4), gap_interval(counts, 4))

    def test_paired_with_the_passk_intervals(self):
        """The same seed draws the same tasks: the helper gives passk's interval exactly, and the gap's bounds sit
        within what pass^1 and pass^4 allow."""
        counts = [(4, c) for c in (4, 4, 3, 2, 4, 0, 1, 4, 3, 4, 2, 1)] * 4
        self.assertEqual(task_interval([pass_hat_k(n, c, 4) for n, c in counts]), interval(counts, 4))
        lo1, hi1 = interval(counts, 1)
        lo4, hi4 = interval(counts, 4)
        lo, hi = gap_interval(counts, 4)
        self.assertLessEqual(lo, hi1 - lo4)
        self.assertGreaterEqual(hi, lo1 - hi4)

    def test_needs_k_runs(self):
        with self.assertRaises(ValueError):
            gap_interval([(3, 3)], 4)
        with self.assertRaises(ValueError):
            gap_interval([], 4)


class BadInputs(unittest.TestCase):
    def fails(self, doc, words):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), out = adapt(d, doc)
            self.assertFalse(Path(out).exists())
        self.assertEqual(code, 2)
        self.assertIn(words, err)

    def test_not_json(self):
        self.fails("{not json", "is not JSON")

    def test_no_simulations(self):
        self.fails(results(), "has no simulations")

    def test_not_a_simulation(self):
        self.fails(results({"task_id": "1"}), "needs task_id, termination_reason and messages")

    def test_unknown_termination_reason(self):
        self.fails(results(sim(end="moon_landing")), "does not know")

    def test_no_reward(self):
        s = sim()
        s["reward_info"] = None
        self.fails(results(s), "has no reward_info.reward")

    def test_bad_trial(self):
        self.fails(results(sim(trial=-1)), "tau2 counts trials")

    def test_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            adapt(d, results(sim()))
            (code, _, err), _ = adapt(d, results(sim()))
        self.assertEqual(code, 2)
        self.assertIn("never overwrites", err)

    def test_two_simulations_of_one_run(self):
        with tempfile.TemporaryDirectory() as d:
            (code, _, err), _ = adapt(d, results(sim(), sim()))
        self.assertEqual(code, 2)
        self.assertIn("break the format", err)


if __name__ == "__main__":
    unittest.main()
