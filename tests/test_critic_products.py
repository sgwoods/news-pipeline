"""The weekly critic reports the newsletter and the podcast apart, this week and as a 4-week trend (Steven, 12-15:
"newsletter quality too - related but not identical")."""
import unittest

from pipeline import critic

S = {k: 6 for k, _, _ in critic.DIMS}


def rec(day, w, p):
    return {"date": day, "ours": {"scores": S, "overall": 60.0, "written_overall": w, "podcast_overall": p}}


class Products(unittest.TestCase):
    def test_this_week_and_trend(self):
        recs = [rec("2026-11-21", 65.3, 63.3), rec("2026-12-05", 55.7, 55.2), rec("2026-12-12", 56.0, 55.9)]
        self.assertEqual(critic.products(recs[-1]), {"newsletter": 56.0, "podcast": 55.9})
        self.assertEqual(critic.product_trend(recs, "2026-12-12"), {"newsletter": 59.0, "podcast": 58.1})
        html, text = critic.chart_pillars(recs[-1], recs)
        self.assertIn("  Newsletter (written edition): 56.0 this week, 59.0 4-week trend", text)
        self.assertIn("  Podcast (audio): 55.9 this week, 58.1 4-week trend", text)

    def test_records_without_product_scores_add_no_rows(self):
        old = {"date": "2026-10-31", "ours": {"scores": S, "overall": 69.6}}
        _, text = critic.chart_pillars(old, [old])
        self.assertFalse(any("Newsletter" in t for t in text))


if __name__ == "__main__":
    unittest.main()
