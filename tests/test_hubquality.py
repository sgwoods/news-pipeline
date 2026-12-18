"""The hub page's quality story (Steven, 12-15): our weekly critic score against the field median, never another
show by name or score; goals stated; what changed and when it was or will be fixed; the daily checks."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import hubquality as hq

SCORES = lambda v: {k: v for k in ("selection", "accuracy", "depth", "timeliness", "structure", "opinion",  # noqa: E731
                                   "distinct", "writing", "tone", "production")}
TIMELINE = """strategy: Reliability first, then accuracy, then craft.
goals:
  - {metric: critic, target: 55, hold: 2, set: 2026-12-12, text: "Weekly critic score 55+"}
  - {metric: critic, target: 65, hold: 2, set: 2026-12-12, text: "Weekly critic score 65+"}
events:
  - {date: 2026-12-01, kind: problem, text: "Network outages on five mornings.", fixed: "fixed in v0.2.64 (12-13)"}
  - {date: 2026-12-13, kind: fix, text: "v0.2.64: the run waits out outages."}
roadmap:
  - area: Accuracy
    items:
      - {text: "A cross-day ledger", status: planned, when: "January"}
misses:
  "Written words": "word cap, v0.2.67 (12-15)"
"""


class HubQuality(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "data" / "critic").mkdir(parents=True)
        (self.root / "data" / "quality").mkdir(parents=True)
        (self.root / "docs" / "public").mkdir(parents=True)
        (self.root / hq.TIMELINE).write_text(TIMELINE, "utf-8")
        for day, ours, field in (("2026-12-05", 55.5, (5, 6, 7, 8)), ("2026-12-12", 56.0, (5, 7, 7, 8))):
            (self.root / "data" / "critic" / f"{day}.json").write_text(json.dumps(
                {"ours": {"overall": ours}, "shows": [{"name": "Stratechery", "scores": SCORES(v)} for v in field]}))
        for day, passed in (("2026-12-13", 11), ("2026-12-14", 15)):
            (self.root / "data" / "quality" / f"{day}.json").write_text(json.dumps(
                {"day": day, "passed": passed, "total": 15,
                 "checks": [{"label": "Written words", "ok": passed == 15}, {"label": "Privacy gate", "ok": True}]}))

    def test_field_median_and_rank_only(self):
        w = hq.weekly(self.root)
        self.assertEqual([x["date"] for x in w], ["2026-12-05", "2026-12-12"])
        self.assertEqual(w[-1]["field_median"], 70.0)
        self.assertEqual((w[-1]["rank"], w[-1]["of"]), (4, 5))   # field 50, 70, 70, 80: three above us
        page = hq.section(self.root)
        self.assertNotIn("Stratechery", page)
        self.assertIn("#4 of 5", page)
        self.assertIn("Field median 70.0", page)

    def test_goals_events_fixes_and_roadmap(self):
        page = hq.section(self.root)
        self.assertIn("Weekly critic score 65+</b>, held 2 weeks", page)
        self.assertIn("Met: held 2 weeks", page)          # 55.5 then 56.0
        self.assertIn("Not yet: 56.0 now", page)
        self.assertNotIn("2027", page)                    # levels, not dates
        self.assertIn("Network outages on five mornings.", page)
        self.assertIn("fixed in v0.2.64 (12-13)", page)
        self.assertIn("Planned · January", page)
        self.assertIn('id="roadmap"', page)

    def test_daily_checks_and_what_addresses_each_miss(self):
        page = hq.section(self.root)
        self.assertIn("every check passed on 1 of them", page)
        self.assertIn("<td>Written words</td><td>1</td><td>word cap, v0.2.67 (12-15)</td>", page)
        self.assertIn("2026-12-13: 11 of 15 checks passed. Missed: Written words", page)

    def test_effort_panel_tokens_first_estimates_marked(self):
        from pipeline import deveffort
        (self.root / deveffort.STORE).parent.mkdir(parents=True)
        (self.root / deveffort.STORE).write_text(json.dumps({"days": {
            "2026-12-14": {"tokens": 2000000, "hours": 2.0, "method": "measured"},
            "2026-12-15": {"tokens": 1000000, "hours": 1.0, "method": "measured"}}}))
        page = hq.section(self.root)
        self.assertIn('id="effort"', page)
        self.assertIn("Since the goals were set</b> (Dec 12): 3.0M tokens, 3.0 agent-hours", page)
        self.assertIn("3.0M tokens, 3.0 agent-hours (measured)", page)

    def test_nothing_measured_says_nothing(self):
        self.assertEqual(hq.section(Path(tempfile.mkdtemp())), "")


if __name__ == "__main__":
    unittest.main()
