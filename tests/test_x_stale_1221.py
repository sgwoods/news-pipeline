"""A cached reply from the X reader is a failure (12-21): from 12-18 06:01 x.com served no posts to the logged-out
reader (xsukax X RSS Generator), which kept answering from its cache with "Source refresh failed; serving cached
items." Every account looked "ok" and no new X post reached an edition for three days."""
import email.utils
import datetime as dt
import logging
import tempfile
import unittest
from pathlib import Path

from pipeline import alerts, xsource

LOG = logging.getLogger("t")
X = ("instances:\n  - 'http://127.0.0.1:8787/?x={handle}&l=20'\ndelay_seconds: 0\n"
     "accounts:\n  - {handle: simonw, name: Simon Willison, tier: follow closely}\n"
     "  - {handle: emollick, name: Ethan Mollick, tier: follow closely}\n")


def rss(h, stale):
    d = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc))
    desc = "RSS feed generated from the public X profile HTML by xsukax X RSS Generator." + (
        " Source refresh failed; serving cached items." if stale else "")
    return (f"<?xml version='1.0'?><rss version='2.0'><channel><title>@{h}</title><description>{desc}</description>"
            f"<item><title>A post</title><link>https://x.com/{h}/status/2133049126451544567</link>"
            f"<description>A post by {h}.</description><pubDate>{d}</pubDate></item></channel></rss>").encode()


class Client:
    def __init__(self, stale):
        self.stale = stale

    def get(self, url):
        h = url.split("x=")[1].split("&")[0]
        return type("R", (), {"status_code": 200, "content": rss(h, h in self.stale)})()


class Stale(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "x.yaml").write_text(X, "utf-8")

    def test_all_stale_is_x_down(self):
        r = xsource.fetch(self.root, {}, "run", LOG, client=Client({"simonw", "emollick"}))
        self.assertEqual(r["items"], [])
        self.assertIn("served cached posts", r["down"])
        self.assertEqual([(s["person"], s["status"]) for s in r["sources"]], [("X", "error")])

    def test_one_stale_account_fails_alone(self):
        r = xsource.fetch(self.root, {}, "run", LOG, client=Client({"emollick"}))
        st = {s["person"]: (s["status"], s.get("error", "")) for s in r["sources"]}
        self.assertEqual(st["Simon Willison"][0], "ok")
        self.assertEqual(st["Ethan Mollick"], ("error", xsource.STALE_WHY))
        self.assertNotIn("down", r)

    def test_alert_kind_exists(self):
        m = alerts.build("x", "2026-12-21", "stale")
        self.assertIn("X is not being read", str(m))


if __name__ == "__main__":
    unittest.main()
