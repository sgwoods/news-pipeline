"""2026-12-12: x.yaml `skip:` handles are never fetched, whether listed in accounts or coming from an X list."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import xsource


class Skip(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "x.yaml").write_text(
            "instances: [https://nitter.net]\nlists: [AI Realists]\n"
            "accounts:\n  - {handle: karpathy, name: Andrej Karpathy, tier: follow closely}\n"
            "  - {handle: '@JPineau1', name: Joelle Pineau, tier: follow}\n"
            "skip:\n  - jpineau1\n  - {handle: '@M_Older', note: no posts to a logged-out reader}\n"
            "  - '@per_anders'\n", "utf-8")
        (self.root / "data" / "state").mkdir(parents=True)
        (self.root / xsource.LISTS).write_text(json.dumps({"lists": [
            {"name": "AI Realists", "members": [{"handle": "m_older"}, {"handle": "Per_Anders"},
                                                 {"handle": "GaryMarcus"}]}]}), "utf-8")

    def test_skipped_handles_are_dropped_from_accounts_and_lists(self):
        x = xsource.load_x(self.root)
        self.assertEqual([a["handle"] for a in x["accounts"]], ["karpathy", "GaryMarcus"])
        self.assertEqual(x["skip"], ["jpineau1", "m_older", "per_anders"])

    def test_no_skip_key_changes_nothing(self):
        (self.root / "x.yaml").write_text("instances: [https://nitter.net]\n"
                                          "accounts:\n  - {handle: karpathy}\n  - {handle: jpineau1}\n", "utf-8")
        x = xsource.load_x(self.root)
        self.assertEqual([a["handle"] for a in x["accounts"]], ["karpathy", "jpineau1"])
        self.assertEqual(x["skip"], [])

    def test_skipped(self):
        self.assertEqual(xsource.skipped({"skip": ["@A_b", {"handle": "C"}, {"note": "x"}, "", None]}), {"a_b", "c"})


if __name__ == "__main__":
    unittest.main()
