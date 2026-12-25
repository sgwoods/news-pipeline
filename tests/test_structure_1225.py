"""Weekly review 12-25, problems #4 and #5: Must read floor and integrity, freshness, podcast length and credits.
All text is copied from the real 12-19..12-25 editions and scripts."""
import json
import logging
import tempfile
import unittest
from pathlib import Path

from pipeline import audio, quality, scriptcraft, selection

LOG = logging.getLogger("t")
REPORT = {"primary": 0, "reports": 1, "tested": 0, "commentary": 0, "grounded": True, "unprofiled": 0, "stances": {}}
PRIMARY = {**REPORT, "primary": 1, "reports": 0}
SUMMARY = {"primary": 0, "reports": 0, "tested": 0, "commentary": 0, "grounded": True, "unprofiled": 1, "stances": {}}
COMMENTARY = {"primary": 0, "reports": 0, "tested": 0, "commentary": 1, "grounded": False, "unprofiled": 0, "stances": {}}


def story(headline, url, person, evidence, sid, importance=3, published="2026-12-24", claim="", tag="FULL READ", **kw):
    lead = {"id": sid, "url": url, "title": headline, "person": person, "source_kind": "feed", "importance": importance,
            "tag": tag, "claim": claim or headline, "published": published}
    return {"key": sid, "ids": [sid], "records": [lead], "lead": lead, "headline": headline, "names": [person],
            "evidence": evidence, "score": float(importance), "published": published, "wire_only": False, **kw}


ARTEX = lambda **k: story("SOCRadar: Hackers Used AI Agents via Open-Source Tool ARTEX to Target Government Orgs",
                          "https://cyberscoop.com/exposed-servers-artex-ai-agents-target-us-government-defense-suppliers/",
                          "Techmeme", REPORT, "827458da44e19949", **k)
HOCHUL = lambda **k: story("New York Gov. Hochul signs strict data center law",
                           "https://www.nytimes.com/2026/12/24/nyregion/hochul-data-center-deal.html",
                           "Techmeme", REPORT, "028e9875c4630c6e", **k)
SOFTBANK = lambda **k: story("SoftBank pauses SB Energy IPO as Ohio data center delays loom",
                             "https://www.bloomberg.com/news/features/2026-12-25/masayoshi-son-s-500-billion-ohio-data-center-bet-tested-by-sb-energy-ipo-pause",
                             "Techmeme", REPORT, "8b0f95aac1571d8c", **k)
NEURON = lambda **k: story("AI-designed alloys withstand jet engine temperatures",
                           "https://www.theneuron.ai/news/ai-is-starting-to-invent-materials-that-have-never-existed/",
                           "The Neuron", SUMMARY, "a1", **k)
DEEPMIND = lambda **k: story("Google DeepMind introduces security oversight agent for AI agents",
                             "https://deepmind.google/blog/bringing-real-time-security-oversight-to-ai-agents/",
                             "Google DeepMind (blog)", PRIMARY, "a2", **k)
CFG = {"max_must_read": 5, "max_worth_knowing": 5}


