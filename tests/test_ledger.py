"""Quality push 12-15, item 6: the cross-day ledger (pipeline/ledger.py). Restatements, contradictions, legitimate
updates and developing-story counters, on lines from the shipped editions (verbatim; bylines shortened) and, for
the update, a verbatim TechCrunch headline. No model is called."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import ledger

RISK_URL = "https://www.anthropic.com/news/risk-report-updates"
TC_DELAY = "https://techcrunch.com/2026/11/30/anthropic-delays-its-next-ai-model-as-amodei-calls-for-laws-to-slow-the-frontier/"

# 12-01, Must read 1 (What happened, first sentence)
DEC01 = f"""# AI Briefing · Tuesday, December 1, 2026

## Must read

### 1. Anthropic delays pretraining for safety; OpenAI proposes shared capability limits
**TechCrunch AI** · report · [source]({TC_DELAY})

- **What happened:** Anthropic delayed pretraining its next model by at least six weeks (November to January), according to Dario Amodei's essay (TechCrunch AI).
"""
# 12-11, top line 1 and Must read 1
DEC11 = f"""# AI Briefing · Friday, December 11, 2026

## Today in 30 seconds

- **Anthropic raises its own risk ratings.** Its December updates to the August 2026 Risk Report move automated AI R&D risk from 'low' to 'uncertain' and keep misalignment risk at 'low' but say it has increased since August. Next frontier pretraining is delayed until January. All self-assessed. [1]({RISK_URL})

## Must read

### 1. Anthropic raises its AI R&D and misalignment risk ratings
**Anthropic** · primary source · [source]({RISK_URL})

- **What happened:** Anthropic published two updates to its August 2026 Risk Report on Dec 10, 2026. AI R&D risk moved from 'low' to 'uncertain', with security, including weight theft, as 'a central reason'. Misalignment risk stays rated 'low'; in August the evidence suggested 'very low', but Anthropic rated it 'low' as a precaution. Next frontier pretraining is delayed to January (Anthropic).
"""
# 12-12 deep dive, Sources
DIVE12 = f"""# Deep dive: Can Post-Training Undo What Pretraining Taught?

## Sources

