"""The approvals check: a person in the loop who approves everything.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from test_check import ROOT, S, inside, run
from test_trace import write_trace
from trustlayer_evals import history, scan
from trustlayer_evals.checks.approvals import FAIL, PASS, approvals_numbers
from trustlayer_evals.checks.compare import change_interval

ED = ROOT / "editions" / "tl-27-approvals"
PUBLISHED = json.loads((ED / "published.json").read_text(encoding="utf-8"))
SAMPLE = str(S / "approvals.csv")
HEADER = "request,decision,seconds,planted\n"


def write_csv(folder: str, text: str, name: str = "approvals.csv") -> str:
    path = Path(folder) / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def planted_csv(folder: str, caught: int, missed: int, others: str = "") -> str:
    rows = [f"p{i},rejected,20,1" for i in range(caught)] + [f"m{i},approved,2,1" for i in range(missed)]
    return write_csv(folder, HEADER + "\n".join(rows) + "\n" + others)


class Edition27(unittest.TestCase):
    def test_every_setup_gives_the_simulations_numbers(self):
        for setup in ("asis", "fewer", "show-diff", "planted"):
            want = PUBLISHED[setup]
            r = approvals_numbers(str(ED / f"requests_{setup}.csv"))
            self.assertEqual((r["n"], r["approved"], r["fast"]), (want["reviewed"], want["approved"], want["fast"]), setup)
            self.assertEqual((r["approval_rate"], r["fast_share"]), (want["approval_rate"], want["fast_share"]), setup)
            self.assertAlmostEqual(r["median_seconds"], want["median_seconds"], places=9, msg=setup)
            if setup == "planted":
                p = want["planted"]["all"]
                self.assertEqual((r["planted"], r["caught"], r["catch_rate"]), (p["n"], p["caught"], p["rate"]))
            else:
                self.assertIsNone(r["catch_rate"], setup)

    def test_by_place_in_the_session_and_planted_share_match_the_simulation(self):
        want = PUBLISHED["planted"]
        r = approvals_numbers(str(ED / "requests_planted.csv"))
        self.assertEqual(r["planted_share"], want["planted_share"])
        self.assertEqual([b["position"] for b in r["by_position"]], list(want["by_position"]))
        for b in r["by_position"]:
            w = want["by_position"][b["position"]]
            self.assertEqual((b["planted"], b["caught"]), (w["planted"]["n"], w["planted"]["caught"]), b["position"])
            self.assertAlmostEqual(b["median_seconds"], w["median_seconds"], places=9)
        caught = [b["catch_rate"] for b in r["by_position"]]
        self.assertGreater(caught[0], caught[-1])       # attention falls as the session goes on

    def test_sample_is_the_planted_setup(self):
        self.assertEqual(approvals_numbers(SAMPLE), approvals_numbers(str(ED / "requests_planted.csv")))

    def test_printed_numbers(self):
        p = PUBLISHED["planted"]["planted"]["all"]
        code, out, err = run("approvals", SAMPLE)
        self.assertEqual((code, err), (0, ""))
        for part in (f"{PUBLISHED['planted']['reviewed']} approval requests\n", "decided in under 5 seconds:",
                     f"planted bad requests:{p['n']:>19}", f"  caught (rejected):{p['caught']:>20}   {p['rate']:6.1%}",
                     "95% interval", "seed 17", "approved anyway: ",
                     f"bar: catch rate on planted bad requests at least 80.0%   verdict: {FAIL}"):
            self.assertIn(part, out)

    def test_same_twice(self):
        self.assertEqual(run("approvals", SAMPLE), run("approvals", SAMPLE))


class Numbers(unittest.TestCase):
    def test_rates_median_and_the_fast_boundary(self):
        text = HEADER + "a,approved,4.9,\nb,approved,5,\nc,Rejected,5.1,0\nd,APPROVED,0,\n"
        with tempfile.TemporaryDirectory() as d:
            r = approvals_numbers(write_csv(d, text))
            five = approvals_numbers(write_csv(d, text), min_seconds=5.1)
            zero = approvals_numbers(write_csv(d, text), min_seconds=0)
        self.assertEqual((r["n"], r["approved"], r["rejected"], r["approval_rate"]), (4, 3, 1, 0.75))
        self.assertAlmostEqual(r["median_seconds"], 4.95)
        self.assertEqual((r["fast"], five["fast"], zero["fast"]), (2, 3, 0))     # exactly min-seconds is not too fast
        self.assertEqual((r["planted"], r["not_planted"], r["unknown"]), (0, 1, 3))

    def test_interval_is_compares_bootstrap_over_planted_requests(self):
        with tempfile.TemporaryDirectory() as d:
            path = planted_csv(d, 30, 20, "x,approved,9,0\n")
            r = approvals_numbers(path)
            again = approvals_numbers(path)
            other = approvals_numbers(path, seed=5)
        self.assertEqual((r["planted"], r["caught"], r["catch_rate"]), (50, 30, 0.6))
        self.assertEqual(r["interval"], list(change_interval([1.0] * 30 + [0.0] * 20, 17)))
        self.assertEqual(r["interval"], again["interval"])
        self.assertEqual(other["interval"], list(change_interval([1.0] * 30 + [0.0] * 20, 5)))
        lo, hi = r["interval"]
        self.assertTrue(0.4 < lo < 0.6 < hi < 0.8, r["interval"])
        self.assertEqual(r["missed"], [f"m{i}" for i in range(10)])

    def test_every_planted_request_the_same_way(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = run("approvals", planted_csv(d, 20, 0), "--gate")
            self.assertEqual(code, 0)
            self.assertIn("95% interval 100.0% to 100.0%", out)
            self.assertIn("the rule of three", out)
            self.assertIn("up to 15.0% from it", out)
            self.assertNotIn("approved anyway", out)
            code, out, _ = run("approvals", planted_csv(d, 0, 4), "--bar", "0", "--gate")
        self.assertEqual(code, 0)       # a bar of 0 is met by a catch rate of 0
        self.assertIn("approved anyway: m0, m1, m2, m3\n", out)
        self.assertIn("the rule of three", out)


class Position(unittest.TestCase):
    def test_buckets_and_their_edges(self):
        rows = [(1, "approved", 20, 1), (10, "rejected", 30, 1), (11, "approved", 2, 1), (25, "approved", 3, 0),
                (26, "approved", 1, ""), (50, "approved", 1, 0), (51, "approved", 2, 1), (400, "rejected", 9, 1)]
        text = "request,decision,seconds,planted,position\n" + "".join(
            f"r{i},{d},{s},{p},{pos}\n" for i, (pos, d, s, p) in enumerate(rows))
        with tempfile.TemporaryDirectory() as d:
            path = write_csv(d, text)
            r = approvals_numbers(path)
            code, out, _ = run("approvals", path)
        got = [(b["position"], b["n"], b["planted"], b["caught"]) for b in r["by_position"]]
        self.assertEqual(got, [("1-10", 2, 2, 1), ("11-25", 2, 1, 0), ("26-50", 2, 0, 0), ("51 or later", 2, 2, 1)])
        self.assertIsNone(r["by_position"][2]["catch_rate"])
        self.assertEqual(code, 0)
        self.assertIn("by place in the reviewer's session:", out)
        self.assertIn("  51 or later          2     50.0%       5.5            1 of 2\n", out)
        self.assertIn("  26-50                2    100.0%       1.0                 -", out)

    def test_no_position_column_no_table(self):
        with tempfile.TemporaryDirectory() as d:
            path = planted_csv(d, 3, 1)
            self.assertIsNone(approvals_numbers(path)["by_position"])
            self.assertNotIn("by place", run("approvals", path)[1])

    def test_bad_position_names_the_row(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("0", "-2", "1.5", "first", ""):
                text = "request,decision,seconds,position\na,approved,3,1\nb,approved,3," + bad + "\n"
                code, _, err = run("approvals", write_csv(d, text))
                self.assertEqual(code, 2, bad)
                self.assertIn("row 3: position must be a whole number", err, bad)

    def test_planted_share_is_always_printed_and_real_bad_warns(self):
        with tempfile.TemporaryDirectory() as d:
            path = planted_csv(d, 1, 0, "".join(f"x{i},approved,9,0\n" for i in range(99)))     # 1 in 100 planted
            out = run("approvals", path)[1]
            self.assertIn("planted bad requests:                  1     1.0%   of all requests", out)
            self.assertIn("this catch rate holds at 1.0% planted", out)
            self.assertNotIn("at least half as common", out)
            self.assertNotIn("at least half as common", run("approvals", path, "--real-bad", "0.021")[1])
            out = run("approvals", path, "--real-bad", "0.02")[1]          # 1% is half of 2%: comparable
            self.assertIn("the plants are at least half as common as real bad requests (1.0% against an estimated 2.0%)", out)
            self.assertTrue(json.loads(run("approvals", path, "--real-bad", "0.02", "--json")[1])["plants_comparable"])
            self.assertFalse(json.loads(run("approvals", path, "--json")[1])["plants_comparable"])
            for bad in ("0", "1.5", "-0.1"):
                code, _, err = run("approvals", path, "--real-bad", bad)
                self.assertEqual(code, 2, bad)
                self.assertIn("--real-bad", err)


class Verdict(unittest.TestCase):
    def test_a_catch_rate_equal_to_the_bar_passes(self):
        with tempfile.TemporaryDirectory() as d:
            path = planted_csv(d, 4, 1)
            code, out, _ = run("approvals", path, "--gate")
            self.assertEqual(code, 0)
            self.assertIn(f"at least 80.0%   verdict: {PASS}", out)
            self.assertEqual(run("approvals", path, "--bar", "0.81", "--gate")[0], 1)
            self.assertEqual(run("approvals", path, "--bar", "0.81")[0], 0)      # without --gate it only reports

    def test_bad_flags_are_refused(self):
        for flags, words in ((("--bar", "1.5"), "from 0 to 1"), (("--bar", "nan"), "from 0 to 1"),
                             (("--min-seconds", "-1"), "0 or more"), (("--min-seconds", "inf"), "0 or more")):
            code, _, err = run("approvals", SAMPLE, *flags)
            self.assertEqual(code, 2, flags)
            self.assertIn(words, err, flags)


class NoPlanted(unittest.TestCase):
    def test_no_planted_rows_is_no_verdict_and_never_a_pass(self):
        texts = ("request,decision,seconds\na,approved,2\nb,approved,30\n",
                 HEADER + "a,approved,2,0\nb,approved,30,\n")
        with tempfile.TemporaryDirectory() as d:
            for text in texts:
                path = write_csv(d, text)
                code, out, err = run("approvals", path)
                self.assertEqual((code, err), (0, ""))
                self.assertIn("so the catch rate cannot be measured", out)
                self.assertTrue(out.endswith("no verdict, neither a pass nor a fail\n"))
                self.assertNotIn("verdict:", out)
                code, _, err = run("approvals", path, "--gate")
                self.assertEqual(code, 2)
                self.assertIn("needs planted rows", err)
                data = json.loads(run("approvals", path, "--json")[1])
                self.assertEqual((data["catch_rate"], data["interval"], data["bar"], data["verdict"]), (None, None, None, None))
                code, out, err = run("approvals", path, "--json", "--gate")
                self.assertEqual((code, err), (2, ""))
                self.assertFalse(json.loads(out)["ok"])

    def test_report_history_scan_and_gate_list(self):
        asis = str(ED / "requests_asis.csv")
        with tempfile.TemporaryDirectory() as d:
            page, hist = Path(d) / "a.html", Path(d) / "h.jsonl"
            self.assertEqual(run("approvals", asis, "--report", str(page), "--save", "--history", str(hist))[0], 0)
            text = page.read_text(encoding="utf-8")
            self.assertIn('class="verdict plain"', text)
            self.assertIn("no verdict, neither a pass nor a fail", text)
            line = json.loads(hist.read_text(encoding="utf-8"))
            self.assertEqual((line["ok"], line["verdict"], line["numbers"]["bar"]), (None, None, None))
            r = scan.run_check("approvals", asis, "requests_asis.csv")
            self.assertEqual(r["status"], "no bar")
            self.assertEqual(r["headline"], "approved 98.7%, catch rate not measured, no planted rows")
            listing = write_csv(d, json.dumps([{"item": "the reviewer reads", "run": ["approvals", asis]}]), "list.json")
            code, out, _ = run("gate", listing)
        self.assertEqual(code, 1)
        self.assertIn("DID NOT RUN  the reviewer reads", out)


class Input(unittest.TestCase):
    def test_bad_cells_name_the_row(self):
        with tempfile.TemporaryDirectory() as d:
            for line in ("x,maybe,3,0", "x,,3,0", "x,approved,-1,0", "x,approved,abc,0", "x,approved,nan,0",
                         "x,approved,inf,0", "x,approved,,0", "x,approved,3,2", "x,approved,3,yes", ",approved,3,0"):
                code, _, err = run("approvals", write_csv(d, HEADER + "a,approved,3,0\n" + line + "\n"))
                self.assertEqual(code, 2, line)
                self.assertIn("row 3", err, line)

    def test_missing_columns_point_to_init(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = run("approvals", write_csv(d, "request,decision\na,approved\n"))
        self.assertEqual(code, 2)
        self.assertIn("Missing: seconds", err)
        self.assertIn("trustlayer-evals init approvals", err)

    def test_flat_json_lines_same_as_csv(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "approvals.jsonl"
            csv_path = write_csv(d, HEADER + "a,approved,2.5,1\nb,rejected,12,1\nc,approved,8,\nd,approved,1,0\n")
            rows = [("a", "approved", 2.5, 1), ("b", "rejected", 12, 1), ("c", "approved", 8, None), ("d", "approved", 1, 0)]
            path.write_text("".join(json.dumps({"request": r, "decision": dec, "seconds": s, "planted": p}) + "\n"
                                    for r, dec, s, p in rows), encoding="utf-8")
            self.assertEqual(run("approvals", str(path)), run("approvals", csv_path))

    def test_a_trace_is_refused_with_the_reason(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = run("approvals", write_trace(d, "t.jsonl", [{"type": "outcome", "task": "a", "passed": True}]))
        self.assertEqual(code, 2)
        self.assertIn("reads a CSV file for now, not a trace", err)


class Output(unittest.TestCase):
    def test_json(self):
        code, out, err = run("approvals", SAMPLE, "--json")
        self.assertEqual((code, err), (0, ""))
        data = json.loads(out)
        self.assertEqual(out, json.dumps(data, sort_keys=True) + "\n")
        p = PUBLISHED["planted"]["planted"]["all"]
        self.assertEqual((data["check"], data["bar"], data["ok"], data["verdict"]), ("approvals", 0.8, False, FAIL))
        self.assertEqual((data["planted"], data["caught"], data["catch_rate"]), (p["n"], p["caught"], p["rate"]))
        self.assertEqual((data["min_seconds"], data["seed"], data["resamples"]), (5.0, 17, 2000))
        self.assertEqual(run("approvals", SAMPLE, "--json", "--gate")[0], 1)
        self.assertTrue(json.loads(run("approvals", SAMPLE, "--json", "--bar", "0.35")[1])["ok"])

    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "approvals.html"
            self.assertEqual(run("approvals", SAMPLE, "--bar", "0.35", "--report", str(page))[0], 0)
            text = page.read_text(encoding="utf-8")
        self.assertIn("catch rate on planted bad requests at least 35.0%", text)
        self.assertIn('class="verdict ok"', text)

    def test_policy_and_gate_list(self):
        with tempfile.TemporaryDirectory() as d:
            p = write_csv(d, json.dumps({"version": 1, "bars": {"approvals": {"bar": 0.35, "min-seconds": 3, "seed": 5}},
                                         "items": [{"item": "the reviewer reads", "run": ["approvals", SAMPLE]}]}),
                          "trustlayer.json")
            self.assertEqual(run("approvals", SAMPLE, "--policy", p, "--gate"),
                             run("approvals", SAMPLE, "--bar", "0.35", "--min-seconds", "3", "--seed", "5", "--gate"))
            self.assertEqual(run("approvals", SAMPLE, "--policy", p, "--bar", "0.8", "--gate")[0], 1)
            data = json.loads(run("approvals", SAMPLE, "--policy", p, "--json")[1])
            self.assertEqual((data["bar"], data["min_seconds"], data["seed"]), (0.35, 3.0, 5))
            code, out, _ = run("gate", p)
            self.assertEqual(code, 0)
            self.assertIn("ok           the reviewer reads", out)
            listing = write_csv(d, json.dumps([{"item": "the reviewer reads", "run": ["approvals", SAMPLE]}]), "list.json")
            code, out, _ = run("gate", listing)
            self.assertEqual(code, 1)
            self.assertIn("FAIL         the reviewer reads", out)
            bad = write_csv(d, json.dumps({"version": 1, "bars": {"approvals": {"min-seconds": "five"}}}), "bad.json")
            code, _, err = run("approvals", SAMPLE, "--policy", bad)
        self.assertEqual(code, 2)
        self.assertIn("bars.approvals.min-seconds must be a number", err)

    def test_save_and_trend(self):
        with tempfile.TemporaryDirectory() as d:
            hist = str(Path(d) / "h.jsonl")
            run("approvals", SAMPLE, "--save", "--history", hist, "--label", "week 1")
            run("approvals", SAMPLE, "--bar", "0.35", "--save", "--history", hist, "--label", "week 2")
            code, out, _ = run("trend", "--history", hist, "--check", "approvals")
        self.assertEqual(code, 0)
        self.assertIn("approvals: catch_rate over 2 runs", out)
        self.assertIn("since last: same, 38.3% -> 38.3% (+0.0 points)", out)
        rows = [{"check": "approvals", "numbers": {"catch_rate": 0.44}}, {"check": "approvals", "numbers": {"catch_rate": 0.9}}]
        t = history.trend_numbers([history.read_one(r) for r in rows])["approvals"]
        self.assertEqual((t["headline"], t["direction"]), ("catch_rate", "better"))

    def test_scan_finds_the_sample(self):
        r = scan.run_check("approvals", SAMPLE, "approvals.csv")
        self.assertEqual((r["status"], r["verdict"]), ("did not pass", FAIL))
        self.assertEqual(r["headline"], "approved 97.8%, catch rate 23 of 60 planted caught (38.3%)")
        self.assertEqual(scan.column_checks(["request", "decision", "seconds", "planted"]), ["approvals"])

    def test_init_example(self):
        with tempfile.TemporaryDirectory() as d, inside(d):
            code, out, _ = run("init", "approvals")
            self.assertEqual(code, 0)
            self.assertIn("trustlayer-evals approvals approvals.csv", out)
            r = approvals_numbers("approvals.csv")
            self.assertEqual(run("init", "approvals")[0], 2)      # never overwrites
            self.assertEqual(os.listdir(d), ["approvals.csv"])
        self.assertEqual((r["n"], r["planted"], r["caught"], r["missed"], r["fast"]), (8, 3, 1, ["A04", "A08"], 4))


if __name__ == "__main__":
    unittest.main()
