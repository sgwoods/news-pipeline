"""The newsletter and the podcast are scored and goaled separately on the hub page (Steven, 12-15: "focusing not only
on podcast quality but newsletter quality too - related but not identical")."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import hubquality as hq

S = {k: 6 for k in ("selection", "accuracy", "depth", "timeliness", "structure", "opinion", "distinct", "writing",
                    "tone", "production")}


class Products(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "data" / "critic").mkdir(parents=True)
        (self.root / "docs" / "public").mkdir(parents=True)
        (self.root / hq.TIMELINE).write_text(
            "goals:\n  - {metric: newsletter, target: 55, hold: 2, text: Newsletter 55+}\n"
            "  - {metric: podcast, target: 56, hold: 2, text: Podcast 56+}\n")
        for day, w, pod in (("2026-12-05", 55.7, 55.2), ("2026-12-12", 56.0, 55.9)):
            (self.root / "data" / "critic" / f"{day}.json").write_text(json.dumps(
                {"ours": {"overall": round((w + pod) / 2, 1), "written_overall": w, "podcast_overall": pod},
                 "shows": [{"scores": S}]}))

    def test_scores_and_goals_per_product(self):
        page = hq.section(self.root)
        self.assertIn("newsletter <b>56.0</b>, podcast <b>55.9</b>", page)
        self.assertIn("Newsletter 55+</b>, held 2 weeks <span class=\"hq-tag\">Met: held 2 weeks", page)
        self.assertIn("Podcast 56+</b>, held 2 weeks <span class=\"hq-tag\">Not yet: 55.9 now", page)

    def test_checks_are_labelled_by_product(self):
        self.assertEqual(hq.product("Episode length"), "Podcast")
        self.assertEqual(hq.product("Written words"), "Newsletter")
        self.assertEqual(hq.product("Figures in no source (cut before sending, or flagged)"), "Both")


if __name__ == "__main__":
    unittest.main()
