"""schedule.timezone: the edition keeps Eastern time wherever the Mac is (Steven, 2026-11-11)."""
import datetime as dt
import unittest
from unittest import mock

from pipeline import clock, schedule, takes


class Clock(unittest.TestCase):
    def test_no_zone_means_the_mac_clock(self):
        self.assertIsNone(clock.zone({}))
        self.assertEqual(clock.mismatch({}), "")
        self.assertLess(abs((clock.now({}) - dt.datetime.now()).total_seconds()), 5)

    def test_configured_zone_is_read_for_the_schedule(self):
        cfg = {"schedule": {"timezone": "America/Toronto", "times": ["05:00"]}}
        # 10:00 UTC on 2026-11-14 is 05:00 in Toronto (EST): the 05:00 run is due, whatever the Mac's own zone
        class FixedDT(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                base = dt.datetime(2026, 11, 14, 10, 1, tzinfo=dt.timezone.utc)
                return base.astimezone(tz) if tz else base.replace(tzinfo=None)
        with mock.patch("pipeline.clock.dt.datetime", FixedDT):
            self.assertEqual(clock.now(cfg).strftime("%H:%M"), "05:01")
            self.assertEqual(schedule.due(cfg, "daily"), "05:00")
        self.assertIsNone(clock.zone({"schedule": {"timezone": "Mars/Olympus"}}))   # a typo never stops the schedule

    def test_mismatch_note_names_both_clocks(self):
        cfg = {"schedule": {"timezone": "America/Toronto"}}
        note = clock.mismatch(cfg)
        # the test machine may or may not be in Toronto: either no note, or one that names the zone
        self.assertTrue(note == "" or "America/Toronto" in note)


class MacLocalTimes(unittest.TestCase):
    """11-21: wake and caffeinate windows speak the Mac's clock, derived from the Toronto schedule."""
    def test_awake_until_and_wake_at_follow_the_zone(self):
        cfg = {"schedule": {"timezone": "America/Toronto", "overnight": ["23:30"]}, "takes": {"cutoff": "09:15"}}
        import datetime as dt
        here = dt.datetime.now().astimezone().utcoffset()
        from zoneinfo import ZoneInfo
        there = dt.datetime.now(ZoneInfo("America/Toronto")).utcoffset()
        shift = int((here - there).total_seconds() // 60)             # e.g. -60 on a Costa Rica Mac
        exp = (dt.datetime.combine(dt.date.today(), dt.time(10, 0)) + dt.timedelta(minutes=shift)).strftime("%H:%M")
        self.assertEqual(clock.awake_until(cfg), exp)
        exp_w = (dt.datetime.combine(dt.date.today(), dt.time(23, 25)) + dt.timedelta(minutes=shift)).strftime("%H:%M") + ":00"
        self.assertEqual(clock.wake_at(cfg), exp_w)
        self.assertEqual(clock.awake_until({"takes": {"cutoff": "09:15"}}), "10:00")       # no zone: the Mac's clock
