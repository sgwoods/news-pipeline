"""Development effort from Claude Code transcripts (Steven, 12-15: tokens first, hours second, his own time out):
totals only, one usage per API response, parallel transcripts add up, the pipeline's `claude -p` left out, measured
days kept after the transcripts are deleted, earlier days estimated from code commits."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import deveffort as de


def rec(ts, kind="assistant", entry="cli", mid=None, usage=None, sid="s1"):
    r = {"type": kind, "entrypoint": entry, "timestamp": ts, "sessionId": sid}
    if kind == "assistant":
        r["message"] = {"id": mid, "usage": usage or {}}
    return json.dumps(r)


class DevEffort(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        d = self.base / "-Users-x-Developer-news-pipeline"
        (d / "s1" / "subagents").mkdir(parents=True)
        u = {"input_tokens": 10, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 50000,
             "output_tokens": 200}
        (d / "s1.jsonl").write_text("\n".join([
            rec("2026-12-15T15:00:00Z", mid="m1", usage=u),
            rec("2026-12-15T15:00:00Z", mid="m1", usage=u),          # the same response, a second content block
            rec("2026-12-15T15:05:00Z", kind="user"),
            rec("2026-12-15T15:10:00Z", mid="m2", usage=u),
            rec("2026-12-15T16:30:00Z", mid="m3", usage=u),          # after 80 idle minutes: not counted as time
            rec("2026-12-15T15:20:00Z", entry="sdk-cli", mid="p1", usage=u),   # the pipeline's claude -p
        ]))
        (d / "s1" / "subagents" / "agent-a.jsonl").write_text("\n".join([
            rec("2026-12-15T15:00:00Z", mid="a1", usage=u), rec("2026-12-15T15:06:00Z", mid="a2", usage=u)]))

    def test_tokens_and_agent_hours(self):
        day = de.scan(self.base)["2026-12-15"]
        self.assertEqual(day["tokens"], 5 * 1210)
        self.assertEqual(day["output"], 5 * 200)
        self.assertEqual(day["cache_read"], 5 * 50000)
        self.assertEqual(day["hours"], round((10 + 6) / 60, 2))    # 10 min main + 6 min subagent, in parallel
        self.assertEqual(day["sessions"], 1)

    def test_measured_days_survive_the_transcripts(self):
        root = Path(tempfile.mkdtemp())
        de.record(root, self.base, today=dt.date(2026, 12, 16))
        de.record(root, Path(tempfile.mkdtemp()), today=dt.date(2026, 12, 20))   # transcripts gone
        self.assertEqual(de.load(root)["days"]["2026-12-15"]["tokens"], 6050)

    def test_earlier_days_estimated_from_commits(self):
        tz = dt.datetime(2026, 12, 15).astimezone().tzinfo
        c = [dt.datetime(2026, 10, 6, 9, 0, tzinfo=tz), dt.datetime(2026, 10, 6, 10, 0, tzinfo=tz),
             dt.datetime(2026, 10, 6, 15, 0, tzinfo=tz)]           # two stretches: 1.5 h and 0.5 h
        est = de.estimate(Path("."), {"2026-12-15": {"tokens": 1000, "hours": 1.0}}, commits=c)
        self.assertEqual(est["2026-10-06"], {"hours": 2.0, "tokens": 2000, "method": "estimated"})
        w = de.weekly(Path("."), {**est, "2026-12-15": {"tokens": 1000, "hours": 1.0, "method": "measured"}})
        self.assertEqual([(x["week"], x["estimated"]) for x in w], [("2026-10-05", True), ("2026-12-14", False)])


if __name__ == "__main__":
    unittest.main()
