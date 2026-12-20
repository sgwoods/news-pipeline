import datetime as dt
import json
import re
import tempfile
import unittest
from pathlib import Path
from tests import gs as gsr

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = "https://script.google.com/macros/s/AKfycbExampleExampleExample/exec"
CFG = {"email": {"script_url": SCRIPT, "enabled": True}, "publish": {"site_url": "https://sgwoods.github.io/ai-briefing/"}}


class ConfirmPage(unittest.TestCase):
    def test_page_confirms_in_background_with_button_fallback(self):
        from pipeline import site
        h = site.confirm_page(CFG)
        self.assertIn(SCRIPT, h)
        self.assertIn("action=confirm&cb=npConfirmed", h)      # JSONP through a script tag
        self.assertIn("setTimeout(fallback", h)
        self.assertIn('id="go"', h)
        self.assertIn("Confirm my subscription", h)
        self.assertNotRegex(h, r"[A-Za-z0-9._-]+@[A-Za-z0-9-]+\.[a-z]{2,}")   # no addresses

    def test_no_page_without_script_url(self):
        from pipeline import site
        self.assertEqual(site.confirm_page({"email": {}}), "")

    def test_landing_copy_names_the_sender_and_spam_folders(self):
        src = (ROOT / "pipeline" / "site.py").read_text("utf-8")
        self.assertIn("from AI Briefing", src)
        self.assertIn("Promotions and Spam", src)


class CodeGs(unittest.TestCase):
    def setUp(self):
        self.gs = (ROOT / "scripts" / "apps-script" / "Code.gs").read_text("utf-8")

    def test_emails_link_to_the_site_page_with_direct_fallback_in_text(self):
        self.assertIn("'confirm.html?t=' + r.token", self.gs)
        for fn in ("function confirmEmail_", "function remindEmail_"):
            body = self.gs.split(fn, 1)[1].split("\nfunction ", 1)[0]
            self.assertIn("confirmLink_(r)", body)
            self.assertIn("directConfirmLink_(r)", body)
            self.assertNotIn("selfUrl_() + '?action=confirm", body)

    def test_jsonp_confirm_validates_callback(self):
        self.assertIn("p.action === 'confirm' && p.cb", self.gs)
        self.assertIn("/^[A-Za-z_][A-Za-z0-9_]{0,40}$/", self.gs)

    def test_check_your_inbox_names_sender_and_folders(self):
        self.assertIn("senderLine_()", self.gs)
        self.assertTrue(gsr.has(self.gs, "Promotions") and gsr.has(self.gs, "Spam"))

    def test_first_reminder_after_two_days(self):
        self.assertEqual(gsr.const(self.gs, "REMIND_AFTER_DAYS"), "2")
        rem = gsr.block(self.gs, "remind")
        self.assertIn("r.created", rem)                                    # counted from sign-up
        self.assertIn("REMIND_AFTER_DAYS", rem)


class PendingCheck(unittest.TestCase):
    def test_stale_pending_counts_dates_only(self):
        from pipeline import mailer
        now = dt.datetime(2026, 12, 16, 12, tzinfo=dt.timezone.utc)
        subs = [{"email": "a@example.test", "status": "pending", "created": "2026-12-10T08:00:00.000Z"},
                {"email": "b@example.test", "status": "pending", "created": "2026-12-16T08:00:00.000Z"},
                {"email": "c@example.test", "status": "active", "created": "2026-12-01T08:00:00.000Z"}]
        r = mailer.stale_pending(subs, now=now)
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["dates"], ["2026-12-10"])
        self.assertNotIn("@", json.dumps(r))

    def test_snapshot_and_report_have_no_addresses(self):
        from pipeline import mailer, report
        root = Path(tempfile.mkdtemp())
        old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=5)).isoformat()
        mailer.snapshot_pending(root, {"email": {}}, [{"email": "x@example.test", "status": "pending", "created": old}])
        txt = (root / "data" / "state" / "email-pending.json").read_text("utf-8")
        self.assertNotIn("@", txt)
        self.assertEqual(json.loads(txt)["count"], 1)
        self.assertEqual(mailer.REMIND_AFTER_DAYS, 2)

    def test_remind_passes_days(self):
        from unittest import mock
        from pipeline import mailer
        with mock.patch("pipeline.mailer.call", return_value={"ok": True}) as c:
            mailer.remind({"email": {}})
        self.assertEqual(c.call_args.kwargs["days"], "2")
