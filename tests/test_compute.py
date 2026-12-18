"""Compute logging (pipeline/llm.py record_call) and the daily/weekly compute series (pipeline/compute.py)."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import compute, llm


class Fake(llm.Backend):
    name = "local"
    model = "test-model"

    def __init__(self, reply="{\"a\": 1}", fail=False, tokens=None):
        self.reply, self.fail, self.tokens = reply, fail, tokens

    def complete(self, system, user, json_mode=True, max_tokens=None):
        if self.tokens:
            llm._note_tokens(*self.tokens)
        if self.fail:
            raise llm.LLMError("down")
        return self.reply


class CallLog(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "compute" / "llm-calls.jsonl"
        llm.CALL_LOG = self.path

    def tearDown(self):
        llm.CALL_LOG = None

    def lines(self):
        return [json.loads(x) for x in self.path.read_text("utf-8").splitlines()]

    def test_one_line_per_call_with_the_schema(self):
        b = Fake()
        b.stage = "rank"
        self.assertEqual(b.complete_json("sys", "user"), {"a": 1})
        (row,) = self.lines()
        self.assertEqual(set(row), {"at", "day", "stage", "backend", "model", "seconds", "ok", "in_chars", "out_chars"})
        self.assertEqual((row["stage"], row["backend"], row["model"], row["ok"]), ("rank", "local", "test-model", True))
        self.assertEqual((row["in_chars"], row["out_chars"]), (len("sys") + len("user"), len("{\"a\": 1}")))
        self.assertEqual(row["day"], row["at"][:10])
        self.assertIsInstance(row["seconds"], float)

    def test_tokens_only_when_reported(self):
        Fake(tokens=(120, 30)).complete("s", "u")
        Fake().complete("s", "u")
        a, b = self.lines()
        self.assertEqual(a["tokens"], {"in": 120, "out": 30})
        self.assertNotIn("tokens", b)            # never estimated, and not carried over from the previous call

    def test_failed_call_logged_and_error_kept(self):
        with self.assertRaises(llm.LLMError):
            Fake(fail=True).complete("s", "u")
        (row,) = self.lines()
        self.assertFalse(row["ok"])
        self.assertEqual(row["out_chars"], 0)

    def test_retry_is_a_second_call(self):
        with self.assertRaises(llm.LLMError):
            Fake(reply="not json").complete_json("s", "u", retries=1)
        self.assertEqual(len(self.lines()), 2)

    def test_for_stage_names_the_stage(self):
        b = llm.for_stage({"llm": {"backend": "local", "local": {"model": "m"}}}, "filter")
        self.assertEqual(b.stage, "filter")

    def test_logging_never_raises(self):
        llm.CALL_LOG = self.dir / "a-file"
        (self.dir / "a-file").mkdir()             # a directory where the file should be: open() fails
        self.assertEqual(Fake(reply="ok").complete("s", "u"), "ok")
        with mock.patch("json.dumps", side_effect=ValueError("boom")):
            self.assertEqual(Fake(reply="ok").complete("s", "u"), "ok")
        llm.record_call("local", "m", "x", "not a number", True, 1, 1)    # bad values: silently skipped

    def test_off_under_np_testing_unless_injected(self):
        llm.CALL_LOG = None
        with mock.patch.dict(os.environ, {"NP_TESTING": "1"}):
            self.assertIsNone(llm.call_log_path())
            with mock.patch("builtins.open", side_effect=AssertionError("must not write")):
                Fake(reply="ok").complete("s", "u")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(llm.call_log_path(), llm.ROOT / "data" / "compute" / "llm-calls.jsonl")

    def test_all_backends_wrapped(self):
        for cls in llm.BACKENDS.values():
            self.assertTrue(getattr(cls.complete, "_compute_logged", False), cls.__name__)

    def test_claude_code_reports_tokens(self):
        out = json.dumps({"result": "{}", "usage": {"input_tokens": 10, "output_tokens": 5,
                                                     "cache_read_input_tokens": 7}})
        llm.ClaudeCode._help = ""
        try:
            with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, out, "")):
                b = llm.ClaudeCode({})
                b.stage = "critique"
                self.assertEqual(b.complete("s", "u"), "{}")
        finally:
            llm.ClaudeCode._help = None
        (row,) = self.lines()
        self.assertEqual(row["backend"], "claude_code")
        self.assertEqual(row["tokens"], {"in": 10, "out": 5, "cache_read": 7})


def run_row(run_id, day, started, ended, stages, log=None):
    return {"run_id": run_id, "day": day, "started": started, "ended": ended, "status": "ok",
            "llm": {"backend": "local", "model": "m", "stages": {"critique": "claude_code", "editorial": "claude_code"}},
            "stages": stages, "log": log or f"logs/run-{run_id}.log"}


class Series(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "data").mkdir()
        (self.root / "logs").mkdir()

    def write_runs(self, runs):
        (self.root / "data" / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in runs), "utf-8")

    def test_estimate_from_stage_seconds_without_logs(self):
        self.write_runs([run_row("20261201T050000", "2026-12-01", "2026-12-01T05:00:00-05:00",
                                 "2026-12-01T05:10:00-05:00", {
                                     "fetch": {"status": "ok", "seconds": 60, "sources_total": 10, "items_new": 4},
                                     "filter": {"status": "ok", "seconds": 120, "model": "local:m"},
                                     "critique": {"status": "ok", "seconds": 60, "model": "claude_code:default"},
                                     "write": {"status": "ok", "seconds": 30, "model": "code"},
                                     "audio": {"status": "ok", "seconds": 120, "model": "claude_code:default"}})])
        (d,) = compute.series(self.root)
        self.assertEqual(d["day"], "2026-12-01")
        self.assertEqual(d["runs"], 1)
        self.assertEqual(d["local_minutes"], 2.0)
        self.assertEqual(d["claude_minutes"], 2.0)            # critique 1 + half the audio (no script line)
        self.assertEqual(d["tts_minutes"], 1.0)
        self.assertEqual(d["other_minutes"], 1.5)             # fetch + code-only write
        self.assertEqual(d["run_minutes"], 6.5)
        self.assertEqual(d["idle_minutes"], 3.5)              # wall 10 minutes
        self.assertEqual((d["sources_checked"], d["items_fetched"]), (10, 4))
        self.assertTrue(d["estimated"])
        self.assertIsNone(d["calls"])

    def test_estimate_from_the_run_log_skips_sleep(self):
        log = "\n".join([
            "05:00:00 INFO stage fetch: start", "05:01:00 INFO stage fetch: ok (60.0s)",
            "05:01:00 INFO stage rank: start", "05:03:00 INFO   summarize 1/1 120.0s",
            "07:03:00 INFO stage rank: ok (7320.0s)",             # two hours asleep: idle, not compute
            "07:03:00 INFO stage write: start", "07:04:00 INFO stage write: ok (60.0s)",
            "07:06:00 INFO deep dive: draft",                     # between stages after write: the editor's model
            "07:06:00 INFO stage audio: start", "07:07:00 INFO   script episode: 3 section(s) in 30.0s",
            "07:08:00 INFO stage audio: ok (120.0s)"])
        (self.root / "logs" / "run-20261202T050000.log").write_text(log, "utf-8")
        self.write_runs([run_row("20261202T050000", "2026-12-02", "2026-12-02T05:00:00-05:00",
                                 "2026-12-02T07:08:00-05:00", {
                                     "fetch": {"status": "ok", "seconds": 60, "sources_total": 5, "items_new": 2},
                                     "rank": {"status": "ok", "seconds": 7320, "model": "local:m"},
                                     "write": {"status": "ok", "seconds": 60, "model": "code", "factcheck": {}},
                                     "audio": {"status": "ok", "seconds": 120, "model": "claude_code:default"}})])
        (d,) = compute.series(self.root)
        self.assertEqual(d["local_minutes"], 2.0)
        self.assertEqual(d["idle_minutes"], 120.0)
        self.assertEqual(d["claude_minutes"], 3.5)            # write fact checks 1 + between 2 + script 0.5
        self.assertEqual(d["tts_minutes"], 1.5)
        self.assertEqual(d["other_minutes"], 1.0)
        self.assertEqual(d["run_minutes"], 8.0)

    def test_measured_calls_win_for_a_fully_logged_day(self):
        self.write_runs([run_row("20261203T050000", "2026-12-03", "2026-12-03T05:00:00-05:00",
                                 "2026-12-03T05:05:00-05:00",
                                 {"filter": {"status": "ok", "seconds": 300, "model": "local:m"}}),
                         run_row("20261204T050000", "2026-12-04", "2026-12-04T05:00:00-05:00",
                                 "2026-12-04T05:05:00-05:00",
                                 {"filter": {"status": "ok", "seconds": 300, "model": "local:m"}})])
        calls = [{"at": "2026-12-03T04:59:00-05:00", "day": "2026-12-03", "backend": "claude_code", "seconds": 90.0},
                 {"at": "2026-12-03T05:01:00-05:00", "day": "2026-12-03", "backend": "local", "seconds": 30.0},
                 {"at": "2026-12-04T05:01:00-05:00", "day": "2026-12-04", "backend": "local", "seconds": 30.0}]
        p = self.root / "data" / "compute" / "llm-calls.jsonl"
        p.parent.mkdir()
        p.write_text("".join(json.dumps(c) + "\n" for c in calls), "utf-8")
        a, b = compute.series(self.root)
        self.assertFalse(a["estimated"])
        self.assertEqual((a["claude_minutes"], a["local_minutes"], a["calls"]), (1.5, 0.5, 2))
        self.assertTrue(b["estimated"])                       # log began after that day's first run
        self.assertEqual(b["local_minutes"], 5.0)
        self.assertEqual(b["calls"], 1)

    def test_weekly_rollup_by_iso_week(self):
        rows = [{"day": day, "runs": 1, "run_minutes": 10.0, "idle_minutes": 0.0, "claude_minutes": 4.0,
                 "local_minutes": 3.0, "tts_minutes": 1.0, "other_minutes": 2.0, "calls": calls,
                 "sources_checked": 5, "items_fetched": 2, "estimated": est}
                for day, calls, est in (("2026-12-06", None, True), ("2026-12-07", None, True),
                                        ("2026-12-13", 7, False))]
        w1, w2 = compute.weekly(self.root, rows=rows)
        self.assertEqual(w1["week"], "2026-11-30")            # Sunday 12-06 is in the week of Monday 11-30
        self.assertEqual(w2["week"], "2026-12-07")
        self.assertEqual((w2["days"], w2["runs"], w2["claude_minutes"], w2["calls"]), (2, 2, 8.0, 7))
        self.assertTrue(w2["estimated"])
        self.assertEqual(w2["estimated_days"], 1)

    def test_empty_root(self):
        self.assertEqual(compute.series(self.root), [])
        self.assertEqual(compute.weekly(self.root), [])


if __name__ == "__main__":
    unittest.main()
