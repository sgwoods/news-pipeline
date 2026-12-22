"""Claude Code's sign-in end date, watched ahead (Steven, 12-22: "lets add the signin warning well in advance (monitor
and advise) on the dashboard and on email two days ahead if we forget"). Fixture: the Mac's own `claude auth status
--text` on 12-22 after the 2.1.352 upgrade ("Sign-in ends: between 2026-12-24 and 2026-12-27")."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import alerts, claudeauth, health

TEXT = ("Login method: Claude Max account\nEmail: someone\n"
        "Sign-in ends: between 2026-12-24 and 2026-12-27 (2026-12-27T23:47:47.081Z)\n")


class R:
    def __init__(self, out):
        self.stdout, self.stderr = out, ""


class SignIn(unittest.TestCase):
    def test_parse_keeps_only_the_dates(self):
        self.assertEqual(claudeauth.parse(TEXT), {"earliest": "2026-12-24", "latest": "2026-12-27"})
        self.assertEqual(claudeauth.parse("Sign-in ends: 2027-01-05"), {"earliest": "2027-01-05", "latest": "2027-01-05"})
        self.assertEqual(claudeauth.parse("Login method: token"), {})

    def test_check_writes_no_account_details(self):
        root = Path(tempfile.mkdtemp())
        rec = claudeauth.check(root, dt.date(2026, 12, 22), run=lambda *a, **k: R(TEXT))
        self.assertEqual(rec["days_left"], 2)
        saved = (root / claudeauth.STATE).read_text()
        self.assertNotIn("someone", saved)
        self.assertNotIn("Max", saved)

    def test_warn_a_week_ahead_and_say_what_to_do(self):
        rec = claudeauth.parse(TEXT)
        self.assertEqual(claudeauth.note(rec, dt.date(2026, 12, 10)), "")              # 14 days: quiet
        n = claudeauth.note(rec, dt.date(2026, 12, 18))
        self.assertIn("in 6 days", n)
        self.assertIn("claude auth login", n)
        self.assertIn("may have ended", claudeauth.note(rec, dt.date(2026, 12, 25)))

    def test_the_tile_turns_amber(self):
        root = Path(tempfile.mkdtemp())
        (root / "data/state").mkdir(parents=True)
        (root / claudeauth.STATE).write_text(json.dumps({**claudeauth.parse(TEXT), "checked": "2026-12-22"}))

        class D(dt.date):
            @classmethod
            def today(cls):
                return dt.date(2026, 12, 22)
        with mock.patch.object(health.dt, "date", D):
            tiles = health.board(root, {}).get("tiles") or []
        t = [x for x in tiles if x.get("name") == "Claude CLI"]
        self.assertTrue(t)
        self.assertEqual(t[0]["state"], health.WARN)
        self.assertIn("in 2 days", t[0]["note"])

    def test_the_email_says_what_to_do(self):
        m = alerts.build("claude-signin", "2026-12-22", detail="Claude sign-in ends 2026-12-24 to 2026-12-27")
        self.assertIn("claude auth login", m["text"])
        self.assertTrue(m["subject"].startswith("AI Briefing"))


if __name__ == "__main__":
    unittest.main()
