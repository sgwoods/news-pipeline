"""The Saturday weekly report (Steven, 12-14: "one weekly email saturday am including quality and critic and
metrics"): pipeline/weekly.py's numbers, critic.py's email with or without a critic result, the daily run's
Saturday fallback, and feedback.tidy (copies and the editor's own takes are not reader feedback)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import critic, feedback, mailer, weekly

SAT = "2026-12-12"


def jl(p: Path, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")


class Numbers(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_window_is_the_seven_days_ending_saturday(self):
        self.assertEqual(weekly.window(SAT), ("2026-12-06", SAT))

    def test_email_stats_leave_out_tests_and_other_weeks(self):
        jl(self.root / "data/email-log.jsonl", [
            {"day": "2026-12-05", "ok": True, "sent": 9, "failed": 0},
            {"day": "2026-12-11", "ok": True, "sent": 9, "failed": 0},
            {"day": "2026-12-12", "ok": True, "sent": 9, "failed": 1},
            {"day": "2026-12-12", "ok": True, "sent": 1, "test": True}])
        e = weekly.email_stats(self.root, *weekly.window(SAT))
        self.assertEqual((e["editions"], e["sent"], e["failed"], e["per_edition"]), (2, 18, 1, 9))

    def test_subscribers_from_the_lists_own_dates(self):
        subs = [{"status": "active", "confirmed": "2026-12-08T10:00:00Z"},
                {"status": "active", "confirmed": "2026-10-01T10:00:00Z"},
                {"status": "pending", "created": "2026-12-09"},
                {"status": "unsubscribed", "updated": "2026-12-10T08:00:00Z"}]
        s = weekly.subscribers(self.root, {}, *weekly.window(SAT), lister=lambda cfg: {"subscribers": subs})
        self.assertEqual((s["n"], s["joined"], s["left"], s["pending"]), (2, 1, 1, 1))

    def test_subscribers_failure_is_a_note_not_an_error(self):
        def boom(cfg):
            raise RuntimeError("script unreachable")
        s = weekly.subscribers(self.root, {}, *weekly.window(SAT), lister=boom)
        self.assertIsNone(s["n"])
        self.assertIn("unreachable", weekly.lines({**self._m(), "subscribers": s})["readers"][1][1])

    def test_reader_feedback_counts_a_message_once_and_never_the_editor(self):
        items = [{"received": "2026-12-07T10:00:00+00:00", "sender": "a1", "text": "It repeats itself.",
                  "status": "triaged", "triage": {"summary": "Says the edition repeats itself"}},
                 {"received": "2026-12-08T10:00:00+00:00", "sender": "a1", "text": "It repeats itself!",
                  "status": "triaged"},
                 {"received": "2026-12-09T10:00:00+00:00", "sender": "ed", "text": "D: my take",
                  "from_editor": True, "status": "triaged"}]
        (self.root / "data/feedback").mkdir(parents=True)
        (self.root / "data/feedback/feedback.json").write_text(json.dumps({"items": items}), "utf-8")
        fb = weekly.reader_feedback(self.root, *weekly.window(SAT))
        self.assertEqual(len(fb["items"]), 1)
        self.assertEqual(fb["items"][0]["summary"], "Says the edition repeats itself")

    def test_slack_counts_the_bots_posts(self):
        msgs = [{"bot_id": "B1", "reactions": [{"name": "+1", "count": 2}], "reply_count": 1},
                {"bot_id": "B1"}, {"user": "U1", "text": "a member's message"}]

        def call(client, method, **kw):
            return {"messages": msgs} if method == "conversations.history" else {"channel": {"num_members": 17}}
        s = weekly.slack({"slack": {"post": {"channel": "cto-ai-newsletter", "channel_id": "C0CDBLD1JT1"}}},
                         "2026-12-06", client=object(), call=call)
        self.assertEqual((s["posts"], s["reactions"], s["replies"], s["others"], s["members"]), (2, 2, 1, 1, 17))

    def test_a_source_dead_all_week_is_named_outage_runs_left_out(self):
        ok = [{"person": n, "status": "ok"} for n in ("Gary Marcus", "Jack Clark", "Noah Smith")]
        bad = {"person": "Microsoft (Source, AI)", "status": "error"}
        runs = [{"started": f"2026-12-{d}T05:00:00", "stages": {"fetch": {"per_source": ok + [bad]}}} for d in ("08", "09", "10")]
        runs.append({"started": "2026-12-11T05:00:00", "stages": {"fetch": {
            "per_source": [dict(o, status="error") for o in ok] + [bad], "outage": {"still_down": True}}}})
        jl(self.root / "data/runs.jsonl", runs)
        s = weekly.sources(self.root, *weekly.window(SAT))
        self.assertEqual(s["dead"], ["Microsoft (Source, AI)"])
        self.assertEqual((s["runs"], s["outage_runs"], s["flaky"]), (4, 1, 0))

    def test_quality_names_the_checks_missed_most(self):
        (self.root / "data/quality").mkdir(parents=True)
        for d, ok in (("2026-12-10", False), ("2026-12-11", False), ("2026-12-12", True)):
            (self.root / f"data/quality/{d}.json").write_text(json.dumps({
                "day": d, "passed": 15 if ok else 14, "total": 15, "values": {"privacy": "pass"},
                "checks": [{"label": "Written words", "ok": ok}]}), "utf-8")
        q = weekly.quality(self.root, *weekly.window(SAT))
        self.assertEqual((q["days"], q["all_pass"]), (3, 1))
        self.assertEqual(q["misses"][0], ("Written words", ["2026-12-10", "2026-12-11"]))

    def test_visits_wait_for_goatcounter(self):
        self.assertIn("not measured yet", weekly.visits({})["note"])
        cfg = {"analytics": {"goatcounter": {"code": "ai-newsletter"}}}
        self.assertIn("GOATCOUNTER_TOKEN", weekly.visits(cfg, token="")["note"])

    def test_visits_count_page_views_and_plays(self):
        cfg = {"analytics": {"goatcounter": {"code": "ai-newsletter"}}}
        seen = {}

        def get(url, params=None, headers=None):
            if url.endswith("/toprefs"):
                return mock.Mock(json=lambda: {"stats": [{"name": "email", "count": 30}, {"name": "slack", "count": 9}]})
            seen.update(url=url, params=params, auth=headers["Authorization"])
            return mock.Mock(json=lambda: {"hits": [
                {"path": "/ai-briefing/", "count": 40}, {"path": "/ai-briefing/briefings/2026-12-12.html", "count": 12},
                {"path": "play/2026-12-12.mp3", "count": 5, "event": True}]})
        v = weekly.visits(cfg, "2026-12-06", SAT, get=get, token="t")
        self.assertEqual((v["views"], v["plays"]), (52, 5))
        self.assertEqual(seen["url"], "https://ai-newsletter.goatcounter.com/api/v0/stats/hits")
        self.assertEqual(seen["params"]["start"], "2026-12-06")
        self.assertEqual(v["by"], {"email": 30, "slack": 9})
        self.assertIn("from email 30, slack 9", v["note"])

    def _m(self):
        return weekly.collect(self.root, {}, SAT)


class Email(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_no_critic_result_sends_the_numbers(self):
        m = critic.render(self.root, SAT, {})
        self.assertFalse(m["critic"])
        self.assertTrue(m["subject"].startswith("AI Briefing · Weekly report · Sat Dec 12"))
        for part in ("Readers and usage", "Quality this week", "Sources", "Check the dashboard",
                     "http://127.0.0.1:8775/quality", "No critic result this week"):
            self.assertIn(part, m["html"])
        self.assertIn("CHECK THE DASHBOARD", m["text"])

    def test_with_a_critic_result_the_numbers_sit_under_the_score(self):
        from tests.test_critic import week
        critic.save(self.root, week(SAT, 6))
        m = critic.render(self.root, SAT, {})
        self.assertTrue(m["critic"])
        self.assertIn("Weekly critic and report", m["subject"])
        h = m["html"]
        self.assertLess(h.index("Readers and usage"), h.index("Top suggestions this week"))
        self.assertLess(h.index("Sources</h2>"), h.index("Check the dashboard"))
        self.assertIn("READERS AND USAGE", m["text"])

    def test_sent_on_records_each_send(self):
        with mock.patch.object(mailer, "call", return_value={"ok": True}), \
                mock.patch.object(mailer, "ecfg", return_value={"test_to": "owner@example.com"}):
            critic.send(self.root, {}, SAT)
        self.assertTrue(critic.sent_on(self.root, SAT))
        self.assertFalse(critic.sent_on(self.root, "2026-12-19"))


class SaturdayFallback(unittest.TestCase):
    def test_only_on_saturday_and_only_once(self):
        import run
        sent = []
        with mock.patch.object(critic, "send", side_effect=lambda root, cfg, d: sent.append(d) or "sent"), \
                mock.patch.object(critic, "sent_on", side_effect=lambda root, d: d in sent):
            run._weekly_report({}, "2026-12-11")            # a Friday
            run._weekly_report({}, SAT)
            run._weekly_report({}, SAT)                     # a retry run the same morning
            run._weekly_report({"weekly_report": {"enabled": False}}, "2026-12-19")
        self.assertEqual(sent, [SAT])


class SiteAnalytics(unittest.TestCase):
    def test_goatcounter_tag_on_production_pages_only(self):
        from pipeline import site
        cfg = {"analytics": {"goatcounter": {"code": "ai-newsletter"}}}
        tag = 'data-goatcounter="https://ai-newsletter.goatcounter.com/count"'
        self.assertIn(tag, site._analytics(cfg))
        self.assertEqual(site._analytics({}), "")
        self.assertEqual(site._analytics({"analytics": {"goatcounter": {"code": "x.evil/"}}}), "")
        with mock.patch.object(site, "_is_staging", return_value=True):
            self.assertEqual(site._analytics(cfg), "")
        self.assertIn('event: true', site.SHARE_JS)          # plays counted as events

    def test_via_tags_the_channel_and_keeps_the_fragment(self):
        from pipeline import site
        self.assertEqual(site.via("https://sgwoods.github.io/ai-briefing/2026-12-12/#listen", "email"),
                         "https://sgwoods.github.io/ai-briefing/2026-12-12/?utm_source=email#listen")
        self.assertEqual(site.via("https://x.example/a?b=1", "slack"), "https://x.example/a?b=1&utm_source=slack")
        self.assertEqual(site.via("https://x.example/a?utm_source=email", "slack"), "https://x.example/a?utm_source=email")


class PodcastDownloads(unittest.TestCase):
    def test_op3_prefix_only_when_asked_and_in_production(self):
        from pipeline import listen, site
        url = "https://sgwoods.github.io/ai-briefing/audio/2026-12-12.mp3"
        on = {"podcast": {"downloads": "op3"}}
        self.assertEqual(site.op3(on, url), "https://op3.dev/e/sgwoods.github.io/ai-briefing/audio/2026-12-12.mp3")
        self.assertEqual(site.op3(on, site.op3(on, url)), site.op3(on, url))      # never twice
        self.assertEqual(site.op3({}, url), url)
        with mock.patch.object(site, "_is_staging", return_value=True):
            self.assertEqual(site.op3(on, url), url)
        feed = f'<item><guid>ai-briefing-2026-12-12</guid><enclosure url="{site.op3(on, url)}"/></item>'
        self.assertEqual(listen.episode_url(feed, "2026-12-12"), url)            # our own check skips the counter


class Tidy(unittest.TestCase):
    def test_copies_and_editor_takes_are_not_feedback(self):
        d = {"items": [
            {"id": "1", "received": "2026-10-20T10:00:00", "sender": "a1", "text": "Here are my thoughts: it repeats",
             "status": "triaged"},
            {"id": "2", "received": "2026-10-21T10:00:00", "sender": "a1", "text": "Here are my thoughts:  it repeats",
             "status": "triaged"},
            {"id": "3", "received": "2026-12-13T20:49:40", "sender": "ed", "from_editor": True,
             "text": "D:  My take is simple", "status": "triaged"},
            {"id": "4", "received": "2026-12-13T21:00:00", "sender": "ed", "from_editor": True,
             "text": "The link in item 3 is broken", "status": "new"}]}
        self.assertEqual(feedback.tidy(d), 2)
        self.assertEqual([i["status"] for i in d["items"]], ["triaged", "duplicate", "take", "new"])
        self.assertEqual(feedback.tidy(d), 0)                # idempotent
        self.assertNotIn("duplicate", feedback.OPEN)


if __name__ == "__main__":
    unittest.main()