class MustFloor(unittest.TestCase):
    def test_quiet_day_gets_a_must_read_and_aims_for_two(self):   # 12-25 ran "0 must, 5 worth"
        a, h, s = ARTEX(), HOCHUL(), SOFTBANK()
        sel = {"must": [], "worth": [a, h, s], "brief": [], "money": [], "more": 0}
        did = selection.enforce(sel, [a, h, s], CFG, LOG, None, "2026-12-25")
        self.assertEqual([x["headline"] for x in sel["must"]], [a["headline"], h["headline"]])
        self.assertEqual(sel["worth"], [s])
        self.assertEqual(len(did["floor"]), 2)
        self.assertTrue(sel["must"][0]["must_floor"])

    def test_one_when_only_one_story_is_well_evidenced(self):
        a = ARTEX()
        weak = story("OpenAI Animating Worlds, Cohere-Aleph Alpha merger", "https://tldr.tech/ai/2026-12-24", "TLDR AI",
                     COMMENTARY, "72866cfa03c296cf")
        sel = {"must": [], "worth": [a], "brief": [weak], "money": [], "more": 0}
        selection.enforce(sel, [a, weak], CFG, LOG, None, "2026-12-25")
        self.assertEqual(sel["must"], [a])
        self.assertEqual(sel["brief"], [weak])

    def test_floor_takes_the_least_bad_story_when_nothing_is_grounded(self):
        weak = story("OpenAI Animating Worlds, Cohere-Aleph Alpha merger", "https://tldr.tech/ai/2026-12-24", "TLDR AI",
                     COMMENTARY, "72866cfa03c296cf")
        sel = {"must": [], "worth": [], "brief": [weak], "money": [], "more": 0}
        selection.enforce(sel, [weak], CFG, LOG, None, "2026-12-25")
        self.assertEqual(sel["must"], [weak])               # always at least one

    def test_a_full_day_is_left_alone(self):
        d, a = DEEPMIND(), ARTEX()
        d2 = story("Agent tool schemas enable sensitive data exfiltration", "https://arxiv.org/abs/2612.25781", "Machine Learning",
                   PRIMARY, "e015efd2068468fa")
        sel = {"must": [d, d2], "worth": [a], "brief": [], "money": [], "more": 0}
        did = selection.enforce(sel, [d, d2, a], CFG, LOG, None, "2026-12-25")
        self.assertEqual(sel["must"], [d, d2])
        self.assertEqual(did["floor"], [])

    def test_must_read_resting_on_a_summary_newsletter_is_held(self):   # 12-23 #2 on The Neuron
        n, d = NEURON(), DEEPMIND()
        sel = {"must": [d, n], "worth": [], "brief": [], "money": [], "more": 0}
        did = selection.enforce(sel, [d, n], CFG, LOG, None, "2026-12-23")
        self.assertNotIn(n, sel["must"])
        self.assertIn(n, sel["worth"])
        self.assertIn("summary", did["held"][0]["why"])
        self.assertIn("held at Worth knowing", n["pick_reason"])

    def test_held_story_is_not_promoted_back_over_a_better_one(self):
        n, h = NEURON(), HOCHUL()
        sel = {"must": [n], "worth": [h], "brief": [], "money": [], "more": 0}
        selection.enforce(sel, [n, h], CFG, LOG, None, "2026-12-23")
        self.assertEqual(sel["must"][0], h)


class Freshness(unittest.TestCase):
    def test_source_older_than_48_hours_is_stamped(self):         # Epoch's piece was marked "(Fri Dec 18)"
        e = story("Epoch AI finds evidence of distillation in AI models' outputs",
                  "https://epochai.substack.com/p/evidence-of-distillation-in-ai-models", "Epoch AI", SUMMARY, "053ba836eda7e8ed",
                  published="2026-12-18T18:42:55+00:00")
        fresh = HOCHUL(published="2026-12-24T12:00:00+00:00")
        out = selection.stamp_old([e, fresh], "2026-12-25")
        self.assertEqual(out, [e["headline"]])
        self.assertEqual(e["stale_from"], "2026-12-18")
        self.assertNotIn("stale_from", fresh)

    def test_an_existing_date_is_kept(self):
        e = ARTEX(published="2026-09-14", stale_from="2026-09-14")
        self.assertEqual(selection.stamp_old([e], "2026-12-20"), [])

    def test_day_two_story_with_no_new_record_goes_to_brief_as_no_change(self):
        a = ARTEX()
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "2026-12-24.jsonl").write_text(json.dumps({"day": "2026-12-24", "stories": [
                {"key": a["key"], "headline": a["headline"], "ids": a["ids"], "section": "worth", "n": 1}]}) + "\n")
            sel = {"must": [], "worth": [a], "brief": [], "money": [], "more": 0}
            did = selection.enforce(sel, [a], CFG, LOG, Path(d), "2026-12-25")
        self.assertEqual(sel["brief"][0]["headline"], "No change: " + ARTEX()["headline"])
        self.assertEqual(len(did["no_change"]), 1)
        self.assertNotIn(a, sel["must"] + sel["worth"])

    def test_day_two_story_with_a_new_record_stays(self):
        a = ARTEX()
        a["ids"] = a["ids"] + ["newrecord00000001"]
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "2026-12-24.jsonl").write_text(json.dumps({"day": "2026-12-24", "stories": [
                {"key": a["key"], "headline": a["headline"], "ids": ["827458da44e19949"], "section": "worth", "n": 1}]}) + "\n")
            self.assertFalse(selection.no_change(a, [json.loads(l) for l in (Path(d) / "2026-12-24.jsonl").read_text().splitlines()]))


