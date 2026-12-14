"""Watchlist news relevance (Steven, 12-14): the qualifier filter applies to news headlines too, and a local-model gate
judges headlines for common-word names, learning from his "not relevant" marks. The headlines are real: the false
mentions of 12-02 to 12-14 (Ranger, Poolside, Modem, Motion, Vessel) and two true ones from published coverage."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import notrelevant, watchgate
from pipeline import watchlist as wl

# As in watchlist.yaml (public names only: the fund is left out of the queries)
COMPANIES = [
    {"name": "Ranger", "relation": "portfolio", "aliases": ["Ranger RFX"], "qualifiers": ["Victoria"],
     "query": '"Ranger" ("Victoria" OR startup OR funding)', "site": "rangerx.ai"},
    {"name": "Poolside", "relation": "portfolio", "aliases": [], "site": "poolside.ai"},
    {"name": "Modem", "relation": "portfolio", "aliases": ["modem.dev"], "qualifiers": ["Toronto"],
     "query": '"Modem" ("Toronto" OR startup OR funding)', "site": "modem.ai"},
    {"name": "Motion", "relation": "portfolio", "aliases": [], "qualifiers": ["Toronto"],
     "query": '"Motion" ("Toronto" OR startup OR funding)', "site": "motionapp.com"},
    {"name": "Vessel", "relation": "portfolio", "aliases": [], "qualifiers": ["Montreal"],
     "query": '"Vessel" ("Montreal" OR startup OR funding)', "site": "vessel.co"},
]
BY = {c["name"]: c for c in COMPANIES}

FALSE = [("Ranger", "Andrew Ranger MP on concerns over cuts to youth employment funding"),
         ("Ranger", "Huge Ford Ranger class action launched"),
         ("Poolside", "From Poolside to Courtside Aboard Feadship Yacht Love"),
         ("Poolside", "Cruise Passenger Blocks Poolside Loungers on Norwegian Gem"),
         ("Modem", "Apple Paid $1B for Intel’s Modem Unit; Now $5.13B in AAPL"),
         ("Motion", "How to read the shaft on Sherwood’s DLX Motion Pro"),
         ("Motion", "Arts In Motion on BBC News HD: full details and when it's on"),
         ("Vessel", "Puget Sound Vessel Traffic Service Outages Spark Safety Fears")]
TRUE = [("Poolside", "AI coding startup Poolside raises $500M from eBay, Nvidia, and others"),     # TechCrunch, 2024-10-02
        ("Modem", "Modem closes $4.4-million USD pre-seed round to help developers ship faster")]   # BetaKit
BETAKIT = "Toronto startup Modem closed a $4.4-million USD equity pre-seed round led by Accel"   # BetaKit, opening sentence (truncated)
MP = FALSE[0]
# What the qualifier filter cannot judge: Poolside has no qualifiers, and the MP headline carries the cue "funding"
QUAL_KEEPS = [MP] + [x for x in FALSE if x[0] == "Poolside"]
WHY = "a different company with the same name"


def row(company, title):
    return {"company": company, "title": title, "url": f"https://news.example/{re.sub(r'[^a-z0-9]+', '-', title.lower())}",
            "source": "news", "via": "news.example", "own_site": False}


class FakeLocal:
    """Says yes only to the true headlines; records every prompt."""
    model = "fake-qwen"

    def __init__(self):
        self.prompts = []

    def complete_json(self, system, user, retries=1, max_tokens=None):
        self.prompts.append(user)
        head = re.search(r"^Headline: (.*)$", user, re.M).group(1)
        return {"about": "yes" if head in {t for _, t in TRUE} else "no", "reason": "test"}


class QualifiersOnNews(unittest.TestCase):
    def test_false_headlines_with_qualifiers_only(self):
        kept = [(c, t) for c, t in FALSE if wl.matches(BY[c], t)]
        self.assertEqual(kept, QUAL_KEEPS)                     # 5 of the 8 dropped
        self.assertEqual(len(FALSE) - len(kept), 5)
        for c, t in TRUE:
            self.assertTrue(wl.matches(BY[c], t), t)

    def test_known_weakness_a_generic_cue_keeps_a_false_headline(self):
        # "funding" is a startup cue for every qualifier company: only the gate drops the MP headline
        self.assertTrue(wl.matches(BY["Ranger"], MP[1]))
        self.assertIn("funding", wl.GENERIC_CUES)

    def test_gnews_applies_qualifiers_to_title_and_description(self):
        apple, betakit = FALSE[4][1], TRUE[1][1]
        rss = ("<?xml version=\"1.0\"?><rss><channel>"
               f"<item><title>{apple} - news.example</title><link>https://news.example/a</link>"
               f"<description>&lt;a href=\"x\"&gt;{apple}&lt;/a&gt;&amp;nbsp;&lt;font&gt;news.example&lt;/font&gt;</description>"
               "<source url=\"https://news.example\">news.example</source></item>"
               f"<item><title>{betakit} - BetaKit</title><link>https://news.example/b</link>"
               f"<description>{betakit}. {BETAKIT}</description>"
               "<source url=\"https://betakit.example\">BetaKit</source></item>"
               "</channel></rss>")

        class G:
            def get(self, url):
                return mock.Mock(status_code=200, text=rss, content=rss.encode())
        with mock.patch("pipeline.watchlist._logreq", lambda *a, **k: None):
            rows = wl.gnews(BY["Modem"], G())
        self.assertEqual([r["title"] for r in rows], [betakit])
        self.assertIn("Toronto startup Modem", rows[0]["snippet"])

    def test_gdelt_all_applies_qualifiers(self):
        arts = [{"url": r["url"], "title": r["title"]} for r in (row(*x) for x in FALSE + TRUE)]

        class One:
            def get(self, url):
                return mock.Mock(status_code=200, json=lambda: {"articles": arts})
        with mock.patch("pipeline.watchlist._logreq", lambda *a, **k: None):
            got = {(r["company"], r["title"]) for r in wl.gdelt_all(COMPANIES, One())}
        self.assertEqual(got, set(QUAL_KEEPS) | set(TRUE))


class Gate(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.log = []

    def test_needs_gate(self):
        self.assertTrue(watchgate.needs_gate(BY["Poolside"]))            # no qualifiers, no query, a dictionary word
        self.assertTrue(watchgate.needs_gate(BY["Ranger"]))              # qualifiers: a common word
        self.assertFalse(watchgate.needs_gate({"name": "Cohere", "query": '"Cohere" (AI OR "Aidan Gomez" OR "Command A")'}))
        with mock.patch.object(watchgate, "_words", {"poolside", "good", "start", "labs"}):
            self.assertTrue(watchgate.needs_gate({"name": "Good Start Labs", "site": "goodstartlabs.com"}))
            self.assertFalse(watchgate.needs_gate({"name": "Novisto", "site": "novisto.com"}))   # a coined name
        with mock.patch.object(watchgate, "_words", set()):                                    # no dictionary: gate
            self.assertTrue(watchgate.needs_gate({"name": "Novisto", "site": "novisto.com"}))

    def test_qualifiers_then_gate_drop_every_false_headline(self):
        llm = FakeLocal()
        news = [row(c, t) for c, t in FALSE + TRUE if wl.matches(BY[c], t)]
        kept = watchgate.gate(self.root, {}, COMPANIES, news, llm=llm, log=self.log.append)
        self.assertEqual({(r["company"], r["title"]) for r in kept}, set(TRUE))
        gated = [json.loads(x) for x in (self.root / watchgate.GATED).read_text().splitlines()]
        self.assertEqual(sorted(g["title"] for g in gated), sorted(t for _, t in QUAL_KEEPS))
        self.assertEqual(gated[0]["model"], "fake-qwen")
        self.assertIn("3 headline(s) dropped", self.log[-1])

    def test_prompt_has_description_and_steven_examples(self):
        neg, judged, pos = FALSE[3][1], FALSE[2][1], TRUE[0][1]
        notrelevant.record(self.root, "mention", neg, "https://news.example/1", WHY, "email", company="Poolside")
        wl.add_mentions(self.root, [{"company": "Poolside", "title": pos, "url": "https://news.example/2",
                                     "source": "news", "found": "2999-01-01T00:00:00"}])
        llm = FakeLocal()
        watchgate.gate(self.root, {}, COMPANIES, [row("Poolside", judged)], llm=llm, log=self.log.append)
        p = llm.prompts[0]
        self.assertIn("Is this headline about Poolside, a venture-backed startup in technology / AI; site poolside.ai", p)
        self.assertIn(f'"{neg}" -> no (Steven: {WHY})', p)
        self.assertIn(f'"{pos}" -> yes', p)
        self.assertIn(f"Headline: {judged}", p)

    def test_marked_link_dropped_without_a_call(self):
        r = row(*FALSE[3])
        notrelevant.record(self.root, "mention", r["title"], r["url"], "", "dashboard", company="Poolside")
        llm = FakeLocal()
        self.assertEqual(watchgate.gate(self.root, {}, COMPANIES, [r], llm=llm, log=self.log.append), [])
        self.assertEqual(llm.prompts, [])

    def test_cache_and_cap(self):
        llm = FakeLocal()
        rows = [row(*x) for x in QUAL_KEEPS]
        kept = watchgate.gate(self.root, {"watchlist": {"gate_max_calls": 2}}, COMPANIES, rows, llm=llm, log=self.log.append)
        self.assertEqual(len(llm.prompts), 2)
        self.assertEqual(len(kept), 1)                                  # the third was not judged: kept
        self.assertIn("cap reached", self.log[-1])
        llm2 = FakeLocal()
        kept = watchgate.gate(self.root, {}, COMPANIES, rows, llm=llm2, log=self.log.append)
        self.assertEqual(len(llm2.prompts), 1)                          # two verdicts came from the cache
        self.assertEqual(kept, [])

    def test_model_down_keeps_everything(self):
        rows = [row(*x) for x in FALSE + TRUE]
        kept = watchgate.gate(self.root, {}, COMPANIES, rows, llm=None, log=self.log.append)   # NP_TESTING: no model
        self.assertEqual(len(kept), len(rows))
        self.assertIn("not available", self.log[-1])
        self.assertFalse((self.root / watchgate.GATED).exists())

        class Broken:
            model = "x"

            def complete_json(self, *a, **k):
                raise RuntimeError("ollama HTTP 500")
        kept = watchgate.gate(self.root, {}, COMPANIES, rows, llm=Broken(), log=self.log.append)
        self.assertEqual(len(kept), len(rows))
        self.assertTrue(any("local model failed" in x for x in self.log))
        self.assertFalse((self.root / watchgate.CACHE).exists() and
                         json.loads((self.root / watchgate.CACHE).read_text()))   # a failure is never cached

    def test_off_switch_and_own_site(self):
        rows = [row(*x) for x in FALSE]
        self.assertEqual(watchgate.gate(self.root, {"watchlist": {"gate": False}}, COMPANIES, rows, llm=FakeLocal()), rows)
        own = dict(row(*FALSE[2]), own_site=True)                       # the company's own site is never asked about
        llm = FakeLocal()
        self.assertEqual(watchgate.gate(self.root, {}, COMPANIES, [own], llm=llm), [own])
        self.assertEqual(llm.prompts, [])

    def test_gate_news_skips_known_rows_and_never_raises(self):
        r = row(*TRUE[0])
        wl.add_mentions(self.root, [dict(r, found="2999-01-01T00:00:00")])
        llm = FakeLocal()
        self.assertEqual(wl.gate_news(self.root, {}, COMPANIES, [dict(r)], llm=llm, log=self.log.append), [])
        self.assertEqual(llm.prompts, [])
        with mock.patch.object(watchgate, "gate", side_effect=RuntimeError("boom")):
            new = row(*FALSE[2])
            self.assertEqual(wl.gate_news(self.root, {}, COMPANIES, [new], log=self.log.append), [new])


if __name__ == "__main__":
    unittest.main()
