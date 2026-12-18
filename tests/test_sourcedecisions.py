"""Source decisions (pipeline/sourcedecisions.py, Steven 12-15): the register, cadence, the fetchers honouring it,
the yield report showing it, and proposals drawn from the yield report."""
import contextlib
import datetime as dt
import email.utils
import io
import json
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from pipeline import sourcedecisions as sd

LOG = logging.getLogger("t")
TODAY = dt.date(2026, 12, 15)
REG = """decisions:
  - {source: BetaKit, channel: Email, cadence: paused, why: duplicate of the web feed, decided: 2026-12-15,
     by: proposed, review: 2027-03-15}
  - {source: Sifted, channel: Web feed, cadence: weekly, why: kept never placed, decided: 2026-12-01, by: Steven}
  - {source: Simon Willison, channel: X, handle: '@SimonW', cadence: paused, why: nothing kept, decided: 2026-12-15}
  - {source: Source A, channel: Web feed, url: 'https://example.org/a/feed', cadence: monthly, why: quiet}
  - {source: Source B, channel: Bluesky, cadence: occasional, why: rarely posts}
  - {source: Source C, cadence: hourly}
  - {cadence: weekly, why: matches nothing}
"""


def _w(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, "utf-8")


class Register(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        _w(self.root / sd.FILE, REG)
        self.e = sd.load(self.root)

    def test_missing_file_is_no_decisions(self):
        self.assertEqual(sd.load(Path(tempfile.mkdtemp())), [])
        self.assertEqual(sd.cadence_for(Path(tempfile.mkdtemp()), "Sifted", "Web feed"), "daily")

    def test_bad_entries_are_left_out(self):
        self.assertEqual(len(self.e), 5)                     # unknown cadence and an entry naming nothing are dropped
        self.assertEqual(self.e[2]["handle"], "simonw")
        self.assertEqual(self.e[2]["by"], "proposed")        # by defaults to proposed

    def test_matching_handle_then_url_then_name(self):
        self.assertEqual(sd.cadence_for(self.e, "Sifted", "Web feed"), "weekly")
        self.assertEqual(sd.cadence_for(self.e, "Sifted", "Email"), "daily")          # another channel
        self.assertEqual(sd.cadence_for(self.e, "Simon W.", "X", handles="simonw"), "paused")   # renamed: handle wins
        self.assertEqual(sd.cadence_for(self.e, "Simon Willison", "X", urls="https://x.com/SimonW"), "paused")
        self.assertEqual(sd.cadence_for(self.e, "Simon Willison", "X", handles="someoneelse"), "daily")
        self.assertEqual(sd.cadence_for(self.e, "Source A", "Web feed", urls="https://www.example.org/a/feed/"), "monthly")
        self.assertEqual(sd.cadence_for(self.e, "Source A", "Web feed", urls="https://example.org/b/feed"), "daily")
        self.assertEqual(sd.cadence_for(self.e, "Source A", {"Web feed", "Web page"}), "monthly")

    def test_handle_of(self):
        self.assertEqual(sd.handle_of("https://x.com/GaryMarcus/status/1"), "garymarcus")
        self.assertEqual(sd.handle_of("https://bsky.app/profile/techmeme.com/post/3n4"), "techmeme.com")
        self.assertEqual(sd.handle_of("https://bsky.app/profile/stevenwoods.com/lists/3latd6bmync2b"), "")
        self.assertEqual(sd.handle_of("https://techcrunch.com/feed/"), "")

    def test_due(self):
        weekly, monthly, occ, paused = (sd.find(self.e, n, c) for n, c in (
            ("Sifted", "Web feed"), ("Source A", "Web feed"), ("Source B", "Bluesky"), ("BetaKit", "Email")))
        self.assertTrue(sd.due(None, None, TODAY))
        self.assertTrue(sd.due(weekly, None, TODAY))                       # never fetched under cadence
        self.assertFalse(sd.due(weekly, "2026-12-09", TODAY))
        self.assertTrue(sd.due(weekly, "2026-12-08", TODAY))
        self.assertFalse(sd.due(monthly, "2026-11-16", TODAY))
        self.assertTrue(sd.due(monthly, "2026-11-15", TODAY))
        self.assertFalse(sd.due(occ, "2026-10-01", TODAY))
        self.assertTrue(sd.due(occ, "2026-09-16", TODAY))
        self.assertFalse(sd.due(paused, "2026-01-01", TODAY))
        self.assertTrue(sd.due(paused, None, dt.date(2027, 3, 15)))        # its review date: read again
        self.assertFalse(sd.due({**paused, "review": ""}, None, dt.date(2030, 1, 1)))

    def test_lookback_covers_the_whole_period(self):
        weekly = sd.find(self.e, "Sifted", "Web feed")
        self.assertEqual(sd.lookback_hours(weekly, "2026-12-08", TODAY, 36), 8 * 24)
        self.assertEqual(sd.lookback_hours(weekly, None, TODAY, 36), 8 * 24)
        self.assertEqual(sd.lookback_hours(None, None, TODAY, 36), 36)

    def test_plan_filters_rows_and_record_keeps_the_date(self):
        rows = [{"person": "TechCrunch AI", "kind": "feed", "url": "https://techcrunch.com/category/artificial-intelligence/feed/"},
                {"person": "Sifted", "kind": "feed", "url": "https://sifted.eu/feed"},
                {"person": "Source A", "kind": "site", "url": "https://example.org/a/feed"}]
        _w(self.root / sd.STATE, json.dumps({sd.key(sd.find(self.e, "Source A", "Web feed")): "2026-12-01"}))
        p = sd.plan(self.root, TODAY)
        due = p.filter_rows(rows, 36)
        self.assertEqual([r["person"] for r in due], ["TechCrunch AI", "Sifted"])
        self.assertNotIn("lookback_hours", due[0])
        self.assertEqual(due[1]["lookback_hours"], 8 * 24)
        self.assertEqual(p.skipped, ["Source A (monthly)"])
        n = sd.record(self.root, [{"person": "Sifted", "kind": "feed", "url": "https://sifted.eu/feed", "status": "ok"},
                                  {"person": "TechCrunch AI", "kind": "feed", "url": rows[0]["url"], "status": "ok"},
                                  {"person": "Source A", "kind": "site", "url": rows[2]["url"], "status": "error"}], TODAY)
        self.assertEqual(n, 1)                               # daily sources and failed fetches are not noted
        st = sd.load_state(self.root)
        self.assertEqual(st[sd.key(sd.find(self.e, "Sifted", "Web feed"))], "2026-12-15")
        self.assertEqual(st[sd.key(sd.find(self.e, "Source A", "Web feed"))], "2026-12-01")
        self.assertEqual(sd.plan(self.root, TODAY).filter_rows(rows[1:2]), [])   # fetched today: not due again

    def test_push_channels_only_pause(self):
        _w(self.root / sd.FILE, REG + "  - {source: The Neuron, channel: Email, cadence: weekly, why: x}\n")
        p = sd.plan(self.root, TODAY)
        self.assertTrue(p.check("The Neuron", "Email", push=True)[0])
        self.assertFalse(p.check("BetaKit", "Email", push=True)[0])

    def test_merge_keeps_stevens_entries(self):
        props = [{"source": "Sifted", "channel": "Web feed", "cadence": "paused", "why": "x", "decided": "2026-12-15"},
                 {"source": "BetaKit", "channel": "Email", "cadence": "monthly", "why": "y", "decided": "2026-12-15"},
                 {"source": "Source D", "channel": "X", "handle": "source_d", "cadence": "paused", "why": "z"}]
        merged, added, replaced = sd.merge(self.e, props)
        self.assertEqual((added, replaced), (1, 1))
        self.assertEqual(sd.cadence_for(merged, "Sifted", "Web feed"), "weekly")      # Steven's: kept
        self.assertEqual(sd.cadence_for(merged, "BetaKit", "Email"), "monthly")       # an earlier proposal: replaced
        merged, added, replaced = sd.merge(self.e, props[:1], by="Steven")
        self.assertEqual(sd.cadence_for(merged, "Sifted", "Web feed"), "paused")      # told otherwise by Steven

    def test_save_round_trips(self):
        sd.save(self.root, self.e)
        self.assertEqual(sd.load(self.root), self.e)
        self.assertTrue((self.root / sd.FILE).read_text("utf-8").startswith("# Source decisions"))

    def test_example_file_loads_empty(self):
        root = Path(__file__).resolve().parent.parent
        self.assertEqual(sd.load(root, "source_decisions.example.yaml"), [])


RSS = ("<?xml version='1.0'?><rss version='2.0'><channel><title>t</title><item><title>Hello</title>"
       "<link>https://x.com/{h}/status/123</link><description>A post by {h} about models.</description>"
       "<pubDate>{d}</pubDate></item></channel></rss>")


class Fetchers(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        _w(self.root / sd.FILE, REG)

    def test_fetch_all_reads_a_weekly_row_back_over_its_period(self):
        from pipeline import fetch
        from pipeline.archive import Archive
        seen = {}

        def feed(client, src, since, now, cfg, run_id, log):
            seen[src["person"]] = round((now - since).total_seconds() / 3600)
            return [], {}
        rows = [{"person": "TechCrunch AI", "kind": "feed", "url": "https://techcrunch.com/feed/"},
                {"person": "Sifted", "kind": "feed", "url": "https://sifted.eu/feed", "lookback_hours": 192}]
        client = lambda **kw: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)), **kw)  # noqa: E731
        with mock.patch("pipeline.netguard.client", client), mock.patch.object(fetch, "fetch_feed", feed):
            res = fetch.fetch_all(rows, {"fetch": {"source_seconds": 180}}, Archive(self.root, {}), "r1", LOG, 36)
        self.assertEqual(seen, {"TechCrunch AI": 36, "Sifted": 192})
        self.assertEqual(len(res["sources"]), 2)

    def test_x_paused_by_handle_is_not_fetched_and_not_failing(self):
        from pipeline import xsource
        _w(self.root / "x.yaml", "instances:\n  - 'http://127.0.0.1:8787/?x={handle}&l=20'\ndelay_seconds: 0\nlists: [AI Realists]\n"
           "accounts:\n  - {handle: simonw, name: Simon Willison, tier: follow closely}\n"
           "  - {handle: GaryMarcus, name: Gary Marcus, tier: follow}\n")
        _w(self.root / xsource.LISTS, json.dumps({"lists": [{"name": "AI Realists", "members": [{"handle": "karpathy"}]}]}))
        _w(self.root / sd.FILE, REG + "  - {source: Source C, channel: X, handle: karpathy, cadence: paused, why: list member}\n")
        d = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc))
        asked = []

        class C:
            def get(self, url):
                h = url.split("x=")[1].split("&")[0]
                asked.append(h)
                return type("R", (), {"status_code": 200, "content": RSS.format(h=h, d=d).encode()})()
        r = xsource.fetch(self.root, {}, "run", LOG, client=C())
        self.assertEqual(sorted(set(asked)), ["GaryMarcus"])
        self.assertEqual([s["person"] for s in r["sources"]], ["Gary Marcus"])
        self.assertEqual(sorted(r["cadence_skipped"]), ["Simon Willison (paused)", "karpathy (paused)"])

    def test_bluesky_list_member_paused_by_handle(self):
        from pipeline import bluesky
        from tests.test_newsources import NOW, FakeClient, post
        _w(self.root / sd.FILE, "decisions:\n  - {source: Zoe, channel: Bluesky, handle: zoe.bsky.social, cadence: paused, "
           "why: nothing kept}\n")
        routes = {
            "com.atproto.identity.resolveHandle": lambda p: {"did": "did:plc:abc"},
            "app.bsky.graph.getList": lambda p: {"list": {"name": "Realistic AI"}, "items": []},
            "app.bsky.feed.getListFeed": lambda p: {"feed": [
                post("gary.bsky.social", "a1", "Benchmarks are theater", "2026-10-10T08:00:00Z"),
                post("zoe.bsky.social", "a2", "A post", "2026-10-10T09:00:00Z")]},
        }

        class FixedDT(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return NOW
        cfg = {"bluesky": {"lists": ["https://bsky.app/profile/stevenwoods.com/lists/3latd6bmync2b"], "lookback_hours": 36}}
        with mock.patch.object(bluesky.dt, "datetime", FixedDT):
            res = bluesky.fetch(cfg, "r1", LOG, client=FakeClient(routes), root=self.root)
        self.assertEqual([i["person"] for i in res["items"]], ["Gary"])
        self.assertEqual(res["cadence_skipped"], ["Zoe (paused, list member)"])
        self.assertEqual(res["sources"][0]["status"], "ok")


class Yield(unittest.TestCase):
    """The yield report shows each source's decision and proposes a change only when the data disagrees."""

    def setUp(self):
        from tests import test_yieldreport as ty
        self.ty = ty
        t = ty.Yield("test_tiers")
        t.setUp()
        self.root = t.root

    def collect(self):
        from pipeline import yieldreport as y
        rep = y.collect(self.root, 7, "2026-12-03")
        return rep, {(x["name"], x["channel"]): x for x in rep["rows"]}

    def test_decisions_shown_and_reconciled(self):
        _w(self.root / sd.FILE, "decisions:\n"
           "  - {source: TechCrunch AI, channel: Web feed, cadence: weekly, why: test, decided: 2026-12-01, by: Steven}\n"
           "  - {source: Sifted, channel: Web feed, cadence: paused, why: none kept, decided: 2026-12-01, review: 2027-03-01}\n"
           "  - {source: Simon Willison, channel: Web feed, cadence: daily, why: core, decided: 2026-12-01}\n")
        rep, by = self.collect()
        tc = by[("TechCrunch AI", "Web feed")]
        self.assertEqual(tc["decision"]["cadence"], "weekly")
        self.assertIn("back to daily", tc["proposal"])          # core but read weekly: the data disagrees
        self.assertEqual(by[("Sifted", "Web feed")]["proposal"], "as decided: paused")
        self.assertEqual(by[("Simon Willison", "Web feed")]["proposal"], "as decided: daily")
        self.assertIsNone(by[("The Robot Report", "Web feed")]["decision"])
        from pipeline import yieldreport as y
        self.assertIn("paused: none kept", y.render_md(rep))
        self.assertIn("weekly", y.render_text(rep))

    def test_review_date_reached(self):
        _w(self.root / sd.FILE, "decisions:\n  - {source: Sifted, channel: Web feed, cadence: paused, why: x, "
           "decided: 2026-11-01, review: 2026-12-02}\n")
        _, by = self.collect()
        self.assertIn("review due", by[("Sifted", "Web feed")]["proposal"])

    def test_a_weekly_source_is_never_no_longer_fetched_and_a_paused_one_still_shows(self):
        ty = self.ty
        runs = [ty.run(f"2026-12-0{d}", [(ty.TC, "ok")] + ([(ty.ROBOT, "ok")] if d == 1 else [])) for d in range(1, 7)]
        ty._w(self.root / "data/runs.jsonl", runs)
        ty._w(self.root / "data/summaries/2026-12-02.jsonl", [ty.item("tc3", ty.TC, "2026-12-02")])
        from pipeline import yieldreport as y
        self.assertEqual(y.collect(self.root, 7, "2026-12-06")["retired"], ["The Robot Report"])
        _w(self.root / sd.FILE, "decisions:\n  - {source: The Robot Report, channel: Web feed, cadence: weekly, why: x}\n"
           "  - {source: Sifted, channel: Web feed, cadence: paused, why: none kept}\n")
        ty._w(self.root / "data/summaries/2026-12-01.jsonl", [])
        rep = y.collect(self.root, 7, "2026-12-06")
        self.assertEqual(rep["retired"], [])
        names = {x["name"] for x in rep["rows"]}
        self.assertIn("The Robot Report", names)
        self.assertIn("Sifted", names)                     # nothing in the window, but decided: still listed


def _row(name, chan, tier="quiet", fetched=5, kept=0, proposal="candidate to drop", why="w", **kw):
    return {"name": name, "channel": chan, "tier": tier, "fetched": fetched, "kept": kept, "proposal": proposal,
            "why": why, "urls": {}, "feeds": [], "handles": [], **kw}


class Proposals(unittest.TestCase):
    def test_recommendations(self):
        core = {"betakit.com": "BetaKit"}
        nls = {"BetaKit": {"name": "BetaKit", "web": "https://betakit.com/"}}
        rec = lambda r: sd.recommend(r, core, nls)[:1] + (sd.recommend(r, core, nls)[2],)  # noqa: E731
        self.assertEqual(rec(_row("Source A", "X")), ("paused", 90))
        self.assertEqual(rec(_row("Source A", "Web feed", kept=3)), ("weekly", None))
        self.assertEqual(rec(_row("Source A", "Web feed", fetched=0, proposal="check it still publishes")), ("monthly", None))
        self.assertEqual(rec(_row("Source A", "Web feed", proposal="too new to judge")), ("daily", 30))
        self.assertEqual(rec(_row("BetaKit", "Email", tier="watch", kept=3, proposal="keep")), ("paused", 90))
        self.assertEqual(sd.recommend(_row("BetaKit", "Email", tier="core", proposal="keep"), core,
                                      {"BetaKit": {**nls["BetaKit"], "backup": True}})[0], None)   # a backup: kept
        self.assertEqual(sd.recommend(_row("BetaKit", "Email", tier="watch"), core, nls)[1], "duplicate of the web feed")
        for keep in ("keep (backup)", "keep (a watchlist company's own channel: judged on the Watchlist page)",
                     "keep (an interest signal, never a source)"):
            self.assertEqual(rec(_row("Source A", "Email", proposal=keep)), (None, None))
        self.assertEqual(rec(_row("Source A", "Web feed", tier="core")), (None, None))
        self.assertEqual(rec(_row("Source A", "Web feed", tier="broken")), (None, None))

    def test_propose_and_apply_from_the_cli(self):
        root = Path(tempfile.mkdtemp())
        rep = {"start": "2026-11-16", "end": "2026-12-15", "days": 30, "rows": [
            _row("BetaKit", "Web feed", tier="core", urls={"https://betakit.com/feed/": {}}),
            _row("BetaKit", "Email", tier="watch", kept=2),
            _row("Source A", "X", handles=["source_a"]),
            _row("Sifted", "Web feed", kept=2)], "lists": [], "retired": []}
        _w(root / "newsletters.yaml", "- name: BetaKit\n  from: [betakit.com]\n  web: https://betakit.com/\n")
        _w(root / sd.FILE, "decisions:\n  - {source: Sifted, channel: Web feed, cadence: daily, why: mine, by: Steven}\n")
        with mock.patch("pipeline.yieldreport.collect", return_value=rep), \
                contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(sd.main(["--propose", "--end", "2026-12-15"], root), 0)
            props = sd.load(root, sd.PROPOSED)
            self.assertEqual([(p["source"], p["channel"], p["cadence"]) for p in props],
                             [("BetaKit", "Email", "paused"), ("Source A", "X", "paused")])   # Steven's Sifted: left alone
            self.assertEqual(props[1]["handle"], "source_a")
            self.assertEqual(props[0]["review"], "2027-03-15")
            self.assertEqual(sd.main(["--apply-proposed"], root), 0)
            self.assertEqual(sd.main(["list"], root), 0)
            self.assertEqual(sd.main(["--bogus"], root), 2)
        self.assertEqual(len(sd.load(root)), 3)
        self.assertIn("PAUSED (2)", buf.getvalue())
        out = Path(tempfile.mkdtemp()) / "p.yaml"
        with mock.patch("pipeline.yieldreport.collect", return_value=rep), contextlib.redirect_stdout(io.StringIO()):
            sd.main(["--propose", "--out", str(out)], root)
        self.assertTrue(out.exists())                      # --out: nothing written under the root


class Health(unittest.TestCase):
    def test_paused_is_not_needs_work_and_weekly_is_not_quiet_too_soon(self):
        from pipeline import sourcehealth
        rows = [{"person": "Sifted", "kind": "feed", "url": "https://sifted.eu/feed", "archived": 5, "newest": "2026-11-20",
                 "last": {"status": "error", "error": "HTTP 403"}},
                {"person": "Source A", "kind": "feed", "url": "https://example.org/a/feed", "archived": 5,
                 "newest": "2026-11-01", "last": {"status": "ok"}}]
        dec = [sd.normalize(d) for d in (
            {"source": "Sifted", "channel": "Web feed", "cadence": "paused", "why": "none kept", "review": "2027-03-01"},
            {"source": "Source A", "channel": "Web feed", "cadence": "monthly", "why": "quiet"})]
        t = sourcehealth.table(rows, {}, [], {}, {}, [], today=TODAY, decisions=dec)
        by = {r["name"]: r for r in t}
        self.assertEqual(by["Sifted"]["status"], "paused")
        self.assertEqual(by["Sifted"]["priority"], "")
        self.assertEqual(by["Source A"]["status"], "ingesting")             # 44 days <= 1.5 x 30
        self.assertEqual(sourcehealth.summary(t)["status"].get("failing", 0), 0)
        t = sourcehealth.table(rows, {}, [], {}, {}, [], today=TODAY)
        self.assertEqual({r["name"]: r["status"] for r in t}, {"Sifted": "failing", "Source A": "quiet"})


if __name__ == "__main__":
    unittest.main()
