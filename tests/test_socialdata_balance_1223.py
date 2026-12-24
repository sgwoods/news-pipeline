"""The paid backup's balance (Steven, 12-23: "send an alert if we get down to a week left based on historical. Be sure
to record the ongoing balance in the dashboard"). The balance reply is the real shape recorded 12-23."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import alerts, xrelay

CFG = {"x_relay": {"providers": ["nitter", "socialdata"]}}


class Resp:
    def __init__(self, code, body):
        self.status_code, self.text = code, json.dumps(body)


class SD:
    def __init__(self, usd, code=200):
        self.usd, self.code, self.calls = usd, code, []

    def get(self, url):
        self.calls.append(url)
        return Resp(self.code, {"balance_usd": self.usd} if self.code == 200 else {"message": "Unauthenticated."})

    def close(self):
        pass


def at(day):
    return dt.datetime.fromisoformat(f"2026-12-{day:02d}T10:00:00+00:00")


class Runway(unittest.TestCase):
    def test_rate_from_drops_and_a_top_up_is_not_spending(self):
        h = [{"day": "2026-12-01", "usd": 2.0}, {"day": "2026-12-05", "usd": 1.6},
             {"day": "2026-12-06", "usd": 11.6}, {"day": "2026-12-11", "usd": 11.0}]
        rw = xrelay.runway(h)
        self.assertAlmostEqual(rw["per_day"], 0.1)                # $1.00 spent over 10 days
        self.assertAlmostEqual(rw["days_left"], 110)
        self.assertIsNone(xrelay.runway(h[:1])["per_day"])        # one day: no rate yet

    def test_window_is_the_last_thirty_days(self):
        h = [{"day": "2026-10-01", "usd": 9.0}, {"day": "2026-11-15", "usd": 3.0}, {"day": "2026-12-15", "usd": 3.0}]
        rw = xrelay.runway(h)                                     # the October drop is out of the window
        self.assertEqual((rw["per_day"], rw["days_left"]), (0.0, None))


class Check(unittest.TestCase):
    def test_once_a_day_recorded_and_shown(self):
        root = Path(tempfile.mkdtemp())
        sd = SD(10.1)
        xrelay.balance(root, CFG, now=at(23), sd=sd, log=lambda *_: None)
        xrelay.balance(root, CFG, now=at(23) + dt.timedelta(hours=5), sd=sd, log=lambda *_: None)
        self.assertEqual(len(sd.calls), 1)
        self.assertTrue(sd.calls[0].endswith("/user/balance"))
        st = xrelay.status(root)["socialdata"]
        self.assertEqual(st["history"], [{"day": "2026-12-23", "usd": 10.1}])
        self.assertEqual(st["runway"]["usd"], 10.1)

    def test_refresh_after_a_backup_read(self):
        root = Path(tempfile.mkdtemp())
        sd = SD(10.1)
        xrelay.balance(root, CFG, now=at(23), sd=sd, log=lambda *_: None)
        xrelay.balance(root, CFG, refresh=True, now=at(23), sd=sd, log=lambda *_: None)
        self.assertEqual(len(sd.calls), 2)

    def test_a_failed_check_keeps_the_history(self):
        root = Path(tempfile.mkdtemp())
        xrelay.balance(root, CFG, now=at(22), sd=SD(10.1), log=lambda *_: None)
        rw = xrelay.balance(root, CFG, now=at(23), sd=SD(0, 401), log=lambda *_: None)
        self.assertEqual(rw["usd"], 10.1)
        self.assertEqual(xrelay.status(root)["socialdata"]["error"], "HTTP 401")

    def test_not_configured_is_none(self):
        self.assertIsNone(xrelay.balance(Path(tempfile.mkdtemp()), {"x_relay": {"providers": ["nitter"]}}))


class Alert(unittest.TestCase):
    def test_a_week_left_alerts_then_every_three_days(self):
        root = Path(tempfile.mkdtemp())
        sent = []
        for day, usd in [(10, 1.0), (11, 0.9), (12, 0.8), (13, 0.7), (14, 0.6), (15, 0.5), (16, 0.4)]:
            rw = xrelay.balance(root, CFG, now=at(day), sd=SD(usd), log=lambda *_: None)
            if rw["alert"]:
                sent.append(day)
        self.assertEqual(sent, [13, 16])                           # 0.7 at $0.1/day = 7 days on the 13th; then 3 days on
        rw = xrelay.balance(root, CFG, now=at(17), sd=SD(0.3), log=lambda *_: None)
        self.assertFalse(rw["alert"])
        self.assertIn("about 3 day(s) left", xrelay.runway_text(rw))

    def test_plenty_left_never_alerts(self):
        root = Path(tempfile.mkdtemp())
        xrelay.balance(root, CFG, now=at(22), sd=SD(10.1), log=lambda *_: None)
        self.assertFalse(xrelay.balance(root, CFG, now=at(23), sd=SD(10.078), log=lambda *_: None)["alert"])

    def test_alert_email_reads_chat_first(self):
        m = alerts.build("socialdata-low", "2026-12-23", detail="balance $0.60")
        self.assertIn("socialdata.tools", m["text"])


if __name__ == "__main__":
    unittest.main()
