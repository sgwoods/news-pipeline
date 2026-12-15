"""Slack channel names and ids never reach the public site (12-15: the private links channel and its id were on
the releases page and the hub page, through CHANGELOG)."""
import tempfile
import unittest
from pathlib import Path

from pipeline import publish

CFG = """slack:
  channel: channel-b
  post:
    channel: channel-a
    channel_id: C0EXAMPLEC
  channels:
    - channel: channel-b
      channel_id: C0EXAMPLEA
"""


class SlackTerms(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "config.yaml").write_text(CFG, "utf-8")
        self.site = self.root / "site"
        (self.site / "releases").mkdir(parents=True)

    def test_terms_come_from_config(self):
        self.assertEqual(publish.slack_terms(self.root), ["C0EXAMPLEA", "C0EXAMPLEC", "channel-a", "channel-b"])

    def test_a_channel_name_or_id_on_a_page_fails_the_scan(self):
        (self.site / "releases" / "index.html").write_text(
            "<li>Slack: #channel-b is read by the AI Briefing bot (id C0EXAMPLEA)</li>", "utf-8")
        self.assertTrue(any("Slack channel" in x for x in publish.scan_site(self.root, self.site)))

    def test_generic_wording_passes(self):
        (self.site / "releases" / "index.html").write_text(
            "<li>Slack: the links channel is read by the AI Briefing bot</li>", "utf-8")
        self.assertFalse([x for x in publish.scan_site(self.root, self.site) if "Slack channel" in x])


if __name__ == "__main__":
    unittest.main()
