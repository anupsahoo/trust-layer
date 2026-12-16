"""The samples come from the editions, so check.py must print the editions' numbers.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import check  # noqa: E402

S = ROOT / "samples"


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = check.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class PassK(unittest.TestCase):
    def test_edition_19_numbers(self):
        r = check.passk_numbers(str(S / "runs.csv"), 3)
        self.assertEqual((r["tasks"], r["runs"], r["never_failed"]), (200, 4000, 22))
        self.assertAlmostEqual(r["pass@1"], 0.79825, places=9)
        self.assertAlmostEqual(r["pass^3"], 0.53829, places=3)
        self.assertAlmostEqual(check.passk_numbers(str(S / "runs.csv"), 5)["pass^5"], 0.388675, places=3)

    def test_interval_contains_the_estimate(self):
        r = check.passk_numbers(str(S / "runs.csv"), 3)
        lo, hi = r["interval"]
        self.assertLess(lo, r["pass^3"])
        self.assertGreater(hi, r["pass^3"])

    def test_gate_blocks_under_the_bar(self):
        self.assertEqual(run("passk", str(S / "runs.csv"))[0], 0)
        self.assertEqual(run("passk", str(S / "runs.csv"), "--gate")[0], 1)
        self.assertEqual(run("passk", str(S / "runs.csv"), "--gate", "--bar", "0.5")[0], 0)

    def test_estimators(self):
        self.assertEqual(check.pass_hat_k(20, 20, 5), 1.0)
        self.assertEqual(check.pass_hat_k(20, 4, 5), 0.0)
        self.assertEqual(check.pass_at_k(20, 0, 5), 0.0)
        self.assertEqual(check.pass_at_k(20, 17, 5), 1.0)
        self.assertAlmostEqual(check.pass_hat_k(3, 2, 2), 1 / 3)

    def test_too_few_runs_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "runs.csv"
            p.write_text("task,passed\nA,1\nA,0\n", encoding="utf-8")
            code, _, err = run("passk", str(p))
            self.assertEqual(code, 2)
            self.assertIn("at least 3 runs", err)


class Judge(unittest.TestCase):
    def test_tone_judge_agrees_by_luck(self):
        r = check.judge_numbers(str(S / "labels_tone_judge.csv"))
        self.assertEqual(r["n"], 40)
        self.assertAlmostEqual(r["agreement"], 0.80)
        self.assertAlmostEqual(r["luck"], 0.80)
        self.assertAlmostEqual(r["kappa"], 0.0)
        self.assertEqual(run("judge", str(S / "labels_tone_judge.csv"), "--gate")[0], 1)

    def test_rubric_judge(self):
        r = check.judge_numbers(str(S / "labels_rubric_judge.csv"))
        self.assertAlmostEqual(r["agreement"], 0.975)
        self.assertAlmostEqual(r["kappa"], 0.9254, places=4)
        self.assertEqual(run("judge", str(S / "labels_rubric_judge.csv"), "--gate")[0], 0)

    def test_one_label_everywhere_has_no_kappa(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "labels.csv"
            p.write_text("human,judge\ngood,good\ngood,good\n", encoding="utf-8")
            self.assertIsNone(check.judge_numbers(str(p))["kappa"])
            self.assertEqual(run("judge", str(p), "--gate")[0], 1)


class Effects(unittest.TestCase):
    def test_replay_agent(self):
        r = check.effects_numbers(str(S / "effects.csv"))
        self.assertEqual((r["n"], r["text"], r["effect"], len(r["said_not_done"])), (12, 12, 3, 9))
        self.assertEqual(run("effects", str(S / "effects.csv"), "--gate")[0], 1)


class Input(unittest.TestCase):
    def test_missing_column_and_bad_value(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.csv"
            p.write_text("task,result\nA,1\n", encoding="utf-8")
            code, _, err = run("passk", str(p))
            self.assertEqual(code, 2)
            self.assertIn("Missing: passed", err)
            p.write_text("Task,Passed\nA,maybe\n", encoding="utf-8")
            code, _, err = run("passk", str(p))
            self.assertEqual(code, 2)
            self.assertIn("row 2", err)

    def test_missing_file(self):
        self.assertEqual(run("judge", "no_such_file.csv")[0], 2)




class JsonOutput(unittest.TestCase):
    def test_passk_json(self):
        path = str(S / "runs.csv")
        code, out, err = run("passk", path, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        data = json.loads(out)
        expected = check.passk_numbers(path, 3)
        expected["interval"] = list(expected["interval"])
        for key, value in expected.items():
            self.assertEqual(data[key], value)
        self.assertEqual(data["k"], 3)
        self.assertFalse(data["ok"])
        self.assertEqual(data["verdict"], "DO NOT SHIP")

    def test_judge_json(self):
        path = str(S / "labels_rubric_judge.csv")
        code, out, err = run("judge", path, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        data = json.loads(out)
        expected = check.judge_numbers(path)
        for key in ("n", "agreement", "luck", "kappa", "human", "judge"):
            self.assertEqual(data[key], expected[key])
        for h, row in data["table"].items():
            for j, count in row.items():
                self.assertEqual(count, expected["table"][(h, j)])
        self.assertEqual(
            sum(sum(row.values()) for row in data["table"].values()),
            expected["n"],
        )
        self.assertTrue(data["ok"])

    def test_effects_json(self):
        path = str(S / "effects.csv")
        code, out, err = run("effects", path, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        data = json.loads(out)
        expected = check.effects_numbers(path)
        for key, value in expected.items():
            self.assertEqual(data[key], value)
        self.assertEqual(data["text_rate"], 1.0)
        self.assertEqual(data["effect_rate"], 0.25)
        self.assertEqual(data["said_not_done_count"], 9)
        self.assertFalse(data["ok"])

    def test_json_preserves_gate_exit_codes(self):
        cases = [
            ("passk", "runs.csv", "--gate"),
            ("passk", "runs.csv", "--gate", "--bar", "0.5"),
            ("judge", "labels_tone_judge.csv", "--gate"),
            ("judge", "labels_rubric_judge.csv", "--gate"),
            ("effects", "effects.csv", "--gate"),
        ]
        for name, sample, *flags in cases:
            with self.subTest(check=name, sample=sample, flags=flags):
                args = (name, str(S / sample), *flags)
                expected = run(*args)[0]
                code, out, err = run(*args, "--json")
                self.assertEqual(code, expected)
                self.assertEqual(err, "")
                self.assertEqual(json.loads(out)["ok"], code == 0)

    def test_undefined_kappa_is_null(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "labels.csv"
            p.write_text("human,judge\ngood,good\n", encoding="utf-8")
            code, out, err = run("judge", str(p), "--json", "--gate")
            self.assertEqual(code, 1)
            self.assertEqual(err, "")
            data = json.loads(out)
            self.assertIsNone(data["kappa"])
            self.assertFalse(data["ok"])

    def test_json_invalid_input(self):
        code, out, err = run("judge", "no_such_file.csv", "--json")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("cannot open", err)

if __name__ == "__main__":
    unittest.main()