- [Updating the alignment and AI R&D risk assessments from our August Risk Report (Anthropic)]({RISK_URL}) · primary source: Misalignment risk moved from very low to low, partly subjective judgment, no specific incident, January pretraining delay
"""
DEC12 = "# AI Briefing · Saturday, December 12, 2026\n\n## Must read\n"

ZVI = "https://thezvi.substack.com/p/rtfb-california-bills-ab-1-and-sb"
CAL = (f"- **7. California bills AB 1 and SB 27 advance AI safety regulation.** California introduced AB 1 (ASSURE "
       f"Act), which adds embedded evaluators and enforcement to SB 53 with a 10^25 FLOP threshold. ([Don't Worry "
       f"About the Vase (Zvi Mowshowitz)]({ZVI}))")
CORE = ("- **Core Scientific secures $1.1B bridge loan for data center buildout.** Core Scientific secured a $1.1B bridge "
        "loan to finance its data center buildout, citing elevated yields on AI debt narrowing long-term financing "
        "options. ([Yahoo](https://finance.yahoo.com/technology/ai/articles/core-scientific-gets-1-1-171133978.html))")
BETAKIT = "https://betakit.com/quantum-unicorn-nord-quantique-closes-series-a-round-at-64-million-usd/"
NORD09 = f"- **Nord Quantique raises $64M Series A at $1.4B valuation.** ([Betakit]({BETAKIT}))"
NORD13 = (f"- **Nord Quantique raises $34M Series A extension for qubit error correction.** ([betakit.com via "
          f"Techmeme]({BETAKIT}))")
TC_RANGE = ("https://techcrunch.com/2026/11/10/anthropic-sets-ipo-price-range-of-70-to-78-per-share-to-reach-an-implied-"
            "valuation-of-1-404-trillion/")
LWIA = "https://lastweekin.ai/p/last-week-in-ai-348-ipo-correction"
RANGE = (f"- **4. Anthropic sets IPO price range of $70 to $78 per share to reach an implied valuation of $1.404 "
         f"trillion.** ([TechCrunch AI]({TC_RANGE}))")
PRICED = (f"- **5. Anthropic prices IPO at $83 a share, raising $81.3B.** Anthropic priced 980M shares at $83 (raising "
          f"$81.3B, up to $93.5B), closing at $97.17 for a $1.27T valuation (Last Week in AI). ([Last Week in AI]({LWIA}))")
NVDA15 = ("- **7. Nvidia halts China-compliant chip shipments; H3C halves Nvidia credit guarantee.** Nvidia halts "
          "shipments of L20, RTX Pro 5000, RTX Pro 5500, and RTX Pro 6000D chips to China (Reuters). *Developing story "
          "· day 5 · first in the briefing Dec 4.* ([reuters.com via Techmeme](https://www.reuters.com/world/china/"
          "nvidia-halts-china-shipments-ai-chips-that-comply-with-us-export-rules-sources-2026-12-15/))")


def edition(day_title: str, sections: dict) -> str:
    out = f"# AI Briefing · {day_title}\n"
    for name, lines in sections.items():
        out += f"\n## {name}\n\n" + "\n".join(lines) + "\n"
    return out


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "briefings" / "deepdives").mkdir(parents=True)
        (self.root / "data" / "stories").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, day: str, md: str, stories=None, dive: str = ""):
        (self.root / "briefings" / f"{day}.md").write_text(md, "utf-8")
        if stories is not None:
            (self.root / "data" / "stories" / f"{day}.jsonl").write_text(
                json.dumps({"day": day, "stories": stories}) + "\n", "utf-8")
        if dive:
            (self.root / "briefings" / "deepdives" / f"{day}.md").write_text(dive, "utf-8")

    def raw(self, day: str, rows: list):
        d = self.root / "data" / "raw" / day
        d.mkdir(parents=True, exist_ok=True)
        (d / "items.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")

    def run_day(self, day: str, cfg=None):
        return ledger.run(self.root, cfg or {}, day, log=lambda *_: None, stamp=lambda: __import__("datetime").datetime(2026, 12, 15))


class TestRestatement(LedgerCase):
    def test_old_fact_told_as_news_in_a_top_line_is_flagged(self):
        """12-11 told the January pretraining delay as news; 12-01 had led on it (critic of 12-12)."""
        self.put("2026-12-01", DEC01)
        self.put("2026-12-11", DEC11)
        r = self.run_day("2026-12-11")
        said = [x["sentence"] for x in r["restated"]]
        self.assertIn("Next frontier pretraining is delayed until January.", said)
        hit = next(x for x in r["restated"] if x["sentence"].startswith("Next frontier"))
        self.assertEqual(hit["first_day"], "2026-12-01")
        self.assertFalse(hit.get("label"))             # another source, inside a new story: flagged, not relabelled
        self.assertGreaterEqual(r["flags"], 1)
        self.assertEqual(ledger.flags(self.root, "2026-12-11"), r["flags"])     # the scorecard reads it

    def test_whole_story_restated_from_the_same_source_is_labelled_developing(self):
        st = [{"key": "cal", "section": "worth", "n": 7, "headline": "California bills AB 1 and SB 27 advance AI "
               "safety regulation", "thread": "cal", "thread_day": 1, "lead_url": ZVI}]
        self.put("2026-12-08", edition("Tuesday, December 8, 2026", {"Worth knowing": [CAL]}), st)
        self.put("2026-12-09", edition("Wednesday, December 9, 2026", {"Worth knowing": [CAL]}), st)
        r = self.run_day("2026-12-09")
        self.assertTrue(r["restated"])
        self.assertEqual(len(r["labelled"]), 1)
        md = (self.root / "briefings" / "2026-12-09.md").read_text("utf-8")
        self.assertIn("*Developing story · day 2 · first in the briefing Dec 8.* ([Don't Worry", md)
        self.assertIn("California introduced AB 1", md)            # never cut

    def test_money_item_repeated_next_day_is_flagged(self):
        self.put("2026-11-30", edition("Monday, November 30, 2026", {"Money": [CORE]}))
        self.put("2026-12-01", edition("Tuesday, December 1, 2026", {"Money": [CORE]}))
        r = self.run_day("2026-12-01")
        self.assertIn("Core Scientific secures $1.1B bridge loan for data center buildout.",
                      [x["sentence"] for x in r["restated"]])

    def test_unsent_edition_is_not_the_record(self):
        """12-08 was built and never sent: what 12-09 repeats from it is news to readers."""
        st = [{"key": "cal", "section": "worth", "n": 7, "headline": "x", "thread": "cal", "thread_day": 1}]
        self.put("2026-12-07", edition("Monday, December 7, 2026", {"Worth knowing": []}))
        self.put("2026-12-08", edition("Tuesday, December 8, 2026", {"Worth knowing": [CAL]}), st)
        self.put("2026-12-09", edition("Wednesday, December 9, 2026", {"Worth knowing": [CAL]}), st)
        (self.root / "data" / "email-log.jsonl").write_text(
            "".join(json.dumps({"day": d, "ok": True, "test": False}) + "\n" for d in ("2026-12-07", "2026-12-09")))
        self.assertEqual(ledger.published(self.root), ["2026-12-07", "2026-12-09"])
        self.assertEqual(self.run_day("2026-12-09")["restated"], [])


class TestContradiction(LedgerCase):
    def test_rating_restated_differently_from_the_same_source(self):
        """12-11 "Misalignment risk stays rated 'low'" vs the 12-12 deep dive "moved from very low to low", both
        from Anthropic's risk-report update."""
        self.put("2026-12-11", DEC11)
        self.put("2026-12-12", DEC12, dive=DIVE12)
        r = self.run_day("2026-12-12")
        c = [x for x in r["contradictions"] if x["pred"] == "rating:misalignment"]
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]["entity"], "anthropic")
        self.assertEqual(c[0]["earlier_day"], "2026-12-11")
        self.assertIn("very low -> low (up)", c[0]["today"])
        self.assertIn("(same)", c[0]["earlier"])
        self.assertIn("for Steven", "\n".join(ledger.report_lines(r)))

    def test_figure_restated_differently_from_the_same_source_is_not_rewritten(self):
        self.put("2026-12-09", edition("Wednesday, December 9, 2026", {"Money": [NORD09]}))
        md13 = edition("Sunday, December 13, 2026", {"Money": [NORD13]})
        self.put("2026-12-13", md13)
        r = self.run_day("2026-12-13")
        self.assertEqual([(x["entity"], x["today"], x["earlier"]) for x in r["contradictions"]],
                         [("nord", "$34M", "$64M")])
        self.assertEqual((self.root / "briefings" / "2026-12-13.md").read_text("utf-8"), md13)


