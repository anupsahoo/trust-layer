"""Edition 26: the handoff simulation, and giveup --handoff-age reading what it writes.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest

from test_check import ROOT, run
from trustlayer_evals.checks.giveup import NOBODY, giveup_numbers, p95

FOLDER = ROOT / "editions" / "tl-26-handoff"
sys.path.insert(0, str(FOLDER))
import handoff  # noqa: E402

PUBLISHED = json.loads((FOLDER / "published.json").read_text(encoding="utf-8"))


def main(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = handoff.main(list(argv))
    return code, out.getvalue()


class Published(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out, cls.rows = handoff.results()

    def test_the_default_seed_gives_the_published_numbers(self):
        for s in handoff.SETUPS:
            self.assertEqual(json.loads(json.dumps(self.out[s])), PUBLISHED[s], s)

    def test_check_passes(self):
        code, out = main("--check")      # the 100 seeds, the typical seed and Little's law, against published.json
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("Made up: a seeded simulation. Seed 26 is a typical seed"))

    def test_the_seed_is_typical(self):
        self.assertEqual(PUBLISHED["seeds_100"]["typical_seed"], handoff.SEED)
        self.assertEqual(handoff.typical({1: 10, 2: 30, 3: 21, 4: 19}), 3)      # median 20: seeds 3 and 4 tie, 3 is lower
        self.assertEqual(handoff.typical({1: 10, 2: 30, 3: 22, 4: 19, 5: 20}), 5)   # median 20: seed 5 is on it
        self.assertEqual(handoff.typical({5: 1, 6: 3, 7: 2, 8: 2}), 7)          # median 2: 7 and 8, the lowest wins

    def test_the_check_reads_the_same_numbers(self):
        for s in handoff.SETUPS:
            x = self.out[s]
            r = giveup_numbers(str(FOLDER / f"tickets_{s}.csv"), handoff.BAR)
            self.assertEqual((r["n"], r["handoffs"], r["handoffs_in_time"], r["handoffs_late"], r["handoffs_never"]),
                             (x["tickets"], x["handoffs"], x["in_time"], x["late"], x["never"]), s)
            self.assertEqual((r["picked_up_median_hours"], r["picked_up_p95_hours"]), (x["median_hours"], x["p95_hours"]), s)
            self.assertEqual((r["quiet"], r["quiet_share"], r["told_stopped"]),
                             (x["quiet"], x["quiet_share"], x["told_stopped"]), s)
            self.assertEqual(r["reasons"][NOBODY], x["quiet"], s)
            self.assertEqual(r["finished"] + r["handed_over"] + r["told_stopped"] + r["quiet"], x["tickets"], s)

    def test_the_csv_is_what_the_code_writes(self):
        for s in handoff.SETUPS:
            text = (FOLDER / f"tickets_{s}.csv").read_text(encoding="utf-8").splitlines()
            self.assertEqual(text[0], ",".join(self.rows[s][0]), s)
            self.assertEqual(len(text) - 1, len(self.rows[s]), s)

    def test_without_the_flag_every_handoff_is_handed_over(self):
        r = giveup_numbers(str(FOLDER / "tickets_queue.csv"))
        self.assertEqual((r["handed_over"], r["quiet"]), (self.out["queue"]["handoffs"], 0))
        code, out, _ = run("giveup", str(FOLDER / "tickets_queue.csv"), "--handoff-age", "24", "--gate")
        self.assertEqual(code, 1)        # 2.1% quietly given up, over the 2% bar
        self.assertIn("handed over, nobody picked it up", out)
        self.assertEqual(run("giveup", str(FOLDER / "tickets_owner.csv"), "--handoff-age", "24", "--gate")[0], 0)


class Model(unittest.TestCase):
    def test_same_luck_in_every_setup(self):
        tickets, _ = handoff.world()
        out, rows = handoff.results()
        self.assertEqual({out[s]["handoffs"] for s in handoff.SETUPS}, {sum(t["handoff"] for t in tickets)})
        arrivals = {tuple(r["arrived"] for r in rows[s]) for s in handoff.SETUPS}
        self.assertEqual(len(arrivals), 1)
        same = ("in_time", "late", "never", "median_hours", "p95_hours")      # backpressure changes words, not the queue
        self.assertEqual([out["queue"][k] for k in same], [out["backpressure"][k] for k in same])

    def test_littles_law_and_prices(self):
        out, _ = handoff.results()
        for s in handoff.SETUPS:
            q = out[s]["little"]
            self.assertTrue(q["holds"], s)
            self.assertAlmostEqual(q["queue_length"], q["arrival_rate"] * q["wait_hours"], places=4)
        self.assertEqual((out["queue"]["pages"], out["queue"]["reassigned"], out["queue"]["told_wait"]), (0, 0, 0))
        self.assertGreater(out["alert"]["pages"], 0)
        self.assertGreater(out["owner"]["reassigned"], 0)
        self.assertGreater(out["backpressure"]["told_wait"], 0)

    def test_p95_is_the_checks_nearest_rank(self):
        for values in ([1.0], [3.0, 1.0, 2.0], [float(i) for i in range(1, 41)], [0.5] * 7 + [9.0]):
            self.assertEqual(handoff.p95(values), p95(values))

    def test_hours_keep_the_boundary(self):
        self.assertEqual(handoff.hours(24 * 60), 24.0)
        self.assertGreater(handoff.hours(24 * 60 + 1), 24)


class Commands(unittest.TestCase):
    def test_show_each_setup(self):
        for s in handoff.SETUPS:
            code, out = main("--show", s)
            self.assertEqual(code, 0, s)
            self.assertTrue(out.startswith("Made up: a seeded simulation."), s)
            self.assertIn("Little's law", out)
        self.assertIn("p95 of all minus p95 of the picked up", main("--show", "queue")[1])
        self.assertEqual(main("--show", "nothing")[0], 2)
        self.assertEqual(main("--seeds", "0")[0], 2)
        self.assertEqual(main("--seeds", "101")[0], 2)

    def test_seeds(self):
        code, out = main("--seeds", "3")
        self.assertEqual(code, 0)
        self.assertIn("on 3 seeds (1 to 3)", out)
        self.assertEqual(handoff.seeds(3)["queue"]["quiet"], handoff.seeds(3)["queue"]["quiet"])


if __name__ == "__main__":
    unittest.main()
