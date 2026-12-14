"""Steven 12-14: #cto-musings moves to the bot path. Links by `authors` are "Shared by Steven" (follow closely) and
his words on a link are take candidates; others' stay plain shared links; posters are never stored; every post is
archived privately (data/slack/<channel>/) for historical reviews; Slack errors say the real reason."""
import json
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import slacksource, takes

CFG = {"slack": {"enabled": False, "lookback_hours": 48,
                 "channels": [{"channel": "cto-musings", "channel_id": "C02", "authors": ["U_ST"], "archive": True}]}}
MSGS = [{"user": "U_ST", "ts": "1793450000.0", "text": "Worth reading on agent evals <https://example.com/s|ex>",
         "attachments": [{"original_url": "https://example.com/s", "title": "Agent evals", "text": "Preview"}]},
        {"user": "U_OT", "ts": "1793450100.0", "text": "<@U_ST> see this one too <https://example.com/o>",
         "reply_count": 2}]


class Resp:
    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d


class Client:
    def __init__(self, msgs, err=None):
        self.msgs, self.err = msgs, err

    def get(self, url, headers=None, params=None):
        return Resp({"ok": False, "error": self.err} if self.err else {"ok": True, "messages": self.msgs})

    def close(self):
        pass


def fetch(root, cfg=CFG, msgs=MSGS, **kw):
    with mock.patch("pipeline.slackpost.token", return_value="xoxb"):
        return slacksource.fetch_channels(root, cfg, "run1", logging.getLogger("t"), client=Client(msgs), **kw)


class Authors(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_authors_links_are_shared_by_steven_others_plain(self):
        r = fetch(self.root)
        by = {i["url"]: i for i in r["items"]}
        self.assertEqual(by["https://example.com/s"]["person"], "Shared by Steven")
        self.assertEqual(by["https://example.com/s"]["tier"], "follow closely")
        self.assertEqual(by["https://example.com/o"]["person"], "Shared internally")
        self.assertEqual(by["https://example.com/o"]["tier"], "follow")
        self.assertNotIn("U_ST", json.dumps(r["items"]))
        self.assertNotIn("U_OT", json.dumps(r["items"]))

    def test_his_words_become_take_candidates_only_his(self):
        fetch(self.root)
        rows = [json.loads(x) for x in (self.root / takes.SLACK).read_text().splitlines()]
        self.assertEqual([r["url"] for r in rows], ["https://example.com/s"])
        self.assertIn("agent evals", rows[0]["text"])

    def test_takes_only_reads_words_and_writes_nothing_else(self):
        r = fetch(self.root, takes_only=True)
        self.assertEqual(r["items"], [])
        self.assertTrue((self.root / takes.SLACK).exists())
        self.assertFalse((self.root / slacksource.PULLS).exists())

    def test_channel_without_authors_keeps_old_behaviour(self):
        cfg = {"slack": {"channels": [{"channel": "discuss", "channel_id": "C9"}]}}
        r = fetch(self.root, cfg)
        self.assertTrue(all(i["person"] == "Shared internally" for i in r["items"]))
        self.assertFalse((self.root / takes.SLACK).exists())
        self.assertFalse((self.root / slacksource.SLACK_ARCHIVE).exists())


class Archive(unittest.TestCase):
    def test_posts_are_archived_once_without_poster_ids(self):
        root = Path(tempfile.mkdtemp())
        fetch(root)
        fetch(root)                                    # same posts again: no duplicates
        files = list((root / slacksource.SLACK_ARCHIVE / "cto-musings").glob("*.jsonl"))
        rows = [json.loads(x) for f in files for x in f.read_text().splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["by"] for r in rows], ["steven", "member"])
        self.assertIn("@someone see this one", rows[1]["text"])
        self.assertEqual(rows[1]["replies"], 2)
        self.assertNotIn("U_ST", json.dumps(rows))
        self.assertNotIn("U_OT", json.dumps(rows))

    def test_history_backfill_paginates(self):
        root = Path(tempfile.mkdtemp())
        pages = [{"ok": True, "messages": MSGS[:1], "response_metadata": {"next_cursor": "c2"}},
                 {"ok": True, "messages": MSGS[1:]}]

        class Paged(Client):
            def get(self, url, headers=None, params=None):
                return Resp(pages.pop(0))

        with mock.patch("pipeline.slackpost.token", return_value="xoxb"):
            n = slacksource.archive_history(root, CFG, "cto-musings", client=Paged([]), log=lambda *a: None)
        self.assertEqual(n, 2)


class Reasons(unittest.TestCase):
    def test_history_error_says_why(self):
        root = Path(tempfile.mkdtemp())
        with mock.patch("pipeline.slackpost.token", return_value="xoxb"):
            r = slacksource.fetch_channels(root, CFG, "r", logging.getLogger("t"), client=Client([], "not_in_channel"))
        self.assertIn("/invite @AI Briefing", r["sources"][0]["error"])

    def test_lookup_by_id_says_why(self):
        def call(client, method, **p):
            raise slacksource.SlackError(f"{method}: account_inactive")
        with self.assertRaises(slacksource.SlackError) as e:
            slacksource.channel_by_id(None, "C02", call=call)
        self.assertIn("inactive", str(e.exception))
        self.assertIn("C02", str(e.exception))


class TakesRefresh(unittest.TestCase):
    def test_refresh_reads_the_bot_path_when_the_old_path_is_off(self):
        with mock.patch("pipeline.slacksource.fetch") as old, \
                mock.patch("pipeline.slacksource.fetch_channels") as new:
            takes._slack_refresh(Path("/tmp"), CFG)
        old.assert_not_called()
        self.assertTrue(new.call_args.kwargs["takes_only"])


if __name__ == "__main__":
    unittest.main()


class EscapedLinks(unittest.TestCase):
    def test_amp_in_text_does_not_make_a_second_link(self):
        m = {"text": "<https://x.com/a/status/1?s=12&amp;t=abc>",
             "attachments": [{"original_url": "https://x.com/a/status/1?s=12&t=abc", "title": "post"}]}
        self.assertEqual(len(slacksource._links(m)), 1)
