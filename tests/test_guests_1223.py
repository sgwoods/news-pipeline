"""The guest sweep (docs/plans/guest-sweep.md; Steven, 12-22: "for Karpathy we should search regularly for other sources
he is quoted or talks"). Fixtures are real, from the 12-23 probes: Dwarkesh Patel's "Andrej Karpathy — “We’re
summoning ghosts, not building animals”" (lXUZvyajciY) and Short Nm6s_3kwdZw; Sequoia Capital's "Andrej Karpathy: From
Vibe Coding to Agentic Engineering w/ Stephanie Zhan" (96jN2OCOfLs, 1789 s); SixtySecFlow's "How to Use Andrej
Karpathy Skills with Claude" (KOE0rF95nws); the playlist's a16z "OpenAI CEO on Where AI Takes Us Next" (oXqDllZfe5g)."""
import datetime as dt
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import guests as g
from pipeline.perspective import load

REPO = Path(__file__).resolve().parent.parent
TODAY = dt.date(2026, 12, 23)
NOW = dt.datetime(2026, 12, 23, 6, 30, tzinfo=dt.timezone.utc)
DWARKESH = "UCXl4i9dYBrFOabk0xGmbkRA"
RSS = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/"
 xmlns="http://www.w3.org/2005/Atom"><title>Dwarkesh Patel</title>
