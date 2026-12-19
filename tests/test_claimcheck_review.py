"""Claim-check changes go to Steven in the takes email (12-18): data/audit/DAY-claimcheck.json -> fact-check items
"keep the change" / "go back to the original wording", and B restores the original line."""
import tempfile
import unittest
from pathlib import Path

from pipeline import claimcheck, factopts

BEFORE = "- **Nvidia** reported $57 billion in quarterly revenue, up 80% from a year earlier."
AFTER = "- **Nvidia** reported $57 billion in quarterly revenue, up 62% from a year earlier."


class Review(unittest.TestCase):
    def test_saved_lines_become_fixed_items(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            claimcheck.save(root, "2026-12-18", {"lines": [{"before": BEFORE, "after": AFTER, "kind": "rewritten",
                                                           "why": "source says 62%"}]})
            its = factopts.items(root, "2026-12-18")
            self.assertEqual(len(its), 1)
            it = its[0]
            self.assertEqual((it["id"], it["kind"], it["rec"]), ("F1", "fixed", "A"))
            self.assertEqual([o[0] for o in it["options"]], ["A", "B"])
            self.assertIn("claim check (rewritten)", it["why"])
            md, done = factopts._replace_in_md("x\n" + AFTER + "\ny", it["after_md"], "", it["before_md"])
            self.assertTrue(done)
            self.assertIn(BEFORE, md)

    def test_no_file_no_items(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(claimcheck.load(Path(d), "2026-12-18"), {})
            self.assertEqual(factopts.items(Path(d), "2026-12-18"), [])


if __name__ == "__main__":
    unittest.main()
