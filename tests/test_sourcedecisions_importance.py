"""Important sources (Steven, 12-15: Mollick; the accounts Noah selected) are never proposed for pausing or slowing,
and the private `selected_by` note survives a rewrite of the register but is never exported."""
import tempfile
import unittest
from pathlib import Path

from pipeline import sourcedecisions as sd


class Importance(unittest.TestCase):
    def test_kept_through_load_and_save(self):
        root = Path(tempfile.mkdtemp())
        (root / sd.FILE).write_text("decisions:\n- {source: Ethan Mollick, channel: X, handle: emollick, cadence: daily,"
                                    " importance: high, selected_by: Steven, category: workflow adoption, by: Steven}\n")
        e = sd.load(root)
        self.assertEqual((e[0]["importance"], e[0]["selected_by"], e[0]["category"]), ("high", "Steven", "workflow adoption"))
        sd.save(root, e)
        self.assertEqual(sd.load(root)[0]["importance"], "high")

    def test_never_re_proposed(self):
        entries = [sd.normalize({"source": "Ethan Mollick", "channel": "X", "handle": "emollick", "cadence": "daily",
                                 "importance": "high", "by": "proposed"})]
        rep = {"rows": [{"name": "Ethan Mollick", "channel": "X", "urls": {}, "handles": {"emollick"}, "tier": "quiet",
                         "fetched": 90, "kept": 0, "placed": {}, "dives": 0, "used_days": 0,
                         "why": "90 fetched, none kept by the filter", "proposal": "candidate to drop"}]}
        self.assertEqual(sd.propose(rep, tempfile.mkdtemp(), entries=entries), [])
        entries[0]["importance"] = ""                     # the same row without the flag would be paused
        self.assertEqual([x["cadence"] for x in sd.propose(rep, tempfile.mkdtemp(), entries=entries)], ["paused"])

    def test_register_is_never_exported(self):
        try:
            from pipeline import export
        except ImportError:
            self.skipTest("pipeline/export.py is private (not in the public export)")
        self.assertIn("source_decisions.yaml", export.NEVER)


if __name__ == "__main__":
    unittest.main()
