"""The X account cap applies after source_decisions.yaml (12-15): paused accounts no longer take slots, so accounts
added later in x.yaml are still read."""
import tempfile
import unittest
from pathlib import Path

from pipeline import xsource


class CapAfterPauses(unittest.TestCase):
    def test_paused_accounts_free_their_slots(self):
        root = Path(tempfile.mkdtemp())
        (root / "x.yaml").write_text("max_accounts: 2\ninstances: []\naccounts:\n"
                                     "  - {handle: alpha1, name: Source A}\n  - {handle: beta2, name: Source B}\n"
                                     "  - {handle: gamma3, name: Source C}\n")
        (root / "source_decisions.yaml").write_text(
            "decisions:\n- {source: Source A, channel: X, handle: alpha1, cadence: paused, by: Steven}\n")
        self.assertEqual([a["handle"] for a in xsource.load_x(root)["accounts"]], ["alpha1", "beta2"])
        self.assertEqual(len(xsource.load_x(root, capped=False)["accounts"]), 3)
        import logging
        from unittest import mock
        (root / "x.yaml").write_text((root / "x.yaml").read_text().replace("instances: []", "instances: [http://127.0.0.1:9]"))
        urls = []

        def probe(client, inst, handle):
            urls.append(handle)
            return True, []
        with mock.patch.object(xsource, "probe", side_effect=probe):
            xsource.fetch(root, {}, "r1", logging.getLogger("t"), client=mock.Mock())
        asked = " ".join(urls)
        self.assertNotIn("alpha1", asked)                  # paused
        self.assertIn("gamma3", asked)                     # third in x.yaml, inside the cap once alpha1 is paused


if __name__ == "__main__":
    unittest.main()
