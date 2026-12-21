"""Weekly critic 12-19, suggestion 2: cross-day drift the ledger (pipeline/ledger.py) missed. Lines are verbatim from
the shipped editions (12-12, 12-13, 12-16, 12-17, 12-18, 12-19; bylines and source lists shortened). No model is
called; flag only, the text is never rewritten."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import ledger

TC_OPENAI = "https://techcrunch.com/2026/12/12/openai-reportedly-sees-major-revenue-slowdown/"
WSJ = ("https://www.wsj.com/tech/ai/openai-financials-show-just-how-much-it-has-riding-on-new-model-launches-"
       "e6b6ac98?st=fxR5WM&reflink=desktopwebshare_permalink")
NYT = "https://www.nytimes.com/2026/12/16/technology/ai-lawsuit-states-new-mexico.html"
IJR = "https://ijr.com/discover/databricks-reportedly-raises-4-billion-at-236-billion-valuation-6c8cc17a"
TC_ANTH = ("https://techcrunch.com/2026/12/18/anthropic-wants-to-pace-ai-development-wall-street-is-betting-on-"
           "acceleration/")

# 12-12, Worth knowing 5
W12 = (f"- **5. OpenAI missed Q4 revenue targets across most segments.** OpenAI trailed Q4 revenue targets in nearly "
       f"every segment in November, missing a business product revenue goal by 42% according to leaked WSJ "
       f"financials. ([wsj.com via Techmeme]({WSJ}))")
# 12-13, Must read 1
M13 = f"""### 1. OpenAI misses revenue targets, enterprise growth slows
**TechCrunch AI** · report · [source]({TC_OPENAI}) · 2026-12-12

*Developing story · day 2 · first in the briefing Dec 12*

- **What happened:** OpenAI missed most revenue targets in November; enterprise sales fell 42% short of target, corporate customer growth at 1% MoM, consumer business up 6%, with key customers like GitHub and Jane Street reducing spending.
- **The case against:** Enterprise sales fell 42% short, corporate customers grew 1% month on month, and sophisticated buyers such as Jane Street and GitHub reduced spending.
"""
# 12-18, Worth knowing 5
W18 = ("- **5. OpenAI Plans Spring IPO Amid Financial Challenges.** Per The Information, OpenAI executives discussed "
       "publishing IPO paperwork by late February for an early-Q2 listing. Q4 revenue is reportedly 42% behind target; "
       "the $20B round at $1.25T is unclosed, with some investors already viewing Anthropic's public stock as safer. "
       "*Developing story · day 3 · first in the briefing Dec 12.* ([The AI Daily Brief (newsletter)]"
       "(https://aidailybrief.ai/))")
# 12-16, top line 6
T16 = (f"- **State AGs reportedly sue eight AI developers.** A Techmeme headline says state attorneys general sued "
       f"OpenAI, Anthropic, Google and five others over 'ultrahazardous activity', though the filing is unverified. "
       f"[6]({NYT})")
# 12-19, Must read 1 (The case against)
M19 = f"""### 1. Anthropic passes $2T market cap; underwriters project $1T revenue by 2031
**TechCrunch AI · Techmeme** · 2 reports · [source]({TC_ANTH})

