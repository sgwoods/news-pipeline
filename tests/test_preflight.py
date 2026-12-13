"""A held-back morning: later scheduled runs send what the release gate blocked; the evening check warns first."""
import unittest
from pathlib import Path
from unittest import mock

import run
from pipeline import service

CFG = {"email": {"enabled": True, "editor_note": True}, "publish": {"auto": True},
       "email_sources": {"enabled": True, "day_labels": True}, "paths": {"runs": "data/runs.jsonl"}}


def setUpModule():                      # the commands print progress; keep the test output (and the release gate's) clean
    global _p
    _p = mock.patch("builtins.print", lambda *a, **k: None)
    _p.start()


def tearDownModule():
    _p.stop()


class Retry(unittest.TestCase):
    def test_sends_once_the_gate_passes(self):
        calls = []
        with mock.patch("pipeline.mailer.sent_days", lambda root: set()), \
                mock.patch("pipeline.release.require", lambda *a, **k: None), \
                mock.patch.object(run, "cmd_publish", lambda cfg: calls.append("publish")), \
                mock.patch.object(run, "cmd_email", lambda cfg, a: calls.append(tuple(a))), \
                mock.patch.object(run, "cmd_newsletters", lambda cfg, a: calls.append(tuple(a))), \
                mock.patch("pipeline.editor_note.send", lambda *a: calls.append("note") or {"skipped": "x"}), \
                mock.patch.object(run, "_notify", lambda *a: None):
            run._retry_outbound(CFG, "2026-10-17")
        self.assertEqual(calls, ["publish", ("send", "2026-10-17"), "note", ("label", "2026-10-17")])

    def test_nothing_when_already_sent_or_still_blocked(self):
        calls = []
        with mock.patch("pipeline.mailer.sent_days", lambda root: {"2026-10-17"}), \
                mock.patch.object(run, "cmd_email", lambda cfg, a: calls.append(a)):
            run._retry_outbound(CFG, "2026-10-17")
        with mock.patch("pipeline.mailer.sent_days", lambda root: set()), \
                mock.patch("pipeline.release.require", side_effect=RuntimeError("blocked")), \
                mock.patch.object(run, "cmd_email", lambda cfg, a: calls.append(a)), \
                mock.patch.object(run, "_notify", lambda *a: calls.append("notified")):
            run._retry_outbound(CFG, "2026-10-17")
        self.assertEqual(calls, ["notified"])


class Preflight(unittest.TestCase):
    def test_evening_job_and_notice(self):
        pl = service.build_plist("preflight", Path("/x"), {"schedule": {"preflight": "21:15"}})
        self.assertEqual(pl["ProgramArguments"][-1], "preflight")
        self.assertEqual(pl["StartCalendarInterval"], [{"Minute": 0}, {"Minute": 30}])  # v0.1.5: the hour is checked by ./np scheduled
        seen = []
        with mock.patch("pipeline.release.check_approval", lambda root: (False, "changed")), \
                mock.patch("pipeline.release.changed_sensitive", lambda root: ["pipeline/site.py"]), \
                mock.patch.object(run, "_notify", lambda t, m: seen.append(m)):
            self.assertEqual(run.cmd_preflight({}), 1)
        self.assertIn("pipeline/site.py", seen[0])


if __name__ == "__main__":
    unittest.main()


class EditorCheck(unittest.TestCase):
    """12-01: the run says so (notification, email, run record) when it has to write without Claude."""

    class _CC:
        cmd = "claude"
        def __init__(self, ok):
            self.ok = ok
            self.waited = []
        def wait_until_answering(self, minutes, every, log=None):
            self.waited.append((minutes, every))
            return {"ok": self.ok, "detail": "ok" if self.ok else "OAuth session expired and could not be refreshed", "ms": 3}

    def _run(self):
        return mock.Mock(record={"stages": {}}, day="2026-12-02", log=mock.Mock())

    def test_down_after_the_wait_is_recorded_and_alerted(self):
        cc, r = self._CC(False), self._run()
        cfg = {"llm": {"claude_code": {"wait_minutes": 30, "retry_every_minutes": 5}}}
        with mock.patch("shutil.which", lambda c: "/usr/local/bin/claude"), \
                mock.patch("run._notify") as notify, mock.patch("run._alert") as alert:
            run._editor_check(r, cfg, {"critique": cc, "select": cc})
        self.assertEqual(cc.waited, [(30.0, 5.0)])
        self.assertEqual(r.record["editor"]["status"], "down")
        self.assertIn("OAuth", r.record["editor"]["detail"])
        notify.assert_called_once()
        alert.assert_called_once_with(cfg, "claude-run", day="2026-12-02", detail=mock.ANY)

    def test_answering_is_quiet(self):
        cc, r = self._CC(True), self._run()
        with mock.patch("shutil.which", lambda c: "/usr/local/bin/claude"), \
                mock.patch("run._notify") as notify, mock.patch("run._alert") as alert:
            run._editor_check(r, {}, {"critique": cc})
        self.assertEqual(r.record["editor"]["status"], "ok")
        notify.assert_not_called(); alert.assert_not_called()

    def test_no_claude_backend_or_binary_means_no_check(self):
        r = self._run()
        run._editor_check(r, {}, {"critique": object()})
        with mock.patch("shutil.which", lambda c: None):
            run._editor_check(r, {}, {"critique": self._CC(False)})
        self.assertNotIn("editor", r.record)
