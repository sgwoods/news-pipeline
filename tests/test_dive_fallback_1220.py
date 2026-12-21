"""The deep dive survives a bad afternoon (weekly critic 12-19, 9C). 12-16 15:30: the advance draft of the 12-17 dive
hit "Can't reach the API server (ENOTFOUND)"; 12-17 05:09 the morning run wrote it fresh and it failed with "only 0
live source(s), 0 open": no dive that day. Now a transient failure keeps the topic scheduled, the evening check
retries the draft once, and a failure on the topic falls back to the top banked explainer in Up next.
Topics, ids, kinds and messages are the production records of those days (data/deepdives.jsonl, logs/)."""
import datetime as dt
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import run as runmod
from pipeline import deepdive
from pipeline.llm import LLMError

ENOTFOUND = "claude -p failed (1): API Error: Can't reach the API server — check your internet or DNS (ENOTFOUND)"
NO_SOURCES = "only 0 live source(s), 0 open"
NATIONALIZE = {"id": "5679b7c7", "topic": "Nationalizing AI: what security clearances would mean for labs",
               "kind": "controversy"}
SKYDIVE = {"id": "1ee9cb8c", "topic": "Why computer-use agents are slow, and Skydive's 26x claim", "kind": "technical"}
LEAN = {"id": "6424b0ad", "topic": "Lean says it compiles: but is it the right theorem?", "kind": "technical"}
ATTACKS = {"id": "d298940f", "topic": "AI attacks in the wild: how do we know?", "kind": "developing"}
QUIET = lambda *a, **k: None      # noqa: E731


def tomorrow() -> str:
    return (dt.date.today() + dt.timedelta(days=1)).isoformat()


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.cfg = {"deepdive": {"enabled": True}, "paths": {"perspective": "perspective.md"}}
        self.calls = []

    def queue(self, *items):
        deepdive.save_queue(self.root, [{**it, "status": "queued", "order": n, "strength": 4}
                                        for n, it in enumerate(items, 1)])

    def status(self, qid):
        return next(x for x in deepdive.load_queue(self.root) if x["id"] == qid)

    def fake_run(self, outcomes):
        """deepdive.run stand-in: each call takes the next outcome (an exception, or a status) for the topic
        scheduled that day, and records what run() itself would write to the log."""
        def fake(root, cfg, day, log=print, **kw):
            item = deepdive.scheduled_for(root, day)
            self.calls.append(item["topic"] if item else None)
            out = outcomes.pop(0)
            if isinstance(out, BaseException):
                raise out
            rec = {"day": day, "at": dt.datetime.now().isoformat(timespec="seconds"), "status": out,
                   "pick": {"topic": item["topic"], "queue_id": item["id"]}}
            if out == "failed":
                rec["reason"] = NO_SOURCES
                deepdive.set_status(root, item["id"], "failed", note=NO_SOURCES)
            else:
                rec.update(title=item["topic"], draft=bool(kw.get("draft")))
                deepdive.set_status(root, item["id"], "done", done_day=day)
            deepdive.append_jsonl(root / deepdive.LOG, [rec])
            return rec
        return fake

    def advance(self, outcomes):
        """The 15:30 draft (draft_tomorrow) with the 12-16 suggestion failure and no email configured."""
        with mock.patch.object(deepdive, "run", self.fake_run(outcomes)), \
                mock.patch.object(deepdive, "suggest", side_effect=LLMError(ENOTFOUND)), \
                mock.patch.object(deepdive, "apply_brief_reply", return_value=""), \
                mock.patch("pipeline.drivedocs.save_deepdive_draft", return_value="https://docs.google.com/x"), \
                mock.patch("pipeline.ntfy.notify", return_value=True):
            return deepdive.draft_tomorrow(self.root, self.cfg, log=QUIET)

    def retry(self, outcomes):
        with mock.patch.object(deepdive, "run", self.fake_run(outcomes)), \
                mock.patch.object(deepdive, "suggest", return_value={"best": None}), \
                mock.patch.object(deepdive, "apply_brief_reply", return_value=""), \
                mock.patch("pipeline.drivedocs.save_deepdive_draft", return_value="https://docs.google.com/x"), \
                mock.patch("pipeline.ntfy.notify", return_value=True):
            return deepdive.retry_advance(self.root, self.cfg, log=QUIET)


