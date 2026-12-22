"""The discussion channel's engagement as a ranking signal (Steven, 12-22: "do not take internal comments from
posters, but only use their comments as an indicator of interest and context"). A link shared by two members, with
reactions and a thread, becomes one item with counts only (no poster ids, no names) and the replies as private cues;
the ranker and the story picker see the level; a high level keeps the item from the model filter's drop.
Fixture link: Simon Willison's post "The lethal trifecta for AI agents: private data, untrusted content, and external
communication" (simonwillison.net, 2025-06-16)."""
import json
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import selection, slacksource, stages

URL = "https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/"
TITLE = "The lethal trifecta for AI agents: private data, untrusted content, and external communication"
CFG = {"slack": {"lookback_hours": 48, "channels": [{"channel": "channel-c", "channel_id": "C123"}]}}
ATT = [{"original_url": URL, "title": TITLE, "text": "If your agent combines these three features"}]
MSGS = [{"user": "U1", "ts": "1793450000.0", "text": f"this matters for every agent product <{URL}>",
         "attachments": ATT, "reply_count": 6, "reactions": [{"name": "eyes", "count": 3}, {"name": "+1", "count": 2}]},
        {"user": "U2", "ts": "1793450500.0", "text": f"<{URL}>", "attachments": ATT}]
REPLIES = [{"user": "U1", "ts": "1793450000.0", "text": "parent"},
           {"user": "U3", "ts": "1793450100.0", "text": "<@U1> we hit exactly this in a customer pilot last month"},
           {"user": "U4", "ts": "1793450200.0", "text": "ok"}]


class Resp:
    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d


class Client:
    def __init__(self):
        self.calls = []

    def get(self, url, headers=None, params=None):
        self.calls.append(url.rsplit("/", 1)[-1])
        return Resp({"ok": True, "messages": REPLIES if url.endswith("conversations.replies") else MSGS})

    def close(self):
        pass


def fetch():
    c = Client()
    with mock.patch("pipeline.slackpost.token", return_value="xoxb"):
        return slacksource.fetch_channels(Path(tempfile.mkdtemp()), CFG, "r1", logging.getLogger("t"), client=c), c


class Interest(unittest.TestCase):
    def test_one_item_with_counts_and_private_cues(self):
        r, c = fetch()
        self.assertEqual(len(r["items"]), 1)
        it = r["items"][0]
        self.assertEqual(it["interest"], {"sharers": 2, "reactions": 5, "replies": 6, "level": "high"})
        self.assertEqual(c.calls.count("conversations.replies"), 1)
        self.assertIn("we hit exactly this in a customer pilot last month", it["source_note"])
        self.assertNotIn("ok |", it["source_note"])                   # a one-word reply is no cue
        blob = json.dumps(it)
        for uid in ("U1", "U2", "U3", "U4"):
            self.assertNotIn(uid, blob)

    def test_the_ranker_and_the_picker_see_the_level(self):
        it = fetch()[0]["items"][0]
        self.assertIn("internal interest", stages.item_block(it, 500))
        self.assertIn("high interest", stages.item_block(it, 500))
        self.assertTrue(stages.protected_from_model_drop(it, {}).startswith("high internal interest"))
        rec = {**it, "tag": ""}
        self.assertIn("internal interest: high", selection.flags_for({"lead": rec, "records": [rec], "ids": [1]}, {}))

    def test_levels(self):
        self.assertEqual(slacksource.interest_level(1, 0, 0), "none")
        self.assertEqual(slacksource.interest_level(1, 1, 0), "some")
        self.assertEqual(slacksource.interest_level(2, 0, 0), "high")
        self.assertEqual(slacksource.interest_level(1, 0, 5), "high")


if __name__ == "__main__":
    unittest.main()
