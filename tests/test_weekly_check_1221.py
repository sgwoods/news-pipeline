"""A source that never answers can be checked weekly (Steven, 12-21, on three X list members that 502 on every
run: "skip them on a daily basis but check in on these weekly"). Before, only a fetch that answered was recorded,
so a failing weekly source was due again every day. Fixture: @jpineau1, whose X account returns 404 since 12-11."""
import datetime as dt
import email.utils
import json
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import sourcedecisions as sd

LOG = logging.getLogger("t")
REG = "decisions:\n  - {source: Joelle Pineau, channel: X, handle: jpineau1, cadence: weekly, why: X 404 since 12-11}\n"
X = ("instances:\n  - 'http://127.0.0.1:8787/?x={handle}&l=20'\ndelay_seconds: 0\n"
     "accounts:\n  - {handle: simonw, name: Simon Willison, tier: follow closely}\n"
     "  - {handle: jpineau1, name: Joelle Pineau, tier: follow}\n")
RSS = ("<?xml version='1.0'?><rss version='2.0'><channel><title>t</title><item><title>Hello</title>"
       "<link>https://x.com/{h}/status/123</link><description>A post by {h} about models.</description>"
       "<pubDate>{d}</pubDate></item></channel></rss>")
FAIL = [{"person": "Joelle Pineau", "kind": "x", "url": "https://x.com/jpineau1", "status": "error", "error": "HTTP 404"}]


def _w(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, "utf-8")


class WeeklyCheck(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        _w(self.root / sd.FILE, REG)

    def due(self, day):
        ok, _, _ = sd.plan(self.root, day).check("Joelle Pineau", "X", "https://x.com/jpineau1", "jpineau1")
        return ok

    def test_a_failed_check_waits_a_week(self):
        d0 = dt.date(2026, 12, 21)
        self.assertTrue(self.due(d0))                                    # never checked: due
        self.assertEqual(sd.record(self.root, FAIL, d0), 0)              # n counts only fetches that answered
        self.assertFalse(self.due(d0 + dt.timedelta(days=1)))            # failed: not tried again tomorrow
        self.assertFalse(self.due(d0 + dt.timedelta(days=6)))
        self.assertTrue(self.due(d0 + dt.timedelta(days=7)))             # the weekly check-in

    def test_lookback_still_runs_from_the_last_fetch_that_answered(self):
        d0 = dt.date(2026, 12, 7)
        sd.record(self.root, [{**FAIL[0], "status": "ok"}], d0)
        sd.record(self.root, FAIL, d0 + dt.timedelta(days=7))
        st = sd.load_state(self.root)
        e = sd.load(self.root)[0]
        self.assertEqual(st[sd.key(e)], "2026-12-07")
        ok, hours, _ = sd.plan(self.root, d0 + dt.timedelta(days=14)).check(
            "Joelle Pineau", "X", "https://x.com/jpineau1", "jpineau1", 36)
        self.assertTrue(ok)
        self.assertEqual(hours, 15 * 24)                                 # back to the 12-07 fetch, nothing lost

    def test_paused_sources_record_no_check(self):
        _w(self.root / sd.FILE, REG.replace("weekly", "paused"))
        sd.record(self.root, FAIL, dt.date(2026, 12, 21))
        self.assertEqual(sd.load_state(self.root), {})

    def test_xsource_fetches_the_dead_account_once_a_week(self):
        from pipeline import xsource
        _w(self.root / "x.yaml", X)
        asked = []

        class C:
            def get(self, url):
                h = url.split("x=")[1].split("&")[0]
                if h == "simonw":                                       # the live account the mirror probe uses
                    d = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc))
                    return type("R", (), {"status_code": 200, "content": RSS.format(h=h, d=d).encode()})()
                asked.append(h)
                return type("R", (), {"status_code": 404, "content": b""})()

        def run(day):
            with mock.patch.object(sd, "_today", lambda today=None: day):
                r = xsource.fetch(self.root, {}, "run", LOG, client=C())
                sd.record(self.root, r["sources"], day)
            return r

        d0 = dt.date(2026, 12, 21)
        run(d0)
        n = len(asked)
        self.assertEqual(asked, ["jpineau1"])
        r = run(d0 + dt.timedelta(days=1))
        self.assertEqual(len(asked), n)                                  # the next day: not asked
        self.assertEqual(r["cadence_skipped"], ["Joelle Pineau (weekly)"])
        run(d0 + dt.timedelta(days=7))
        self.assertEqual(asked, ["jpineau1", "jpineau1"])                # a week on: checked again
        self.assertTrue(json.loads((self.root / sd.STATE).read_text()))


if __name__ == "__main__":
    unittest.main()