- **The case against:** Both banks underwrote the IPO. Wells Fargo's own model has $400B a year in compute. State AGs are suing over SB 27 compute caps.
"""
# 12-17, Money (first sentence and its source)
D17 = (f"- **Databricks raises $4B at $236B valuation, says run-rate passed $8B.** Databricks raised $4B, led by TPG, "
       f"at a $236B valuation (24% above August's $190B). ([Ijr]({IJR}))")
# 12-19, Worth knowing 4 (first source kept)
D19 = ("- **4. Databricks raises $4B at $236B, open-sources Unity Ontology.** Databricks open-sourced Unity Ontology "
       "(formerly Genie Ontology) on a Unity Catalog OSS branch (Latent Space). It announced $4B strategic funding at "
       "$236B valuation and an $8B+ revenue run-rate, up 70% YoY (AINews). ([Latent Space]"
       "(https://latent.space/p/databricks-unity-ontology/))")


def edition(day_title: str, sections: dict) -> str:
    out = f"# AI Briefing · {day_title}\n"
    for name, body in sections.items():
        out += f"\n## {name}\n\n" + ("\n".join(body) if isinstance(body, list) else body) + "\n"
    return out


class DriftCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "briefings" / "deepdives").mkdir(parents=True)
        (self.root / "data" / "stories").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, day: str, md: str):
        (self.root / "briefings" / f"{day}.md").write_text(md, "utf-8")

    def run_day(self, day: str):
        return ledger.run(self.root, {}, day, log=lambda *_: None,
                          stamp=lambda: __import__("datetime").datetime(2026, 12, 20))


class TestReframedFigure(DriftCase):
    def setUp(self):
        super().setUp()
        self.put("2026-12-12", edition("Saturday, December 12, 2026", {"Worth knowing": [W12]}))
        self.put("2026-12-13", edition("Sunday, December 13, 2026", {"Must read": M13}))

    def test_target_misses_carry_their_scope(self):
        preds = {c["pred"] for c in ledger.extract("OpenAI missed most revenue targets in November; enterprise sales "
                                                   "fell 42% short of target, corporate customer growth at 1% MoM.",
                                                   "openai") if c["value"] == 42}
        self.assertEqual(preds, {"pct:target-enterprise"})
        preds = {c["pred"] for c in ledger.extract("Q4 revenue is reportedly 42% behind target; the $20B round at "
                                                   "$1.25T is unclosed.", "openai") if c["value"] == 42}
        self.assertEqual(preds, {"pct:target-revenue@q4"})

    def test_the_same_miss_retold_consistently_is_not_drift(self):
        """12-13 retells 12-12's business-product miss as an enterprise miss: the same claim."""
        r = self.run_day("2026-12-13")
        self.assertEqual(r["drift"], [])
        self.assertEqual(r["contradictions"], [])

    def test_enterprise_miss_retold_as_a_revenue_miss_is_flagged(self):
        self.run_day("2026-12-13")
        self.put("2026-12-18", edition("Friday, December 18, 2026", {"Worth knowing": [W18]}))
        md0 = (self.root / "briefings" / "2026-12-18.md").read_text("utf-8")
        r = self.run_day("2026-12-18")
        d = [x for x in r["drift"] if x["kind"] == "reframed figure"]
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["entity"], "openai")
        self.assertEqual(d[0]["pred"], "pct:target-revenue@q4")
        self.assertEqual(d[0]["earlier_pred"], "pct:target-enterprise")
        self.assertTrue(d[0]["sentence"].startswith("Q4 revenue is reportedly 42% behind target"))
        self.assertGreaterEqual(r["flags"], 1)                   # a developing story is still held to its figures
        md = (self.root / "briefings" / "2026-12-18.md").read_text("utf-8")
        self.assertIn("Q4 revenue is reportedly 42% behind target;", md)       # never rewritten
        self.assertEqual(md.replace("day 7 ·", "day 3 ·"), md0)               # only the day counter (calendar)
        self.assertTrue(any("drift (reframed figure)" in ln for ln in ledger.report_lines(r)))


class TestLawsuitGrounds(DriftCase):
    def test_suit_retold_as_over_a_bill_is_flagged(self):
        self.put("2026-12-16", edition("Wednesday, December 16, 2026", {"Today in 30 seconds": [T16]}))
        self.run_day("2026-12-16")
        self.put("2026-12-19", edition("Saturday, December 19, 2026", {"Must read": M19}))
        r = self.run_day("2026-12-19")
        d = [x for x in r["drift"] if x["kind"] == "lawsuit grounds"]
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["entity"], "state attorneys general")
        self.assertEqual(d[0]["sentence"], "State AGs are suing over SB 27 compute caps.")
        self.assertEqual(d[0]["earlier_day"], "2026-12-16")

    def test_the_same_grounds_again_are_not_drift(self):
        self.put("2026-12-16", edition("Wednesday, December 16, 2026", {"Today in 30 seconds": [T16]}))
        self.run_day("2026-12-16")
        self.put("2026-12-17", edition("Thursday, December 17, 2026", {"Today in 30 seconds": [T16]}))
        self.assertEqual(self.run_day("2026-12-17")["drift"], [])


class TestFiguresRestated(DriftCase):
    def test_headline_repeating_an_earlier_storys_figures_is_flagged_not_labelled(self):
        self.put("2026-12-17", edition("Thursday, December 17, 2026", {"Money": [D17]}))
        self.run_day("2026-12-17")
        self.put("2026-12-19", edition("Saturday, December 19, 2026", {"Worth knowing": [D19]}))
        md0 = (self.root / "briefings" / "2026-12-19.md").read_text("utf-8")
        r = self.run_day("2026-12-19")
        hit = [x for x in r["restated"] if x.get("figures_only")]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0]["sentence"], "Databricks raises $4B at $236B, open-sources Unity Ontology.")
        self.assertEqual(hit[0]["first_day"], "2026-12-17")
        self.assertFalse(hit[0].get("label"))                    # it also carries news: flagged, never labelled
        self.assertEqual(r["labelled"], [])
        self.assertGreaterEqual(r["flags"], 1)
        self.assertEqual((self.root / "briefings" / "2026-12-19.md").read_text("utf-8"), md0)

    def test_a_single_background_figure_is_not_a_restatement(self):
        """One repeated figure with an unknown anchor isn't enough: the 45-day replay showed that is background."""
        self.put("2026-12-17", edition("Thursday, December 17, 2026", {"Money": [D17]}))
        self.run_day("2026-12-17")
        rows = ledger.claims_for(self.root, "2026-12-19", edition("Saturday, December 19, 2026",
                                                                  {"Worth knowing": [D19]}))
        prior = ledger.load(ledger.store_dir(self.root))
        one = [dict(c) for c in rows if c["head"] and c["pred"] != "money:raise"]   # keep only the $236B figure
        res = ledger.check(one, prior)
        self.assertFalse([x for x in res["restated"] if x["sentence"].startswith("Databricks raises")])


if __name__ == "__main__":
    unittest.main()