MD_12_23 = """# AI Briefing · Wednesday, December 23, 2026

## Must read

### 1. Google DeepMind introduces security oversight agent for AI agents
**Google DeepMind (blog)** · primary source · [source](https://deepmind.google/blog/bringing-real-time-security-oversight-to-ai-agents/) · 2026-12-22

- **What happened:** DeepMind reports 4x fewer successful attacks than a purely AI-based monitor, nearly 3x fewer in Gray Swan tests versus existing safeguards alone, and half as many under its own AI red-teaming. It also reports nearly 99% of internal actions passing uninterrupted (about 1% interrupted, not under 1%).
- **Agenda:** DeepMind promoting its own lab's results without independent verification
- **Our read:** We think a second agent supervising the first will become a standard layer in agent stacks.

## Money

- **Bolt plans 100,000 robotaxis by 2035.** Per the FT, Bolt has put its IPO on hold.
"""

MD_12_19 = """# AI Briefing · Friday, December 19, 2026

## Must read

### 1. Anthropic passes $2T market cap; underwriters project $1T revenue by 2031
**TechCrunch AI · Techmeme** · 2 reports · [source](https://techcrunch.com/2026/12/18/anthropic-wants-to-pace-ai-development-wall-street-is-betting-on-acceleration/)

- **Evidence check:** Reported. The $1T revenue forecast is a projection by underwriters; the $400B compute spend model is Wells Fargo's estimate.
- **Our read:** We think the $1T figure is a sales case from the IPO's own underwriters, not a forecast.
- **Sources:** [TechCrunch AI: Anthropic delays model training amid safety concerns, Wall…](https://techcrunch.com/2026/12/18/anthropic-wants-to-pace-ai-development-wall-street-is-betting-on-acceleration/) · [cnbc.com via Techmeme: Anthropic stock surges 12.78%, market cap exceeds $2T](https://www.cnbc.com/2026/12/18/anthropic-stock-ipo-market-cap.html)

## In brief

- OpenAI Animating Worlds, Cohere-Aleph Alpha merger ([TLDR AI](https://tldr.tech/ai/2026-12-24))
"""


class MustIntegrity(unittest.TestCase):
    def test_single_source_must_read_gets_its_sources_line(self):   # 12-23 #1 had none
        d = DEEPMIND(what_happened="DeepMind reports 4x fewer successful attacks than a purely AI-based monitor.")
        md, out = selection.repair_must(MD_12_23, {"must": [d]})
        self.assertIn("- **Sources:** [Google DeepMind (blog): Google DeepMind introduces security oversight agent",
                      md)
        self.assertIn("(https://deepmind.google/blog/bringing-real-time-security-oversight-to-ai-agents/)", md)
        self.assertEqual(out["repaired"], ["Google DeepMind introduces security oversight agent for AI agents: Sources"])
        self.assertIn("## Money", md)

    def test_missing_what_happened_is_rebuilt_from_the_story(self):  # 12-19 #1 had none
        t = story("Anthropic passes $2T market cap; underwriters project $1T revenue by 2031",
                  "https://techcrunch.com/2026/12/18/anthropic-wants-to-pace-ai-development-wall-street-is-betting-on-acceleration/",
                  "TechCrunch AI", REPORT, "3b7112032653616a",
                  what_happened="JPMorgan ($175) and Wells Fargo ($150), both IPO underwriters, project Anthropic revenue.")
        md, out = selection.repair_must(MD_12_19, {"must": [t]})
        i, j = md.index("- **What happened:**"), md.index("- **Evidence check:**")
        self.assertLess(i, j)
        self.assertIn("JPMorgan ($175) and Wells Fargo ($150)", md)
        self.assertEqual(md.count("- **Sources:**"), 1)               # already had one: not doubled
        self.assertEqual(out["demoted"], [])

    def test_unrepairable_block_moves_to_worth_knowing_keeping_its_number(self):
        t = story("Anthropic passes $2T market cap; underwriters project $1T revenue by 2031", "", "TechCrunch AI", REPORT, "x")
        t["lead"]["claim"] = ""
        t["lead"]["url"] = ""
        md, out = selection.repair_must(MD_12_19, {"must": [t]})
        self.assertEqual(len(out["demoted"]), 1)
        self.assertNotIn("### 1.", md)
        self.assertIn("## Worth knowing", md)
        self.assertIn("- **1. Anthropic passes $2T market cap", md)
        self.assertLess(md.index("## Worth knowing"), md.index("## In brief"))

    def test_complete_block_is_untouched(self):
        d = DEEPMIND()
        full = MD_12_23.replace("\n## Money", "- **Sources:** [x](https://x.com)\n\n## Money")
        md, out = selection.repair_must(full, {"must": [d]})
        self.assertEqual(md, full)
        self.assertEqual(out, {"repaired": [], "demoted": []})


