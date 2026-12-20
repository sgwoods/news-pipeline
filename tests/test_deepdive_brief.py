"""Brief for the editor (Steven, 12-13): every scheduled, queued or suggested topic has a brief (its angle, up to
1,000 characters) that the writer works from. Edited on the dashboard and the email queue page, or sent by email as
"B: <brief>" before the 15:30 draft is written."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import deepdive, editor_note, takes
from tests import gs as gsr

ROOT = Path(__file__).resolve().parent.parent


def fresh():
    root = Path(tempfile.mkdtemp())
    a = deepdive.add_manual(root, "Chip export controls", day="2026-12-13")
    s = deepdive.add_suggestions(root, "2026-12-13", [{"topic": "Sovereign cloud demand", "strength": 4,
                                                       "angle": "Model angle.", "search_hints": ["old hint"]}], [])[0]
    return root, a, s


class SetBrief(unittest.TestCase):
    def test_brief_sets_the_angle_and_hints(self):
        root, a, s = fresh()
        it = deepdive.set_brief(root, s["id"], "  Who pays,\n and when.  ", "EU tender; sovereign  cloud\nGaia-X")
        self.assertEqual(it["angle"], "Who pays, and when.")
        self.assertEqual(it["search_hints"], ["EU tender", "sovereign cloud", "Gaia-X"])
        self.assertEqual(it["brief_by"], "steven")
        self.assertEqual(deepdive.brief_of(it), "Who pays, and when.")
        self.assertEqual(deepdive.angle_for(it), "Who pays, and when.")              # what the writer gets

    def test_hints_unchanged_when_not_given_and_limit_is_1000(self):
        root, a, s = fresh()
        it = deepdive.set_brief(root, s["id"], "x" * 1500)
        self.assertEqual(len(it["angle"]), deepdive.ANGLE_MAX)
        self.assertEqual(deepdive.ANGLE_MAX, 1000)
        self.assertEqual(it["search_hints"], ["old hint"])

    def test_empty_brief_falls_back_to_the_topic(self):
        root, a, s = fresh()
        deepdive.set_brief(root, a["id"], "Something")
        it = deepdive.set_brief(root, a["id"], "")
        self.assertEqual(it["angle"], "Chip export controls")
        self.assertNotIn("brief_at", it)
        self.assertEqual(deepdive.brief_of(it), "")

    def test_only_open_topics(self):
        root, a, s = fresh()
        deepdive.set_status(root, s["id"], "scheduled", for_day="2026-12-14")
        deepdive.set_brief(root, s["id"], "ok when scheduled")
        deepdive.set_status(root, a["id"], "done")
        with self.assertRaises(ValueError):
            deepdive.set_brief(root, a["id"], "too late")
        with self.assertRaises(KeyError):
            deepdive.set_brief(root, "nope", "x")

    def test_manual_add_keeps_a_long_angle(self):
        root = Path(tempfile.mkdtemp())
        it = deepdive.add_manual(root, "Long brief topic", "y" * 900)
        self.assertEqual(len(it["angle"]), 900)

    def test_snapshot_carries_the_brief(self):
        root, a, s = fresh()
        deepdive.set_brief(root, a["id"], "The brief.")
        snap = {x["id"]: x for x in deepdive.snapshot(root)}
        self.assertEqual(snap[a["id"]]["brief"], "The brief.")
        self.assertEqual(snap[s["id"]]["brief"], "Model angle.")


class EmailQueuePage(unittest.TestCase):
    def test_remote_brief_op(self):
        root, a, s = fresh()
        acts = [{"at": "2026-12-13T10:00:00", "op": "brief", "id": s["id"], "topic": "", "angle": "From the phone."},
                {"at": "2026-12-13T10:01:00", "op": "add", "id": "", "topic": "Long one", "angle": "z" * 900}]
        with mock.patch("pipeline.mailer.call", side_effect=lambda cfg, act, **p: {"actions": acts} if act == "ddactions" else {}):
            n = deepdive.apply_remote(root, {}, log=lambda *x: None)
        self.assertEqual(n, 2)
        q = {x["topic"]: x for x in deepdive.load_queue(root)}
        self.assertEqual(q["Sovereign cloud demand"]["angle"], "From the phone.")
        self.assertEqual(len(q["Long one"]["angle"]), 900)

    def test_script_has_the_brief_op_column_and_box(self):
        gs = (ROOT / "scripts" / "apps-script" / "Code.gs").read_text("utf-8")
        self.assertTrue(gsr.has(gs, "QHEAD.push('brief')"))
        self.assertTrue({"brief", "queue", "take"} <= set(gsr.ops(gs)))
        self.assertTrue(gsr.has(gs, "op === 'brief') q[i].brief = clean_(angle, 1000)"))
        page = gs[gs.index("function queuePage_"):gs.index("function stars_")]
        self.assertIn("esc_(r.brief || '')", page)
        self.assertIn("pop === 'brief'", page)
        self.assertTrue(gsr.has(gs, "/^s_B$/i.test(k)"))                       # the one-page form's B box
        self.assertTrue(gsr.has(gs, "/^(\\d{1,2}|T|W|D|N|B)$/"))

    def test_evening_note_has_brief_button_and_reply_hint(self):
        root, a, s = fresh()
        m = editor_note.build(root, {}, "2026-12-13", new_mentions=[])
        self.assertIn("op=brief", m["html"])
        self.assertIn('"B: what the episode should be about"', m["text"])
        self.assertIn(editor_note.note_needle("2026-12-14"), m["subject"])


class ReplySlotB(unittest.TestCase):
    def test_parse_and_slots(self):
        r = takes.parse("B: Focus on who pays.\nKeep it short.\n\nD: Mine.\nF1: B")
        self.assertEqual(r["takes"]["B"], "Focus on who pays. Keep it short.")
        self.assertEqual(r["takes"]["D"], "Mine.")
        self.assertEqual(r["facts"], {"F1": "B"})                               # a fact choice is not a brief
        self.assertIn("B", dict(takes.DD_SLOTS))

    def test_dd_email_and_form_offer_B(self):
        root = Path(tempfile.mkdtemp())
        with mock.patch.object(takes, "dd_sections", return_value=[]):
            m = takes.build_dd_email(root, {}, "2026-12-14", "T")
            page = takes.dd_review_page(root, {}, "2026-12-14", "T")
        self.assertIn("B · Brief for the editor", m["html"])
        self.assertIn("B: a brief for the editor", m["text"])
        self.assertIn('name="s_B"', page)

    def test_fetch_dd_brief_reads_note_and_draft_threads_and_form(self):
        seen = {}

        def replies(root, cfg, day, log=print, needle=""):
            seen["needle"] = needle
            return [{"received": "2026-12-13T09:00:00+00:00", "takes": {"B": "Older brief."}},
                    {"received": "2026-12-13T11:00:00+00:00", "takes": {"N": "a note"}}]
        site = [{"received": "2026-12-13T10:00:00+00:00", "takes": {"B": "Newest brief."}}]
        with mock.patch.object(takes, "fetch_replies", side_effect=replies), \
                mock.patch.object(takes, "fetch_site", return_value=site):
            self.assertEqual(takes.fetch_dd_brief(Path("."), {}, "2026-12-14", log=lambda *a: None), "Newest brief.")
        self.assertIn(takes.dd_subject("2026-12-14"), seen["needle"])
        self.assertIn(editor_note.note_needle("2026-12-14"), seen["needle"])

    def test_site_rows_accept_B(self):
        with mock.patch("pipeline.mailer.call", return_value={"takes": [{"at": "1", "slot": "B", "text": "brief"}]}):
            rows = takes.fetch_site({}, "2026-12-14")
        self.assertEqual(rows[0]["takes"], {"B": "brief"})

    def test_daily_takes_leave_B_to_the_deep_dive(self):
        self.assertIn("B", dict(takes.DD_SLOTS))      # collect() drops DD_SLOTS keys from the edition's takes


class DraftUsesTheBrief(unittest.TestCase):
    def test_brief_reply_lands_on_the_topic_before_the_draft(self):
        root, a, s = fresh()
        target = (dt.date.today() + dt.timedelta(days=1)).isoformat()
        order = []

        def plan(root_, cfg, tgt, llm=None, log=print):
            return deepdive.set_status(root_, a["id"], "scheduled", for_day=tgt)

        def run(root_, cfg, day, **kw):
            order.append(deepdive.scheduled_for(root_, day)["angle"])
            return {"status": "skipped", "reason": "test"}
        with mock.patch.object(deepdive, "plan_ahead", side_effect=plan), \
                mock.patch.object(deepdive, "run", side_effect=run), \
                mock.patch.object(takes, "fetch_dd_brief", return_value="Explain the licence regime."):
            deepdive.draft_tomorrow(root, {}, log=lambda *x: None)
        self.assertEqual(order, ["Explain the licence regime."])            # the writer saw the brief
        self.assertEqual(deepdive.scheduled_for(root, target)["brief_by"], "steven")

    def test_no_brief_leaves_the_angle(self):
        root, a, s = fresh()
        it = deepdive.set_status(root, s["id"], "scheduled", for_day="2026-12-14")
        with mock.patch.object(takes, "fetch_dd_brief", return_value=""):
            self.assertEqual(deepdive.apply_brief_reply(root, {}, "2026-12-14", it, log=lambda *x: None), "")
        with mock.patch.object(takes, "fetch_dd_brief", side_effect=RuntimeError("offline")):
            self.assertEqual(deepdive.apply_brief_reply(root, {}, "2026-12-14", it, log=lambda *x: None), "")
        self.assertEqual(deepdive.load_queue(root)[1]["angle"], "Model angle.")

    def test_brief_after_the_draft_becomes_a_revision_note(self):
        root, a, s = fresh()
        day = "2026-12-14"
        deepdive.set_status(root, a["id"], "done", done_day=day)
        rec = {"status": "written", "draft": True, "pick": {"queue_id": a["id"], "angle": "Chip export controls"}}
        got = {}

        def run(root_, cfg, d, **kw):
            got["notes"] = kw.get("notes")
            got["angle"] = deepdive.scheduled_for(root_, d)["angle"]
            return {"status": "written"}
        with mock.patch.object(deepdive, "latest", return_value=rec), \
                mock.patch("pipeline.drivedocs.fetch_deepdive_draft", return_value={}), \
                mock.patch.object(takes, "fetch_dd_feedback", return_value={"take": "", "notes": "", "brief": "New brief."}), \
                mock.patch.object(deepdive, "written_md", return_value="draft"), \
                mock.patch.object(deepdive, "run", side_effect=run):
            out = deepdive.apply_draft_feedback(root, {}, day, log=lambda *x: None)
        self.assertTrue(out["revised"])
        self.assertIn("New brief.", got["notes"])
        self.assertEqual(got["angle"], "New brief.")


class Dashboard(unittest.TestCase):
    def test_template_and_route(self):
        t = (ROOT / "dashboard" / "templates" / "deepdives.html").read_text("utf-8")
        self.assertIn('action="/api/deep-dives/{{ x.id }}/brief"', t)
        self.assertIn('maxlength="1000"', t)
        self.assertIn("{{ briefform(x) }}", t)
        src = (ROOT / "dashboard" / "explore.py").read_text("utf-8")
        self.assertIn('elif op == "brief"', src)

    @unittest.skipUnless((ROOT / "config.yaml").exists(), "needs a checkout with config.yaml")
    def test_post_brief_needs_csrf_and_saves(self):
        from dashboard.app import create_app
        app = create_app(ROOT)
        c = app.test_client()
        h = {"Host": "127.0.0.1:8775"}
        with mock.patch("pipeline.deepdive.set_brief") as sb, mock.patch("dashboard.explore.Archive"):
            self.assertEqual(c.post("/api/deep-dives/abc/brief", data={"brief": "x"}, headers=h).status_code, 403)
            sb.assert_not_called()
            r = c.post("/api/deep-dives/abc/brief", data={"csrf": app.config["CSRF"], "brief": "The brief", "hints": "a; b"},
                       headers=h)
            self.assertEqual(r.status_code, 302)
            sb.assert_called_once_with(ROOT, "abc", "The brief", "a; b")
            sb.reset_mock()
            c.post("/api/deep-dives/abc/brief", data={"csrf": app.config["CSRF"], "brief": "Only"}, headers=h)
            sb.assert_called_once_with(ROOT, "abc", "Only", None)


if __name__ == "__main__":
    unittest.main()
