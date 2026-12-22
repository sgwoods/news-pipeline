"""The public status page (Steven, 12-22: "1 yes 2 yes 3 yes": latest edition, reliability, accuracy, software; on
time = delivered by 07:00 ET; misses shown openly). Fixture days are the real December record: 12-08 was on the site
without an email, 12-18 the first 06:30 send (06:35:46), 11-26 delivered the next morning."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import statuspage

SHIPPED = {"2026-11-26": {"at": "2026-11-27T10:21:26", "pages": ["2026-11-26/index.html"]},
           "2026-12-17": {"at": "2026-12-17T09:20:31", "pages": ["2026-12-17/index.html"]},
           "2026-12-18": {"at": "2026-12-18T06:35:46", "pages": ["2026-12-18/index.html", "2026-12-18/deep-dive/index.html"]},
           "2026-12-19": {"at": "2026-12-19T07:12:00", "pages": ["2026-12-19/index.html"]}}


class States(unittest.TestCase):
    def test_day_states(self):
        self.assertEqual(statuspage.day_state("2026-12-18", SHIPPED["2026-12-18"])[0], "ontime")
        self.assertEqual(statuspage.day_state("2026-12-19", SHIPPED["2026-12-19"])[0], "late")
        self.assertEqual(statuspage.day_state("2026-12-17", SHIPPED["2026-12-17"])[0], "earlier")
        self.assertEqual(statuspage.day_state("2026-12-08", None, on_site=True)[0], "web")
        self.assertEqual(statuspage.day_state("2026-11-25", None)[0], "missed")
        self.assertIn("Nov 27", statuspage.day_state("2026-11-26", SHIPPED["2026-11-26"])[1])

    def test_reliability_counts_and_today_not_a_miss(self):
        r = statuspage.reliability(SHIPPED, dt.date(2026, 12, 20), on_site={"2026-12-08"})
        self.assertEqual(r["days"], 30)
        self.assertEqual(r["rows"][-1]["day"], "2026-12-19")              # 12-20 not out yet: not counted as missed
        self.assertEqual((r["judged"], r["on_time"]), (2, 1))
        self.assertEqual(r["web"], 1)
        self.assertEqual(r["deep_dives"], 1)


class Page(unittest.TestCase):
    def test_page_has_the_sections_and_nothing_private(self):
        root = Path(tempfile.mkdtemp())
        (root / "data/state").mkdir(parents=True)
        (root / "data/state/shipped.json").write_text(json.dumps(SHIPPED))
        (root / "briefings").mkdir()
        h = statuspage.page(root, {"code_repo": "sgwoods/news-pipeline"}, {"day": "2026-12-19", "title": "AI Briefing"},
                            {"episode": "15.4", "deep_dive": ""}, lambda t, b, rel, cfg: b,
                            now=dt.datetime(2026, 12, 20, 12, 0))
        for s in ("Latest edition", "Reliability, last 30 days", "Accuracy, last 30 days", "Software", "Late",
                  "07:00 ET", "class=\"sd ontime\"", "class=\"sd missed\""):
            self.assertIn(s, h)
        for s in ("subscriber", "opened", "listener", "Keychain", "127.0.0.1", "queue"):
            self.assertNotIn(s, h.lower() if s.islower() else h)


if __name__ == "__main__":
    unittest.main()
