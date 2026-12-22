"""compare: did this release make it worse? Run from the repo root:  python3 -m unittest discover -s tests"""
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
from trustlayer_evals import policy  # noqa: E402
from trustlayer_evals.checks.compare import change_interval, compare_numbers  # noqa: E402

S = ROOT / "samples"


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = check.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Compare(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def csv(self, name: str, runs: dict[str, str], groups: dict[str, str] | None = None) -> str:
        """runs: task -> a string of 1s and 0s, one per run."""
        path = Path(self.dir.name) / name
        head = "task,group,passed" if groups else "task,passed"
        lines = [head] + [f"{t},{groups[t]},{p}" if groups else f"{t},{p}" for t, ps in runs.items() for p in ps]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def test_hand_computed_example(self):
        old = self.csv("old.csv", {"A": "111", "B": "110", "C": "100", "E": "111"})
        new = self.csv("new.csv", {"A": "110", "B": "111", "C": "010", "D": "111"})
        r = compare_numbers(old, new, k=3)
        status = {t["task"]: t["status"] for t in r["tasks_compared"]}
        self.assertEqual(status, {"A": "worse", "B": "better", "C": "same"})
        self.assertEqual((r["tasks"], r["worse"], r["better"], r["same"], r["no_longer_reliable"]), (3, 1, 1, 1, 1))
        self.assertEqual((r["only_in_old"], r["only_in_new"]), (["E"], ["D"]))
        # pass^3 is 1 only for a task that passed 3 of 3: old A, new B. pass@1 is 2/3 on both sides.
        self.assertAlmostEqual(r["old"]["pass^3"], 1 / 3)
        self.assertAlmostEqual(r["new"]["pass^3"], 1 / 3)
        self.assertAlmostEqual(r["old"]["pass@1"], 2 / 3)
        self.assertAlmostEqual(r["change"]["pass@1"], 0)
        self.assertEqual(r["verdict"], "no clear change")
        code, out, _ = run("compare", old, new)
        self.assertEqual(code, 0)
        self.assertIn("tasks that got worse: 1", out)
        self.assertRegex(out, r"\nA +3/3 +2/3   was reliable, now not\n")
        self.assertIn("only in", out)
        self.assertIn("verdict: no clear change.", out)

    def test_k_and_pass_at_1(self):
        old = self.csv("old.csv", {"A": "1111", "B": "1100"})
        new = self.csv("new.csv", {"A": "1110", "B": "1100"})
        r = compare_numbers(old, new, k=2)
        # pass^2 = C(c,2)/C(n,2): old A 6/6, B 1/6; new A 3/6, B 1/6.
        self.assertAlmostEqual(r["old"]["pass^2"], 7 / 12)
        self.assertAlmostEqual(r["new"]["pass^2"], 4 / 12)
        self.assertAlmostEqual(r["change"]["pass@1"], -1 / 8)

    def test_identical_files_no_change(self):
        code, out, _ = run("compare", str(S / "runs.csv"), str(S / "runs.csv"), "--gate", "--strict")
        self.assertEqual(code, 0)
        self.assertIn("tasks that got worse: 0", out)
        self.assertIn("+0.0 points to +0.0 points", out)
        self.assertIn("verdict: no clear change.", out)
        r = compare_numbers(str(S / "runs.csv"), str(S / "runs.csv"))
        self.assertEqual((r["tasks"], r["same"], r["interval"]), (200, 200, [0.0, 0.0]))
        self.assertAlmostEqual(r["old"]["pass^3"], check.passk_numbers(str(S / "runs.csv"), 3)["pass^3"])

    def test_seeded_and_deterministic(self):
        a = run("compare", str(S / "runs.csv"), str(S / "runs_new.csv"))
        self.assertEqual(a, run("compare", str(S / "runs.csv"), str(S / "runs_new.csv")))
        diffs = [0.5, -1.0, 0.0, -0.25, 1.0, -0.5]
        self.assertEqual(change_interval(diffs, 17), change_interval(diffs, 17))
        self.assertNotEqual(change_interval(diffs, 17), change_interval(diffs, 18))
        r = compare_numbers(str(S / "runs.csv"), str(S / "runs_new.csv"), seed=5)
        self.assertEqual(r["seed"], 5)

    def test_sample_release_is_worse(self):
        code, out, _ = run("compare", str(S / "runs.csv"), str(S / "runs_new.csv"), "--top", "3")
        self.assertEqual(code, 0)
        self.assertIn("tasks that got worse: 88, the 3 biggest drops first", out)
        self.assertIn("verdict: worse.", out)
        self.assertEqual(run("compare", str(S / "runs.csv"), str(S / "runs_new.csv"), "--gate")[0], 1)

    def test_groups(self):
        groups = {"A": "easy", "B": "easy", "C": "hard"}
        old = self.csv("old.csv", {"A": "111", "B": "111", "C": "111"}, groups)
        new = self.csv("new.csv", {"A": "111", "B": "111", "C": "000"}, groups)
        r = compare_numbers(old, new)
        self.assertEqual(list(r["groups"]), ["easy", "hard"])
        self.assertEqual((r["groups"]["easy"]["worse"], r["groups"]["hard"]["worse"]), (0, 1))
        self.assertAlmostEqual(r["groups"]["hard"]["change"]["pass^3"], -1.0)
        self.assertIn("all groups together:", run("compare", old, new)[1])
        no_groups = self.csv("plain.csv", {"A": "111", "B": "111", "C": "000"})
        self.assertNotIn("groups", compare_numbers(old, no_groups))

    def test_gate_and_strict(self):
        tasks = [f"T{i}" for i in range(10)]
        old = self.csv("old.csv", {t: "111" for t in tasks})
        new = self.csv("new.csv", {t: "000" for t in tasks})
        self.assertEqual(run("compare", old, new)[0], 0)
        self.assertEqual(run("compare", old, new, "--gate")[0], 1)
        # one reliable task slips, another improves: no clear change, so only --strict stops it
        old = self.csv("old2.csv", {"A": "111", "B": "000", "C": "110"})
        new = self.csv("new2.csv", {"A": "110", "B": "111", "C": "110"})
        self.assertEqual(compare_numbers(old, new)["verdict"], "no clear change")
        self.assertEqual(run("compare", old, new, "--gate")[0], 0)
        self.assertEqual(run("compare", old, new, "--strict")[0], 0)
        self.assertEqual(run("compare", old, new, "--gate", "--strict")[0], 1)

    def test_json(self):
        old = self.csv("old.csv", {"A": "111", "B": "110"})
        new = self.csv("new.csv", {"A": "110", "B": "110"})
        code, out, _ = run("compare", old, new, "--json")
        r = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual((r["check"], r["k"], r["seed"], r["worse"], r["ok"]), ("compare", 3, 17, 1, True))
        self.assertEqual(list(r), sorted(r))

    def test_policy_sets_k_seed_top_and_strict(self):
        self.assertIn("compare", policy.checks())
        old = self.csv("old.csv", {"A": "111", "B": "000", "C": "110"})
        new = self.csv("new.csv", {"A": "110", "B": "111", "C": "110"})
        p = Path(self.dir.name) / "trustlayer.json"
        bars = {"k": 2, "seed": 3, "top": 1, "strict": True}
        items = [{"item": "no reliable task slips", "run": ["compare", old, new]}]
        p.write_text(json.dumps({"version": 1, "bars": {"compare": bars}, "items": items}), encoding="utf-8")
        self.assertEqual(policy.bars_for(policy.load(str(p)), "compare"), bars)
        self.assertEqual(run("compare", old, new, "--policy", str(p), "--gate"),
                         run("compare", old, new, "--k", "2", "--seed", "3", "--top", "1", "--strict", "--gate"))
        self.assertEqual(run("compare", old, new, "--policy", str(p), "--gate")[0], 1)
        code, out, _ = run("gate", str(p))
        self.assertEqual(code, 1)
        self.assertIn("FAIL         no reliable task slips", out)
        p.write_text(json.dumps({"version": 1, "bars": {"compare": {"seed": 3}}, "items": items}), encoding="utf-8")
        self.assertEqual(run("gate", str(p))[0], 0)
        p.write_text(json.dumps({"version": 1, "bars": {"compare": {"bar": 0.5}}}), encoding="utf-8")
        code, _, err = run("compare", old, new, "--policy", str(p))
        self.assertEqual(code, 2)
        self.assertIn("bars.compare.bar is not a flag of compare", err)

    def test_reads_json_lines(self):
        path = Path(self.dir.name) / "new.jsonl"
        path.write_text("".join(json.dumps({"task": t, "passed": True}) + "\n" for t in "AB" for _ in range(3)),
                        encoding="utf-8")
        old = self.csv("old.csv", {"A": "111", "B": "100"})
        self.assertEqual(compare_numbers(old, str(path))["better"], 1)

    def test_bad_input(self):
        good = self.csv("good.csv", {"A": "111"})
        bad = Path(self.dir.name) / "bad.csv"
        bad.write_text("task,result\nA,1\n", encoding="utf-8")
        code, _, err = run("compare", good, str(bad))
        self.assertEqual(code, 2)
        self.assertIn("Missing: passed", err)
        self.assertIn("trustlayer-evals init passk", err)
        code, _, err = run("compare", good, self.csv("short.csv", {"A": "11"}))
        self.assertEqual(code, 2)
        self.assertIn("needs at least 3 runs", err)
        self.assertEqual(run("compare", good, self.csv("short.csv", {"A": "11"}), "--k", "2")[0], 0)
        code, _, err = run("compare", good, self.csv("other.csv", {"B": "111"}))
        self.assertEqual(code, 2)
        self.assertIn("no task is in both", err)
        self.assertEqual(run("compare", good, str(Path(self.dir.name) / "missing.csv"))[0], 2)
        code, _, err = run("compare", good, self.csv("maybe.csv", {"A": "11x"}))
        self.assertEqual(code, 2)
        self.assertIn("cannot read 'x'", err)


if __name__ == "__main__":
    unittest.main()
