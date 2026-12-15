"""12-15 (Steven: "sure do them together"): the editor's note rides in the 15:30 draft email of tomorrow's deep dive.
The separate morning note stops (email.editor_note: true keeps it); with no draft email at 15:30 the note goes alone."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import run
from pipeline import deepdive, editor_note, mailer, ntfy, takes, watchlist

from tests import test_deepdive as td

PAGE_H = "{{SCRIPT}}?action=queue&amp;t={{OWNER}}"


def _now(**kw) -> str:
    return (dt.datetime.now() - dt.timedelta(**kw)).isoformat(timespec="seconds")


def _queue(root: Path):
    today = dt.date.today().isoformat()
    a = deepdive.add_manual(root, "How AI proofs get checked", day=today)
    b = deepdive.add_manual(root, "Lab economics in the filings", day=today)
    deepdive.add_suggestions(root, today, [{"topic": "Sovereign cloud demand", "strength": 5, "why_today": "Filings"}], [])
    s = next(x for x in deepdive.load_queue(root) if x["status"] == "suggested")
    return today, a, b, s


def _draft(subject="AI Briefing · your take on tomorrow's deep dive · test"):
    return {"subject": subject, "text": "DRAFT TEXT\n", "html": "<div>DRAFT HTML</div>"}


class Mode(unittest.TestCase):
    def test_values(self):
        self.assertEqual(editor_note.mode({}), "draft")
        self.assertEqual(editor_note.mode({"email": {"editor_note": "draft"}}), "draft")
        self.assertEqual(editor_note.mode({"email": {"editor_note": True}}), "morning")
        self.assertEqual(editor_note.mode({"email": {"editor_note": "morning"}}), "morning")
        self.assertEqual(editor_note.mode({"email": {"editor_note": False}}), "off")
        self.assertFalse(editor_note.in_morning({}))
        self.assertTrue(editor_note.in_morning({"email": {"editor_note": True}}))


class Fold(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.today, self.a, self.b, self.s = _queue(self.root)
        deepdive.set_take(self.root, self.a["id"], "Sneaky {{OWNER}} here")
        watchlist.add_mentions(self.root, [{"company": "Cohere", "title": "", "url": "https://cohere.com/blog",
                                            "source": "news", "found": _now(hours=2)}])

    def test_sections_after_the_draft_with_every_button(self):
        m = editor_note.fold(self.root, {}, self.today, _draft())
        self.assertTrue(m["note"])
        self.assertTrue(m["subject"].startswith("AI Briefing · your take on tomorrow's deep dive"))  # replies match
        self.assertTrue(m["text"].startswith("DRAFT TEXT"))
        self.assertTrue(m["html"].startswith("<div>DRAFT HTML</div>"))
        self.assertLess(m["html"].index("DRAFT HTML"), m["html"].index("Your editor"))
        self.assertNotIn("TOMORROW'S DEEP DIVE", m["text"])                 # the draft is tomorrow's deep dive
        for s in ("UP NEXT, AFTER TOMORROW", "NEW SUGGESTIONS TODAY", "WATCHLIST: NEW MENTIONS", "Cohere: https://cohere.com/blog"):
            self.assertIn(s, m["text"])
        page = "{{SCRIPT}}?action=queue&t={{OWNER}}"
        for op in ("take", "brief", "down", "dismiss"):                       # the next to air
            self.assertIn(f"{page}&pick={self.a['id']}&op={op}", m["text"])
        for op in ("next", "take", "dismiss"):                               # the last one
            self.assertIn(f"&pick={self.b['id']}&op={op}", m["text"])
        for op in ("next", "queue", "take", "dismiss", "irrelevant"):        # a suggestion
            self.assertIn(f"&pick={self.s['id']}&op={op}", m["text"])
        self.assertIn("&pick=m-", m["text"])                                 # the mention's Not relevant button
        self.assertIn(PAGE_H + "&amp;pick=", m["html"])                      # placeholders survive defusing
        self.assertNotIn("Sneaky {{OWNER}}", m["html"] + m["text"])          # a take can't inject the token
        self.assertIn("Only you receive this email", m["html"])

    def test_note_alone_unchanged_when_tomorrow_is_not_drafted(self):
        m = editor_note.preview(self.root, {}, self.today)
        self.assertFalse(m["note"])
        self.assertIn("TOMORROW'S DEEP DIVE", m["text"])
        self.assertEqual(m, editor_note.build(self.root, {}, self.today) | {"note": False})

    def test_mentions_since_the_last_note(self):
        watchlist.add_mentions(self.root, [{"company": "Mistral AI", "title": "", "url": "https://mistral.ai/news",
                                            "source": "news", "found": _now(hours=30)}])
        self.assertEqual({m["company"] for m in editor_note.fresh_mentions(self.root)}, {"Cohere"})   # 24 h
        p = self.root / editor_note.STAMP
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"day": "x", "at": _now(hours=40)}))
        self.assertEqual({m["company"] for m in editor_note.fresh_mentions(self.root)}, {"Cohere", "Mistral AI"})
        p.write_text(json.dumps({"day": "x", "at": _now(hours=1)}))
        self.assertEqual(editor_note.fresh_mentions(self.root), [])


class Send(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.today, self.a, *_ = _queue(self.root)
        self.target = (dt.date.fromisoformat(self.today) + dt.timedelta(days=1)).isoformat()
        self.sent = []

    def _call(self, cfg, act, _alert=False, **p):
        self.sent.append((act, p))
        return {"ok": True}

    def test_one_email_logged_and_stamped(self):
        logs = []
        with mock.patch.object(mailer, "call", side_effect=self._call), \
                mock.patch.object(mailer, "ecfg", return_value={"test_to": "owner@example.com"}), \
                mock.patch.object(takes, "dd_sections", return_value=[]):
            r = editor_note.send_draft(self.root, {}, self.target, "How AI proofs get checked", doc="https://docs/x",
                                       log=logs.append)
        self.assertEqual((r["ok"], r["note"]), (True, True))
        acts = [a for a, _ in self.sent]
        self.assertEqual(acts, ["setqueue", "send"])                         # the queue page's snapshot first
        p = self.sent[-1][1]
        self.assertEqual(p["subject"], takes.dd_subject(self.target))
        self.assertIn("{{OWNERT}}", p["html"])                               # the draft's one-page form link
        self.assertIn(PAGE_H, p["html"])                                     # the note's queue page
        self.assertTrue(any(s.startswith("Draft email sent to the owner") and "editor's note" in s for s in logs))
        self.assertTrue(editor_note.sent_today(self.root, self.today))
        self.assertEqual(editor_note._doc(self.root, self.today, self.target), "https://docs/x")

    def test_off_sends_the_draft_alone(self):
        with mock.patch.object(mailer, "call", side_effect=self._call), \
                mock.patch.object(mailer, "ecfg", return_value={"test_to": "owner@example.com"}), \
                mock.patch.object(takes, "dd_sections", return_value=[]):
            r = editor_note.send_draft(self.root, {"email": {"editor_note": False}}, self.target, "T", log=lambda *a: None)
        self.assertFalse(r["note"])
        self.assertEqual([a for a, _ in self.sent], ["send"])
        self.assertNotIn("Your editor", self.sent[0][1]["html"])
        self.assertFalse(editor_note.sent_today(self.root, self.today))

    def test_after_draft(self):
        cfg = {"email": {"enabled": True}}
        with mock.patch.object(editor_note, "send", side_effect=lambda *a, **k: self.sent.append("note") or {"ok": True}):
            editor_note.after_draft(self.root, cfg, self.today, {"status": "drafted", "note": True}, log=lambda *a: None)
            self.assertEqual(self.sent, [])                                  # it was in the draft email
            editor_note.after_draft(self.root, cfg, self.today, {"skipped": "nothing to draft"}, log=lambda *a: None)
            self.assertEqual(self.sent, ["note"])                            # no draft email: the note alone
            editor_note.after_draft(self.root, {"email": {"enabled": True, "editor_note": True}}, self.today,
                                    {"skipped": "x"}, log=lambda *a: None)
            self.assertEqual(self.sent, ["note"])                            # morning mode: sent in the morning


class RunWiring(unittest.TestCase):
    def test_morning_note_only_in_morning_mode(self):
        calls = []
        with mock.patch("pipeline.editor_note.send", lambda *a, **k: calls.append("note") or {"skipped": "x"}), \
                mock.patch("builtins.print", lambda *a, **k: None):
            run._morning_note({"email": {"enabled": True}}, "2026-12-15")
            self.assertEqual(calls, [])
            run._morning_note({"email": {"enabled": True, "editor_note": True}}, "2026-12-15")
            self.assertEqual(calls, ["note"])

    def test_note_send_explains_without_a_draft(self):
        out = []
        with mock.patch.object(run, "ROOT", Path(tempfile.mkdtemp())), \
                mock.patch("pipeline.editor_note.send_draft", side_effect=AssertionError("no send")), \
                mock.patch("builtins.print", lambda *a, **k: out.append(" ".join(map(str, a)))):
            self.assertEqual(run._note_send({}, "2026-12-15"), 1)
        self.assertIn("15:30 draft email", out[0])


class DraftTomorrow(unittest.TestCase):
    setUp, tearDown = td.DeepDive.setUp, td.DeepDive.tearDown

    def test_the_draft_email_carries_the_note(self):
        self.cfg["email"] = {"test_to": "o@x.com", "script_url": "https://script.google.com/x"}
        self.cfg["deepdive"]["flagship"] = {"enabled": False}
        deepdive.add_manual(self.root, "How AI proofs get checked")
        deepdive.add_manual(self.root, "Lab economics in the filings")
        saved, logs = {}, []
        with mock.patch.object(deepdive, "_backend", return_value=td.Fake(td.WRITE)), \
                mock.patch.object(deepdive, "suggest", return_value={"best": None}), \
                mock.patch.object(mailer, "call", side_effect=lambda cfg, a, **p: saved.setdefault(a, []).append(p) or {"ok": True, "url": "https://docs/x"}), \
                mock.patch.object(ntfy, "notify", return_value=True):
            out = deepdive.draft_tomorrow(self.root, self.cfg, log=logs.append)
        self.assertEqual((out["status"], out["email"], out["note"]), ("drafted", True, True))
        self.assertEqual(len(saved["send"]), 1)                              # one email, not two
        html = saved["send"][0]["html"]
        self.assertIn("Your editor", html)
        self.assertIn("Lab economics in the filings", html)                  # the queue after tomorrow
        self.assertIn("setqueue", saved)
        self.assertTrue(any(str(s).startswith("Draft email sent to the owner") for s in logs))
        today = dt.date.today().isoformat()
        self.assertTrue(editor_note.sent_today(self.root, today))
        m = editor_note.preview(self.root, self.cfg, today)                  # ./np note preview shows that email
        self.assertTrue(m["note"])
        self.assertEqual(m["subject"], saved["send"][0]["subject"])


if __name__ == "__main__":
    unittest.main()
