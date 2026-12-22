"""Steven, 12-22: "update the posts in slack to be sure they reflect the way to use the podcast feed ... promote that.
Also check all the links and make sure there is a how-to aspect that is simple on the website. Also make sure the deep
dive links clearly to the daily newsletter page and vice versa." A link check of the built site found the deep-dive
pages' "How we check" link one folder short (../accuracy/ from <day>/deep-dive/)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import feedpage, site, slackpost

BASE = "https://sgwoods.github.io/ai-briefing"


class HowTo(unittest.TestCase):
    def test_subscribe_page_starts_with_three_simple_steps(self):
        h = feedpage.subscribe_html(None, BASE + "/", [
            ("daily-show", "AI Briefing (briefing + deep dive)", "Every morning.", "podcast.xml", "")])
        self.assertIn('id="how"', h)
        self.assertLess(h.index('id="how"'), h.index('id="daily-show"'))
        for app, _ in feedpage.APP_STEPS:
            self.assertIn(app, h)

    def test_feed_strip_links_the_how_to(self):
        self.assertIn('href="../subscribe.html#how"', site._feed_strip(BASE, "../"))


class Slack(unittest.TestCase):
    def test_main_post_promotes_the_feed(self):
        line = slackpost.podcast_line(BASE)
        self.assertIn(f"`{BASE}/podcast.xml`", line)
        self.assertIn("subscribe.html?utm_source=slack#how", line)
        self.assertEqual(slackpost.podcast_line(""), "")


class Notes(unittest.TestCase):
    def test_deep_dive_how_we_check_reaches_the_accuracy_page(self):
        pc = {"at": "2026-12-22T06:10:00", "checked": 12, "fixes": []}
        with mock.patch("pipeline.audit.load_deepdive_check", return_value=pc), \
                mock.patch("pipeline.audit.load_presend", return_value=pc):
            _, dd = site._footnotes(Path(tempfile.mkdtemp()), "2026-12-22", [], kind="deepdive")
            _, day = site._footnotes(Path(tempfile.mkdtemp()), "2026-12-22", [])
        self.assertIn('href="../../accuracy/"', dd)
        self.assertIn('href="../accuracy/"', day)


if __name__ == "__main__":
    unittest.main()
