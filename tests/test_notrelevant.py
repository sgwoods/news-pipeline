""""Not relevant" (Steven, 12-14): a button on every deep-dive suggestion and watchlist mention in the evening note,
the email queue page and the dashboard. It asks why (optional), dismisses a suggestion or hides a mention, and
records the mark in data/feedback/not-relevant.jsonl, which the news gate, the suggestion prompt and the Saturday
critic email learn from. Topics and headlines are real (the deep-dive queue and watchlist mentions of 12-02 to 12-14)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import critic, deepdive, editor_note, notrelevant, watchlist
from tests import gs as gsr

ROOT = Path(__file__).resolve().parent.parent
DAY = "2026-12-14"
WHY = "a different company with the same name"
OFF = "unrelated to the newsletter's AI purpose"
FORD = "Huge Ford Ranger class action launched"
POOL = "AI coding startup Poolside raises $500M from eBay, Nvidia, and others"
ARTS = "Arts In Motion on BBC News HD: full details and when it's on"
# Real suggestion topics from data/deepdive_queue.json
TOPICS = ["Vibe-coding app builders: is there anything that holds users?",
          "Forward-deployed lawyers: software margins or a services firm?",
          "METR's doubling trend: benchmark speed versus research speed",
          "Open on-device speech models and the per-minute ASR business",
          "Canada's Bill C-22: lawful access, encryption and metadata",
          "Can agents cut your inference bill? Inco and AutoInference",
          "Who pays for the grid: Hawley's data center moratorium",
          "Small surrogate models replacing physics simulation: Crashtral",
          "Sparse MoE: can 4.1B active parameters match 32B dense?",
          "Insurance claims as proof of self-driving safety",
          "When a lab raises its own risk ratings",
          "Cost per task: reading GPT-6.3 Astra's tenfold claim",
          "A state compute limit: what California's SB 27 would cap",
          "Supervised autonomy in surgery: what Polaris's ten cases show",
          "Pretraining a 72B MoE in 18 days on TPUs",
          "Nationalizing AI: what security clearances would mean for labs",
          "Spatial reasoning in language models: what GPT-6.3's 3D test shows",
          "Why GPU rental prices are splitting by chip generation",
          "Nvidia's late 10-Q: probes, export review, control weaknesses",
          "Six AI futures: how to use scenarios without forecasting",
          "Who grades the robots? Evaluation as a robotics moat",
          "OpenAI's enterprise slowdown: are AI budgets shrinking or switching?",
          "Can post-training fix what pretraining data taught?",
          "Video-action models: can image generators run robot hands?",
          "When a user says they'll hurt someone: chatbot duty to act"]


def fresh():
    root = Path(tempfile.mkdtemp())
    s = deepdive.add_suggestions(root, DAY, [{"topic": TOPICS[0], "strength": 3}], [])[0]
    watchlist.add_mentions(root, [
        {"company": "Ranger", "title": FORD, "url": "https://news.example/ford",
         "source": "news", "via": "news.example", "found": "2999-01-01T00:00:00"},
        {"company": "Poolside", "title": POOL, "url": "https://news.example/pool",
         "source": "news", "via": "news.example", "found": "2999-01-01T00:00:00"}])
    ms = {m["company"]: m for m in watchlist.mentions(root, 3650)}
    return root, s, ms


def rows(root):
    p = root / notrelevant.FILE
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


class RoundTrip(unittest.TestCase):
    def test_email_queue_page_ops_apply_at_the_next_run(self):
        root, s, ms = fresh()
        ford = ms["Ranger"]
        acts = [{"at": "2026-12-14T21:00:00", "op": "irrelevant", "id": s["id"], "topic": s["topic"], "angle": OFF},
                {"at": "2026-12-14T21:01:00", "op": "irrelevant", "id": "m-" + ford["id"],
                 "topic": f"Ranger: {FORD}", "angle": WHY},
                {"at": "2026-12-14T21:02:00", "op": "irrelevant", "id": "m-0123456789ab",
                 "topic": f"Motion: {ARTS}", "angle": ""}]
        with mock.patch("pipeline.mailer.call", side_effect=lambda cfg, act, **p: {"actions": acts} if act == "ddactions" else {}):
            n = deepdive.apply_remote(root, {}, log=lambda *x: None)
        self.assertEqual(n, 3)
        it = next(x for x in deepdive.load_queue(root) if x["id"] == s["id"])
        self.assertEqual(it["status"], "dismissed")
        self.assertTrue(it["not_relevant"])
        self.assertEqual(it["not_relevant_why"], OFF)
        r = rows(root)
        self.assertEqual([x["kind"] for x in r], ["suggestion", "mention", "mention"])
        self.assertEqual({k: r[0][k] for k in ("topic", "title", "why", "via")},
                         {"topic": s["topic"], "title": s["topic"], "why": OFF, "via": "email"})
        self.assertEqual({k: r[1][k] for k in ("company", "title", "url", "why", "via", "id")},
                         {"company": "Ranger", "title": FORD, "url": "https://news.example/ford",
                          "why": WHY, "via": "email", "id": ford["id"]})
        self.assertEqual((r[2]["company"], r[2]["title"], r[2]["why"]), ("Motion", ARTS, ""))   # no longer in the store
        for x in r:
            self.assertIn("at", x)
        # the mention is hidden from the note and the dashboard, kept in the store
        self.assertEqual([m["company"] for m in watchlist.mentions(root, 3650)], ["Poolside"])
        self.assertEqual(len(watchlist.mentions(root, 3650, include_hidden=True)), 2)

    def test_dashboard_marks(self):
        root, s, ms = fresh()
        notrelevant.mark_suggestion(root, s["id"], "  unrelated to the   newsletter's AI purpose ", via="dashboard")
        notrelevant.mark_mention(root, ms["Poolside"]["id"], "", via="dashboard")
        r = rows(root)
        self.assertEqual((r[0]["why"], r[0]["via"]), (OFF, "dashboard"))
        self.assertEqual((r[1]["company"], r[1]["why"]), ("Poolside", ""))
        with self.assertRaises(KeyError):
            notrelevant.mark_mention(root, "nope")
        with self.assertRaises(KeyError):
            notrelevant.mark_suggestion(root, "nope")

    def test_script_has_the_op_page_and_prompt(self):
        gs = (ROOT / "scripts" / "apps-script" / "Code.gs").read_text("utf-8")
        self.assertIn("irrelevant", gsr.ops(gs))
        self.assertTrue(gsr.has(gs, "op === 'irrelevant') q.splice(i, 1)"))
        page = gs[gs.index("function queuePage_"):gs.index("function stars_")]
        self.assertIn("pop === 'irrelevant'", page)
        self.assertIn("pick.indexOf('m-') === 0", page)
        self.assertIn('placeholder="Why?', page)                         # the box asks why
        self.assertIn("nrBox(r)", page)
        self.assertIn("font-size:16px", page[page.index("var nrForm"):page.index("var nrBox")])   # no zoom on phones
        self.assertLessEqual(len("irrelevant"), 10)                    # the queue link's op is cut at 10 characters
        self.assertIn("clean_(p.op, 10)", gs)


class EveningNote(unittest.TestCase):
    def test_buttons_on_suggestions_and_mentions(self):
        root, s, ms = fresh()
        new = list(ms.values())
        m = editor_note.build(root, {}, DAY, new_mentions=new)
        self.assertIn(f"pick={s['id']}&amp;op=irrelevant", m["html"])
        for x in new:
            self.assertIn(f"pick=m-{x['id']}&amp;op=irrelevant", m["html"])
            self.assertIn(f"pick=m-{x['id']}&op=irrelevant", m["text"])
        self.assertIn("✕ Not relevant", m["html"])
        self.assertIn("✕ Not relevant: {{SCRIPT}}", m["text"])
        self.assertIn(notrelevant.WHY_PROMPT, m["text"])
        self.assertIn("op=suggest&amp;topic=Ranger", m["html"])            # Suggest keeps no pick
        self.assertNotIn("pick=m-" + ms["Ranger"]["id"] + "&amp;op=suggest", m["html"])

    def test_marked_mention_is_not_shown(self):
        root, s, ms = fresh()
        notrelevant.mark_mention(root, ms["Ranger"]["id"], WHY)
        m = editor_note.build(root, {}, DAY, new_mentions=list(ms.values()))
        self.assertNotIn(FORD, m["text"])
        self.assertIn(POOL, m["text"])
        m = editor_note.build(root, {}, DAY)                              # the default: the last day's mentions
        self.assertNotIn(FORD, m["text"])


class SuggestionPrompt(unittest.TestCase):
    def test_marks_and_whys_go_into_the_prompt(self):
        root, s, ms = fresh()
        for i, t in enumerate(TOPICS):
            notrelevant.record(root, "suggestion", t, why=OFF if i % 2 else "", via="email", topic=t)
        (root / "perspective.md").write_text("lens")
        seen = {}

        def ask(llm, system, user, n):
            seen["user"] = user
            return {"candidates": [], "best": -1}
        with mock.patch.object(deepdive, "today_block", return_value=("1. story", [{"headline": "h", "ids": []}])), \
                mock.patch("pipeline.stages._ask", side_effect=ask):
            deepdive.suggest(root, {"paths": {"perspective": "perspective.md"}}, DAY, llm=object(), log=lambda *x: None)
        u = seen["user"]
        self.assertIn("STEVEN MARKED THESE NOT RELEVANT, AND WHY", u)
        self.assertIn(f"- {TOPICS[24]} (no reason given)", u)
        self.assertIn(f"- {TOPICS[23]} (why: {OFF})", u)
        self.assertNotIn(f"- {TOPICS[4]}", u)                              # the latest 20 only
        self.assertNotIn("{{not_relevant}}", u)

    def test_empty(self):
        self.assertEqual(notrelevant.suggestion_block(Path(tempfile.mkdtemp())), "(none yet)")


class WeeklyCritic(unittest.TestCase):
    def test_grouped_by_company_with_proposals(self):
        root = Path(tempfile.mkdtemp())
        (root / "watchlist.yaml").write_text(
            "companies:\n- name: Poolside\n  relation: portfolio\n  site: poolside.ai\n"
            "- name: Ranger\n  relation: portfolio\n  qualifiers: [Victoria]\n"
            "  query: '\"Ranger\" (\"Victoria\" OR startup OR funding)'\n  site: rangerx.ai\n")
        before = (root / "watchlist.yaml").read_text()
        at = "2026-12-12T10:00:00"
        for t, why in [("From Poolside to Courtside Aboard Feadship Yacht Love", WHY),
                       ("Cruise Passenger Blocks Poolside Loungers on Norwegian Gem", "")]:
            notrelevant.record(root, "mention", t, "https://news.example/" + t[:12], why, "email", company="Poolside", at=at)
        notrelevant.record(root, "mention", FORD, "https://news.example/f", WHY, "email", company="Ranger", at=at)
        notrelevant.record(root, "suggestion", TOPICS[6], why=OFF, topic=TOPICS[6], at=at)
        notrelevant.record(root, "mention", "Andrew Ranger MP on concerns over cuts to youth employment funding",
                           "https://news.example/o", "", "email", company="Ranger", at="2026-11-01T10:00:00")
        html, text = critic.not_relevant(root, DAY)
        t = "\n".join(text)
        self.assertIn("Poolside (2)", t)
        self.assertIn("Ranger (1)", t)
        self.assertNotIn("Andrew Ranger MP", t)                            # older than the week
        self.assertIn(f"Deep-dive suggestions (1): {TOPICS[6]}", t)
        self.assertIn("Proposed watchlist.yaml changes", t)
        self.assertIn("Poolside: query: '\"Poolside\"", t)
        self.assertIn("qualifiers: [poolside.ai, AI]", t)
        self.assertNotIn("Ranger: query", t)                               # one mark: no proposal
        self.assertIn(f"(your reasons: {WHY})", t)
        self.assertIn("Proposed watchlist.yaml changes", html)
        self.assertEqual((root / "watchlist.yaml").read_text(), before)    # never written

    def test_quiet_week(self):
        html, text = critic.not_relevant(Path(tempfile.mkdtemp()), DAY)
        self.assertEqual(text, ["No marks in the last 7 days."])


class Dashboard(unittest.TestCase):
    def test_templates(self):
        t = (ROOT / "dashboard" / "templates" / "deepdives.html").read_text("utf-8")
        self.assertIn('action="/api/deep-dives/{{ x.id }}/irrelevant"', t)
        self.assertIn('placeholder="Why? e.g. a different company with the same name"', t)
        w = (ROOT / "dashboard" / "templates" / "watchlist.html").read_text("utf-8")
        self.assertIn('action="/api/watchlist/irrelevant"', w)
        self.assertIn('placeholder="Why? e.g. a different company with the same name"', w)

    @unittest.skipUnless((ROOT / "config.yaml").exists(), "needs a checkout with config.yaml")
    def test_posts_need_csrf(self):
        from dashboard.app import create_app
        app = create_app(ROOT)
        c = app.test_client()
        h = {"Host": "127.0.0.1:8775"}
        tok = app.config["CSRF"]
        with mock.patch("pipeline.notrelevant.mark_suggestion") as ms, \
                mock.patch("pipeline.notrelevant.mark_mention", return_value={"company": "Poolside"}) as mm, \
                mock.patch("dashboard.explore.Archive"):
            self.assertEqual(c.post("/api/deep-dives/abc/irrelevant", data={"why": "x"}, headers=h).status_code, 403)
            self.assertEqual(c.post("/api/watchlist/irrelevant", data={"id": "m1"}, headers=h).status_code, 403)
            ms.assert_not_called()
            mm.assert_not_called()
            r = c.post("/api/deep-dives/abc/irrelevant", data={"csrf": tok, "why": OFF}, headers=h)
            self.assertEqual(r.status_code, 302)
            ms.assert_called_once_with(ROOT, "abc", OFF, via="dashboard")
            r = c.post("/api/watchlist/irrelevant", data={"csrf": tok, "id": "m1", "why": WHY}, headers=h)
            self.assertEqual(r.status_code, 302)
            mm.assert_called_once_with(ROOT, "m1", WHY, via="dashboard")


if __name__ == "__main__":
    unittest.main()