<entry><id>yt:video:lXUZvyajciY</id><yt:videoId>lXUZvyajciY</yt:videoId><yt:channelId>{DWARKESH}</yt:channelId>
<title>Andrej Karpathy — “We’re summoning ghosts, not building animals”</title>
<link rel="alternate" href="https://www.youtube.com/watch?v=lXUZvyajciY"/><author><name>Dwarkesh Patel</name></author>
<published>2026-12-22T18:30:19+00:00</published>
<media:group><media:description>The Andrej Karpathy episode.</media:description></media:group></entry>
<entry><id>yt:video:Nm6s_3kwdZw</id><yt:videoId>Nm6s_3kwdZw</yt:videoId><yt:channelId>{DWARKESH}</yt:channelId>
<title>How AI Solved 50 "Impossible" Math Problems - Terence Tao</title>
<link rel="alternate" href="https://www.youtube.com/shorts/Nm6s_3kwdZw"/><published>2026-12-23T18:30:19+00:00</published></entry>
</feed>""".encode()
SEARCH = {"entries": [
    {"id": "UCXUPKJO5MZQN11PqgIvyuvQ", "title": "Andrej Karpathy", "channel": "Andrej Karpathy"},
    {"id": "96jN2OCOfLs", "title": "Andrej Karpathy: From Vibe Coding to Agentic Engineering w/ Stephanie Zhan",
     "channel": "Sequoia Capital", "channel_id": "UCWrF0oN6unbXrWsTN7RctTw", "duration": 1789},
    {"id": "KOE0rF95nws", "title": "How to Use Andrej Karpathy Skills with Claude", "channel": "SixtySecFlow",
     "channel_id": "UCx", "duration": 300},
    {"id": "lXUZvyajciY", "title": "Andrej Karpathy — “We’re summoning ghosts, not building animals”",
     "channel": "Dwarkesh Patel", "channel_id": DWARKESH, "duration": 8768}]}
PLAYLIST = {"entries": [{"id": "oXqDllZfe5g", "title": "OpenAI CEO on Where AI Takes Us Next", "channel": "a16z",
                         "channel_id": "UC9cn0TuPq4dnbTY-CBsm8XA", "duration": 2790}]}
CFG = {"guests": {"channels": [{"name": "Dwarkesh Patel", "id": DWARKESH, "person": "Dwarkesh Patel"}],
                  "playlist": "PLUpkBN__yxwI", "podengine": {"enabled": False}}}


class R:
    def __init__(self, code=200, content=b"", text=""):
        self.status_code, self.content, self.text = code, content, text


class Client:
    def get(self, url, **kw):
        if "feeds/videos.xml" in url:
            return R(content=RSS)
        if "timedtext" in url:
            return R(text=json.dumps({"events": [{"segs": [{"utf8": "it's the decade of agents"}]},
                                                 {"segs": [{"utf8": "it's the decade of agents"}]}]}))
        return R(404)

    def close(self):
        pass


def fake_run(playlist=PLAYLIST, bot=False):
    def run(args):
        url = args[-1]
        if "playlist?list=" in url:
            return playlist
        if "results?search_query" in url:
            if bot:
                raise g.BotCheck("YouTube bot check (retried once): Sign in to confirm you're not a bot")
            return SEARCH if "Karpathy" in url else {"entries": []}
        vid = url.rsplit("=", 1)[-1]
        return {"upload_date": "20261222", "channel": "Dwarkesh Patel", "channel_id": DWARKESH, "title": "",
                "description": "The Andrej Karpathy episode.",
                "automatic_captions": {"en": [{"ext": "json3", "url": f"https://www.youtube.com/api/timedtext?v={vid}"}]}}
    return run


PRIVATE = unittest.skipUnless((REPO / "perspective.md").is_file(), "perspective.md is private (not in the public repo)")


@PRIVATE
class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        shutil.copy(REPO / "perspective.md", self.root / "perspective.md")

    def sweep(self, **kw):
        return g.daily(self.root, CFG, today=TODAY, now=NOW, client=Client(), log=lambda *_: None, **kw)


class Names(unittest.TestCase):
    def test_person_names(self):
        self.assertEqual(g.person_name("Marc Andreessen + Valley VCs"), "Marc Andreessen")
        self.assertEqual(g.person_name("Cohere / Cohere Labs"), "")
        self.assertEqual(g.person_name("All In podcast"), "")
        self.assertEqual(g.person_name("Fei-Fei Li"), "Fei-Fei Li")

    @PRIVATE
    def test_searched_voices_come_from_perspective(self):
        v = {p["name"]: p["search"] for p in g.voices(load(REPO / "perspective.md"))}
        for n in ("Andrej Karpathy", "Ilya Sutskever", "Demis Hassabis", "Chris Olah", "Yoshua Bengio",
                  "Richard Sutton", "Fei-Fei Li", "Noam Brown"):
            self.assertTrue(v.get(n), n)
        self.assertFalse(v["Gary Marcus"])

    def test_full_name_only(self):
        people = [{"name": "Andrej Karpathy"}]
        self.assertTrue(g.named("Andrej Karpathy: From Vibe Coding to Agentic Engineering", people))
        self.assertFalse(g.named("Karpathy's Loop Builds Unlimited Trading Bots While You Sleep", people))

    def test_host_monologue_is_not_an_appearance(self):        # real titles from the 12-23 live run
        self.assertTrue(g.as_guest("Andrej Karpathy — “We’re summoning ghosts, not building animals”", "Andrej Karpathy"))
        self.assertTrue(g.as_guest("Andrej Karpathy: From Vibe Coding to Agentic Engineering w/ Stephanie Zhan",
                                   "Stephanie Zhan"))
        self.assertFalse(g.as_guest("Monologue: Arrest Sam Altman For Felony Hacking | Better Offline", "Sam Altman"))

    def test_namesakes_left_out_of_review(self):
        self.assertFalse(g.AI_WORDS.search("Sunday PM Worship - Richard Sutton 12/20/2026 Linder Road Church of Christ"))
        self.assertTrue(g.AI_WORDS.search("Nobel Winner Demis Hassabis: How AI Reverse-Engineered Reality"))


class Sweep(Base):
    def test_vetted_channel_and_search(self):
        r = self.sweep(run=fake_run())
        auto = {f["video"]: f for f in r["auto"]}
        self.assertIn("lXUZvyajciY", auto)                         # vetted channel names a tracked voice
        self.assertNotIn("Nm6s_3kwdZw", auto)                      # Shorts are clips
        self.assertEqual(auto["lXUZvyajciY"]["person"], "Andrej Karpathy")
        self.assertIn("decade of agents", auto["lXUZvyajciY"]["captions"])
        self.assertEqual(auto["lXUZvyajciY"]["captions"].count("decade of agents"), 1)
        rev = {f["video"] for f in r["review"]}
        self.assertEqual(rev, {"96jN2OCOfLs"})                     # off the scan list, interview length -> review
        self.assertEqual(r["status"]["playlist"].get("note"), "baseline recorded")
        self.assertEqual(r["failed"], [])

    def test_playlist_new_entry_is_a_pick(self):
        self.sweep(run=fake_run(playlist={"entries": []}))
        r = g.daily(self.root, CFG, today=TODAY + dt.timedelta(days=1), now=NOW + dt.timedelta(days=1),
                    client=Client(), run=fake_run(), log=lambda *_: None)
        pick = next(f for f in r["auto"] if f["video"] == "oXqDllZfe5g")
        self.assertEqual(pick["via"], "playlist")
        self.assertEqual(pick["person"], "")                       # no tracked name in the title: credited to a16z

    def test_bot_check_is_a_failure_not_an_empty_pass(self):
        r = self.sweep(run=fake_run(bot=True))
        self.assertEqual(r["status"]["search"]["status"], "bot-check")
        self.assertIn("search", r["failed"])

    def test_fetch_reads_each_find_once_credited_to_the_channel(self):
        self.sweep(run=fake_run())
        a = g.fetch(self.root, CFG, "run-1", today=TODAY)["items"]
        it = next(i for i in a if "lXUZvyajciY" in i["url"])
        self.assertEqual((it["person"], it["source_label"], it["source_kind"]), ("Andrej Karpathy", "Dwarkesh Patel", "feed"))
        self.assertNotIn("Steven", json.dumps(it))
        self.assertEqual(g.fetch(self.root, CFG, "run-2", today=TODAY)["items"], [])
        g.decide(self.root, "yt-96jN2OCOfLs", "accepted")
        b = g.fetch(self.root, CFG, "run-3", today=TODAY)["items"]
        self.assertEqual([i["url"] for i in b], ["https://www.youtube.com/watch?v=96jN2OCOfLs"])

    def test_due_once_a_day(self):
        self.assertTrue(g.due(self.root, CFG, TODAY))
        self.sweep(run=fake_run())
        self.assertFalse(g.due(self.root, CFG, TODAY))
        self.assertTrue(g.due(self.root, CFG, TODAY + dt.timedelta(days=1)))


class YtDlp(unittest.TestCase):
    def test_bot_check_retried_once(self):
        bad = mock.Mock(returncode=1, stdout="", stderr="ERROR: Sign in to confirm you’re not a bot")
        good = mock.Mock(returncode=0, stdout='{"entries": []}', stderr="")
        with mock.patch("subprocess.run", side_effect=[bad, good]) as m:
            self.assertEqual(g.ytdlp(["x"], sleep=lambda s: None), {"entries": []})
        self.assertEqual(m.call_count, 2)
        with mock.patch("subprocess.run", side_effect=[bad, bad]):
            with self.assertRaises(g.BotCheck):
                g.ytdlp(["x"], sleep=lambda s: None)


class PodEngine(unittest.TestCase):
    def test_loose_guest_tags_dropped(self):
        # 12-22 probe: guest tags are loose. A real title that names the guest is kept; a real title that does not
        # (Dwarkesh Patel's Terence Tao Short, tagged here with Karpathy) is dropped.
        hit = lambda title: {"episodeId": "e1", "episodeRssTitle": title, "episodePodcastTitleDenormalized": "Show",
                             "episodeGuestsAndHosts": [{"name": "Andrej Karpathy", "type": "guest"}]}
        c = mock.Mock()
        c.post.return_value = mock.Mock(status_code=200, json=lambda: {"status": "OK", "data": {"result": {"hits": [
            hit("Andrej Karpathy: From Vibe Coding to Agentic Engineering w/ Stephanie Zhan"),
            hit('How AI Solved 50 "Impossible" Math Problems - Terence Tao')]}}})
        out = g.pe_search(c, "k", "Andrej Karpathy", TODAY)
        self.assertEqual([o["title"] for o in out], ["Andrej Karpathy: From Vibe Coding to Agentic Engineering w/ Stephanie Zhan"])

if __name__ == "__main__":
    unittest.main()
