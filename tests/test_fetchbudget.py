"""Wall clocks on network reads (quality push item 2; pipeline/fetchbudget.py).

12-08: the 05:00 run read Gmail at 05:24 and its fetch stage ended at 18:12 with BrokenPipeError (run
20261208T050042); the error then failed the whole run, so there was no edition. The same morning the All-In Podcast feed
took from 05:09:47 to 05:24:08, a body arriving past a 20-second per-read timeout."""
import datetime as dt
import functools
import gzip
import logging
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

from pipeline import fetchbudget

LOG = logging.getLogger("test-fetchbudget")
LOG.addHandler(logging.NullHandler())
LOG.propagate = False


class Clock:
    """A wall clock the test moves."""

    def __init__(self, t: float = 1_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class BudgetBasics(unittest.TestCase):
    def test_spent_overrun_and_until(self):
        c = Clock()
        b = fetchbudget.Budget(1200, c)
        self.assertFalse(b.spent())
        self.assertEqual(b.until(180), c.t + 180)
        c.t += 1150
        self.assertEqual(b.until(180), b.deadline)           # a source's clock never runs past the stage's
        c.t += 60
        self.assertTrue(b.spent())
        self.assertFalse(b.overrun())
        c.t += fetchbudget.GRACE + 1
        self.assertTrue(b.overrun())

    def test_config_default_is_twenty_minutes(self):
        self.assertEqual(fetchbudget.from_cfg({}).seconds, 1200)
        self.assertEqual(fetchbudget.from_cfg({"fetch": {"budget_minutes": 5}}).seconds, 300)
        self.assertEqual(fetchbudget.source_seconds({}), 180)


class Trickle(httpx.SyncByteStream):
    """A body sent a few bytes at a time; each chunk moves the clock on 60 s."""

    def __init__(self, clock: Clock, chunks: int = 30):
        self.clock, self.chunks = clock, chunks

    def __iter__(self):
        for _ in range(self.chunks):
            self.clock.t += 60
            yield b"<rss>"


class WallGet(unittest.TestCase):
    def test_a_trickling_body_is_abandoned_at_the_deadline(self):
        c = Clock()
        client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, stream=Trickle(c))))
        with self.assertRaises(fetchbudget.WallClockTimeout) as e:
            fetchbudget.wall_get(client, "https://feeds.example.com/podcast.xml", c.t + 180, c)
        self.assertIn("timeout", str(e.exception))           # Sources page category "timeout"
        self.assertLessEqual(c.t, 1_000_000.0 + 240)

    def test_a_normal_body_reads_as_client_get_would(self):
        body = "<rss><channel><title>Latent Space</title></channel></rss>".encode()
        tr = httpx.MockTransport(lambda req: httpx.Response(
            200, headers={"content-encoding": "gzip", "content-type": "application/rss+xml; charset=utf-8"},
            content=gzip.compress(body)))
        client = httpx.Client(transport=tr)
        r = fetchbudget.Bounded(client, time.time() + 60).get("https://www.example.com/feed")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, body)                    # decoded once, not twice
        self.assertIn("Latent Space", r.text)
        self.assertEqual(str(r.url), "https://www.example.com/feed")

    def test_no_request_once_the_deadline_has_passed(self):
        calls = []
        client = httpx.Client(transport=httpx.MockTransport(lambda req: calls.append(1) or httpx.Response(200)))
        with self.assertRaises(fetchbudget.WallClockTimeout):
            fetchbudget.wall_get(client, "https://www.example.com/", time.time() - 1)
        self.assertEqual(calls, [])


