"""Newsletter status counts issues that arrived even when each was a copy of a web-feed item (12-17: such
newsletters showed "never" in ./np newsletters status and "known, not ingested" in source health)."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import mailsource
from pipeline import sourcehealth as sh

NAME = "Interconnects by Nathan Lambert"


def run(per_source):
    return {"run_id": "r", "stages": {"fetch": {"per_source": per_source}}}


class Received(unittest.TestCase):
    def test_sums_ok_email_records_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            rows = [run([{"person": NAME, "kind": "email", "url": "gmail:x", "status": "ok", "new": 2, "latest": "2026-12-10"}]),
                    run([{"person": NAME, "kind": "email", "url": "gmail:x", "status": "ok", "new": 1, "latest": "2026-12-15"},
                         {"person": NAME, "kind": "rss", "url": "https://www.interconnects.ai/feed", "status": "ok", "new": 4}]),
                    run([{"person": "Gmail newsletters", "kind": "email", "url": "gmail", "status": "error"}])]
            (root / "data" / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", "utf-8")
            got = mailsource.received(root)
            self.assertEqual(got[NAME], {"received": 3, "received_latest": "2026-12-15"})
            self.assertNotIn("Gmail newsletters", got)

    def test_missing_runs_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(mailsource.received(Path(d)), {})


class Health(unittest.TestCase):
    def test_copies_count_as_ingesting(self):
        news = [{"name": NAME, "from": [], "count": 0, "latest": "", "received": 7, "received_latest": "2026-12-15",
                 "tier": "follow"}]
        t = {r["name"]: r for r in sh.table([], {}, news, {}, {}, [], today=dt.date(2026, 12, 17))}
        self.assertEqual(t[NAME]["status"], "ingesting")
        self.assertIn("7 issue(s) arrived", t[NAME]["note"])

    def test_nothing_received_still_not_ingested(self):
        news = [{"name": NAME, "from": [], "count": 0, "latest": "", "tier": "follow"}]
        t = {r["name"]: r for r in sh.table([], {}, news, {}, {}, [], today=dt.date(2026, 12, 17))}
        self.assertEqual(t[NAME]["status"], "known, not ingested")


if __name__ == "__main__":
    unittest.main()
