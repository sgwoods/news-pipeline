"""The Readers page and the home page's engagement strip (Steven, 12-14: "keep the dashboard increasingly focused on
quality, usage, feedback and engagement"): dashboard/readers.py over pipeline/weekly.py. No live call is made here:
the subscriber list, Slack and GoatCounter are fakes, and the defaults are patched to fail if reached."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from dashboard import readers
from pipeline import weekly

END = "2026-12-12"
ADDRESS = re.compile(r"[\w.+-]+@example\.com")    # every address in the fixtures
CFG = {"email": {"script_url": "https://script.google.com/macros/s/x/exec"},
       "slack": {"post": {"channel": "cto-ai-newsletter", "channel_id": "C0CDBLD1JT1"}},
       "analytics": {"goatcounter": {"code": "ai-newsletter"}}}


def jl(p: Path, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")


def root_with(cfg=None) -> Path:
    r = Path(tempfile.mkdtemp())
    (r / "config.yaml").write_text(yaml.safe_dump(cfg or {}), "utf-8")
    return r


def fixtures(r: Path):
    jl(r / "data/email-log.jsonl", [{"day": "2026-12-03", "ok": True, "sent": 8, "failed": 0},
                                     {"day": "2026-12-10", "ok": True, "sent": 9, "failed": 0},
                                     {"day": "2026-12-11", "ok": True, "sent": 9, "failed": 0}])
    (r / "data/feedback").mkdir(parents=True)
    (r / "data/feedback/feedback.json").write_text(json.dumps({"items": [
        {"received": "2026-12-09T10:00:00+00:00", "day": "2026-12-09", "sender": "reader@example.com",
         "text": "It repeats itself. Write to me at reader@example.com", "status": "triaged",
         "triage": {"summary": "Says the edition repeats itself (reader@example.com)", "severity": "medium"}}]}),
        "utf-8")
    jl(r / "data/ratings-stars.jsonl", [{"day": "2026-12-10", "at": "2026-12-10T09:00:00", "who": "site", "score": 5}])
    (r / "data/quality").mkdir(parents=True)
    (r / "data/quality/2026-12-11.json").write_text(json.dumps({
        "day": "2026-12-11", "passed": 15, "total": 16, "values": {"privacy": "pass"},
        "checks": [{"label": "Written words", "ok": False}]}), "utf-8")


SUBS = [{"email": "joined@example.com", "status": "active", "confirmed": "2026-12-08T10:00:00Z"},
        {"email": "early@example.com", "status": "active", "confirmed": "2026-10-01T10:00:00Z"},
        {"email": "waiting@example.com", "status": "pending", "created": "2026-12-09"},
        {"email": "gone@example.com", "status": "unsubscribed", "updated": "2026-12-04T08:00:00Z"}]


class Fakes:
    def __init__(self):
        self.n = {"list": 0, "slack": 0, "visits": 0}

    def lister(self, cfg):
        self.n["list"] += 1
        return {"subscribers": SUBS}

    def slack(self, client, method, **kw):
        self.n["slack"] += 1
        if method == "conversations.info":
            return {"channel": {"num_members": 17}}
        this_week = float(kw["oldest"]) >= __import__("datetime").datetime.fromisoformat("2026-12-06").timestamp()
        return {"messages": [{"bot_id": "B1", "reactions": [{"name": "+1", "count": 4 if this_week else 1}],
                              "reply_count": 2 if this_week else 0}]}

    def visits(self, cfg, start, end):
        self.n["visits"] += 1
        return {"views": 120 if end == END else 90, "plays": 7, "top": [("/ai-briefing/", 80)], "note": "x"}


def no_live():
    """Patch every default live call to fail the test if it is reached."""
    boom = mock.Mock(side_effect=AssertionError("a live call was made"))
    return [mock.patch("pipeline.mailer.subscribers", boom), mock.patch("pipeline.slacksource.bot_call", boom),
            mock.patch.object(weekly, "visits", boom)]


class Page(unittest.TestCase):
    def app(self, root, live=None):
        from dashboard.app import create_app
        app = create_app(root)
        if live is not None:
            app.config["READERS_LIVE"] = live
        return app.test_client()

    def test_empty_root_renders_every_view(self):
        c = self.app(root_with())
        for u in ("/readers", "/", "/partials/readers-strip"):
            r = c.get(u)
            self.assertEqual(r.status_code, 200, u)
        self.assertIn("Readers", c.get("/readers").get_data(as_text=True))

    def test_fixture_numbers_this_week_and_last_without_addresses(self):
        r, f = root_with(CFG), Fakes()
        fixtures(r)
        live = readers.Live(f.lister, f.slack, f.visits)
        c = self.app(r, live)
        with mock.patch.object(readers, "_today", return_value=END):
            page = c.get("/readers").get_data(as_text=True)
            home = c.get("/").get_data(as_text=True)
        for part in ("2026-12-06 to 2026-12-12", "2026-11-29 to 2026-12-05", "Says the edition repeats itself",
                     "Signed up, not yet confirmed", 'href="/subscribers"', "Written words"):
            self.assertIn(part, page)
        self.assertIn("<td>18</td><td>8</td>", page.replace("\n", ""))      # emails sent, this week and last
        self.assertIsNone(ADDRESS.search(page), ADDRESS.search(page))
        self.assertIsNone(ADDRESS.search(home), ADDRESS.search(home))
        self.assertIn('id="readers-strip"', home)
        self.assertNotIn("hx-get=\"/partials/readers-strip\"", home)         # the page warmed the cache
        self.assertEqual(f.n["list"], 1)                                     # kept, not called again

    def test_home_never_waits_on_a_live_call(self):
        r = root_with(CFG)
        patches = no_live()
        for p in patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in patches])
        home = self.app(r).get("/").get_data(as_text=True)
        self.assertIn('id="readers-strip"', home)
        self.assertIn('hx-get="/partials/readers-strip"', home)              # the rest after the page loads
        for link in ('href="/readers"', 'href="/quality"', 'href="/feedback"'):
            self.assertIn(link, home)
        self.assertLess(home.index('id="readers-strip"'), home.index("<h2>System</h2>"))

    def test_nav_puts_readers_first_and_system_last(self):
        html = self.app(root_with()).get("/readers").get_data(as_text=True)
        nav = html[html.index("<nav>"):html.index("</nav>")]
        groups = re.findall(r'<span class="gl[^"]*">(\w+)', nav)
        self.assertEqual(groups[0], "Readers")
        self.assertEqual(groups[-1], "System")
        self.assertLess(nav.index('href="/readers"'), nav.index('href="/subscribers"'))


class Cache(unittest.TestCase):
    def test_answers_kept_for_the_ttl_failures_retried_sooner(self):
        t = [1000.0]
        calls = []

        def lister(cfg):
            calls.append(1)
            return {"subscribers": []}
        live = readers.Live(lister=lister, clock=lambda: t[0])
        get = live.calls()["lister"]
        get({}), get({})
        self.assertEqual(len(calls), 1)
        t[0] += readers.TTL + 1
        get({})
        self.assertEqual(len(calls), 2)

        def boom(cfg):
            calls.append(1)
            raise RuntimeError("script unreachable")
        live = readers.Live(lister=boom, clock=lambda: t[0])
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                live.calls()["lister"]({})
        self.assertEqual(len(calls), 3)
        t[0] += readers.TTL_FAIL + 1
        with self.assertRaises(RuntimeError):
            live.calls()["lister"]({})
        self.assertEqual(len(calls), 4)

    def test_peek_makes_no_call(self):
        live = readers.Live(lister=mock.Mock(side_effect=AssertionError("called")))
        with self.assertRaises(readers.NotLoaded):
            live.calls(peek=True)["lister"]({})
        self.assertEqual(live.calls(peek=True)["visits_fn"]({}, "2026-12-06", END), {"note": "loading"})


class Compare(unittest.TestCase):
    def test_previous_week(self):
        self.assertEqual(weekly.previous(END), "2026-12-05")
        self.assertEqual(weekly.window(weekly.previous(END)), ("2026-11-29", "2026-12-05"))

    def test_rows_side_by_side(self):
        r, f = root_with(), Fakes()
        fixtures(r)
        kw = {"lister": f.lister, "slack_call": f.slack, "visits_fn": f.visits}
        m = weekly.collect(r, CFG, END, **kw)
        p = weekly.collect(r, CFG, weekly.previous(END), **kw)
        rows = {x["key"]: x for x in weekly.compare(m, p)}
        self.assertEqual((rows["sent"]["now"], rows["sent"]["prev"], rows["sent"]["delta"]), (18, 8, 10))
        self.assertEqual((rows["active"]["now"], rows["active"]["prev"]), (2, 1))   # one joined this week
        self.assertEqual((rows["left"]["now"], rows["left"]["prev"]), (0, 1))
        self.assertEqual((rows["pending"]["now"], rows["pending"]["prev"]), (1, None))
        self.assertEqual((rows["replies"]["now"], rows["ratings"]["now"]), (1, 1))
        self.assertEqual((rows["reactions"]["now"], rows["reactions"]["prev"]), (4, 1))
        self.assertEqual((rows["views"]["now"], rows["views"]["delta"]), (120, 30))
        self.assertEqual((rows["all_pass"]["now"], rows["all_pass"]["prev"]), (0, None))

    def test_unread_counts_are_none_not_zero(self):
        m = weekly.collect(root_with(), {}, END)
        rows = {x["key"]: x for x in weekly.compare(m, m)}
        for k in ("active", "reactions", "views"):
            self.assertIsNone(rows[k]["now"], k)
            self.assertIsNone(rows[k]["delta"], k)

    def test_slack_reads_only_the_window_when_given_an_end(self):
        seen = {}

        def call(client, method, **kw):
            seen.setdefault(method, kw)
            return {"messages": []} if method == "conversations.history" else {"channel": {}}
        weekly.slack(CFG, "2026-11-29", client=object(), call=call, end="2026-12-05")
        h = seen["conversations.history"]
        self.assertEqual(float(h["latest"]) - float(h["oldest"]), 7 * 86400)


if __name__ == "__main__":
    unittest.main()