class Call(unittest.TestCase):
    def test_result_and_error(self):
        b = fetchbudget.Budget(60)
        self.assertEqual(fetchbudget.call(lambda: {"items": [1]}, b, poll=0.01), ("ok", {"items": [1]}))
        state, why = fetchbudget.call(lambda: (_ for _ in ()).throw(BrokenPipeError(32, "Broken pipe")), b, poll=0.01)
        self.assertEqual(state, "error")
        self.assertIn("BrokenPipeError", why)

    def test_spent_budget_skips_without_calling(self):
        c = Clock()
        b = fetchbudget.Budget(10, c)
        c.t += 11
        called = []
        self.assertEqual(fetchbudget.call(lambda: called.append(1), b)[0], "skipped")
        self.assertEqual(called, [])

    def test_a_hung_fetcher_is_abandoned_once_past_the_budget(self):
        c = Clock()
        b = fetchbudget.Budget(1200, c)
        release = threading.Event()

        def hung():
            c.t += 1200 + fetchbudget.GRACE + 1                 # the Mac sleeps through the hang: wall clock moves
            release.wait(5)
            return {"items": []}
        state, why = fetchbudget.call(hung, b, poll=0.01)
        release.set()
        self.assertEqual(state, "skipped")
        self.assertIn("abandoned", why)


class FetchAllBudget(unittest.TestCase):
    def setUp(self):
        from pipeline.archive import Archive
        self.root = Path(tempfile.mkdtemp())
        self.archive = Archive(self.root, {})

    def _run(self, handler, rows, budget):
        from pipeline import fetch
        client = lambda **kw: httpx.Client(transport=httpx.MockTransport(handler), **kw)  # noqa: E731
        with mock.patch("pipeline.netguard.client", client):
            return fetch.fetch_all(rows, {"fetch": {"source_seconds": 180}}, self.archive, "r1", LOG, 36, budget=budget)

    def test_spent_budget_skips_sources_and_does_not_mark_them_failing(self):
        c = Clock()
        b = fetchbudget.Budget(1200, c)
        c.t += 1201
        rows = [{"person": "Latent Space", "kind": "feed", "url": "https://feeds.example.com/latent.xml"},
                {"person": "Stratechery", "kind": "feed", "url": "https://feeds.example.org/strat.xml"}]
        res = self._run(lambda req: httpx.Response(200, content=b""), rows, b)
        self.assertEqual(res["sources"], [])
        self.assertEqual(res["skipped"], ["Latent Space", "Stratechery"])

    def test_the_14_minute_feed_times_out_and_the_next_source_still_runs(self):
        c = Clock()
        b = fetchbudget.Budget(1200, c)
        feed = (b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>'
                b'<item><title>One</title><link>https://www.example.com/a</link></item></channel></rss>')

        def handler(req):
            if "allin" in str(req.url):
                return httpx.Response(200, stream=Trickle(c, chunks=14))
            return httpx.Response(200, content=feed)
        rows = [{"person": "All-In Podcast", "kind": "feed", "url": "https://feeds.example.com/allin.xml"},
                {"person": "Acquired", "kind": "feed", "url": "https://feeds.example.net/acquired.xml"}]
        res = self._run(handler, rows, b)
        st = {s["person"]: s for s in res["sources"]}
        self.assertEqual(st["All-In Podcast"]["status"], "error")
        self.assertIn("timeout", st["All-In Podcast"]["error"])
        self.assertEqual(st["Acquired"]["status"], "ok")
        self.assertEqual(res["skipped"], [])


class Box:
    """An IMAP box as GuardedIMAP presents it: the 12-08 read on a dead connection, replayed."""

    def __init__(self, n, fail_at=None, hang_at=None):
        self.uids = [str(i).encode() for i in range(1, n + 1)]
        self.fail_at, self.hang_at = fail_at, hang_at
        self.fetched, self.aborted = [], threading.Event()

    def select(self, *a, **k):
        return "OK", [b"3"]

    def search(self, *a):
        return "OK", [b" ".join(self.uids)]

    def fetch(self, u, parts):
        k = len(self.fetched) + 1
        if k == self.fail_at:
            raise BrokenPipeError(32, "Broken pipe")
        if k == self.hang_at:
            if not self.aborted.wait(10):
                raise AssertionError("never aborted")
            raise OSError("socket shut down")
        self.fetched.append(u)
        return "OK", [(b"1 (RFC822 {10}", b"raw message")]

    def abort(self):
        self.aborted.set()

    def logout(self):
        pass


