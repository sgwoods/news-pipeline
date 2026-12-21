"""subscribe.html (12-21): Chrome no longer runs XSLT, so the live deepdive.xml showed "This document cannot be
formatted as intended". The site's subscribe links now open a plain HTML page with both feeds."""
import unittest

from pipeline import feedpage


class Subscribe(unittest.TestCase):
    def test_page_has_each_feed_with_app_links(self):
        h = feedpage.subscribe_html(None, "https://sgwoods.github.io/ai-briefing/", [
            ("deep-dives", "AI Briefing: Deep Dive", "One story, slowly.", "deepdive.xml", "deepdive-cover.png"),
            ("daily-show", "AI Briefing (briefing + deep dive)", "Every morning.", "podcast.xml", "podcast-cover.png")])
        self.assertIn('id="deep-dives"', h)
        self.assertIn('id="daily-show"', h)
        self.assertIn("podcast://sgwoods.github.io/ai-briefing/deepdive.xml", h)
        self.assertIn("overcast://x-callback-url/add?url=https%3A%2F%2Fsgwoods.github.io%2Fai-briefing%2Fpodcast.xml", h)
        self.assertIn("pktc://subscribe/sgwoods.github.io/ai-briefing/podcast.xml", h)
        self.assertIn('data-copy="https://sgwoods.github.io/ai-briefing/deepdive.xml"', h)
        self.assertNotIn("xsl", h.lower())
        self.assertTrue(h.startswith("<!doctype html>"))


if __name__ == "__main__":
    unittest.main()
