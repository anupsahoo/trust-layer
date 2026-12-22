"""Edition 26: giveup --handoff-age reads the same numbers the simulation published.
The simulation itself runs in CI from its folder, with --check against published.json, as every edition does.
Run from the repo root:  python3 -m unittest discover -s tests
"""
from __future__ import annotations

import csv
import json
import math
import unittest

from test_check import ROOT, run
from trustlayer_evals.checks.giveup import NOBODY, giveup_numbers, p95

FOLDER = ROOT / "editions" / "tl-26-handoff"
PUBLISHED = json.loads((FOLDER / "published.json").read_text(encoding="utf-8"))
SETUPS = ("queue", "first", "owner", "alert", "backpressure")
BAR = 24


def rows(setup: str) -> list[dict]:
    with open(FOLDER / f"tickets_{setup}.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Edition26(unittest.TestCase):
    def test_the_check_gives_the_published_numbers(self):
        for s in SETUPS:
            x = PUBLISHED[s]
            r = giveup_numbers(str(FOLDER / f"tickets_{s}.csv"), BAR)
            self.assertEqual((r["n"], r["handoffs"], r["handoffs_in_time"], r["handoffs_late"], r["handoffs_never"]),
                             (x["tickets"], x["handoffs"], x["in_time"], x["late"], x["never"]), s)
            self.assertEqual((r["picked_up_median_hours"], r["picked_up_p95_hours"]), (x["median_hours"], x["p95_hours"]), s)
            self.assertEqual((r["quiet"], r["quiet_share"], r["told_stopped"]), (x["quiet"], x["quiet_share"], 0), s)
            self.assertEqual(r["reasons"][NOBODY], x["quiet"], s)    # every ticket the agent kept was finished
            self.assertEqual(r["finished"] + r["handed_over"] + r["told_stopped"] + r["quiet"], x["tickets"], s)

    def test_p95_is_nearest_rank_on_the_edition(self):
        for s in SETUPS:
            ages = sorted(float(r["picked_up_hours"]) for r in rows(s) if r["picked_up_hours"])
            self.assertEqual(p95(ages), ages[math.ceil(0.95 * len(ages)) - 1], s)
            self.assertEqual(p95(ages), PUBLISHED[s]["p95_hours"], s)

    def test_same_arrivals_and_handoffs_in_every_setup(self):
        first = [(r["task"], r["arrived"], r["outcome"]) for r in rows("queue")]
        for s in SETUPS[1:]:
            self.assertEqual([(r["task"], r["arrived"], r["outcome"]) for r in rows(s)], first, s)
    def test_backpressure_changes_what_the_customer_knows_not_the_queue(self):
        same = ("in_time", "late", "never", "median_hours", "p95_hours", "p95_all_hours", "quiet")
        self.assertEqual([PUBLISHED["queue"][k] for k in same], [PUBLISHED["backpressure"][k] for k in same])
        q, b = rows("queue"), rows("backpressure")
        self.assertEqual([r["picked_up_hours"] for r in q], [r["picked_up_hours"] for r in b])
        told = [r for r in b if r["told_wait_hours"]]
        self.assertEqual(len(told), PUBLISHED["backpressure"]["told_wait"])
        self.assertEqual({r["told"] for r in told}, {"handoff"})      # told the wait and handed over: not told it stopped
        self.assertEqual(giveup_numbers(str(FOLDER / "tickets_backpressure.csv"), BAR)["told_stopped"], 0)

    def test_typical_seed_littles_law_and_prices(self):
        self.assertEqual(PUBLISHED["seeds_100"]["typical_seed"], 26)
        self.assertEqual(PUBLISHED["seeds_100"]["queue"]["quiet"]["median"], 41)
        for s in SETUPS:
            q = PUBLISHED[s]["little"]
            self.assertTrue(q["holds"], s)
            self.assertAlmostEqual(q["queue_length"], q["arrival_rate"] * q["wait_hours"], places=4)
        q = PUBLISHED["queue"]
        self.assertEqual((q["pages"], q["reassigned"], q["told_wait"], q["lead_hours"]), (0, 0, 0, 0))
        self.assertEqual((q["late_at_weekend"], q["late"] + q["never"]), (41, 42))
        self.assertGreater(PUBLISHED["alert"]["lead_hours"], 0)
        self.assertGreater(PUBLISHED["alert"]["pages"], 0)
        self.assertGreater(PUBLISHED["owner"]["reassigned"], 0)
        self.assertGreater(PUBLISHED["backpressure"]["told_wait"], 0)

    def test_owner_against_the_first_control(self):
        x = PUBLISHED["seeds_100"]
        self.assertEqual(x["first"]["vs_first"], {"median": 0, "min": 0, "max": 0, "better": 0, "same": 100, "worse": 0})
        self.assertEqual((x["owner"]["vs_first"]["worse"], x["owner"]["vs_first"]["better"]), (98, 2))
        self.assertEqual([x[s]["seeds_over_bar"] for s in SETUPS], [52, 3, 24, 0, 52])
        for s in SETUPS:
            self.assertGreaterEqual(x[s]["p95_gap_hours"]["max"], 0, s)

    def test_without_the_flag_every_handoff_is_handed_over(self):
        r = giveup_numbers(str(FOLDER / "tickets_queue.csv"))
        self.assertEqual((r["handed_over"], r["quiet"]), (PUBLISHED["queue"]["handoffs"], 0))
        code, out, _ = run("giveup", str(FOLDER / "tickets_queue.csv"), "--handoff-age", "24", "--gate")
        self.assertEqual(code, 1)        # 2.1% quietly given up, over the 2% bar
        self.assertIn("handed over, nobody picked it up", out)
        self.assertEqual(run("giveup", str(FOLDER / "tickets_owner.csv"), "--handoff-age", "24", "--gate")[0], 0)
        self.assertEqual(run("giveup", str(FOLDER / "tickets_queue.csv"), "--handoff-age", "24"),
                         run("giveup", str(FOLDER / "tickets_queue.csv"), "--handoff-age", "24"))


if __name__ == "__main__":
    unittest.main()
