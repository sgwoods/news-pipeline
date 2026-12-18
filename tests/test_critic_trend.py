"""The critic's reliability / show-quality split and the trailing 4-week trend (docs/CRITIC.md "Trend reporting")."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import critic

DIMS = [k for k, _, _ in critic.DIMS]


def rec(date, timeliness, rest, shows=True):
    """A critic record: TIMELINESS for Timeliness & cadence, REST for the other nine (synthetic numbers)."""
    scores = {k: (timeliness if k == "timeliness" else rest) for k in DIMS}
    w = {"date": date, "ours": {"scores": scores}, "suggestions": []}
    if shows:   # real benchmark show names (docs/CRITIC.md), synthetic scores
        w["shows"] = [{"name": n, "episode": "", "date": date, "link": "", "scores": {k: v for k in DIMS}}
                      for n, v in (("Stratechery", 8), ("Latent Space", 6))]
    return w


class Pillars(unittest.TestCase):
    def test_split_and_rescaled_weights(self):
        p = critic.pillars(rec("2026-12-12", 3.5, 6.0))
        self.assertEqual(p["reliability"], 35.0)
        self.assertEqual(p["quality"], 60.0)
        self.assertNotIn("overall", critic.PILLARS)
        self.assertEqual(set(critic.PILLARS["quality"]) | {"timeliness"}, set(DIMS))

    def test_overall_is_the_blend_of_the_two(self):
        scores = dict(zip(DIMS, [6, 5, 6.5, 3.5, 5.25, 6.5, 6.75, 5.75, 6.5, 4.25]))
        r = {"date": "2026-12-12", "ours": {"scores": scores}}
        p = critic.pillars(r)
        self.assertEqual(p["overall"], critic.overall(scores))
        self.assertAlmostEqual(0.1 * p["reliability"] + 0.9 * p["quality"], p["overall"], delta=0.1)

    def test_stored_overall_is_reported_as_is(self):
        r = rec("2026-12-12", 5, 5)
        r["ours"]["overall"] = 49.9
        self.assertEqual(critic.pillars(r)["overall"], 49.9)

    def test_missing_characteristic_is_left_out_not_zero(self):
        r = rec("2026-12-12", 4, 7)
        del r["ours"]["scores"]["timeliness"]
        p = critic.pillars(r)
        self.assertIsNone(p["reliability"])
        self.assertEqual(p["quality"], 70.0)


class Trend(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def write(self, w):
        """A past record as written before the split: overall scores, no pillars on it."""
        w["ours"]["overall"] = critic.overall(w["ours"]["scores"])
        for s in w.get("shows", []):
            s["overall"] = critic.overall(s["scores"])
        d = self.root / critic.DIR
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{w['date']}.json").write_text(json.dumps(w), "utf-8")

    def test_mean_of_the_weeks_in_the_window_skipping_a_missing_week(self):
        for date, t in (("2026-11-14", 8), ("2026-11-21", 6), ("2026-12-05", 4), ("2026-12-12", 2)):
            self.write(rec(date, t, 6))                    # no run on 2026-11-28
        t = critic.trend(self.root)
        self.assertEqual(t["weeks"], ["2026-11-21", "2026-12-05", "2026-12-12"])
        self.assertEqual(t["reliability"], 40.0)           # (60 + 40 + 20) / 3, the gap not counted as 0
        self.assertEqual(t["quality"], 60.0)
        t = critic.trend(self.root, date="2026-11-21")
        self.assertEqual(t["weeks"], ["2026-11-14", "2026-11-21"])
        self.assertEqual(t["reliability"], 70.0)
        self.assertEqual(critic.trend(self.root, weeks=1)["weeks"], ["2026-12-12"])

    def test_no_records(self):
        self.assertEqual(critic.trend(self.root), {"reliability": None, "quality": None, "overall": None, "weeks": []})

    def test_save_puts_pillars_and_trend_on_the_record_only(self):
        self.write(rec("2026-12-05", 6, 6))
        before = (self.root / critic.DIR / "2026-12-05.json").read_text("utf-8")
        critic.save(self.root, rec("2026-12-12", 2, 6))
        saved = json.loads((self.root / critic.DIR / "2026-12-12.json").read_text("utf-8"))
        self.assertEqual(saved["ours"]["pillars"], {"reliability": 20.0, "quality": 60.0, "overall": 56.0})
        self.assertEqual(saved["ours"]["trend"]["weeks"], ["2026-12-05", "2026-12-12"])
        self.assertEqual(saved["ours"]["trend"]["reliability"], 40.0)
        self.assertEqual((self.root / critic.DIR / "2026-12-05.json").read_text("utf-8"), before)

    def test_email_shows_this_week_beside_the_trend(self):
        self.write(rec("2026-12-05", 6, 6))
        critic.save(self.root, rec("2026-12-12", 2, 6))
        m = critic.render(self.root)
        self.assertIn("Reliability and show quality", m["html"])
        self.assertLess(m["html"].index("Reliability and show quality"),
                        m["html"].index("How we stack up, by characteristic"))
        self.assertIn("4-week trend", m["html"])
        self.assertIn("Reliability (timeliness & cadence): 20.0 this week, 40.0 4-week trend", m["text"])
        self.assertIn("Show quality (the other nine): 60.0 this week, 60.0 4-week trend", m["text"])
        self.assertIn("Combined (overall): 56.0 this week, 58.0 4-week trend", m["text"])
        self.assertIn("-20.0", m["html"])
        old = critic.render(self.root, "2026-12-05")
        self.assertIn("Reliability (timeliness & cadence): 60.0 this week, 60.0 4-week trend", old["text"])


if __name__ == "__main__":
    unittest.main()
