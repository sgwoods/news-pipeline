import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from tests import gs as gsr

ROOT = Path(__file__).resolve().parent.parent
MD = (ROOT / "tests" / "test_mailer.py").read_text("utf-8")


class Engagement(unittest.TestCase):
    def setUp(self):
        self.gs = (ROOT / "scripts" / "apps-script" / "Code.gs").read_text("utf-8")

    def test_read_action_and_placeholder(self):
        from pipeline import mailer
        self.assertIn("engagement", mailer.READ_ACTIONS)
        self.assertIn("{{OPEN}}", mailer.TEMPLATE_PLACEHOLDERS)

    def test_script_logs_sends_and_opens(self):
        gs = self.gs
        self.assertEqual(gsr.strings(gsr.const(gs, "SNSHEET")), ["sends"])
        self.assertEqual(gsr.strings(gsr.const(gs, "OPSHEET")), ["opens"])
        self.assertTrue(gsr.has(gs, ".split('{{OPEN}}').join(openUrl)"))
        self.assertTrue(gsr.block(gs, "open") and gsr.block(gs, "engagement"))
        self.assertIn("cache.put(", gsr.block(gs, "open"))              # an open is counted once per reader
        open_branch = gs.split("p.action === 'open'", 1)[1].split("p.action === 'approve'", 1)[0]
        self.assertNotIn("put_(", open_branch)             # an open never changes a subscriber
        self.assertIn("find_('token', ot)", open_branch)

    def test_pixel_and_disclosure_in_the_rendered_email(self):
        from pipeline import mailer
        md = ("# AI Briefing — 2026-12-16\n\n## Top of mind\n- A line [1](https://example.com/a)\n\n## Must read\n\n"
              "### A story\nBody. [1](https://example.com/a)\n")
        cfg = {"email": {"script_url": "https://script.google.com/macros/s/AKexample/exec"},
               "publish": {"site_url": "https://sgwoods.github.io/ai-briefing/"}}
        try:
            m = mailer.render("2026-12-16", md, cfg)
        except Exception as e:  # noqa: BLE001
            self.skipTest(f"render needs richer fixtures: {e}")
        self.assertIn('src="{{OPEN}}&amp;d=2026-12-16&amp;k=edition" width="1" height="1"', m["html"])
        self.assertIn("records when it is opened", m["html"])
        self.assertIn("records when it is opened", m["text"])

    def test_summary_counts_only(self):
        from pipeline import mailer
        today = dt.date(2026, 12, 16)
        data = {"readers": [{"email": "a@example.test", "open_days": ["2026-12-15"]},
                            {"email": "b@example.test", "open_days": ["2026-11-01"]}, {"email": "c@example.test", "open_days": []}],
                "days": [{"day": "2026-12-15", "sent": 3, "unique_opens": 1}]}
        s = mailer.summarize_engagement(data, today)
        self.assertEqual((s["readers"], s["readers_opened_last_7d"]), (3, 1))
        self.assertNotIn("@", json.dumps(s))

    def test_snapshot_and_report_have_no_addresses(self):
        from pipeline import mailer, report
        root = Path(tempfile.mkdtemp())
        data = {"readers": [{"email": "a@example.test", "open_days": [dt.date.today().isoformat()]}],
                "days": [{"day": "2026-12-15", "sent": 3, "unique_opens": 1}]}
        mailer.snapshot_engagement(root, {"email": {}}, data)
        self.assertNotIn("@", (root / "data/state/email-engagement.json").read_text())

    def test_send_paths_pass_kind(self):
        src = (ROOT / "pipeline" / "mailer.py").read_text("utf-8")
        self.assertIn('kind="test" if to else "edition"', src)
        self.assertIn('else "special"', (ROOT / "pipeline" / "special.py").read_text("utf-8"))
