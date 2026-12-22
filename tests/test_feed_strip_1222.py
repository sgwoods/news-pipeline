"""The podcast feed address at the top of the pages (Steven, 12-22: "I cannot find the actual XML that people should
use - this should be at the top of the pages for the briefing and deep dive"), and the hub page's "Podcast feed"
button opening the subscribe page instead of the raw XML (a browser shows it raw; Chrome dropped XSLT, 12-21)."""
import tempfile
import unittest
from pathlib import Path

from pipeline import hub, site

BASE = "https://sgwoods.github.io/ai-briefing/"


class FeedStrip(unittest.TestCase):
    def test_briefing_page_shows_the_daily_feed_with_copy(self):
        h = site._feed_strip(BASE, "../")
        self.assertIn("<code>https://sgwoods.github.io/ai-briefing/podcast.xml</code>", h)
        self.assertIn('data-copy data-url="https://sgwoods.github.io/ai-briefing/podcast.xml"', h)
        self.assertIn('href="../subscribe.html#daily-show"', h)
        self.assertNotIn('href="https://sgwoods.github.io/ai-briefing/podcast.xml"', h)   # never the raw XML

    def test_deep_dive_page_shows_the_deep_dive_feed(self):
        h = site._feed_strip(BASE, "../../", ("dive",))
        self.assertIn("<code>https://sgwoods.github.io/ai-briefing/deepdive.xml</code>", h)
        self.assertIn('href="../../subscribe.html#deep-dives"', h)
        self.assertNotIn("podcast.xml", h)

    def test_home_page_shows_both(self):
        h = site._feed_strip(BASE, "", ("daily", "dive"))
        self.assertIn("podcast.xml</code>", h)
        self.assertIn("deepdive.xml</code>", h)
        self.assertIn("The daily show", h)

    def test_hub_buttons_open_the_subscribe_page(self):
        root = Path(tempfile.mkdtemp())
        (root / "briefings" / "deepdives").mkdir(parents=True)
        (root / "briefings" / "2026-12-22.md").write_text("# x\n")
        (root / "CHANGELOG.md").write_text("# Changelog\n\n## v0.2.83-beta · 2026-12-22\n- **Sign-in watch**.\n")
        cfg = {"publish": {"repo": "sgwoods/ai-briefing", "site_url": BASE}, "code_repo": "sgwoods/news-pipeline"}
        src = {"source_commit": "b" * 40, "source_commit_at": "2026-12-22T12:00:00Z", "source_ref": "v0.2.83-beta",
               "source_dirty": False}
        pg = hub.page(hub.manifest(root, cfg, src), cfg, root)
        self.assertIn('href="https://sgwoods.github.io/ai-briefing/subscribe.html#daily-show">Podcast feed', pg)
        self.assertIn('href="https://sgwoods.github.io/ai-briefing/subscribe.html#deep-dives">Deep-dive feed', pg)
        self.assertNotIn('podcast.xml">Podcast feed', pg)


if __name__ == "__main__":
    unittest.main()
