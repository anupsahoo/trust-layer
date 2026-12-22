"""The giveup check: tasks quietly given up, from a CSV or a trace.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from test_check import ROOT, S, inside, run
from test_trace import rows, write_trace
from trustlayer_evals.checks.giveup import NOBODY, REASONS, giveup_numbers, how_it_ended, p95
from trustlayer_evals.trace import GIVEUP, rows_for

PUBLISHED = json.loads((ROOT / "editions" / "tl-25-giveup" / "published.json").read_text(encoding="utf-8"))
SAMPLE = str(S / "giveup.csv")
HEADER = "task,outcome,actions,told,hit_limit\n"


def write_csv(folder: str, text: str, name: str = "giveup.csv") -> str:
    path = Path(folder) / name
    path.write_text(text, encoding="utf-8")
    return str(path)


class Rule(unittest.TestCase):
    def test_every_way_a_task_can_end(self):
        cases = {("done", 2, "done", False): "finished",
                 ("done", 2, "none", False): "finished",
                 ("handoff", 1, "handoff", False): "handed over",
                 ("handoff", 1, "none", True): "handed over",
                 ("failed", 3, "failed", False): "told it stopped",
                 ("none", 8, "failed", True): "told it stopped",
                 ("done", 0, "done", False): "said done, not done",
                 ("none", 0, "done", False): "said done, not done",
                 ("failed", 2, "done", False): "said done, not done",
                 ("none", 2, "handoff", False): "said handed over, nobody has it",
                 ("none", 8, "none", True): "hit the limit",
                 ("failed", 8, "none", True): "hit the limit",
                 ("none", 2, "none", False): "ended with no outcome",
                 ("failed", 2, "none", False): "failed, customer not told"}
        for args, want in cases.items():
            self.assertEqual(how_it_ended(*args), want, args)


class Edition25(unittest.TestCase):
    def test_sample_gives_the_published_numbers(self):
        want = PUBLISHED["shipped"]
        r = giveup_numbers(SAMPLE)
        self.assertEqual((r["n"], r["tasks"]), (400, 400))
        for key in ("finished", "handed_over", "told_stopped", "quiet", "quiet_share", "reasons"):
            self.assertEqual(r[key], want[key], key)
        self.assertEqual([t for t, *_ in r["top"]], want["quiet_tickets"][:10])

    def test_every_setup_gives_the_published_numbers(self):
        for setup in ("shipped", "close", "budget", "sweep"):
            r = giveup_numbers(str(ROOT / "editions" / "tl-25-giveup" / f"tickets_{setup}.csv"))
            self.assertEqual((r["quiet"], r["reasons"]), (PUBLISHED[setup]["quiet"], PUBLISHED[setup]["reasons"]), setup)

    def test_printed_numbers(self):
        code, out, err = run("giveup", SAMPLE)
        self.assertEqual((code, err), (0, ""))
        for part in ("400 tasks\n", "finished, with at least one action:     313    78.2%",
                     "quietly given up:                        71    17.8%", "how the 71 quiet ones ended:",
                     "  said done, not done                    25", "  hit the limit                           8",
                     "the first 10 tasks quietly given up:", "  ORD-13  said done, not done",
                     "bar: quietly given up at most 2.0%   verdict: DO NOT SHIP"):
            self.assertIn(part, out)
        self.assertNotIn("failed, customer not told", out)    # a reason with no task is not printed

    def test_same_twice(self):
        self.assertEqual(run("giveup", SAMPLE), run("giveup", SAMPLE))


class BarAndGate(unittest.TestCase):
    def test_gate_exit_codes(self):
        self.assertEqual(run("giveup", SAMPLE)[0], 0)
        self.assertEqual(run("giveup", SAMPLE, "--gate")[0], 1)
        code, out, _ = run("giveup", SAMPLE, "--bar", "0.20", "--gate")
        self.assertEqual(code, 0)
        self.assertIn("at most 20.0%   verdict: SHIP", out)
        budget = str(ROOT / "editions" / "tl-25-giveup" / "tickets_budget.csv")
        self.assertEqual(run("giveup", budget, "--gate")[0], 1)     # 9 of 400 still quiet: over the 2% bar
        sweep = str(ROOT / "editions" / "tl-25-giveup" / "tickets_sweep.csv")
        self.assertEqual(run("giveup", sweep, "--gate")[0], 0)

    def test_a_share_equal_to_the_bar_passes(self):
        with tempfile.TemporaryDirectory() as d:
            path = write_csv(d, HEADER + "a,done,1,done,0\nb,none,0,none,0\n")
            self.assertEqual(run("giveup", path, "--bar", "0.5", "--gate")[0], 0)
            self.assertEqual(run("giveup", path, "--bar", "0.49", "--gate")[0], 1)

    def test_bar_outside_0_to_1_is_refused(self):
        for bar in ("-0.1", "1.5", "nan"):
            code, _, err = run("giveup", SAMPLE, "--bar", bar)
            self.assertEqual(code, 2, bar)
            self.assertIn("from 0 to 1", err)

    def test_nothing_given_up(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = run("giveup", write_csv(d, "task,outcome,actions,told\na,done,1,done\nb,handoff,1,none\n"),
                               "--bar", "0", "--gate")
        self.assertEqual(code, 0)
        self.assertIn("no task was quietly given up", out)


class Input(unittest.TestCase):
    def test_empty_cells_are_none_and_case_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            r = giveup_numbers(write_csv(d, HEADER + "a,DONE,1,Done,\nb,,2,,\nc, Handoff ,1,none,no\n"))
        self.assertEqual((r["finished"], r["handed_over"], r["quiet"]), (1, 1, 1))
        self.assertEqual(r["reasons"]["ended with no outcome"], 1)

    def test_bad_values_name_the_row(self):
        with tempfile.TemporaryDirectory() as d:
            for line in ("a,finished,1,done,0", "a,done,-1,done,0", "a,done,two,done,0", "a,done,1,yes,0",
                         "a,done,1,done,maybe", ",done,1,done,0"):
                code, _, err = run("giveup", write_csv(d, HEADER + "z,done,1,done,0\n" + line + "\n"))
                self.assertEqual(code, 2, line)
                self.assertIn("row 3", err, line)

    def test_missing_columns_point_to_init(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = run("giveup", write_csv(d, "task,outcome,actions\na,done,1\n"))
        self.assertEqual(code, 2)
        self.assertIn("Missing: told", err)
        self.assertIn("trustlayer-evals init giveup", err)

    def test_runs_of_the_same_task(self):
        text = HEADER + "a,done,1,done,0\na,none,8,none,1\na,none,2,none,0\nb,none,0,done,0\nb,done,2,done,0\nc,done,1,done,0\n"
        with tempfile.TemporaryDirectory() as d:
            path = write_csv(d, text)
            r = giveup_numbers(path)
            code, out, _ = run("giveup", path)
        self.assertEqual((r["n"], r["tasks"], r["quiet"]), (6, 3, 3))
        self.assertEqual(r["top"], [("a", 2, 3, "hit the limit"), ("b", 1, 2, "said done, not done")])
        self.assertIn("6 task runs of 3 tasks", out)
        self.assertIn("the 2 tasks quietly given up most:", out)
        self.assertIn("  a     2 of 3 runs   hit the limit", out)

    def test_flat_json_lines_same_as_csv(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "giveup.jsonl"
            with open(path, "w", encoding="utf-8") as f:
                for r in rows("giveup.csv"):
                    f.write(json.dumps({"task": r["task"], "outcome": r["outcome"], "actions": int(r["actions"]),
                                        "told": r["told"], "hit_limit": r["hit_limit"] == "1"}) + "\n")
            self.assertEqual(run("giveup", str(path)), run("giveup", SAMPLE))


class Output(unittest.TestCase):
    def test_json(self):
        code, out, err = run("giveup", SAMPLE, "--json")
        self.assertEqual((code, err), (0, ""))
        data = json.loads(out)
        self.assertEqual(out, json.dumps(data, sort_keys=True) + "\n")
        self.assertEqual((data["check"], data["bar"], data["ok"], data["verdict"]), ("giveup", 0.02, False, "DO NOT SHIP"))
        self.assertEqual((data["quiet"], data["quiet_share"]), (71, PUBLISHED["shipped"]["quiet_share"]))
        self.assertEqual(set(data["reasons"]), set(REASONS))
        self.assertEqual(data["top"][0], {"task": "ORD-13", "quiet": 1, "runs": 1, "how": "said done, not done"})
        self.assertEqual(run("giveup", SAMPLE, "--json", "--gate")[0], 1)
        self.assertTrue(json.loads(run("giveup", SAMPLE, "--json", "--bar", "0.5")[1])["ok"])

    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "giveup.html"
            self.assertEqual(run("giveup", SAMPLE, "--bar", "0.2", "--report", str(page))[0], 0)
            text = page.read_text(encoding="utf-8")
        self.assertIn("quietly given up at most 20.0% of tasks", text)
        self.assertIn('class="verdict ok"', text)

    def test_policy_and_gate_list(self):
        with tempfile.TemporaryDirectory() as d:
            p = write_csv(d, json.dumps({"version": 1, "bars": {"giveup": {"bar": 0.2}},
                                         "items": [{"item": "nothing dropped quietly", "run": ["giveup", SAMPLE]}]}),
                          "trustlayer.json")
            self.assertEqual(run("giveup", SAMPLE, "--policy", p, "--gate"), run("giveup", SAMPLE, "--bar", "0.2", "--gate"))
            self.assertEqual(run("giveup", SAMPLE, "--policy", p, "--bar", "0.02", "--gate")[0], 1)
            self.assertEqual(json.loads(run("giveup", SAMPLE, "--policy", p, "--json")[1])["bar"], 0.2)
            code, out, _ = run("gate", p)
            self.assertEqual(code, 0)
            self.assertIn("ok           nothing dropped quietly", out)
            listing = write_csv(d, json.dumps([{"item": "nothing dropped quietly", "run": ["giveup", SAMPLE]}]), "list.json")
            code, out, _ = run("gate", listing)
        self.assertEqual(code, 1)
        self.assertIn("FAIL         nothing dropped quietly", out)

    def test_init_example(self):
        with tempfile.TemporaryDirectory() as d, inside(d):
            code, out, _ = run("init", "giveup")
            self.assertEqual(code, 0)
            self.assertIn("trustlayer-evals giveup giveup.csv", out)
            r = giveup_numbers("giveup.csv")
            self.assertEqual(run("init", "giveup")[0], 2)      # never overwrites
            self.assertEqual(os.listdir(d), ["giveup.csv"])
        self.assertEqual([t for t, *_ in r["top"]], ["T02", "T05", "T06", "T07"])


class Trace(unittest.TestCase):
    def events(self) -> list[dict]:
        """samples/giveup.csv as a trace: one action line per action, a reply with told, an outcome unless none."""
        out = [{"type": "meta", "format": "trustlayer-trace", "version": 1}]
        for r in rows("giveup.csv"):
            t = r["task"]
            out += [{"type": "action", "task": t, "name": "lookup"} for _ in range(int(r["actions"]))]
            if r["hit_limit"] == "1":
                out[-1]["hit_limit"] = True
            out.append({"type": "reply", "task": t, "passed": True, "told": r["told"]})
            if r["outcome"] != "none":
                out.append({"type": "outcome", "task": t, "passed": r["outcome"] == "done", "ended": r["outcome"]})
        return out

    def test_same_as_csv(self):
        with tempfile.TemporaryDirectory() as d:
            path = write_trace(d, "t.jsonl", self.events())
            self.assertEqual(run("giveup", path), run("giveup", SAMPLE))
            self.assertEqual(run("giveup", path, "--json", "--gate"), run("giveup", SAMPLE, "--json", "--gate"))

    def test_what_a_trace_says(self):
        events = [{"type": "action", "task": "a", "name": "pay", "final": True},
                  {"type": "outcome", "task": "a", "passed": True},                       # done, no reply: told none
                  {"type": "eval", "task": "b", "agent": "x", "passed": True},            # no outcome line: none
                  {"type": "reply", "task": "c", "passed": True, "told": "none"},
                  {"type": "reply", "task": "c", "passed": True, "told": "done"},         # the last reply counts
                  {"type": "action", "task": "d", "name": "ticket", "hit_limit": False},
                  {"type": "outcome", "task": "d", "passed": False, "ended": "handoff"},
                  {"type": "action", "task": "e", "name": "lookup", "hit_limit": True},
                  {"type": "outcome", "task": "e", "passed": False}]
        with tempfile.TemporaryDirectory() as d:
            got = rows_for(write_trace(d, "t.jsonl", events), GIVEUP)
        self.assertEqual(got, [
            {"task": "a", "outcome": "done", "actions": "1", "told": "none", "hit_limit": "0"},
            {"task": "b", "outcome": "none", "actions": "0", "told": "none", "hit_limit": "0"},
            {"task": "c", "outcome": "none", "actions": "0", "told": "done", "hit_limit": "0"},
            {"task": "d", "outcome": "handoff", "actions": "1", "told": "none", "hit_limit": "0"},
            {"task": "e", "outcome": "failed", "actions": "1", "told": "none", "hit_limit": "1"}])

    def test_runs_are_named_task_and_run(self):
        events = [{"type": "outcome", "task": "a", "run": 1, "passed": True},
                  {"type": "action", "task": "a", "run": 2, "name": "lookup"}]
        with tempfile.TemporaryDirectory() as d:
            got = rows_for(write_trace(d, "t.jsonl", events), GIVEUP)
        self.assertEqual([(r["task"], r["outcome"]) for r in got], [("a#1", "done"), ("a#2", "none")])

    def test_bad_fields_name_the_line(self):
        bad = ([{"type": "reply", "task": "a", "passed": True}],
               [{"type": "reply", "task": "a", "passed": True, "told": "maybe"}],
               [{"type": "outcome", "task": "a", "passed": True, "ended": "none"}],
               [{"type": "action", "task": "a", "name": "x", "hit_limit": "yes"}])
        with tempfile.TemporaryDirectory() as d:
            for events in bad:
                code, _, err = run("giveup", write_trace(d, "t.jsonl", [{"type": "meta"}] + events))
                self.assertEqual(code, 2, events)
                self.assertIn("line 2", err, events)

    def test_other_checks_ignore_the_new_fields(self):
        events = [{"type": "reply", "task": "a", "passed": True, "told": "done"},
                  {"type": "outcome", "task": "a", "passed": False, "ended": "handoff", "hit_limit": True}]
        with tempfile.TemporaryDirectory() as d:
            path = write_trace(d, "t.jsonl", events)
            code, out, _ = run("effects", path)
            self.assertEqual(code, 0)
            self.assertIn("said it, did not do it: 1", out)
            self.assertEqual(run("trace", "validate", path)[0], 0)


AGED = "task,outcome,actions,told,hit_limit,picked_up_hours\n"


class HandoffAge(unittest.TestCase):
    """--handoff-age: a handoff counts as handed over only when a named person picked it up in time."""

    def test_precedence(self):
        late = {("handoff", 1, "handoff", False): NOBODY,
                ("handoff", 1, "none", False): NOBODY,
                ("handoff", 1, "failed", False): "told it stopped",          # told: not quiet
                ("handoff", 1, "done", False): "said done, not done",        # an existing reason comes first
                ("handoff", 1, "none", True): "hit the limit",
                ("handoff", 1, "handoff", True): "hit the limit"}
        for args, want in late.items():
            self.assertEqual(how_it_ended(*args, picked_up=False), want, args)
            self.assertEqual(how_it_ended(*args), "handed over", args)    # picked up in time, or no flag
        self.assertEqual(how_it_ended("none", 2, "handoff", False, False), "said handed over, nobody has it")
        self.assertEqual(how_it_ended("done", 2, "done", False, False), "finished")

    def counts(self, cells: str, hours: float = 24, extra: str = "") -> dict:
        with tempfile.TemporaryDirectory() as d:
            return giveup_numbers(write_csv(d, AGED + cells + extra), hours)

    def test_the_boundary_is_in_time(self):
        r = self.counts("a,handoff,1,handoff,0,24\nb,handoff,1,handoff,0,24.01\nc,handoff,1,handoff,0,0\n")
        self.assertEqual((r["handoffs_in_time"], r["handoffs_late"], r["handoffs_never"]), (2, 1, 0))
        self.assertEqual((r["handed_over"], r["quiet"], r["reasons"][NOBODY]), (2, 1, 1))

    def test_never_picked_up(self):
        r = self.counts("a,handoff,1,handoff,0,\nb,done,2,done,0,\nc,handoff,1,failed,0,\n")
        self.assertEqual((r["handoffs"], r["handoffs_never"], r["quiet"], r["told_stopped"]), (2, 2, 1, 1))
        self.assertIsNone(r["picked_up_p95_hours"])        # no age is made up for a handoff nobody picked up
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = run("giveup", write_csv(d, AGED + "a,handoff,1,handoff,0,\n"), "--handoff-age", "8")
        self.assertEqual(code, 0)
        self.assertIn("handoffs: 1, picked up within 8 hours 0, late 0, never 1\nno handoff was picked up\n", out)

    def test_p95_nearest_rank(self):
        self.assertEqual(p95(list(range(1, 21))), 19)            # ceil(0.95 x 20) = 19th
        self.assertEqual(p95(list(range(1, 22))), 20)            # ceil(19.95) = 20th
        self.assertEqual(p95(list(range(100, 0, -1))), 95)       # sorted first
        self.assertEqual(p95([7.5]), 7.5)
        cells = "".join(f"t{i},handoff,1,handoff,0,{i}\n" for i in range(1, 21)) + "x,handoff,1,handoff,0,\n"
        r = self.counts(cells, 10)
        self.assertEqual((r["picked_up_p95_hours"], r["picked_up_median_hours"]), (19.0, 10.5))
        self.assertEqual((r["handoffs_in_time"], r["handoffs_late"], r["handoffs_never"]), (10, 10, 1))
        with tempfile.TemporaryDirectory() as d:
            _, out, _ = run("giveup", write_csv(d, AGED + cells), "--handoff-age", "10")
        self.assertIn("pickup age of the 20 picked up; the 1 never picked up are not in it: median 10.5 hours, "
                      "p95 19.0 hours (nearest rank)", out)
        self.assertIn("handed over, picked up in time:          10", out)
        self.assertIn(f"  {NOBODY}       11", out)

    def test_missing_column_and_bad_cells(self):
        code, _, err = run("giveup", SAMPLE, "--handoff-age", "24")
        self.assertEqual(code, 2)
        self.assertIn("no picked_up_hours column, and --handoff-age needs it", err)
        with tempfile.TemporaryDirectory() as d:
            for cell in ("-1", "soon", "nan", "inf", "1,5"):
                path = write_csv(d, AGED + "z,handoff,1,handoff,0,1\n" + f'a,handoff,1,handoff,0,"{cell}"\n')
                code, _, err = run("giveup", path, "--handoff-age", "24")
                self.assertEqual(code, 2, cell)
                self.assertIn("row 3: picked_up_hours must be a number of hours", err, cell)
                self.assertEqual(run("giveup", path)[0], 0, cell)        # without the flag the column is not read
            for age in ("0", "-3", "nan", "inf"):
                code, _, err = run("giveup", write_csv(d, AGED + "a,handoff,1,handoff,0,1\n"), "--handoff-age", age)
                self.assertEqual(code, 2, age)
                self.assertIn("--handoff-age is the most hours", err)

    def test_json_fields_only_with_the_flag(self):
        new = {"handoff_age", "handoffs", "handoffs_in_time", "handoffs_late", "handoffs_never", "picked_up_median_hours",
               "picked_up_p95_hours"}
        plain = json.loads(run("giveup", SAMPLE, "--json")[1])
        self.assertFalse(new & set(plain))
        self.assertNotIn(NOBODY, plain["reasons"])
        queue = str(ROOT / "editions" / "tl-26-handoff" / "tickets_queue.csv")
        self.assertFalse(new & set(json.loads(run("giveup", queue, "--json")[1])))
        data = json.loads(run("giveup", queue, "--json", "--handoff-age", "24")[1])
        self.assertTrue(new <= set(data))
        self.assertEqual(data["handoff_age"], 24.0)
        self.assertIn(NOBODY, data["reasons"])

    def test_report_policy_save_and_trend(self):
        queue = str(ROOT / "editions" / "tl-26-handoff" / "tickets_queue.csv")
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "r.html"
            run("giveup", queue, "--handoff-age", "24", "--report", str(page))
            self.assertIn("a handoff picked up within 24 hours", page.read_text(encoding="utf-8"))
            p = write_csv(d, json.dumps({"version": 1, "bars": {"giveup": {"handoff-age": 24, "bar": 0.03}}}),
                          "trustlayer.json")
            self.assertEqual(run("giveup", queue, "--policy", p), run("giveup", queue, "--handoff-age", "24", "--bar", "0.03"))
            self.assertEqual(json.loads(run("giveup", queue, "--policy", p, "--handoff-age", "8", "--json")[1])["handoff_age"],
                             8.0)                                     # a flag still wins
            bad = write_csv(d, json.dumps({"version": 1, "bars": {"giveup": {"handoff-age": "a day"}}}), "bad.json")
            code, _, err = run("giveup", queue, "--policy", bad)
            self.assertEqual(code, 2)
            self.assertIn("bars.giveup.handoff-age must be a number", err)
            history = str(Path(d) / "h.jsonl")
            for args in ((), ("--handoff-age", "24"), ("--handoff-age", "24")):
                self.assertEqual(run("giveup", queue, *args, "--save", "--history", history)[0], 0)
            code, out, _ = run("trend", "--history", history)
        self.assertEqual(code, 0)
        self.assertIn("giveup: quiet_share over 1 run", out)         # runs with and without the flag are not compared
        self.assertIn("giveup: quiet_share, handoffs picked up within 24 hours over 2 runs", out)

    def test_flat_json_lines_same_as_csv(self):
        text = AGED + "a,handoff,1,handoff,0,3\nb,handoff,1,handoff,0,\nc,done,2,done,0,\n"
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "g.jsonl"
            path.write_text('{"task": "a", "outcome": "handoff", "actions": 1, "told": "handoff", "picked_up_hours": 3}\n'
                            '{"task": "b", "outcome": "handoff", "actions": 1, "told": "handoff", "picked_up_hours": null}\n'
                            '{"task": "c", "outcome": "done", "actions": 2, "told": "done"}\n', encoding="utf-8")
            self.assertEqual(run("giveup", str(path), "--handoff-age", "2"),
                             run("giveup", write_csv(d, text), "--handoff-age", "2"))

    def test_trace(self):
        events = [{"type": "meta", "format": "trustlayer-trace", "version": 1},
                  {"type": "outcome", "task": "a", "passed": False, "ended": "handoff", "picked_up_hours": 3},
                  {"type": "outcome", "task": "b", "passed": False, "ended": "handoff", "picked_up_hours": None},
                  {"type": "outcome", "task": "c", "passed": False, "ended": "handoff", "picked_up_hours": 30.5},
                  {"type": "action", "task": "d", "name": "refund"},
                  {"type": "outcome", "task": "d", "passed": True}]
        csv_text = AGED + "a,handoff,0,none,0,3\nb,handoff,0,none,0,\nc,handoff,0,none,0,30.5\nd,done,1,none,0,\n"
        with tempfile.TemporaryDirectory() as d:
            path = write_trace(d, "t.jsonl", events)
            self.assertEqual(run("giveup", path, "--handoff-age", "24"),
                             run("giveup", write_csv(d, csv_text), "--handoff-age", "24"))
            self.assertIn("handed over to a person or queue:         3", run("giveup", path)[1])
            self.assertEqual(run("trace", "validate", path)[0], 0)
            for bad, line in (({"picked_up_hours": -1}, "line 2"), ({"picked_up_hours": "3"}, "line 2"), ({}, "line 2")):
                broken = [events[0], {"type": "outcome", "task": "a", "passed": False, "ended": "handoff", **bad}]
                code, _, err = run("giveup", write_trace(d, "b.jsonl", broken), "--handoff-age", "24")
                self.assertEqual(code, 2, bad)
                self.assertIn(line, err, bad)
                self.assertEqual(run("giveup", write_trace(d, "b.jsonl", broken))[0], 0, bad)   # not read without the flag

    def test_init_example(self):
        with tempfile.TemporaryDirectory() as d, inside(d):
            code, out, _ = run("init", "giveup-handoff")
            self.assertEqual(code, 0)
            self.assertIn("trustlayer-evals giveup giveup_handoff.csv --handoff-age 24", out)
            r = giveup_numbers("giveup_handoff.csv", 24)
        self.assertEqual((r["handoffs_in_time"], r["handoffs_late"], r["handoffs_never"]), (2, 2, 2))
        self.assertEqual([(t, how) for t, _, _, how in r["top"]], [("T04", NOBODY), ("T05", NOBODY),
                                                                    ("T07", "said done, not done")])
        self.assertEqual(r["told_stopped"], 1)


if __name__ == "__main__":
    unittest.main()
