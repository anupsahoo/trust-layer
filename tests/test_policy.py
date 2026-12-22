"""trustlayer.json: one policy file with every bar and the release checklist (spec/policy-v1.md).
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import check  # noqa: E402
from trustlayer_evals import policy  # noqa: E402
from trustlayer_evals.common import BadInput  # noqa: E402

S = ROOT / "samples"


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = check.main(list(argv))
    return code, out.getvalue(), err.getvalue()


@contextlib.contextmanager
def inside(folder: str):
    before = os.getcwd()
    os.chdir(folder)
    try:
        yield
    finally:
        os.chdir(before)


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def write(self, data, name: str = "trustlayer.json") -> str:
        path = Path(self.dir.name) / name
        path.write_text(data if isinstance(data, str) else json.dumps(data, indent=2), encoding="utf-8")
        return str(path)


class Load(Files):
    def test_reads_bars_and_items(self):
        p = policy.load(self.write({"version": 1, "bars": {"passk": {"k": 5, "bar": 0.8}, "calibrate": {"bar": 12}},
                                    "items": [{"item": "x", "run": ["passk", "runs.csv", "--k", 2]}]}))
        self.assertEqual(p.version, 1)
        self.assertEqual(policy.bars_for(p, "passk"), {"k": 5, "bar": 0.8})
        self.assertEqual(policy.bars_for(p, "calibrate"), {"bar": 12.0})
        self.assertIsInstance(policy.bars_for(p, "calibrate")["bar"], float)
        self.assertEqual(policy.bars_for(p, "team"), {})
        self.assertEqual(policy.bars_for(None, "passk"), {})
        self.assertEqual(p.items, [{"item": "x", "run": ["passk", "runs.csv", "--k", "2"]}])

    def test_bars_and_items_are_optional(self):
        p = policy.load(self.write({"version": 1}))
        self.assertEqual((p.bars, p.items), ({}, []))

    def test_any_flag_of_a_check_can_be_set(self):
        p = policy.load(self.write({"version": 1, "bars": {"judge": {"interval": True, "seed": 3}}}))
        self.assertEqual(policy.bars_for(p, "judge"), {"interval": True, "seed": 3})

    def test_checks_come_from_the_command_line(self):
        self.assertEqual(set(policy.checks()) >= {"passk", "judge", "effects", "team", "drift", "calibrate", "cost"}, True)
        self.assertNotIn("gate", policy.checks())
        self.assertNotIn("init", policy.checks())

    def errors(self, data) -> str:
        with self.assertRaises(BadInput) as caught:
            policy.load(self.write(data))
        return str(caught.exception)

    def test_errors_name_the_key(self):
        cases = [
            ({"version": 1, "bars": {"pask": {"k": 3}}}, "bars.pask: unknown check"),
            ({"version": 1, "bars": {"init": {}}}, "bars.init: unknown check"),
            ({"version": 1, "bars": {"passk": {"kk": 3}}}, "bars.passk.kk is not a flag of passk. It has: k, bar"),
            ({"version": 1, "bars": {"passk": {"gate": True}}}, "bars.passk.gate is not a flag of passk"),
            ({"version": 1, "bars": {"effects": {"bar": 1}}}, "It has no bars to set"),
            ({"version": 1, "bars": {"passk": {"k": 2.5}}}, "bars.passk.k must be a whole number"),
            ({"version": 1, "bars": {"passk": {"bar": "high"}}}, "bars.passk.bar must be a number"),
            ({"version": 1, "bars": {"passk": {"bar": True}}}, "bars.passk.bar must be a number"),
            ({"version": 1, "bars": {"judge": {"interval": 1}}}, "bars.judge.interval must be true or false"),
            ({"version": 1, "bars": {"passk": 3}}, "bars.passk must be an object"),
            ({"version": 1, "bars": []}, "bars must be an object"),
            ({"version": 1, "bar": {}}, "unknown key 'bar'"),
            ({"bars": {}}, "version must be the whole number 1"),
            ({"version": "1"}, "version must be the whole number 1"),
            ({"version": 2}, "version 2 is not one this tool reads"),
            ({"version": 1, "items": {}}, "items must be a list"),
            ({"version": 1, "items": [{"item": "x"}]}, "items[1] must be an object with exactly the keys item and run"),
            ({"version": 1, "items": [{"item": "x", "run": ["passk"], "why": 1}]}, "exactly the keys item and run"),
            ({"version": 1, "items": [{"item": "", "run": ["passk"]}]}, "items[1].item must be a line of text"),
            ({"version": 1, "items": [{"item": "x", "run": []}]}, "items[1].run must be a list of text"),
            ({"version": 1, "items": [{"item": "x", "run": ["gate", "a.json"]}]}, "'gate' is not a check"),
            ([], "a policy is one JSON object"),
        ]
        for data, message in cases:
            with self.subTest(message=message):
                self.assertIn(message, self.errors(data))

    def test_errors_give_the_line(self):
        text = '{\n  "version": 1,\n  "bars": {\n    "passk": {"kk": 3}\n  }\n}\n'
        self.assertIn("trustlayer.json (line 4): bars.passk.kk", self.errors(text))
        self.assertIn(", line 2: not valid JSON", self.errors('{\n  "version": 1,,\n}'))
        self.assertIn("appears twice", self.errors('{"version": 1, "version": 1}'))

    def test_missing_file(self):
        with self.assertRaises(BadInput) as caught:
            policy.load(str(Path(self.dir.name) / "nope.json"))
        self.assertIn("cannot read the policy", str(caught.exception))


class Flag(Files):
    def test_policy_bars_become_the_defaults(self):
        p = self.write({"version": 1, "bars": {"passk": {"k": 5, "bar": 0.30}}})
        self.assertEqual(run("passk", str(S / "runs.csv"), "--policy", p),
                         run("passk", str(S / "runs.csv"), "--k", "5", "--bar", "0.30"))
        code, out, _ = run("passk", str(S / "runs.csv"), "--policy", p, "--gate")
        self.assertEqual(code, 0)
        self.assertIn("pass^5 at least 30%", out)

    def test_a_flag_on_the_command_line_wins(self):
        p = self.write({"version": 1, "bars": {"passk": {"k": 5, "bar": 0.30}}})
        self.assertEqual(run("passk", str(S / "runs.csv"), "--policy", p, "--bar", "0.90", "--gate"),
                         run("passk", str(S / "runs.csv"), "--k", "5", "--bar", "0.90", "--gate"))
        self.assertEqual(run("passk", str(S / "runs.csv"), "--k", "2", "--policy", p),
                         run("passk", str(S / "runs.csv"), "--k", "2", "--bar", "0.30"))

    def test_every_check_takes_it(self):
        p = self.write({"version": 1, "bars": {"team": {"bar": 0.5}, "calibrate": {"bar": 50}, "judge": {"bar": 0.1}}})
        for name, sample in (("passk", "runs.csv"), ("judge", "labels_tone_judge.csv"), ("effects", "effects.csv"),
                             ("team", "team.csv"), ("drift", "scores.csv"), ("calibrate", "answers.csv")):
            with self.subTest(check=name):
                flags = [f"--{k}={v}" for k, v in policy.bars_for(policy.load(p), name).items()]
                self.assertEqual(run(name, str(S / sample), "--policy", p, "--gate"),
                                 run(name, str(S / sample), *flags, "--gate"))

    def test_cost_takes_its_k_and_bar_from_the_policy(self):
        p = self.write({"version": 1, "bars": {"cost": {"k": 3, "bar": 5.0}}})
        code, out, err = run("cost", str(S / "cost.csv"), "--policy", p, "--gate")
        self.assertEqual((code, out, err), run("cost", str(S / "cost.csv"), "--k", "3", "--bar", "5", "--gate"))
        self.assertEqual(code, 0)
        self.assertIn("at most 5.00   verdict: WITHIN BUDGET", out)
        self.assertEqual(run("cost", str(S / "cost.csv"), "--policy", p, "--bar", "1", "--gate")[0], 1)
        code, out, _ = run("cost", str(S / "cost.csv"), "--policy", p, "--json")
        self.assertEqual(json.loads(out)["bar"], 5.0)
        self.assertIn("bars.cost.bar must be a number",
                      self.errors_for({"version": 1, "bars": {"cost": {"bar": "cheap"}}}))

    def test_cost_gate_without_any_bar_is_still_a_usage_error(self):
        p = self.write({"version": 1, "bars": {"cost": {"k": 3}}})
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            check.main(["cost", str(S / "cost.csv"), "--policy", p, "--gate"])

    def errors_for(self, data) -> str:
        with self.assertRaises(BadInput) as caught:
            policy.load(self.write(data, "other.json"))
        return str(caught.exception)

    def test_json_shows_the_bar_from_the_policy(self):
        p = self.write({"version": 1, "bars": {"team": {"bar": 0.5}}})
        code, out, _ = run("team", str(S / "team.csv"), "--policy", p, "--json")
        self.assertEqual((code, json.loads(out)["bar"]), (0, 0.5))

    def test_a_broken_policy_stops_with_code_2(self):
        p = self.write({"version": 1, "bars": {"passk": {"kk": 3}}})
        code, out, err = run("passk", str(S / "runs.csv"), "--policy", p)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("bars.passk.kk is not a flag of passk", err)

    def test_policy_k_below_one_is_refused(self):
        p = self.write({"version": 1, "bars": {"passk": {"k": 0}}})
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            check.main(["passk", str(S / "runs.csv"), "--policy", p])


class Gate(Files):
    def test_a_list_is_unchanged(self):
        with inside(str(ROOT)):
            code, out, err = run("gate", "samples/release.json")
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines()[-1], "1 of 5 ok   verdict: STOP THE LAUNCH")

    def test_a_policy_runs_its_items_with_its_bars(self):
        items = [{"item": "passes every time", "run": ["passk", str(S / "runs.csv")]},
                 {"item": "own bar wins", "run": ["passk", str(S / "runs.csv"), "--bar", "0.99"]},
                 {"item": "judge agrees", "run": ["judge", str(S / "labels_rubric_judge.csv")]}]
        p = self.write({"version": 1, "bars": {"passk": {"bar": 0.50}}, "items": items})
        code, out, _ = run("gate", p)
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines(), ["ok           passes every time", "FAIL         own bar wins",
                                            "ok           judge agrees", "2 of 3 ok   verdict: STOP THE LAUNCH"])
        code, out, _ = run("gate", p, "--json")
        data = json.loads(out)
        self.assertEqual([i["result"] for i in data["items"]], ["ok", "FAIL", "ok"])
        self.assertEqual(data["items"][0]["run"], ["passk", str(S / "runs.csv")])

    def test_a_list_with_policy_flag_uses_its_bars(self):
        p = self.write({"version": 1, "bars": {"passk": {"bar": 0.50}}})
        lst = self.write([{"item": "passk", "run": ["passk", str(S / "runs.csv")]}], "list.json")
        self.assertEqual(run("gate", lst)[0], 1)
        self.assertEqual(run("gate", lst, "--policy", p)[0], 0)

    def test_a_policy_without_items(self):
        code, _, err = run("gate", self.write({"version": 1}))
        self.assertEqual(code, 2)
        self.assertIn("has no items", err)

    def test_no_argument_finds_trustlayer_json(self):
        with inside(self.dir.name):
            code, _, err = run("gate")
            self.assertEqual(code, 2)
            self.assertIn("no trustlayer.json in this folder", err)
            self.write({"version": 1, "bars": {"passk": {"bar": 0.5}},
                        "items": [{"item": "passes", "run": ["passk", str(S / "runs.csv")]}]})
            code, out, _ = run("gate")
        self.assertEqual((code, out.splitlines()[-1]), (0, "1 of 1 ok   verdict: CLEAR TO SHIP"))


class Init(Files):
    def test_init_policy_writes_a_valid_example_and_never_overwrites(self):
        with inside(self.dir.name):
            code, out, _ = run("init", "policy")
            self.assertEqual(code, 0)
            self.assertIn("made trustlayer.json", out)
            p = policy.load("trustlayer.json")
            self.assertEqual(policy.bars_for(p, "passk"), {"k": 3, "bar": 0.8})
            self.assertEqual([i["run"][0] for i in p.items], ["passk", "judge"])
            before = Path("trustlayer.json").read_bytes()
            self.assertEqual(run("init", "policy")[0], 2)
            self.assertEqual(Path("trustlayer.json").read_bytes(), before)
            run("init", "passk")
            run("init", "judge")
            code, out, _ = run("gate")
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines()[-1], "0 of 2 ok   verdict: STOP THE LAUNCH")


if __name__ == "__main__":
    unittest.main()
