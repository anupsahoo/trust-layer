"""The audit check: how often the record is wrong, from a sample checked against a second source.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import csv
import json
import math
import os
import shutil
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from statistics import NormalDist

from test_check import ROOT, S, inside, run
from trustlayer_evals import history
from trustlayer_evals.checks.audit import Z, Z_ONE_SIDED, audit_numbers, needed, verdict, wilson

ED = ROOT / "editions" / "tl-28-audit"
PUBLISHED = json.loads((ED / "published.json").read_text(encoding="utf-8"))
SAMPLE = str(S / "audit.csv")
HEADER = "item,recorded,verified\n"


def write_csv(folder: str, text: str, name: str = "audit.csv") -> str:
    path = Path(folder) / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def rows_of(n: int, wrong: int) -> str:
    """n items, the first `wrong` of them wrong."""
    return HEADER + "".join(f"R{i},done,{'failed' if i < wrong else 'done'}\n" for i in range(n))


class Wilson(unittest.TestCase):
    def test_known_values(self):
        # Newcombe (1998), Statistics in Medicine 17:857-872, table I, method 3: the Wilson score interval
        for (wrong, n), (low, high) in {(81, 263): (0.2553, 0.3662), (15, 148): (0.0624, 0.1605),
                                        (0, 20): (0.0, 0.1611), (1, 29): (0.0061, 0.1718)}.items():
            got = wilson(wrong, n)
            self.assertAlmostEqual(got[0], low, places=4, msg=(wrong, n))
            self.assertAlmostEqual(got[1], high, places=4, msg=(wrong, n))

    def test_edges_and_symmetry(self):
        self.assertAlmostEqual(Z, NormalDist().inv_cdf(0.975))
        for n in (1, 7, 73, 400):
            self.assertEqual(wilson(0, n)[0], 0.0)
            self.assertAlmostEqual(wilson(0, n)[1], Z * Z / (n + Z * Z))
            self.assertAlmostEqual(wilson(n, n)[1], 1.0)
            for wrong in range(0, n + 1, max(1, n // 5)):
                low, high = wilson(wrong, n)
                self.assertLessEqual(low, wrong / n)
                self.assertGreaterEqual(high, wrong / n)
                mirror = wilson(n - wrong, n)
                self.assertAlmostEqual(low, 1 - mirror[1])
        for bad in ((1, 0), (-1, 5), (6, 5)):
            with self.assertRaises(ValueError):
                wilson(*bad)

    def test_no_errors_against_wald_and_the_rule_of_three(self):
        for n, top in ((30, 0.1135), (100, 0.0370), (300, 0.0126)):
            p = 0 / n
            wald = (p - Z * math.sqrt(p * (1 - p) / n), p + Z * math.sqrt(p * (1 - p) / n))
            self.assertEqual(wald, (0.0, 0.0))                       # the plain normal interval collapses
            self.assertAlmostEqual(wilson(0, n)[1], top, places=4)    # Wilson still gives a real top
            exact = 1 - 0.05 ** (1 / n)                               # the exact one-sided 95% bound with no errors
            self.assertAlmostEqual(3 / n, exact, delta=0.1 * exact)   # the rule of three is close to it
            self.assertGreater(wilson(0, n)[1], 3 / n)                # and the verdict's top is stricter
        self.assertAlmostEqual(Z_ONE_SIDED, NormalDist().inv_cdf(0.95))
        self.assertAlmostEqual(wilson(0, 100, Z_ONE_SIDED)[1], 0.0263, places=4)
        with tempfile.TemporaryDirectory() as d:
            out = run("audit", write_csv(d, rows_of(100, 0)))[1]
            self.assertIn("95% interval 0.0% to 3.7%   one-sided 95% upper bound 2.6%", out)
            self.assertIn("no errors is not a rate of 0. The verdict's one-sided 97.5% bound still reaches 3.7%. "
                          "One-sided 95%: Wilson 2.6%, the rule of three 3.0%. A plain normal interval would say 0.0% to 0.0%",
                          out)
            self.assertNotIn("rule of three", run("audit", write_csv(d, rows_of(29, 0)))[1])   # 3 / n needs 30 or more

    def test_needed_is_the_smallest_sample(self):
        self.assertEqual(needed(0.05), 73)
        for bar in (0.5, 0.2, 0.1, 0.05, 0.03, 0.02, 0.01, 0.001):
            n = needed(bar)
            self.assertLessEqual(wilson(0, n)[1], bar, bar)
            if n > 1:
                self.assertGreater(wilson(0, n - 1)[1], bar, bar)
            self.assertEqual(n, math.ceil(Z * Z * (1 - bar) / bar), bar)
        self.assertEqual(needed(1), 1)
        self.assertEqual([needed(0.05, e) for e in range(4)], [73, 110, 142, 173])
        for bar in (0.2, 0.05, 0.02):
            for errors in range(1, 4):
                n = needed(bar, errors)
                self.assertLessEqual(wilson(errors, n)[1], bar, (bar, errors))
                self.assertGreater(wilson(errors, n - 1)[1], bar, (bar, errors))
        for bad in (0, -0.1, 1.5):
            with self.assertRaises(ValueError):
                needed(bad)

    def test_verdict(self):
        self.assertEqual(verdict(0, 72, 0.05), "SAMPLE TOO SMALL")
        self.assertEqual(verdict(0, 73, 0.05), "TRUST THE RECORD")
        self.assertEqual(verdict(1, 73, 0.05), "DO NOT TRUST THE RECORD")
        self.assertEqual(verdict(5, 400, 0.05), "TRUST THE RECORD")
        # errors enough to show it over the bar win before the size test: 10 of 24 is 24.5% to 61.2%
        self.assertEqual(verdict(10, 24, 0.05), "SHOWN OVER THE BAR")
        self.assertGreater(wilson(10, 24)[0], 0.05)
        self.assertEqual(verdict(1, 24, 0.05), "SAMPLE TOO SMALL")
        self.assertEqual(verdict(40, 400, 0.05), "SHOWN OVER THE BAR")
        self.assertEqual(verdict(25, 400, 0.05), "DO NOT TRUST THE RECORD")     # 4.3% to 9.1%: neither shown

    def test_shown_over_the_bar_in_the_output(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = run("audit", write_csv(d, rows_of(24, 10)), "--gate")
        self.assertEqual(code, 1)
        self.assertIn("the bottom of the 95% interval, 24.5%, is over 5.0%: the record is wrong too often", out)
        self.assertIn("a pass needs at least 73 items with no errors found, 110 with 1, 142 with 2, 173 with 3", out)
        self.assertNotIn("too few", out)
        self.assertTrue(out.endswith("verdict: SHOWN OVER THE BAR\n"))


class BarAndGate(unittest.TestCase):
    def test_a_top_equal_to_the_bar_passes(self):
        with tempfile.TemporaryDirectory() as d:
            path = write_csv(d, rows_of(200, 3))
            top = wilson(3, 200)[1]
            self.assertEqual(run("audit", path, "--bar", repr(top), "--gate")[0], 0)
            self.assertEqual(run("audit", path, "--bar", repr(top - 1e-9), "--gate")[0], 1)

    def test_too_small_even_with_no_errors(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, err = run("audit", write_csv(d, rows_of(72, 0)), "--gate")
            self.assertEqual((code, err), (1, ""))
            self.assertIn("the record matched the check on every item", out)
            self.assertIn("with no errors at all, the 95% interval for 72 items still reaches 5.1%, over 5.0%. "
                          "Check at least 73 items.", out)
            self.assertTrue(out.endswith("verdict: SAMPLE TOO SMALL\n"))
            self.assertEqual(run("audit", write_csv(d, rows_of(72, 0)))[0], 0)     # no --gate: numbers only
            code, out, _ = run("audit", write_csv(d, rows_of(73, 0)), "--gate")
            self.assertEqual(code, 0)
            self.assertIn("verdict: TRUST THE RECORD", out)
            self.assertNotIn("too few", out)
            code, out, _ = run("audit", write_csv(d, rows_of(10, 4)), "--bar", "0.2", "--gate")
            self.assertEqual(code, 1)
            self.assertIn("Check at least 16 items.", out)

    def test_bar_must_be_above_0_and_at_most_1(self):
        for bar in ("0", "-0.1", "1.5", "nan"):
            code, _, err = run("audit", SAMPLE, "--bar", bar)
            self.assertEqual(code, 2, bar)
            self.assertIn("more than 0 and at most 1", err)
        self.assertEqual(run("audit", SAMPLE, "--bar", "1", "--gate")[0], 0)


class Input(unittest.TestCase):
    def test_bad_cells_name_the_row(self):
        with tempfile.TemporaryDirectory() as d:
            for line, words in ((",done,done", "the item column is empty"), ("z,done,done", "also on row 2"),
                                ("b,,done", "recorded is empty"), ("b,done, ", "verified is empty")):
                code, _, err = run("audit", write_csv(d, HEADER + "z,done,done\n" + line + "\n"))
                self.assertEqual(code, 2, line)
                self.assertIn("row 3", err, line)
                self.assertIn(words, err, line)

    def test_labels_ignore_case_and_spaces(self):
        with tempfile.TemporaryDirectory() as d:
            r = audit_numbers(write_csv(d, HEADER + "a,Done, done\nb,FAILED,done\nc, none ,None\n"))
        self.assertEqual((r["n"], r["wrong"]), (3, 1))
        self.assertEqual(r["mismatches"], [{"recorded": "failed", "verified": "done", "count": 1}])
        self.assertEqual(r["by_recorded"], {"done": {"n": 1, "wrong": 0}, "failed": {"n": 1, "wrong": 1},
                                            "none": {"n": 1, "wrong": 0}})

    def test_any_labels_and_the_confusion(self):
        text = HEADER + "a,paid,paid\nb,paid,refunded\nc,paid,refunded\nd,refunded,paid\ne,open,closed\n"
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = run("audit", write_csv(d, text), "--bar", "0.9")
        self.assertEqual(code, 0)
        for part in ("the record was wrong on 4 of 5 (80.0%)", "  paid                3       2        66.7%",
                     "  record says paid, check found refunded       2",
                     "  record says open, check found closed         1"):
            self.assertIn(part, out)

    def test_missing_columns_point_to_init(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = run("audit", write_csv(d, "item,recorded\na,done\n"))
        self.assertEqual(code, 2)
        self.assertIn("Missing: verified", err)
        self.assertIn("trustlayer-evals init audit", err)

    def test_flat_json_lines_same_as_csv(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "audit.jsonl"
            with open(SAMPLE, newline="", encoding="utf-8") as f, open(path, "w", encoding="utf-8") as out:
                for r in csv.DictReader(f):
                    out.write(json.dumps({"item": r["item"], "recorded": r["recorded"], "verified": r["verified"]}) + "\n")
            self.assertEqual(run("audit", str(path)), run("audit", SAMPLE))


class Edition28(unittest.TestCase):
    """The check's numbers are the simulation's numbers."""
    def assertSame(self, r: dict, want: dict, what: str):
        self.assertEqual((r["n"], r["wrong"], r["error_rate"]), (want["n"], want["wrong"], want["error_rate"]), what)
        self.assertEqual(r["interval"], [want["low"], want["high"]], what)

    def test_sample_and_fix_writes(self):
        self.assertSame(audit_numbers(SAMPLE), PUBLISHED["sample"], "sample")
        self.assertSame(audit_numbers(str(ED / "sample.csv")), PUBLISHED["sample"], "sample")
        self.assertSame(audit_numbers(str(ED / "sample_fixed.csv")), PUBLISHED["fix-writes"], "fix-writes")
        for name, setup in (("sample.csv", "sample"), ("sample_fixed.csv", "fix-writes")):
            code, out, _ = run("audit", str(ED / name))
            self.assertIn(f"verdict: {PUBLISHED[setup]['verdict']}", out, name)

    def test_targeted_weighted_back_by_kind(self):
        first = {}      # the duplicate pass: the first record of each ticket
        with open(ED / "records.csv", newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                first.setdefault(r["task"], r)
        records = Counter(r["kind"] for r in first.values())
        self.assertEqual(sum(records.values()), PUBLISHED["frame"])
        want = PUBLISHED["targeted"]
        total = sum(records.values())
        weighted = variance = found = checked = 0
        for kind, x in want["kinds"].items():
            r = audit_numbers(str(ED / f"targeted_{kind.split()[0]}.csv"))
            self.assertSame(r, x, kind)
            self.assertEqual(records[kind], x["records"], kind)
            w, n, p = records[kind] / total, r["n"], r["error_rate"]
            weighted += w * p
            variance += w * w * (1 - n / records[kind]) * (n / (n - 1) * p * (1 - p)) / n
            found, checked = found + r["wrong"], checked + n
        self.assertAlmostEqual(weighted, want["weighted"], places=12)
        self.assertAlmostEqual(math.sqrt(variance), want["se"], places=12)
        self.assertEqual((found / checked, checked), (want["unweighted"], want["verified_by_hand"]))

    def test_weighting_keeps_the_estimate_unbiased(self):
        r, true = PUBLISHED["targeted"]["repeated"], PUBLISHED["targeted"]["true_rate"]
        for k in ("random", "weighted"):
            self.assertLess(abs(r[k]["mean"] - true), 3 * r[k]["sd"] / math.sqrt(r["draws"]), k)
        e = PUBLISHED["seeds_100"]["estimate_error"]       # over 100 seeds, estimate minus truth
        for k in ("random", "weighted"):
            self.assertLess(abs(e[k]["mean"]), 3 * e[k]["sd"] / math.sqrt(100), k)

    def test_verdict_counts_over_seeds(self):
        v = PUBLISHED["seeds_100"]["verdicts"]
        for row in v.values():
            self.assertEqual(sum(row.values()), 100)
        self.assertEqual(v["fix-writes 100"]["SHOWN OVER THE BAR"], 0)

    def test_giveup_on_the_record_and_on_the_truth(self):
        for name, key in (("records.csv", "record_file"), ("truth.csv", "truth")):
            data = json.loads(run("giveup", str(ED / name), "--json")[1])
            want = PUBLISHED["trust"][key]
            self.assertEqual((data["n"], data["quiet"], data["quiet_share"]), (want["rows"], want["quiet"],
                                                                               want["quiet_share"]), name)

    def test_the_default_seed_is_the_typical_one(self):
        self.assertEqual(PUBLISHED["seeds_100"]["typical"], PUBLISHED["seed"])

    def test_printed_numbers(self):
        code, out, err = run("audit", SAMPLE)
        self.assertEqual((code, err), (0, ""))
        for part in ("100 records: the record's label checked against a second source's\n",
                     "the record was wrong on 3 of 100 (3.0%)   95% interval 1.0% to 8.5%",
                     "  failed              8       2        25.0%", "  record says failed, check found done       2",
                     "one-sided 95% upper bound 7.3%",
                     "not shown to be under 5.0%, and not shown to be over it.",
                     "bar: the record wrong at most 5.0%, held to the one-sided 97.5% upper bound (the top of the 95% "
                     "interval)   verdict: DO NOT TRUST THE RECORD"):
            self.assertIn(part, out)

    def test_same_twice(self):
        self.assertEqual(run("audit", SAMPLE), run("audit", SAMPLE))


class Output(unittest.TestCase):
    def test_json(self):
        code, out, err = run("audit", SAMPLE, "--json")
        self.assertEqual((code, err), (0, ""))
        data = json.loads(out)
        self.assertEqual(out, json.dumps(data, sort_keys=True) + "\n")
        self.assertEqual((data["check"], data["bar"], data["ok"], data["verdict"]),
                         ("audit", 0.05, False, "DO NOT TRUST THE RECORD"))
        self.assertEqual((data["needed"], data["too_small"]), (73, False))
        self.assertEqual(data["needed_with_errors"], [73, 110, 142, 173])
        self.assertEqual(data["interval"], [PUBLISHED["sample"]["low"], PUBLISHED["sample"]["high"]])
        self.assertEqual(run("audit", SAMPLE, "--json", "--gate")[0], 1)
        self.assertTrue(json.loads(run("audit", SAMPLE, "--json", "--bar", "0.1")[1])["ok"])
        small = json.loads(run("audit", str(ED / "targeted_order.csv"), "--json")[1])
        self.assertEqual((small["too_small"], small["ok"], small["verdict"]), (True, False, "SAMPLE TOO SMALL"))

    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "audit.html"
            self.assertEqual(run("audit", SAMPLE, "--bar", "0.1", "--report", str(page))[0], 0)
            text = page.read_text(encoding="utf-8")
            self.assertIn("the record&#x27;s label wrong at most 10.0%, held to the one-sided 97.5% upper bound", text)
            self.assertIn('class="verdict ok"', text)
            run("audit", SAMPLE, "--report", str(page))
            self.assertIn('class="verdict bad"', page.read_text(encoding="utf-8"))

    def test_policy_and_gate_list(self):
        with tempfile.TemporaryDirectory() as d:
            p = write_csv(d, json.dumps({"version": 1, "bars": {"audit": {"bar": 0.1}},
                                         "items": [{"item": "the record holds", "run": ["audit", SAMPLE]}]}),
                          "trustlayer.json")
            self.assertEqual(run("audit", SAMPLE, "--policy", p, "--gate"), run("audit", SAMPLE, "--bar", "0.1", "--gate"))
            self.assertEqual(run("audit", SAMPLE, "--policy", p, "--bar", "0.05", "--gate")[0], 1)
            self.assertEqual(json.loads(run("audit", SAMPLE, "--policy", p, "--json")[1])["bar"], 0.1)
            code, out, _ = run("gate", p)
            self.assertEqual(code, 0)
            self.assertIn("ok           the record holds", out)
            listing = write_csv(d, json.dumps([{"item": "the record holds", "run": ["audit", SAMPLE]}]), "list.json")
            code, out, _ = run("gate", listing)
            self.assertEqual(code, 1)
            self.assertIn("FAIL         the record holds", out)
            bad = write_csv(d, json.dumps({"version": 1, "bars": {"audit": {"bar": "high"}}}), "bad.json")
            code, _, err = run("audit", SAMPLE, "--policy", bad)
            self.assertEqual(code, 2)
            self.assertIn("bars.audit.bar must be a number", err)

    def test_init_example(self):
        with tempfile.TemporaryDirectory() as d, inside(d):
            code, out, _ = run("init", "audit")
            self.assertEqual(code, 0)
            self.assertIn("trustlayer-evals audit audit.csv", out)
            r = audit_numbers("audit.csv")
            self.assertEqual(run("init", "audit")[0], 2)      # never overwrites
            self.assertEqual(os.listdir(d), ["audit.csv"])
        self.assertEqual((r["n"], r["wrong"]), (8, 2))

    def test_scan_and_trend(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        shutil.copy(SAMPLE, d / "audit.csv")
        code, out, err = run("scan", str(d))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("audit.csv  csv  audit      did not pass    record wrong 3 of 100 (3.0%, 95% interval 1.0% to 8.5%)"
                      "   DO NOT TRUST THE RECORD", out)
        h = str(d / "h.jsonl")
        run("audit", SAMPLE, "--save", "--history", h)
        run("audit", str(ED / "sample_fixed.csv"), "--save", "--history", h)
        t = json.loads(run("trend", "--history", h, "--json")[1])["checks"]["audit"]
        self.assertEqual((t["headline"], t["direction"], t["format"]), ("error_rate", "better", "rate"))
        self.assertEqual(history.HEADLINE["audit"][2], False)


if __name__ == "__main__":
    unittest.main()