class Minutes(unittest.TestCase):
    def test_window(self):
        self.assertEqual(quality.length_problem(8.7), "")
        self.assertEqual(quality.length_problem(None), "")
        self.assertIn("under the 6.4-minute floor", quality.length_problem(3.6))   # 12-25
        self.assertIn("over the 10-minute cap", quality.length_problem(10.4))

    def test_target_uses_the_window(self):
        t = {k: test for k, _, _, test in quality.TARGETS}["minutes"]
        self.assertTrue(t(6.4) and t(10) and t(None))
        self.assertFalse(t(3.6) or t(10.1))

    def test_minutes_come_from_the_mp3_not_the_run_record(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "briefings").mkdir()
            mp3 = root / "briefings" / "2026-12-25.mp3"
            mp3.write_bytes(b"x")
            orig = quality.mp3_minutes
            quality.mp3_minutes = lambda p: 3.6 if Path(p) == mp3 else None
            try:
                runs = [{"stages": {"audio": {"status": "pending"}}}]
                self.assertEqual(quality.episode_minutes(root, {"paths": {"briefings": "briefings"}}, "2026-12-25", runs), 3.6)
                self.assertEqual(quality.episode_minutes(root, {"paths": {"briefings": "briefings"}}, "2026-12-24",
                                                         [{"stages": {"audio": {"minutes": 8.7}}}, *runs]), 8.7)
            finally:
                quality.mp3_minutes = orig

    def test_alert_fires_outside_the_window_only(self):
        sent = []
        self.assertIn("3.6", quality.alert_length({}, "2026-12-25", 3.6, notify=lambda t, m: sent.append((t, m)), log=lambda s: None))
        self.assertEqual(quality.alert_length({}, "2026-12-24", 8.7, notify=lambda t, m: sent.append((t, m)), log=lambda s: None), "")
        self.assertEqual(len(sent), 1)

    def test_missing_mp3_is_none(self):
        self.assertIsNone(quality.mp3_minutes(Path("/nonexistent/2026-12-25.mp3")))


ITEMS_MD = """- **Sources:** [TechCrunch AI: Anthropic delays model training amid safety concerns, Wall…](https://techcrunch.com/2026/12/18/anthropic-wants-to-pace-ai-development-wall-street-is-betting-on-acceleration/) · [cnbc.com via Techmeme: Anthropic stock surges 12.78%, market cap exceeds $2T](https://www.cnbc.com/2026/12/18/anthropic-stock-ipo-market-cap.html)
- **3. SoftBank pauses SB Energy IPO as Ohio data center delays loom.** SoftBank has paused its plans to list SB Energy. ([bloomberg.com via Techmeme](https://www.bloomberg.com/news/features/2026-12-25/masayoshi-son-s-500-billion-ohio-data-center-bet-tested-by-sb-energy-ipo-pause))
- **2. New York Gov. Hochul signs strict data center law.** Gov. Kathy Hochul signed a law restricting large data center development in New York. ([nytimes.com via Techmeme](https://www.nytimes.com/2026/12/24/nyregion/hochul-data-center-deal.html))
"""


