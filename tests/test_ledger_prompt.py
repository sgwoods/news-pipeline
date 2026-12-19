"""The editor sees what earlier editions already said about today's entities (Steven, 12-15: ledger flags into the
editorial prompt, "all recommended"): only the edition's own past, never later days."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import editorial, ledger


class LedgerPrompt(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        d = self.root / ledger.DIR
        d.mkdir(parents=True)
        rows = [{"day": "2026-12-09", "rev": 1, "entity": "Company A", "sentence": "Company A raised $64M in a Series A.",
                 "pred": "money:raise", "value": 64e6},
                {"day": "2026-12-14", "rev": 1, "entity": "Company A", "sentence": "Company A opened a second lab.",
                 "pred": "status", "value": "open"},
                {"day": "2026-12-09", "rev": 1, "entity": "Company B", "sentence": "Company B shut down.",
                 "pred": "status", "value": "shut"}]
        (d / "claims.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        (d / "days.json").write_text(json.dumps({"2026-12-09": 1, "2026-12-14": 1}))

    def test_only_entities_in_todays_stories_and_only_earlier_days(self):
        b = ledger.prompt_block(self.root, "Today: Company A expands.", "2026-12-12")
        self.assertIn("2026-12-09 · Company A: Company A raised $64M in a Series A.", b)
        self.assertNotIn("second lab", b)                  # 12-14 is after the edition's day
        self.assertNotIn("Company B", b)                   # not in today's stories
        self.assertEqual(ledger.prompt_block(self.root, "Nothing related.", "2026-12-12"), "")

    def test_switch(self):
        self.assertEqual(editorial._ledger_block({"ledger": {"prompt": False}}, ["Company A"]), "")


if __name__ == "__main__":
    unittest.main()
