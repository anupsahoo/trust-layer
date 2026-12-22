"""scan finds what each file is, runs every check that can run on it, and never counts one that did not run.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from test_check import ROOT, S, inside, run
from trustlayer_evals import policy

EXPORTS = Path(__file__).parent / "exports"
TRACE = [{"type": "meta", "format": "trustlayer-trace", "version": 1}] + [
    e for t in ("A", "B") for r in (1, 2, 3) for e in (
        {"type": "outcome", "task": t, "run": r, "passed": r != 3 or t == "A"},
        {"type": "reply", "task": t, "run": r, "passed": True})]


def lines(rows) -> str:
    return "".join(json.dumps(x) + "\n" for x in rows)


class Scan(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def folder(self) -> Path:
        """One of each kind, a file that cannot be read, and one scan does not read."""
        d = self.dir
        for name in ("runs.csv", "labels_rubric_judge.csv", "effects.csv", "team.csv", "scores.csv", "answers.csv",
                     "runs.jsonl"):
            shutil.copy(S / name, d / name)
        shutil.copy(EXPORTS / "langsmith_runs.json", d / "z_langsmith.json")
        (d / "trace.jsonl").write_text(lines(TRACE), encoding="utf-8")
        (d / "broken.jsonl").write_text('{"task": "A", "passed": true}\nnot json\n', encoding="utf-8")
        (d / "binary.csv").write_bytes(b"\xff\xfe\x00\x01task,passed\n")
        (d / "notes.txt").write_text("hello\n", encoding="utf-8")
        (d / "sub").mkdir()
        shutil.copy(S / "runs.csv", d / "sub" / "deep.csv")
        return d

    def scan(self, *argv):
        code, out, err = run("scan", *argv)
        return code, out, err

    def test_folder_of_mixed_files(self):
        code, out, err = self.scan(str(self.folder()))
        self.assertEqual((code, err), (0, ""))
        found = {(x.split()[0], x.split()[-1]) for x in out.splitlines()[1:-2]}
        self.assertIn(("runs.csv", "SHIP"), found)
        self.assertIn(("labels_rubric_judge.csv", "JUDGE"), found)
        self.assertIn(("scores.csv", "WORSE"), found)
        self.assertIn(("answers.csv", "YET"), found)
        text = {x.split()[0]: x for x in out.splitlines()[1:]}
        self.assertIn("said it, did not do it: 9 of 12", text["effects.csv"])
        self.assertIn("right for the customer 75.0%", text["team.csv"])
        self.assertIn("json lines", text["runs.jsonl"])
        self.assertIn("langsmith export", text["z_langsmith.json"])
        self.assertIn("line 2: not valid JSON", text["broken.jsonl"])
        self.assertIn("UnicodeDecodeError", text["binary.csv"])
        self.assertIn("skipped", text["notes.txt"])
        self.assertNotIn("deep.csv", out)
        self.assertIn("verdict: ", out.splitlines()[-1])

    def test_each_kind_and_its_checks(self):
        code, out, _ = self.scan(str(self.folder()), "--json")
        r = json.loads(out)
        files = {f["file"]: f for f in r["files"]}
        kinds = {name: f["kind"] for name, f in files.items()}
        self.assertEqual(kinds["runs.csv"], "csv")
        self.assertEqual(kinds["runs.jsonl"], "json lines")
        self.assertEqual(kinds["trace.jsonl"], "trace")
        self.assertEqual(kinds["z_langsmith.json"], "langsmith export")
        self.assertEqual([c["check"] for c in files["trace.jsonl"]["checks"]], ["passk", "effects"])
        checks = {name: [(c["check"], c["status"]) for c in f["checks"]] for name, f in files.items()}
        self.assertEqual(checks["runs.csv"], [("passk", "did not pass")])
        self.assertEqual(checks["labels_rubric_judge.csv"], [("judge", "passed")])
        self.assertEqual(checks["trace.jsonl"], [("passk", "did not pass"), ("effects", "did not pass")])
        self.assertEqual(checks["z_langsmith.json"], [("passk", "could not run"), ("team", "did not pass")])
        self.assertIsNotNone(files["binary.csv"]["note"])
        self.assertEqual(files["binary.csv"]["checks"], [])
        ran = [c for f in r["files"] for c in f["checks"] if c["status"] != "could not run"]
        self.assertEqual((r["ran"], r["failed"], r["could_not_run"]), (len(ran), 9, 1))
        self.assertFalse(r["ok"])
        self.assertEqual(out, json.dumps(r, sort_keys=True) + "\n")

    def test_numbers_match_the_check_alone(self):
        _, out, _ = self.scan(str(S), "--json")
        files = {f["file"]: f for f in json.loads(out)["files"]}
        _, alone, _ = run("passk", str(S / "runs.csv"), "--json")
        self.assertEqual(files["runs.csv"]["checks"][0]["result"], json.loads(alone))
        self.assertIn("gate checklist", files["release.json"]["note"])

    def test_without_a_policy_bars_are_the_checks_own_defaults(self):
        with inside(str(self.dir)):
            _, out, _ = self.scan(str(S), "--json")
        r = json.loads(out)
        self.assertEqual((r["policy"], r["bars"]), (None, {}))
        results = {(f["file"], c["check"]): c["result"] for f in r["files"] for c in f["checks"]}
        self.assertEqual(results[("runs.csv", "passk")]["bar"], 0.70)
        self.assertEqual(results[("team.csv", "team")]["bar"], 0.90)
        self.assertIsNone(results[("cost.csv", "cost")]["bar"])

    def policy(self, bars) -> Path:
        p = self.dir / "trustlayer.json"
        p.write_text(json.dumps({"version": 1, "bars": bars}), encoding="utf-8")
        return p

    def test_bars_from_a_policy_change_the_verdict(self):
        p = self.policy({"passk": {"bar": 0.5}, "cost": {"bar": 5}, "judge": {"bar": 0.95}})
        code, out, _ = self.scan(str(S), "--policy", str(p), "--json")
        r = json.loads(out)
        status = {(f["file"], c["check"]): c["status"] for f in r["files"] for c in f["checks"]}
        self.assertEqual(status[("runs.csv", "passk")], "passed")
        self.assertEqual(status[("cost.csv", "cost")], "passed")
        self.assertEqual(status[("labels_rubric_judge.csv", "judge")], "did not pass")
        self.assertEqual((r["policy"], r["no_bar"]), (str(p), 0))
        self.assertEqual(r["bars"]["cost"], {"bar": 5.0})
        results = {(f["file"], c["check"]): c["result"] for f in r["files"] for c in f["checks"]}
        _, alone, _ = run("cost", str(S / "cost.csv"), "--policy", str(p), "--json")
        self.assertEqual(results[("cost.csv", "cost")], json.loads(alone))
        self.assertEqual(results[("cost.csv", "cost")]["verdict"], "WITHIN BUDGET")
        p = self.policy({"cost": {"bar": 4}})
        _, out, _ = self.scan(str(S / "cost.csv"), "--policy", str(p))
        self.assertIn("did not pass", [x for x in out.splitlines() if "  cost  " in x][0])
        self.assertIn("OVER BUDGET", out)
        self.assertIn(f"bars from {p}", out.splitlines()[1])

    def test_finds_trustlayer_json_in_the_current_folder(self):
        with inside(str(self.dir)):
            _, out, _ = self.scan(str(S / "runs.csv"))
            self.assertNotIn("bars from", out)
            self.policy({"passk": {"bar": 0.5}})
            code, out, _ = self.scan(str(S / "runs.csv"), "--gate")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[1], "bars from trustlayer.json")
        self.assertIn("pass^3 53.8%   SHIP", out)

    def test_a_broken_policy_stops_with_code_2(self):
        p = self.dir / "trustlayer.json"
        p.write_text('{"version": 1, "bars": {"passk": {"bar": "high"}}}', encoding="utf-8")
        for argv in (("--policy", str(p)), ()):
            with self.subTest(argv=argv), inside(str(self.dir)):
                code, out, err = self.scan(str(S), *argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("bars.passk.bar must be a number", err)

    def test_scan_is_not_a_check_a_policy_can_set(self):
        self.assertNotIn("scan", policy.checks())
        p = self.policy({"scan": {"gate": True}})
        code, _, err = self.scan(str(S), "--policy", str(p))
        self.assertEqual(code, 2)
        self.assertIn("bars.scan: unknown check", err)
        _, out, _ = self.scan(str(self.dir))
        self.assertIn("a release policy", out)

    def test_cost_has_no_bar_and_is_never_a_pass(self):
        d = self.dir / "cost"
        d.mkdir()
        shutil.copy(S / "cost.csv", d / "cost.csv")
        code, out, _ = self.scan(str(d / "cost.csv"), "--json")
        r = json.loads(out)
        checks = r["files"][0]["checks"]
        self.assertEqual([(c["check"], c["status"]) for c in checks], [("passk", "did not pass"), ("cost", "no bar")])
        _, alone, _ = run("cost", str(S / "cost.csv"), "--json")
        self.assertEqual(checks[1]["result"], json.loads(alone))
        self.assertIsNone(checks[1]["verdict"])
        self.assertEqual((r["ran"], r["failed"], r["no_bar"]), (2, 1, 1))
        (d / "cost.csv").write_text("task,passed,cost\n" + "".join(f"T{i},1,0.5\n" for i in (1, 1, 1, 2, 2, 2)),
                                    encoding="utf-8")
        code, out, _ = self.scan(str(d), "--gate")
        self.assertEqual(code, 0)
        self.assertIn("cost per reliably solved task 0.50 (pass^3 100.0%)", out)
        self.assertEqual(out.splitlines()[-1], "verdict: 1 OF 2 CHECKS PASSED, 1 HAD NO BAR")

    def test_giveup_runs_on_its_columns_and_on_traces_that_say_how_runs_ended(self):
        shutil.copy(S / "giveup.csv", self.dir / "giveup.csv")
        told = [{**e, "told": "done"} if e["type"] == "reply" else e for e in TRACE]
        (self.dir / "told.jsonl").write_text(lines(told), encoding="utf-8")
        (self.dir / "plain.jsonl").write_text(lines(TRACE), encoding="utf-8")
        code, out, err = self.scan(str(self.dir))
        self.assertEqual((code, err), (0, ""))
        checks = {(x.split()[0], x.split()[2]) for x in out.splitlines()[1:-2] if len(x.split()) > 2}
        self.assertIn(("giveup.csv", "giveup"), checks)
        self.assertIn(("told.jsonl", "giveup"), checks)
        self.assertNotIn(("plain.jsonl", "giveup"), checks)
        self.assertIn("quietly given up 71 of 400 (17.8%)", out)
        alone = run("giveup", str(S / "giveup.csv"), "--json")[1]
        self.assertEqual(json.loads(alone)["quiet"], 71)

    def test_exit_codes(self):
        d = self.folder()
        self.assertEqual(self.scan(str(d))[0], 0)
        self.assertEqual(self.scan(str(d), "--gate")[0], 1)
        self.assertEqual(self.scan(str(S / "labels_rubric_judge.csv"), "--gate")[0], 0)
        mixed = self.dir / "mixed"
        mixed.mkdir()
        shutil.copy(S / "labels_rubric_judge.csv", mixed / "judge.csv")
        (mixed / "once.csv").write_text("task,passed\nA,1\n", encoding="utf-8")
        code, out, _ = self.scan(str(mixed))
        self.assertEqual(code, 0)
        self.assertIn("once.csv", out)
        self.assertIn("1 could not run", out)
        self.assertEqual(out.splitlines()[-1], "verdict: THE 1 CHECK THAT RAN PASSED, 1 COULD NOT RUN")
        code, out, _ = self.scan(str(mixed), "--gate")
        self.assertEqual(code, 1)
        self.assertIn("With --gate each one counts as a fail", out)
        self.assertFalse(json.loads(self.scan(str(mixed), "--json")[1])["ok"])
        empty = self.dir / "empty"
        empty.mkdir()
        (empty / "notes.txt").write_text("hello\n", encoding="utf-8")
        code, out, _ = self.scan(str(empty))
        self.assertEqual(code, 2)
        self.assertIn("0 checks ran", out)
        self.assertIn("verdict: NOTHING COULD BE CHECKED", out)
        code, _, err = self.scan(str(self.dir / "missing"))
        self.assertEqual(code, 2)
        self.assertIn("no such file or folder", err)

    def test_recursive_and_order(self):
        d = self.folder()
        _, out, _ = self.scan(str(d), "--recursive", "--json")
        names = [f["file"] for f in json.loads(out)["files"]]
        self.assertIn("sub/deep.csv", names)
        self.assertEqual(names, sorted(names))
        self.assertEqual(self.scan(str(d))[1], self.scan(str(d))[1])

    def test_nothing_written_to_the_folder(self):
        d = self.folder()
        before = sorted(p.name for p in d.rglob("*"))
        self.scan(str(d))
        self.assertEqual(sorted(p.name for p in d.rglob("*")), before)
        self.assertTrue((ROOT / "trustlayer_evals" / "scan.py").is_file())


if __name__ == "__main__":
    unittest.main()
