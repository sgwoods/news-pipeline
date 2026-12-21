"""12-21: the podcast feeds open as a readable page in a browser (xml-stylesheet + feed.xsl); apps still get the same RSS."""
import datetime as dt
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from pipeline import deepdive, feedpage, site

MD = "# AI Briefing · {day}\n\n**The day in brief.** Agents went rogue.\n\n## Top of mind\n\n- **Lead.** Text. [1](https://x.com/a)\n"


def build_site():
    root = Path(tempfile.mkdtemp())
    day = dt.date.today().isoformat()
    (root / "briefings" / "deepdives").mkdir(parents=True)
    (root / "briefings" / f"{day}.md").write_text(MD.format(day=day))
    (root / "briefings" / f"{day}.mp3").write_bytes(b"ID3" + b"\0" * 100)
    (root / deepdive.DIR / f"{day}.md").write_text("# Deep dive: Proofs\n\n*meta*\n\nWhat was proved.\n\n## Sources\n\n- [a](https://a.com)\n")
    (root / deepdive.DIR / f"{day}.mp3").write_bytes(b"ID3")
    (root / "data").mkdir(exist_ok=True)
    (root / deepdive.LOG).write_text(json.dumps({"day": day, "status": "published", "title": "Proofs"}))
    site.build(root, {"podcast": {"title": "AI Briefing"}, "site": {}}, out=root / "site", base_url="https://x.github.io/b")
    return root / "site"


class FeedPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = build_site()

    def test_both_feeds_carry_the_stylesheet_and_still_parse(self):
        for name in ("podcast.xml", "deepdive.xml"):
            p = self.out / name
            self.assertTrue(p.exists(), name)
            text = p.read_text()
            self.assertIn('<?xml-stylesheet type="text/xsl" href="feed.xsl"?>', text, name)
            self.assertTrue(text.startswith('<?xml version="1.0" encoding="UTF-8"?><?xml-stylesheet'), name)
            root = ET.fromstring(text.encode())
            self.assertEqual(root.tag, "rss")
            encl = root.findall("./channel/item/enclosure")
            self.assertTrue(encl, name)
            self.assertTrue(all(e.get("url", "").endswith(".mp3") and e.get("type") == "audio/mpeg" for e in encl))

    def test_xsl_is_written_and_well_formed(self):
        x = self.out / "feed.xsl"
        self.assertTrue(x.exists())
        root = ET.fromstring(x.read_bytes())
        self.assertTrue(root.tag.endswith("stylesheet"))
        t = x.read_text()
        for needle in ("podcast://", "overcast://x-callback-url/add?url=", "pktc://subscribe/", "<audio", "Copy feed URL",
                       "This is a podcast feed", "--teal"):
            self.assertIn(needle, t)

    def test_xsl_renders_when_an_xslt_engine_is_present(self):
        try:
            from lxml import etree
        except ImportError:
            self.skipTest("lxml not installed")
        xslt = etree.XSLT(etree.parse(str(self.out / "feed.xsl")))
        for name in ("podcast.xml", "deepdive.xml"):
            html = str(xslt(etree.parse(str(self.out / name))))
            self.assertIn("This is a podcast feed", html)
            self.assertIn("<audio", html)

    def test_index_buttons_open_the_subscribe_page(self):
        # 12-21: changed (with Steven told): Chrome dropped XSLT, so the buttons open subscribe.html, which shows the
        # same feed URLs; the feeds themselves stay at deepdive.xml and podcast.xml.
        idx = (self.out / "index.html").read_text()
        self.assertIn('href="subscribe.html#deep-dives">🎧 Subscribe to the deep dives', idx)
        self.assertIn('class="button" href="subscribe.html#daily-show">The daily show', idx)
        sub = (self.out / "subscribe.html").read_text()
        self.assertIn("/deepdive.xml", sub)
        self.assertIn("/podcast.xml", sub)

    def test_pi_constant(self):
        self.assertEqual(feedpage.STYLESHEET_PI, '<?xml-stylesheet type="text/xsl" href="feed.xsl"?>')


if __name__ == "__main__":
    unittest.main()