TITLES = ["Magic walks away from $10B", "Odoo joins the decacorns"]     # real Dealroom Daily Deal subjects, 12-10


def _item(n):
    return {"id": f"m{n}", "url": f"https://www.example.com/issue/{n}", "title": TITLES[(n - 1) % 2],
            "person": "Dealroom Daily Deal", "from_addr": "newsletter@example.com", "unlisted": False,
            "published": "2026-12-10T07:16:46+00:00", "author": "Dealroom Daily Deal"}


class GmailMidRead(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.saved = {}
        self.n = 0

    def _fetch(self, box, budget=None):
        from pipeline import mailsource

        def parse(raw, *a, **k):
            self.n += 1
            return _item(self.n)
        m = {"label": "AI-Briefing/Sources", "account": "a@example.com", "lookback_days": 3}
        with mock.patch.object(mailsource, "connect", lambda cfg: box), \
                mock.patch.object(mailsource, "mcfg", lambda cfg: m), \
                mock.patch.object(mailsource, "load_newsletters", lambda root: []), \
                mock.patch.object(mailsource, "adopt_unlisted", lambda *a: []), \
                mock.patch.object(mailsource, "_seen", lambda root: {}), \
                mock.patch.object(mailsource, "_save_seen", lambda root, seen: self.saved.update(seen)), \
                mock.patch.object(mailsource, "parse_message", parse), \
                mock.patch("pipeline.fetchbudget.on_deadline", functools.partial(fetchbudget.on_deadline, poll=0.02)):
            return mailsource.fetch(self.root, {}, "r1", LOG, budget=budget)

    def test_broken_pipe_keeps_what_was_read_and_does_not_raise(self):
        res = self._fetch(Box(5, fail_at=3))
        self.assertEqual(len(res["items"]), 2)
        bad = [s for s in res["sources"] if s["status"] == "error"]
        self.assertEqual(len(bad), 1)
        self.assertIn("BrokenPipeError", bad[0]["error"])
        self.assertIn("3 message(s) left", bad[0]["error"])
        self.assertEqual(sorted(self.saved), ["a@example.com:1", "a@example.com:2"])   # the rest stay unseen

    def test_a_read_hung_past_the_budget_is_cut_and_counted_as_skipped(self):
        box = Box(4, hang_at=2)
        res = self._fetch(box, fetchbudget.Budget(0.2))
        self.assertTrue(box.aborted.is_set())
        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(res["skipped"], ["Gmail newsletters"])
        self.assertFalse([s for s in res["sources"] if s["status"] == "error"])
        self.assertEqual(sorted(self.saved), ["a@example.com:1"])

    def test_nothing_saved_when_the_run_stopped_waiting(self):
        c = Clock()
        b = fetchbudget.Budget(1200, c)

        class Late(Box):
            def fetch(self, u, parts):
                c.t += 1200 + fetchbudget.GRACE + 5
                return super().fetch(u, parts)
        res = self._fetch(Late(2), b)
        self.assertEqual(res["items"], [])
        self.assertEqual(self.saved, {})


class GuardedAbort(unittest.TestCase):
    def test_abort_unblocks_a_read_on_a_dead_connection(self):
        from pipeline.mailguard import GuardedIMAP
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)

        class Raw:
            sock = a
        g = GuardedIMAP(Raw(), {}, "newsletters", root=Path(tempfile.mkdtemp()))
        got = {}
        t = threading.Thread(target=lambda: got.setdefault("data", a.recv(10)))
        t.start()
        time.sleep(0.05)
        g.abort()
        t.join(2)
        self.assertFalse(t.is_alive(), "the blocked read did not return")
        self.assertEqual(got["data"], b"")


if __name__ == "__main__":
    unittest.main()