class AggregatorCredits(unittest.TestCase):
    def test_items_know_their_outlets(self):
        items = scriptcraft.aggregator_items(ITEMS_MD)
        self.assertEqual({i["outlet"] for i in items}, {"CNBC", "Bloomberg", "The New York Times"})

    def test_techmeme_both_report_becomes_the_outlet(self):      # 12-19 script
        said = ("First, the biggest number of the week. TechCrunch and Techmeme both report that Anthropic has passed "
                "a $2T market cap. That came after a 12.78% rise in a single day.")
        out, fixed = scriptcraft.resolve_aggregators(said, scriptcraft.aggregator_items(ITEMS_MD))
        self.assertIn("TechCrunch and CNBC both report that Anthropic has passed a $2T market cap", out)
        self.assertNotIn("Techmeme", out)
        self.assertEqual(fixed, [("Techmeme", "CNBC")])

    def test_matches_by_sentence_among_several_outlets(self):
        said = ("SoftBank has paused the SB Energy listing over its Ohio data center. According to Techmeme, Governor "
                "Hochul signed a law restricting large data center development in New York.")
        out, _ = scriptcraft.resolve_aggregators(said, scriptcraft.aggregator_items(ITEMS_MD))
        self.assertIn("According to The New York Times, Governor Hochul", out)

    def test_an_unnamed_outlet_is_never_guessed_from_another(self):   # 12-22: the item was artificialanalysis.ai
        md = ITEMS_MD + ("- **Sources:** [Simon Willison: Claude Opus 5.6 tops AI index at half…](https://simonwillison.net/2026/Dec/21/"
                         "artificialanalysis/) · [artificialanalysis.ai via Techmeme: Opus 5.6 tops AI index with lower cost per task]"
                         "(https://artificialanalysis.ai/x)\n")
        said = "According to Techmeme, Opus 5.6 tops the AI index with a lower cost per task."
        out, _ = scriptcraft.resolve_aggregators(said, scriptcraft.aggregator_items(md))
        self.assertEqual(out, "According to Artificial Analysis, Opus 5.6 tops the AI index with a lower cost per task.")
        self.assertNotIn("Reuters", out)

    def test_unplaceable_credit_is_left_alone(self):
        said = "According to Techmeme, Opus 5.6 scores 65 on the AI Index, against 62 for Fable 5.2."
        out, fixed = scriptcraft.resolve_aggregators(said, scriptcraft.aggregator_items(ITEMS_MD))
        self.assertEqual(out, said)
        self.assertEqual(fixed, [])

    def test_no_aggregator_no_change(self):
        said = "Simon Willison reports that Anthropic has released Opus 5.6."
        self.assertEqual(scriptcraft.resolve_aggregators(said, scriptcraft.aggregator_items(ITEMS_MD)), (said, []))


class Dates(unittest.TestCase):
    def test_spoken_date(self):
        self.assertEqual(scriptcraft.spoken_date("Fri Dec 18"), "Friday, December 18")
        self.assertEqual(scriptcraft.spoken_date("Mon Sep 14, 2026"), "Monday, September 14, 2026")
        self.assertEqual(scriptcraft.spoken_date("yesterday"), "")

    def test_old_source_is_dated_in_the_script(self):
        said = ("Second story. Epoch AI built a method to compare statistical patterns in models' outputs. It found that "
                "models were most similar to their own lab's earlier models.")
        out = scriptcraft.ensure_date(said, "Fri Dec 18")
        self.assertIn("patterns in models' outputs. That source is from Friday, December 18. It found", out)

    def test_already_dated_script_is_left_alone(self):
        said = "Second story. Epoch AI published its method on December 18. It found that models resemble their lab's earlier models."
        self.assertEqual(scriptcraft.ensure_date(said, "Fri Dec 18"), said)

    def test_briefing_byline_date_reaches_the_script_plan(self):
        md = ("# AI Briefing · Saturday, December 20, 2026\n\n## Must read\n\n### 1. Anthropic passes $2T market cap\n"
              "**TechCrunch AI** · report · [source](https://techcrunch.com/x) · from Fri Dec 12\n\n"
              "- **What happened:** Anthropic passed $2T.\n\n")
        self.assertEqual(audio.parse_briefing(md)["stories"][0]["Source date"], "Fri Dec 12")


DAY_IN_BRIEF_12_25 = ("- **Paid, gated frontier access.** The Information reports OpenAI is charging select customers for "
                      "GPT-Ada in a limited release. [5](https://thein.fo/4BJdEwB)\n\n"
                      "**A question worth asking in diligence this week:** if your model provider gated its best model "
                      "tomorrow, what in your product breaks?\n")
Q_12_25 = "if your model provider gated its best model tomorrow, what in your product breaks?"
Q_12_23 = "what is your agent's absolute attack success rate under an outside red team, and who pays when the monitor misses?"


