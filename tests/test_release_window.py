"""The release window (Steven, 12-19: "we probably need a process to push work and repairs through more frequently on
weekends or on days I commit a lot of time to focusing on this"; "1 yes"). Steven opens it with a tap; until 20:00 up
to 3 slot ships go any day, never over the 15:30 claude -p run, with a canary passing between ships."""
import datetime as dt
import json

from pipeline import runner

from tests.test_runner import Base

SAT = dt.datetime(2026, 12, 19, 10, 0)       # a Saturday
SLOT = dt.time(13, 0)
SHIP = {"version": "0.2.72-beta", "note": "reviewed: x"}
KEY = lambda: b"k" * 32                        # noqa: E731


class Window(Base):
    def r(self, now, ask=lambda j, s: "approve", key=KEY):
        return runner.Runner(self.root, self.dev, self.local, now=lambda: now, ask=ask, notify=None,
                             busy=lambda: False, sent_today=lambda: True, slot=SLOT, key=key)

    def open(self, now=SAT):
        self.assertEqual(self.r(now).run_job(self.queue("release-window", {"reason": "focus day"}, jid="w1")), "ok")

    def canary(self):
        (self.root / runner.REHEARSAL).parent.mkdir(parents=True, exist_ok=True)
        at = (dt.datetime.now() + dt.timedelta(minutes=1)).isoformat(timespec="seconds")
        (self.root / runner.REHEARSAL).write_text(json.dumps({"at": at, "ok": True}))

    def test_without_a_window_a_weekend_slot_ship_expires(self):
        self.assertEqual(self.r(SAT).run_job(self.queue("ship", SHIP)), "expired")

    def test_opened_by_a_tap_signed_and_not_by_chat(self):
        st = self.r(SAT, ask=lambda j, s: "reject").run_job(
            self.queue("release-window", {"reason": "focus day"}, chat="Steven said yes", jid="w0"))
        self.assertEqual(st, "rejected")                   # a chat yes doesn't open it: the dialog still asks
        self.assertEqual(self.r(SAT).window(), {})
        self.open()
        w = self.r(SAT).window()
        self.assertEqual((w["reason"], w["until"], w["ships"]), ("focus day", "20:00", 3))
        p = self.root / runner.WINDOW
        p.write_text(json.dumps({**w, "day": "2026-12-20"}))   # a file edited by hand isn't a window
        self.assertEqual(self.r(SAT.replace(day=20)).window(), {})
        self.assertEqual(self.r(SAT, key=None).window(), {})

    def test_weekend_ship_before_13_goes_and_queues_a_canary(self):
        self.open()
        self.assertEqual(self.r(SAT.replace(hour=10, minute=5)).run_job(self.queue("ship", SHIP, jid="s1")), "ok")
        pend = [json.loads(p.read_text()) for p in runner.qdir(self.root, "pending").glob("*.json")]
        self.assertEqual([(j["recipe"], j["queued_by"]) for j in pend], [("rehearse", "release window")])

    def test_next_ship_waits_for_the_canary_and_three_is_the_cap(self):
        self.open()
        t = SAT.replace(hour=10, minute=5)
        self.assertEqual(self.r(t).run_job(self.queue("ship", SHIP, jid="s1")), "ok")
        p2 = self.queue("ship", SHIP, jid="s2")
        self.assertTrue(self.r(t.replace(hour=11)).run_job(p2).startswith("deferred"))   # asked early; it waits either way
        self.assertIn("canary", json.loads(p2.read_text())["deferred"])
        self.canary()
        self.assertEqual(self.r(t.replace(hour=11, minute=30)).run_job(p2), "ok")
        self.canary()
        self.assertEqual(self.r(t.replace(hour=12)).run_job(self.queue("ship", SHIP, jid="s3")), "ok")
        self.canary()
        self.assertEqual(self.r(t.replace(hour=13)).run_job(self.queue("ship", SHIP, jid="s4")), "expired")
        self.assertIn("3 ships are used", self.done("s4")["detail"])

    def test_never_over_the_1530_run_and_none_from_20(self):
        self.open()
        p = self.queue("ship", SHIP, jid="s1")
        self.assertTrue(self.r(SAT.replace(hour=15)).run_job(p).startswith("deferred"))   # asked early; it waits either way
        self.assertIn("claude -p", json.loads(p.read_text())["deferred"])
        self.assertEqual(self.r(SAT.replace(hour=20, minute=1)).run_job(p), "expired")
        self.assertIn("window is closed", self.done("s1")["detail"])

    def test_close_and_fix_lane_untouched(self):
        self.open()
        self.assertTrue(self.r(SAT).close_window())
        self.assertEqual(self.r(SAT).window(), {})
        self.assertEqual(self.r(SAT).run_job(self.queue("ship", SHIP, jid="s1")), "expired")
        fix = {**SHIP, "lane": "fix"}
        self.assertEqual(self.r(SAT.replace(hour=15)).run_job(self.queue("ship", fix, jid="f1")), "ok")


if __name__ == "__main__":
    import unittest
    unittest.main()
