"""--save keeps a history, trend reads it. Every test writes into a temporary folder, never the repo.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from test_check import S, run

from trustlayer_evals import history, policy, scan

CHECKS = [("passk", "runs.csv"), ("judge", "labels_rubric_judge.csv"), ("effects", "effects.csv"),
          ("team", "team.csv"), ("drift", "scores.csv"), ("calibrate", "answers.csv"),
          ("cost", "cost.csv"), ("giveup", "giveup.csv"), ("audit", "audit.csv")]


class Save(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "h.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def lines(self) -> list[dict]:
        return [json.loads(x) for x in Path(self.path).read_text(encoding="utf-8").splitlines()]

    def test_output_and_exit_code_unchanged(self):
        for check, name in CHECKS:
            for extra in ([], ["--json"], ["--gate"], ["--json", "--gate"]):
                argv = [check, str(S / name), *extra, *(["--bar", "5"] if check == "cost" and "--gate" in extra else [])]
                plain = run(*argv)
                saved = run(*argv, "--save", "--history", self.path)
                self.assertEqual(saved[:2], plain[:2], argv)
                self.assertEqual(saved[2], plain[2] + f"trustlayer-evals: saved to {self.path}\n", argv)
        self.assertEqual(len(self.lines()), len(CHECKS) * 4)

    def test_line_holds_the_json_object(self):
        code, out, _ = run("passk", str(S / "runs.csv"), "--json")
        run("passk", str(S / "runs.csv"), "--save", "--history", self.path, "--label", "release 25.9")
        (line,) = self.lines()
        self.assertEqual(set(line), {"when", "label", "check", "file", "numbers", "ok", "verdict", "version"})
        self.assertEqual(line["numbers"], json.loads(out))
        self.assertEqual((line["label"], line["check"], line["file"]), ("release 25.9", "passk", str(S / "runs.csv")))
        self.assertEqual((line["ok"], line["verdict"]), (False, "DO NOT SHIP"))
        self.assertEqual(line["version"], history.__version__)
        self.assertRegex(line["when"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_gate_saves_its_items(self):
        root = S.parent
        cwd = os.getcwd()
        os.chdir(root)  # the list names samples/... relative to the repo
        try:
            plain = run("gate", "samples/release.json")
            saved = run("gate", "samples/release.json", "--save", "--history", self.path)
        finally:
            os.chdir(cwd)
        self.assertEqual(saved[:2], plain[:2])
        (line,) = self.lines()
        self.assertEqual((line["check"], line["numbers"]["passed"], line["numbers"]["total"]), ("gate", 1, 5))
        self.assertEqual(line["verdict"], "STOP THE LAUNCH")

    def test_default_path_in_current_folder(self):
        cwd = os.getcwd()
        os.chdir(self.tmp.name)
        try:
            code, _, err = run("team", str(S / "team.csv"), "--save")
            self.assertEqual(code, 0)
            self.assertIn("saved to .trustlayer", err)
            self.assertTrue(Path(".trustlayer/history.jsonl").is_file())
            self.assertEqual(run("trend")[0], 0)
        finally:
            os.chdir(cwd)

    def test_saved_numbers_use_the_policy_bar(self):
        policy = Path(self.tmp.name) / "trustlayer.json"
        policy.write_text(json.dumps({"version": 1, "bars": {"passk": {"k": 5, "bar": 0.30},
                                                             "cost": {"bar": 5}}}), encoding="utf-8")
        for check, name in (("passk", "runs.csv"), ("cost", "cost.csv")):
            argv = [check, str(S / name), "--policy", str(policy)]
            plain = run(*argv)
            self.assertEqual(run(*argv, "--save", "--history", self.path)[:2], plain[:2])
        passk, cost = self.lines()
        self.assertEqual((passk["numbers"]["k"], passk["numbers"]["bar"]), (5, 0.30))
        self.assertEqual((passk["ok"], passk["verdict"]), (True, "SHIP"))
        self.assertEqual((cost["numbers"]["bar"], cost["ok"]), (5, True))

    def test_cost_without_a_bar_saves_numbers_only(self):
        run("cost", str(S / "cost.csv"), "--save", "--history", self.path)
        run("cost", str(S / "cost.csv"), "--k", "5", "--save", "--history", self.path)
        a, b = self.lines()
        self.assertEqual((a["ok"], a["verdict"], a["numbers"]["bar"]), (None, None, None))
        self.assertAlmostEqual(a["numbers"]["per_reliable"], 4.4215, places=4)
        result = json.loads(run("trend", "--history", self.path, "--json")[1])["checks"]
        self.assertEqual(sorted(result), ["cost k=3", "cost k=5"])
        self.assertEqual((result["cost k=3"]["headline"], result["cost k=3"]["higher_is_better"]),
                         ("per_reliable at pass^3", False))

    def test_policy_refuses_history_flags_as_bars(self):
        for flag in ("save", "history", "label"):
            policy = Path(self.tmp.name) / f"{flag}.json"
            policy.write_text(json.dumps({"version": 1, "bars": {"passk": {flag: True}}}), encoding="utf-8")
            code, _, err = run("passk", str(S / "runs.csv"), "--policy", str(policy))
            self.assertEqual(code, 2, flag)
            self.assertIn(f"bars.passk.{flag} is not a flag of passk", err)

    def test_unreadable_input_saves_nothing(self):
        code, _, _ = run("passk", str(S / "no-such-file.csv"), "--save", "--history", self.path)
        self.assertEqual(code, 2)
        self.assertFalse(Path(self.path).exists())


class Trend(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "deep" / "h.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_history_exits_2(self):
        code, out, err = run("trend", "--history", self.path)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("--save", err)

    def test_runs_over_time(self):
        run("judge", str(S / "labels_tone_judge.csv"), "--save", "--history", self.path, "--label", "r1")
        run("judge", str(S / "labels_rubric_judge.csv"), "--save", "--history", self.path, "--label", "r2")
        run("passk", str(S / "runs.csv"), "--save", "--history", self.path)
        code, out, _ = run("trend", "--history", self.path)
        self.assertEqual(code, 0)
        self.assertIn("judge: kappa over 2 runs", out)
        self.assertIn("since last: better, 0.00 -> 0.93 (+0.93)", out)
        self.assertIn("trend: [_#]", out)
        self.assertIn("passk: pass^3 over 1 run", out)
        self.assertIn("labels_rubric_judge.csv", out)
        self.assertIn("nothing to compare yet", out)
        out.encode("ascii")  # safe on any console

        code, out, _ = run("trend", "--history", self.path, "--check", "judge", "--last", "1", "--json")
        result = json.loads(out)
        self.assertEqual(list(result["checks"]), ["judge"])
        (only,) = result["checks"]["judge"]["runs"]
        self.assertEqual(only["label"], "r2")
        self.assertAlmostEqual(only["value"], 0.92537, places=4)
        self.assertEqual(run("trend", "--history", self.path, "--check", "team")[0], 2)

    def test_passk_groups_by_k(self):
        for k in ("3", "5", "3"):
            run("passk", str(S / "runs.csv"), "--k", k, "--save", "--history", self.path)
        code, out, _ = run("trend", "--history", self.path)
        self.assertEqual(code, 0)
        self.assertIn("passk: pass^3 over 2 runs", out)
        self.assertIn("passk: pass^5 over 1 run", out)
        self.assertIn("since last: same, 53.8% -> 53.8% (+0.0 points)", out)
        self.assertNotIn("worse", out)
        result = json.loads(run("trend", "--history", self.path, "--json", "--last", "1")[1])["checks"]
        self.assertEqual(sorted(result), ["passk k=3", "passk k=5"])
        self.assertEqual((result["passk k=3"]["k"], len(result["passk k=3"]["runs"])), (3, 1))
        self.assertAlmostEqual(result["passk k=5"]["runs"][0]["value"], 0.388675, places=3)

    def test_every_check_has_a_trend_number_and_a_place_in_scan(self):
        one_log = set(policy.checks()) - {"compare"}    # compare reads two releases, not one log
        self.assertLessEqual(one_log, set(history.HEADLINE))
        self.assertEqual(one_log, set(scan.ORDER))

    def test_short_file(self):
        self.assertEqual(history.short_file("a/b/runs.csv"), "runs.csv")
        self.assertEqual(history.short_file("C:\\logs\\a_very_long_file_name_for_runs.csv"), "a_very_long_file_name...")

    def test_cost_lower_is_better(self):
        rows = [{"check": "cost", "numbers": {"k": 3, "per_reliable": 4.5}},
                {"check": "cost", "numbers": {"k": 3, "per_reliable": 4.0}}]
        t = history.trend_numbers([history.read_one(r) for r in rows])["cost k=3"]
        self.assertEqual(t["direction"], "better")

    def test_giveup_lower_is_better(self):
        rows = [{"check": "giveup", "numbers": {"quiet_share": 0.1775}},
                {"check": "giveup", "numbers": {"quiet_share": 0.0275}}]
        t = history.trend_numbers([history.read_one(r) for r in rows])["giveup"]
        self.assertEqual((t["headline"], t["direction"]), ("quiet_share", "better"))

    def test_worse_and_lower_is_better(self):
        rows = [{"check": "drift", "numbers": {"slices": {"a": {"flag": None}}}},
                {"check": "drift", "numbers": {"slices": {"a": {"flag": {"week": 3}}, "b": {"flag": None}}}}]
        t = history.trend_numbers([{**history.read_one(r)} for r in rows])["drift"]
        self.assertEqual((t["direction"], t["change"]), ("worse", 1.0))

    def test_reads_future_lines(self):
        Path(self.path).parent.mkdir(parents=True)
        lines = ['{"check": "team", "numbers": {"right_rate": 0.7}, "when": "2026-01-01T00:00:00Z", "new_key": 1}',
                 "not json", "[1, 2]", '{"no_check": true}',
                 '{"check": "team", "numbers": {"right_rate": 0.75}, "label": "next", "extra": {"x": 1}}',
                 '{"check": "brand-new", "numbers": {}}']
        Path(self.path).write_text("\n".join(lines) + "\n", encoding="utf-8")
        code, out, _ = run("trend", "--history", self.path, "--json")
        self.assertEqual(code, 0)
        checks = json.loads(out)["checks"]
        self.assertEqual(checks["team"]["direction"], "better")
        self.assertAlmostEqual(checks["team"]["change"], 0.05)
        self.assertIsNone(checks["brand-new"]["runs"][0]["value"])

    def test_sparkline_is_ascii(self):
        self.assertEqual(history.sparkline([0.1, 0.5, 0.9]), "_-#")
        self.assertEqual(history.sparkline([0.5, None, 0.5]), "- -")
        self.assertEqual(history.sparkline([None]), "")


if __name__ == "__main__":
    unittest.main()
