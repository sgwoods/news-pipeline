"""12-24 incident: the 23:30 overnight run (20261223T233003) ran 9.5 h because the Mac slept on battery; the 05:00 run
(20261224T050238) waited behind it; a second publish + email started from release-check approve."""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import alerts, mailer, morning, publish, stages  # noqa: E402

CFG = {"schedule": {"times": ["05:00", "06:30", "07:30"], "timezone": "America/Toronto", "overnight_deadline": "04:30"},
       "paths": {"run_current": "data/run_current.json", "runs": "data/runs.jsonl"}}


class Deadline(unittest.TestCase):
    def test_overnight_deadline_next_0430(self):
        n = dt.datetime(2026, 12, 23, 23, 30, 3)               # the run that took 9.5 h
        self.assertEqual(morning.overnight_deadline(CFG, n), dt.datetime(2026, 12, 24, 4, 30))
        n = dt.datetime(2026, 12, 24, 3, 30, 5)
        self.assertEqual(morning.overnight_deadline(CFG, n), dt.datetime(2026, 12, 24, 4, 30))

    def test_no_deadline_by_day_or_when_off(self):
        self.assertIsNone(morning.overnight_deadline(CFG, dt.datetime(2026, 12, 24, 13, 0)))
        off = {"schedule": {"overnight_deadline": "off"}}
        self.assertIsNone(morning.overnight_deadline(off, dt.datetime(2026, 12, 23, 23, 30)))

    def test_loops_stop_at_the_deadline(self):
        class Log:
            def __init__(self): self.w = []
            def info(self, *a): pass
            def warning(self, m, *a): self.w.append(m)
        class LLM:
            calls = 0
        items = [{"id": f"i{n}", "title": "The Coming Two-Tier AI Economy", "text": "x" * 50} for n in range(5)]
        log = Log()
        stages.set_stop_at(time.time() - 1)
        try:
            with mock.patch.object(stages, "_ask", side_effect=AssertionError("must not call the model")):
                out, _, errs = stages.run_summarize(LLM(), items, "sys", {}, log)
        finally:
            stages.set_stop_at(None)
        self.assertEqual((out, errs), ({}, []))
        self.assertTrue(any("overnight deadline" in m for m in log.w))
        self.assertFalse(stages.past_stop())

    def test_unsummarized_kept_item_leaves_no_record(self):          # so the 05:00 run retries it
        it = {"id": "a", "url": "https://x.example/a"}
        self.assertEqual(stages.build_records([it], {"a": {"keep": True}}, {}, {}, {}), [])


class StaleRun(unittest.TestCase):
    def _root(self, **cur):
        d = Path(tempfile.mkdtemp())
        (d / "data").mkdir()
        (d / "data/run_current.json").write_text(json.dumps(cur))
        return d

    OVERNIGHT = {"run_id": "20261223T233003", "pid": 4242, "status": "running", "kind": "overnight",
                 "started": "2026-12-23T23:30:03-05:00", "ended": None}

    def test_older_run_is_stale_at_0502(self):
        d = self._root(**self.OVERNIGHT)
        now = dt.datetime.fromisoformat("2026-12-24T05:02:38-05:00")
        v = morning.stale_run(d, CFG, now, alive=lambda p: True, me=1)
        self.assertEqual(v["run_id"], "20261223T233003")
        self.assertIn("holding the model", v["why"])

    def test_not_stale_before_0500_or_if_started_after_or_own_pid(self):
        d = self._root(**self.OVERNIGHT)
        before = dt.datetime.fromisoformat("2026-12-24T03:40:00-05:00")
        self.assertIsNone(morning.stale_run(d, CFG, before, alive=lambda p: True, me=1))
        now = dt.datetime.fromisoformat("2026-12-24T05:02:38-05:00")
        self.assertIsNone(morning.stale_run(d, CFG, now, alive=lambda p: True, me=4242))
        self.assertIsNone(morning.stale_run(d, CFG, now, alive=lambda p: False, me=1))
        daily = self._root(run_id="20261224T050238", pid=77, status="running", started="2026-12-24T05:02:38-05:00", ended=None)
        self.assertIsNone(morning.stale_run(daily, CFG, now + dt.timedelta(minutes=70), alive=lambda p: True, me=1))

    def test_close_run_names_who_stopped_it(self):
        d = self._root(**self.OVERNIGHT, stages={"filter": {"status": "running"}})
        (d / "data/runs.jsonl").write_text("")
        morning.close_run(d, CFG, {"run_id": "20261223T233003", "why": "x"}, who="the 05:00 run")
        cur = json.loads((d / "data/run_current.json").read_text())
        self.assertEqual(cur["status"], "error")
        self.assertIn("stopped by the 05:00 run", cur["watchdog"])