class Transient(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(deepdive.transient(LLMError(ENOTFOUND)), "network")
        self.assertEqual(deepdive.transient(subprocess.TimeoutExpired(["claude", "-p"], 1800)), "timeout")
        self.assertEqual(deepdive.transient("Claude AI usage limit reached"), "usage")
        self.assertEqual(deepdive.transient(NO_SOURCES), "")
        self.assertEqual(deepdive.transient(ValueError("script failed checks: quote not found")), "")


class AdvanceOnABadLine(Base):
    def test_1216_network_error_keeps_the_topic_and_tries_nothing_else(self):
        self.queue(NATIONALIZE, SKYDIVE)
        out = self.advance([LLMError(ENOTFOUND)])
        self.assertIn("ENOTFOUND", out["skipped"])
        self.assertEqual(self.calls, [NATIONALIZE["topic"]])                 # no second topic burnt on a dead line
        it = self.status(NATIONALIZE["id"])
        self.assertEqual((it["status"], it["for_day"]), ("scheduled", tomorrow()))   # not "failed": the topic was fine
        self.assertEqual(self.status(SKYDIVE["id"])["status"], "queued")
        rec = deepdive.latest(self.root, tomorrow())
        self.assertEqual((rec["status"], rec["transient"], rec["advance"]), ("failed", "network", True))
        self.assertNotIn("draft", rec)       # the morning run reads "draft" as "yesterday's draft is ready"

    def test_evening_retry_drafts_it_once_the_line_is_back(self):
        self.queue(NATIONALIZE, SKYDIVE)
        self.advance([LLMError(ENOTFOUND)])
        self.calls.clear()
        out = self.retry(["written"])
        self.assertEqual((out["status"], out["day"]), ("drafted", tomorrow()))
        self.assertEqual(self.calls, [NATIONALIZE["topic"]])                 # the same topic, Steven's order kept
        self.assertTrue(deepdive.latest(self.root, tomorrow())["draft"])
        self.assertIn("written", self.retry([])["skipped"])                  # 23:00: nothing more to do, nothing sent

    def test_retried_once_only(self):
        self.queue(NATIONALIZE, SKYDIVE)
        self.advance([LLMError(ENOTFOUND)])
        self.assertIn("ENOTFOUND", self.retry([LLMError(ENOTFOUND)])["skipped"])
        self.calls.clear()
        self.assertIn("retried", self.retry([])["skipped"])
        self.assertEqual(self.calls, [])

    def test_no_evening_retry_when_the_topic_failed(self):
        self.queue(NATIONALIZE, SKYDIVE)
        self.advance(["failed", "failed"])                                   # sources, then the fallback too
        self.calls.clear()
        self.assertIn("morning", self.retry([])["skipped"])
        self.assertEqual(self.calls, [])

    def test_no_retry_without_an_advance_run_or_after_a_draft(self):
        self.assertIn("no advance run", self.retry([])["skipped"])
        self.queue(LEAN)
        self.assertEqual(self.advance(["written"])["status"], "drafted")
        self.assertIn("written", self.retry([])["skipped"])


class Morning(Base):
    DAY = "2026-12-17"

    def test_1217_failed_topic_falls_back_to_the_top_banked_explainer(self):
        self.queue(ATTACKS, LEAN)                       # a news reaction at the top, an explainer banked behind it
        items = deepdive.load_queue(self.root) + [{**NATIONALIZE, "status": "scheduled", "for_day": self.DAY}]
        deepdive.save_queue(self.root, items)
        with mock.patch.object(deepdive, "run", self.fake_run(["failed", "written"])):
            rec = deepdive.run_or_next(self.root, self.cfg, self.DAY, log=QUIET, tts=False)
        self.assertEqual(self.calls, [NATIONALIZE["topic"], LEAN["topic"]])
        self.assertEqual(rec["status"], "written")
        self.assertEqual(rec["fallback_from"], NO_SOURCES)
        self.assertEqual(self.status(NATIONALIZE["id"])["status"], "failed")
        self.assertEqual(self.status(ATTACKS["id"])["status"], "queued")         # still next in Steven's order

    def test_transient_in_the_morning_tries_no_second_topic(self):
        self.queue(LEAN)
        deepdive.save_queue(self.root, deepdive.load_queue(self.root)
                            + [{**NATIONALIZE, "status": "scheduled", "for_day": self.DAY}])
        with mock.patch.object(deepdive, "run", self.fake_run([LLMError(ENOTFOUND)])):
            rec = deepdive.run_or_next(self.root, self.cfg, self.DAY, log=QUIET, tts=False)
        self.assertEqual((rec["status"], rec["transient"]), ("failed", "network"))
        self.assertEqual(self.calls, [NATIONALIZE["topic"]])
        self.assertEqual(self.status(LEAN["id"])["status"], "queued")

    def test_morning_after_a_failed_advance_writes_the_kept_topic(self):
        self.queue(NATIONALIZE, SKYDIVE)
        self.advance([LLMError(ENOTFOUND)])
        day = tomorrow()
        self.assertFalse((deepdive.latest(self.root, day) or {}).get("draft"))   # run.py: not "yesterday's draft"
        with mock.patch.object(deepdive, "suggest", return_value={"best": None}):
            pick = deepdive.plan_today(self.root, self.cfg, day, log=QUIET)
        self.assertEqual(pick["id"], NATIONALIZE["id"])


class EveningCheck(unittest.TestCase):
    def test_preflight_retries_only_when_claude_answers(self):
        seen = []
        with mock.patch.object(runmod, "_claude_probe", return_value=False), \
                mock.patch("pipeline.deepdive.retry_advance", lambda *a, **k: seen.append(1) or {}), \
                mock.patch("pipeline.release.check_approval", lambda root: (False, "changed")), \
                mock.patch("pipeline.release.changed_sensitive", lambda root: []), \
                mock.patch.object(runmod, "_notify", QUIET), mock.patch.object(runmod, "_alert", QUIET), \
                mock.patch("builtins.print", QUIET):
            runmod.cmd_preflight({"deepdive": {"enabled": True}})
            self.assertEqual(seen, [])
            with mock.patch.object(runmod, "_claude_probe", return_value=True):
                runmod.cmd_preflight({"deepdive": {"enabled": True}, "archive": {"git_commit": False}})
        self.assertEqual(seen, [1])

    def test_retry_error_never_fails_the_check(self):
        with mock.patch("pipeline.deepdive.retry_advance", side_effect=OSError("disk")), \
                mock.patch("builtins.print", QUIET):
            self.assertEqual(runmod._advance_retry({"deepdive": {"enabled": True}}), {})
        self.assertEqual(runmod._advance_retry({}), {})


if __name__ == "__main__":
    unittest.main()