class TestUpdate(LedgerCase):
    def test_newer_source_is_an_update_not_a_contradiction(self):
        self.raw("2026-11-10", [{"id": "a", "url": TC_RANGE, "published": "2026-11-10T14:01:39+00:00"}])
        self.raw("2026-11-21", [{"id": "b", "url": LWIA, "published": "2026-11-21T08:41:43+00:00"}])
        self.put("2026-11-11", edition("Wednesday, November 11, 2026", {"Worth knowing": [RANGE]}))
        self.put("2026-11-21", edition("Saturday, November 21, 2026", {"Worth knowing": [PRICED]}))
        r = self.run_day("2026-11-21")
        self.assertEqual(r["contradictions"], [])
        self.assertTrue(any(u["pred"] == "money:valuation" for u in r["updates"]))
        rows = ledger.load(self.root / ledger.DIR)
        new = [x for x in rows if x["day"] == "2026-11-21" and x["pred"] == "money:valuation"]
        old = [x for x in rows if x["day"] == "2026-11-11" and x["pred"] == "money:valuation"]
        self.assertEqual(new[0]["supersedes"], old[0]["id"])
        idx = json.loads((self.root / ledger.DIR / "index.json").read_text())
        self.assertIn(new[0]["id"], idx["anthropic"])

    def test_approximate_figures_are_not_held_to(self):
        c = ledger.extract("Anthropic IPO at over $1T valuation stirs wealth, governance debate.", None)
        self.assertTrue(c and c[0].get("approx"))


class TestCounters(LedgerCase):
    def _thread(self):
        for d in ("2026-12-04", "2026-12-05", "2026-12-10", "2026-12-12"):
            self.put(d, edition(d, {"Worth knowing": []}), [{"key": "k" + d, "thread": "nv", "section": "worth"}])
        st = [{"key": "k15", "section": "worth", "n": 7, "thread": "nv", "thread_day": 5}]
        self.put("2026-12-15", edition("Tuesday, December 15, 2026", {"Worth knowing": [NVDA15]}), st)
        return st

    def test_day_counter_counts_calendar_days_since_the_first_appearance(self):
        """12-15: "day 5 · first in the briefing Dec 4" (five editions) read as day 12 of the story."""
        self._thread()
        r = self.run_day("2026-12-15")
        self.assertEqual(r["counters_fixed"][0]["after"], "Developing story · day 12 · first in the briefing Dec 4")
        md = (self.root / "briefings" / "2026-12-15.md").read_text("utf-8")
        self.assertIn("*Developing story · day 12 · first in the briefing Dec 4.*", md)
        self.assertNotIn("day 5", md)

    def test_editions_mode_keeps_a_right_count_and_fixes_a_wrong_first_date(self):
        st = self._thread()
        md = (self.root / "briefings" / "2026-12-15.md").read_text("utf-8")
        th = ledger._thread_days(self.root, "2026-12-15")
        self.assertEqual(ledger.fix_counters(md, "2026-12-15", st, th, "editions")[1], [])
        wrong = md.replace("first in the briefing Dec 4", "first in the briefing Nov 30")
        out, fixes = ledger.fix_counters(wrong, "2026-12-15", st, th, "editions")
        self.assertEqual(len(fixes), 1)
        self.assertIn("day 5 · first in the briefing Dec 4", out)


if __name__ == "__main__":
    unittest.main()
