"""12-24: the word cap kept emptying Worth knowing when five Must reads ran long (two ships stopped at the compare:
"Worth knowing empty"). The cap now keeps at least 2 Worth knowing items, as editorial.fit already did, and the
long-Must-read trim (optional lines first) takes the rest. Steven, 12-24: "go ahead"."""
import unittest

from pipeline import written
from tests.test_written import MUST, WORTH6, WORTH7, TOP, edition


def worth_count(md: str) -> int:
    sec = md.split("## Worth knowing", 1)[1].split("\n## ", 1)[0]
    return sum(1 for ln in sec.splitlines() if ln.startswith("- "))


class WorthFloor(unittest.TestCase):
    def test_floor_matches_editorial_fit(self):
        self.assertEqual(written.FLOOR["worth"], 2)

    def test_worth_never_goes_below_two_even_when_far_over(self):
        md = edition(must=5, brief=3, worth6=1)
        out, st = written.enforce_cap(md, 50)                         # unreachable: everything but the floors
        self.assertEqual(worth_count(out), 2)
        self.assertIn(WORTH7, out)
        self.assertIn(WORTH6, out)
        self.assertNotIn("## In brief", out)                          # In brief still goes first, all of it
        self.assertGreater(st["over_by"], 0)
        self.assertEqual(out.count(MUST), 5)
        self.assertIn(TOP, out)

    def test_extra_worth_items_above_the_floor_still_go(self):
        md = edition(brief=0, worth6=3)                              # 4 items: 6, 6, 6, 7
        out, st = written.enforce_cap(md, len(md.split()) - 15)
        self.assertNotIn(WORTH7, out)
        self.assertEqual(worth_count(out), 3)
        self.assertEqual([t["n"] for t in st["trimmed"]], [7])

    def test_finish_logs_no_worth_cut_at_the_floor(self):
        logs = []
        md = edition(must=5, brief=0, worth6=1)
        written.finish(md, 50, logs.append)
        self.assertFalse(any("left out Worth knowing" in m for m in logs))


if __name__ == "__main__":
    unittest.main()