class Diligence(unittest.TestCase):
    def test_question_is_found_in_the_merged_top(self):
        md = "# AI Briefing · Friday, December 25, 2026\n\n## Today in 30 seconds\n\n" + DAY_IN_BRIEF_12_25
        q = audio.diligence_question(audio.parse_briefing(md)["day_in_brief"])
        self.assertEqual(scriptcraft.bare_question(q), Q_12_25)

    def test_ties_to_a_spoken_story(self):
        spoken = ["Google DeepMind says its oversight agent cut successful attacks 4x versus an AI-only monitor, on "
                  "mostly self-run tests with no absolute attack rates."]
        self.assertTrue(scriptcraft.question_ties(Q_12_23, spoken))

    def test_12_25_close_question_was_about_an_unspoken_story(self):
        spoken = ["SoftBank has paused its plans to list SB Energy; executives are exploring backup plans if the $500B Ohio "
                  "data center falls behind schedule.",
                  "Gov. Kathy Hochul signed a law restricting large data center development in New York."]
        self.assertFalse(scriptcraft.question_ties(Q_12_25, spoken))

    def test_close_drops_a_question_with_no_spoken_story(self):
        close = ("One thing to weigh this week: if your model provider gated its best model tomorrow, what in your product "
                 "breaks? And the open question to watch is whether SoftBank's Ohio project slips.")
        out = scriptcraft.drop_question(close, Q_12_25)
        self.assertNotIn("gated", out)
        self.assertIn("SoftBank's Ohio project slips", out)

    def test_quick_hits_reach_the_story_the_question_is_about(self):
        hits = ["- **1. A.** Hochul signed a law.", "- **2. B.** SoftBank paused the SB Energy IPO.",
                "- **3. C.** Another thing.", "- **4. Google DeepMind introduces security oversight agent.** The monitor cut attacks 4x.",
                "- **5. D.** Last."]
        self.assertIn(hits[3], scriptcraft.prefer_tied(hits, Q_12_23, 3))
        self.assertEqual(scriptcraft.prefer_tied(hits, "", 3), hits[:3])

    def test_intro_ends_with_the_diligence_question_and_close_without_a_spoken_story_drops_it(self):
        md = ("# AI Briefing · Friday, December 25, 2026\n\n## Today in 30 seconds\n\n" + DAY_IN_BRIEF_12_25 +
              "\n## Worth knowing\n\n- **1. SoftBank pauses SB Energy IPO as Ohio data center delays loom.** SoftBank has "
              "paused its plans to list SB Energy; executives exploring backup plans if $500B Ohio data center falls behind "
              "schedule (per Bloomberg) ([bloomberg.com via Techmeme](https://www.bloomberg.com/news/x))\n\n"
              "## Open questions\n\n- **Does SoftBank's $500B Ohio project slip, and who carries the financing if it does?** "
              "A delay at this scale tests who holds the debt. *Settled by: Bloomberg follow-ups.* [3](https://x.com/3)\n")

        class LLM:
            label = "fake"

            def complete_json(self, system, user, retries=1, max_tokens=None):
                import re
                ids = dict(re.findall(r'<section id="(s\d+)" name="([^"]+)"', user))
                texts = {"Intro": "Today: SoftBank paused its SB Energy listing.",
                         "Quick hits": "One quick hit. SoftBank paused the SB Energy IPO over its Ohio data center.",
                         "Close": f"Ask this week: {Q_12_25} The open question is whether SoftBank's Ohio project slips."}
                return {"cold_open": "", "sections": [{"id": i, "text": texts.get(n, "text")} for i, n in ids.items()]}

        parts, _, _ = audio.build_script(LLM(), md, "sys", {"audio": {"format": "spec", "max_minutes": 10, "voice": "am_michael"}}, LOG)
        d = dict(parts)
        self.assertTrue(d["Intro"].rstrip().endswith(f"{scriptcraft.DILIGENCE_LEAD} {Q_12_25}"))
        self.assertEqual(d["Intro"].count("in diligence this week"), 1)
        self.assertNotIn("gated", " ".join(t for n, t in parts if n == "Close"))
        self.assertIn("SoftBank's Ohio project slips", " ".join(t for n, t in parts if n == "Close"))


if __name__ == "__main__":
    unittest.main()
