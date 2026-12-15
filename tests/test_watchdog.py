"""The 08:00 missing-edition watchdog (quality push item 1; pipeline/morning.py watchdog, run.py _edition_watchdog).

12-08: run 20261208T050042 started its fetch at 05:00:42, read Gmail at 05:24 and hung there until 18:12. At 08:00 the
morning check logged "no edition is being held today; nothing to do", and the edition never shipped."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import morning

TZ = dt.timezone(dt.timedelta(hours=-5))
DAY = "2026-12-08"
AT_0800 = dt.datetime(2026, 12, 8, 8, 0, tzinfo=TZ)
RUN = "20261208T050042"


def _stages(**over):
    st = {s: {"status": "pending"} for s in ("fetch", "filter", "rank", "critique", "cluster", "editorial", "write", "audio")}
    st.update(over)
    return st


def _hung_record(pid=4242):
    return {"run_id": RUN, "day": DAY, "started": "2026-12-08T05:00:42-05:00", "ended": None, "status": "running",
            "pid": pid, "log": f"logs/run-{RUN}.log",
            "stages": _stages(fetch={"status": "running", "started": "2026-12-08T05:00:42-05:00"})}


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "data").mkdir()
        self.cfg = {"paths": {"runs": "data/runs.jsonl", "run_current": "data/run_current.json"}}

    def runs(self, *recs):
        (self.root / "data" / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), "utf-8")

    def current(self, rec):
        (self.root / "data" / "run_current.json").write_text(json.dumps(rec), "utf-8")

    def check(self, now=AT_0800, alive=lambda pid: True, **kw):
        return morning.watchdog(self.root, self.cfg, DAY, now=now, alive=alive, **kw)


class Verdicts(Base):
    def test_the_12_08_hang_is_stuck(self):
        overnight = {"run_id": "20261208T014904", "day": DAY, "kind": "overnight", "status": "partial",
                     "stages": _stages(write={"status": "skipped"})}
        self.runs(overnight)
        self.current(_hung_record())
        v = self.check()
        self.assertEqual(v["state"], "stuck")
        self.assertEqual((v["run_id"], v["pid"], v["stage"]), (RUN, 4242, "fetch"))
        self.assertEqual(v["minutes"], 179)

    def test_built_when_a_run_wrote_the_edition(self):
        self.runs({"run_id": "20261215T050011", "day": DAY, "status": "partial",
                   "stages": _stages(fetch={"status": "partial"}, write={"status": "ok", "file": "briefings/2026-12-08.md"})})
        self.current(_hung_record())                 # whatever run_current says later
        self.assertEqual(self.check()["state"], "built")

    def test_an_experiment_does_not_count(self):
        self.runs({"run_id": "x", "day": DAY, "experiment": "voice", "status": "ok", "stages": _stages(write={"status": "ok"})})
        self.current({**_hung_record(), "status": "ok", "ended": "2026-12-08T06:00:00-05:00"})
        self.assertEqual(self.check()["state"], "missing")

    def test_dead_when_the_process_is_gone(self):
        self.current(_hung_record())
        self.assertEqual(self.check(alive=lambda pid: False)["state"], "dead")

    def test_a_stage_making_progress_is_left_alone(self):
        rec = _hung_record()
        rec["stages"]["fetch"] = {"status": "ok", "started": "2026-12-08T07:30:00-05:00", "seconds": 300}
        rec["stages"]["rank"] = {"status": "running", "started": "2026-12-08T07:40:00-05:00"}
        self.current(rec)
        v = self.check()
        self.assertEqual((v["state"], v["stage"], v["minutes"]), ("running", "rank", 20))

    def test_between_stages_allows_the_claude_wait(self):
        rec = _hung_record()
        rec["started"] = "2026-12-08T05:00:00-05:00"
        rec["stages"]["fetch"] = {"status": "ok", "started": "2026-12-08T05:00:00-05:00", "seconds": 600}
        self.current(rec)
        self.assertEqual(self.check(now=dt.datetime(2026, 12, 8, 6, 30, tzinfo=TZ))["state"], "running")   # 80 min
        self.assertEqual(self.check(now=dt.datetime(2026, 12, 8, 7, 20, tzinfo=TZ))["state"], "stuck")     # 130 min

    def test_missing_when_no_run_is_going(self):
        self.runs({"run_id": RUN, "day": DAY, "status": "error",
                   "stages": _stages(fetch={"status": "error", "error": "BrokenPipeError: [Errno 32] Broken pipe"})})
        self.current({**_hung_record(), "status": "error", "ended": "2026-12-08T18:12:04-05:00"})
        v = self.check()
        self.assertEqual(v["state"], "missing")
        self.assertIn("Broken pipe", v["why"])

    def test_a_daily_process_still_in_its_network_wait_is_running(self):
        self.current({"run_id": "20261208T033005", "day": DAY, "status": "ok", "ended": "2026-12-08T03:40:00-05:00",
                      "kind": "overnight", "stages": _stages()})
        self.assertEqual(self.check(daily_pids=lambda: [5151])["state"], "running")
        self.assertEqual(self.check(daily_pids=lambda: [])["state"], "missing")

    def test_old_records_without_a_pid_still_judged_by_age(self):
        rec = _hung_record()
        rec.pop("pid")
        self.current(rec)
        self.assertEqual(self.check(alive=lambda pid: False)["state"], "stuck")


class StopAndClose(Base):
    def test_close_run_records_the_stopped_run(self):
        self.current(_hung_record())
        v = self.check()
        morning.close_run(self.root, self.cfg, v)
        cur = json.loads((self.root / "data" / "run_current.json").read_text("utf-8"))
        self.assertEqual(cur["status"], "error")
        self.assertTrue(cur["ended"])
        self.assertEqual(cur["stages"]["fetch"]["status"], "error")
        self.assertIn("watchdog", cur["stages"]["fetch"]["error"])
        last = json.loads((self.root / "data" / "runs.jsonl").read_text("utf-8").splitlines()[-1])
        self.assertEqual(last["run_id"], RUN)
        from pipeline.releaser import run_in_progress  # the run queue no longer waits on the hung run
        self.assertFalse(run_in_progress(self.root))

    def test_stop_run_terms_then_kills(self):
        sent, state = [], {"alive": True}

        def kill(pid, sig):
            sent.append(sig)
            if len(sent) == 2:
                state["alive"] = False
        ok = morning.stop_run(4242, wait=3, alive=lambda p: state["alive"], is_ours=lambda p: True, kill=kill,
                              sleep=lambda s: None)
        import signal
        self.assertTrue(ok)
        self.assertEqual(sent, [signal.SIGTERM, signal.SIGKILL])

    def test_never_stops_a_process_that_is_not_the_pipeline(self):
        sent = []
        ok = morning.stop_run(4242, alive=lambda p: True, is_ours=lambda p: False, kill=lambda *a: sent.append(a))
        self.assertFalse(ok)
        self.assertEqual(sent, [])


class MorningCheckWiring(unittest.TestCase):
    """run.py: the 08:00 check asks the watchdog first, and the rebuild is cmd_daily without a fetch."""

    def setUp(self):
        import run
        self.run = run
        self.cfg = {"schedule": {"times": ["05:00", "06:30", "07:30"]}, "paths": {}}
        self.p = [mock.patch.object(run, "_alert"), mock.patch.object(run, "_notify"),
                  mock.patch("pipeline.clock.now", lambda cfg: dt.datetime(2026, 12, 8, 8, 0)),
                  mock.patch.object(morning, "record")]
        self.alert, self.notify = self.p[0].start(), self.p[1].start()
        for x in self.p[2:]:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_stuck_run_is_stopped_then_rebuilt(self):
        v = {"state": "stuck", "why": f"run {RUN} is stuck: fetch for 179 min", "run_id": RUN, "pid": 4242}
        with mock.patch.object(morning, "watchdog", return_value=v), \
                mock.patch.object(morning, "stop_run", return_value=True) as stop, \
                mock.patch.object(morning, "close_run") as close, \
                mock.patch.object(self.run, "cmd_daily", return_value=0) as daily:
            rc = self.run.cmd_morning(self.cfg)
        self.assertEqual(rc, 0)
        stop.assert_called_once_with(4242)
        close.assert_called_once()
        self.assertEqual(daily.call_args.kwargs["rebuild"], "watchdog rebuild (stuck)")
        self.assertEqual(self.alert.call_args.args[1], "missing")

    def test_unstoppable_run_is_reported_not_rebuilt(self):
        v = {"state": "stuck", "why": "stuck", "run_id": RUN, "pid": 4242}
        with mock.patch.object(morning, "watchdog", return_value=v), \
                mock.patch.object(morning, "stop_run", return_value=False), \
                mock.patch.object(self.run, "cmd_daily") as daily:
            self.assertEqual(self.run.cmd_morning(self.cfg), 1)
        daily.assert_not_called()
        self.assertIn("could not be stopped", self.alert.call_args.kwargs["detail"])

    def test_built_edition_goes_on_to_the_usual_check(self):
        with mock.patch.object(morning, "watchdog", return_value={"state": "built", "why": ""}), \
                mock.patch("pipeline.takes.waiting", return_value=False), \
                mock.patch.object(self.run, "cmd_daily") as daily:
            self.assertEqual(self.run.cmd_morning(self.cfg), 0)
        daily.assert_not_called()
        self.alert.assert_not_called()

    def test_not_before_the_first_run(self):
        with mock.patch("pipeline.clock.now", lambda cfg: dt.datetime(2026, 12, 8, 4, 0)), \
                mock.patch.object(morning, "watchdog") as w:
            self.assertIsNone(self.run._edition_watchdog(self.cfg, DAY))
        w.assert_not_called()

    def test_rebuild_skips_the_fetch_and_builds_from_the_archive(self):
        seen = {}

        class Stop(Exception):
            pass

        def fake_run(cfg, net=None, **kw):
            seen["net"] = net
            raise Stop
        d = Path(tempfile.mkdtemp())
        cfg = {"paths": {"runs": str(d / "runs.jsonl")}}
        with mock.patch.object(self.run, "cmd_run", fake_run), \
                mock.patch("pipeline.netcheck.wait") as wait, \
                mock.patch.object(self.run, "_network_alert") as netalert:
            with self.assertRaises(Stop):
                self.run.cmd_daily(cfg, rebuild="watchdog rebuild (stuck)")
        wait.assert_not_called()
        netalert.assert_not_called()
        self.assertFalse(seen["net"]["ok"])
        self.assertEqual(seen["net"]["skip_reason"], "watchdog rebuild (stuck)")
        self.assertTrue(seen["net"]["limited"].startswith("built from archive"))


if __name__ == "__main__":
    unittest.main()