class LateAlert(unittest.TestCase):
    def test_late_and_power_alerts_lead_with_chat_or_dashboard(self):
        for kind in ("late", "power"):
            m = alerts.build(kind, "2026-12-24")
            first = m["text"].split("What to do", 1)[1].strip().splitlines()[0]
            self.assertNotIn("./np", first)
            self.assertIn("2026-12-24", m["subject"])


class SendLock(unittest.TestCase):
    def test_second_sender_sees_already_sent(self):
        d = Path(tempfile.mkdtemp())
        order = []
        got_lock = threading.Event()
        def first():
            with mailer.send_lock(d):
                got_lock.set()
                time.sleep(1.2)
                order.append("first sent")
        t = threading.Thread(target=first)
        t.start()
        got_lock.wait(5)
        t0 = time.time()
        with mailer.send_lock(d):                       # blocks until the first is done
            order.append("second may check")
        t.join()
        self.assertEqual(order, ["first sent", "second may check"])
        self.assertGreater(time.time() - t0, 0.5)

    def test_send_day_skips_when_sent_under_the_lock(self):
        d = Path(tempfile.mkdtemp())
        (d / "briefings").mkdir()
        (d / "briefings/2026-12-24.md").write_text("# x\n")
        with mock.patch.object(mailer, "sent_days", return_value={"2026-12-24"}), \
                mock.patch.object(mailer, "call", side_effect=AssertionError("must not send")):
            r = mailer.send_day(d, {"paths": {"briefings": "briefings"}}, "2026-12-24")
        self.assertIn("already emailed", r["skipped"])
        self.assertTrue((d / "data/state/email-send.lock").exists())

    def test_lock_times_out_with_a_clear_error(self):
        d = Path(tempfile.mkdtemp())
        ready = threading.Event()
        def hold():
            with mailer.send_lock(d):
                ready.set()
                time.sleep(2)
        t = threading.Thread(target=hold)
        t.start()
        ready.wait(5)
        with self.assertRaises(mailer.MailError):
            with mailer.send_lock(d, wait=0.5):
                pass
        t.join()


class PushTimeout(unittest.TestCase):
    def test_timeout_kills_the_whole_process_group(self):
        d = Path(tempfile.mkdtemp())
        pidfile = d / "child.pid"
        # a shell that starts a background helper holding the pipe open, like `git remote-https`
        script = f"sleep 300 & echo $! > {pidfile}; wait"
        t0 = time.time()
        with self.assertRaises(RuntimeError) as cm:
            publish._run(["sh", "-c", script], timeout=1)
        self.assertLess(time.time() - t0, 20)
        self.assertIn("timed out", str(cm.exception))
        child = int(pidfile.read_text())
        time.sleep(0.5)
        with self.assertRaises(ProcessLookupError):
            os.kill(child, 0)

    def test_previous_push_has_a_timeout_and_never_raises(self):
        src = (ROOT / "pipeline/publish.py").read_text()
        self.assertIn("PREVIOUS_PUSH_TIMEOUT", src)
        self.assertRegex(src, r'"push", "-q", "-f", "origin", "previous"\], cwd=pub, check=False, timeout=PREVIOUS_PUSH_TIMEOUT')

    def test_run_still_returns_output(self):
        r = publish._run(["sh", "-c", "echo ok"])
        self.assertEqual(r.stdout.strip(), "ok")
        with self.assertRaises(RuntimeError):
            publish._run(["sh", "-c", "exit 3"])
        self.assertEqual(publish._run(["sh", "-c", "exit 3"], check=False).returncode, 3)


class ApproveWhileDailyRuns(unittest.TestCase):
    def test_approve_does_not_send_while_daily_is_running(self):
        import run as runmod
        src = Path(runmod.__file__).read_text()
        i = src.index("def cmd_release_check")
        body = src[i:src.index("def _runner_verify")]
        self.assertIn("_daily_pids()", body)
        self.assertLess(body.index("_daily_pids()"), body.index("_retry_outbound(cfg, today)"))


if __name__ == "__main__":
    unittest.main()
