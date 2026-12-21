"""The Must read diet (weekly critic 12-19, suggestion 8, craft: focus): a boilerplate Agenda line goes, and an item's
analysis past analysis.must_words (130) loses its optional fields first, never What happened, the Evidence check, Our
read, For early-stage, the lead's case for and against, Steven's take or the Sources line.

Fixtures are verbatim from the published editions of 2026-12-15 (Must read 1 and 5) and 2026-12-13 (Must read 2)."""
import unittest

from pipeline import editorial, written

ORACLE_1215 = (
    '### 1. Oracle confirms AI build-out fully funded through 2030' "\n"
    '**TechCrunch AI** · report · [source](https://techcrunch.com/2026/12/14/oracle-thumbs-its-nose-at-ai-bears-says-its-fully-funded-through-2030-for-its-ai-build-out/) · 2026-12-15' "\n"
    '' "\n"
    '- **What happened:** Oracle says it is fully funded for fiscal 2027–2030, excluding debt refinancing. RPO is $638B, up $115B year over year, below the $689B analysts expected. Oracle expects to defer about $110B in upfront cash: $40B customer prepayments, $45B customer-provided hardware, $25B vendor financing.' "\n"
    "- **Agenda:** TechCrunch reporting neutral but may amplify Oracle's narrative without deeper scrutiny" "\n"
    "- **Evidence check:** Overstated. 'Fully funded' is Oracle's own claim, resting on $110B of expected customer and vendor deferrals. Free cash flow: -$24.4B." "\n"
    "- **Our read:** We think 'fully funded' means Oracle has moved leverage onto counterparties, not removed it: $45B of customer hardware and $25B of vendor financing are debt by another name. With free cash flow at -$24.4B, the open question is who holds it. *(House view: The AI debt comes due)*" "\n"
    "- **The case for:** RPO of $638B is up $115B, and $110B of expected prepayments, customer hardware and vendor financing mean customers and suppliers are co-funding Oracle's build-out." "\n"
    "- **The case against:** Free cash flow is -$24.4B, RPO missed the $689B analysts expected, and 'fully funded' excludes refinancing and depends on deferrals Oracle expects rather than has." "\n"
    '- **The deciding question:** Do the $40B in prepayments and $45B in customer hardware arrive on schedule, and from whom?' "\n"
    '- **Our lean:** Bearish, under our AI-debt view: pushing $110B onto customers and vendors spreads the leverage across the system rather than retiring it.' "\n"
    '- **For early-stage:** Startups with large compute commitments may face prepayment or bring-your-own-hardware terms; a useful diligence point is who funds their capacity and how much runway that consumes.' "\n"
)

SKYDIVE_1215 = (
    '### 5. OpenAI launches Skydive, says Mac computer use runs 17x–26x faster' "\n"
    '**Latent Space · TechCrunch AI** · 1 report + 1 commentary · [source](https://latent.space/p/ainews-template-substack-style-6ccd999f58f86e89/)' "\n"
    '' "\n"
    '- **What happened:** OpenAI launched Skydive, a realtime computer-use feature for ChatGPT Pro users outside the EEA/UK/Switzerland and Business Premium users (Latent Space). OpenAI claims 17x faster response on Default and 26x on Fastest versus the same model on existing ChatGPT computer use, with OSWorld 2.1 tasks dropping from ~11 to ~2 minutes at similar accuracy (Latent Space); in "fastest" mode it can click 300 times per minute, about 26x faster than OpenAI\'s Terra model (TechCrunch AI).' "\n"
    "- **Evidence check:** Overstated. Speed claims are OpenAI's own vendor-timed metrics; independent verification is lacking, and 'similar accuracy' unquantified. Pricing details confirmed." "\n"
    "- **Our read:** We think latency is the right axis for computer use, but these are OpenAI's own timings and accuracy is unquantified. We would want error rates per task before treating the 11-to-2-minute drop as production-ready. *(House view: Weigh the claim by the claimant)*" "\n"
    '- **For early-stage:** Startups selling RPA-style computer-use agents on frontier models now compete with a first-party feature on a $500 plan; their wedge has to be vertical workflow, reliability or price.' "\n"
    '- **The AGI-forward view:** A 17x–26x latency cut is what moves computer use from demo to daily tool: if OSWorld tasks fall from 11 to about 2 minutes, agents start working at human desk pace.' "\n"
    "- **Sources:** [Latent Space: OpenAI Skydive speeds up Mac computer use 17x-26x](https://latent.space/p/ainews-template-substack-style-6ccd999f58f86e89/) · [TechCrunch AI: OpenAI's Skydive offers high-speed voice-controlled computer use](https://techcrunch.com/2026/12/14/openais-skydive-offers-high-speed-voice-controlled-computer-use/)" "\n"
)

SB27_1213 = (
    '### 2. Ex-OpenAI and Anthropic safety staff push for AI regulation' "\n"
    '**TechCrunch AI** · report · [source](https://techcrunch.com/2026/12/12/ex-openai-and-anthropic-safety-insiders-turn-to-lawmakers-to-rein-in-former-employers/) · 2026-12-12' "\n"
    '' "\n"
    '*Developing story · day 4 · first covered here Dec 8*' "\n"
    '' "\n"
    '- **What happened:** Ex-safety staff Gavin Weinberg (Anthropic) and Jasmine Wang (OpenAI) joined Encode, which co-sponsors SB 27. The bill would let the state limit compute for frontier R&D, including RSI, and impose a still-undefined waiting period after weight changes before using a model to advance frontier development.' "\n"
    '- **Agenda:** TechCrunch reporting on AI policy with cited sources, neutral stance' "\n"
    "- **Evidence check:** Reported. Solid reporting on who joined Encode and what SB 27 proposes; insider R&D figures are advocates' unverified claims." "\n"
    '- **Our read:** We think this is regulation being drafted ahead of an incident, which cuts against our view that rules arrive only after damage. If SB 27 passes with a defined waiting period, eval and compute-audit vendors gain a statutory buyer. *(House view: A security reckoning, then regulation)*' "\n"
    '- **For early-stage:** A statutory waiting period after weight changes would open a compliance-tooling category (compute accounting, pre-deployment evals) at seed, with California frontier labs as forced buyers.' "\n"
    '- **The AGI-forward view:** Safety staff who left both leading labs are backing compute limits on self-improving R&D now, which suggests they believe that loop is closer than outsiders assume.' "\n"
)


def edition(*items):
    return "\n".join(["# AI Briefing · Tuesday, December 15, 2026", "", "## Must read", ""]
                     + [x.rstrip("\n") + "\n" for x in items] + ["## Worth knowing", "", "- **6. Item.** Text.", ""])


def fields(md, n):
    """{label: body} of Must read item N in MD."""
    block = md.split("\n### ")[n].split("\n## ")[0]
    out = {}
    for ln in block.splitlines():
        m = written._FIELD.match(ln)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def analysis(f, lead=False):
    skip = ("What happened", "Sources") + (written.LEAD_UNCOUNTED if lead else ())
    return sum(written.words(v) for k, v in f.items() if k not in skip)


class BoilerplateAgenda(unittest.TestCase):
    DROP = [   # Agenda lines from the published editions of 2026-10 to 2026-12
        "TechCrunch reporting neutral but may amplify Oracle's narrative without deeper scrutiny",
        "WSJ report cited by TechCrunch, neutral stance",
        "TechCrunch reporting on AI policy with cited sources, neutral stance",
        "Transformer is a reporting site citing sources; no clear conflict noted",
        "FT is reporting on a potential deal; no clear conflict or slant noted",
        "The author's role and any stake aren't stated in the source.",
        "State-level reporting on California's new AI bills",
        "No clear conflict",
    ]
    KEEP = [
        "OpenAI promoting its own governance framework",
        "Legora is delighted and likely promoting its own narrative; Ackman has $20M stake in Legora pre-IPO",
        "F-Prime's sponsored report on robotics investing; neutral stance but may overemphasize market growth without exit context",
        "Crunchbase is a data company with vested interest in reporting funding trends",
        "Gartner is a market research firm with incentive to highlight consolidation trends for client reports.",
        "Transformer (Shakeel Hashim) reporting on Anthropic's self-improvement claims; likely safety-focused perspective",
        "Ed Zitron (economics/financing bear) reporting on Reuters' findings",
    ]

    def test_neutral_stance_notes_are_boilerplate(self):
        for a in self.DROP:
            self.assertTrue(editorial.boilerplate_agenda(a), a)

    def test_a_named_incentive_stays(self):
        for a in self.KEEP:
            self.assertFalse(editorial.boilerplate_agenda(a), a)

    def test_render_leaves_it_out(self):
        self.assertEqual(editorial._agenda({"agenda_flag": self.DROP[0]}), "")
        self.assertEqual(editorial._agenda({"agenda_flag": self.KEEP[0]}), self.KEEP[0])

    def test_prompt_asks_for_the_incentive_not_a_stance(self):
        from pipeline.stages import prompt
        text, _ = prompt("summarize")
        self.assertIn("never a neutral-stance note", text)


class Diet(unittest.TestCase):
    def test_lead_loses_boilerplate_agenda_and_a_repeated_lean(self):
        md = edition(ORACLE_1215, SKYDIVE_1215)
        before = fields(md, 1)
        self.assertGreater(analysis(before, lead=True), 130)
        out, cut = written.must_diet(md)
        f = fields(out, 1)
        self.assertNotIn("Agenda", f)
        self.assertNotIn("Our lean", f)                      # its words are already in Our read
        for core in ("What happened", "Evidence check", "Our read", "The case for", "The case against",
                     "For early-stage"):
            self.assertEqual(f[core], before[core])
        self.assertIn("The deciding question", f)            # within the budget once the lean is gone
        self.assertLessEqual(analysis(f, lead=True), 130)
        self.assertEqual([(c["n"], c["label"]) for c in cut], [(1, "Agenda"), (1, "Our lean")])

    def test_item_within_budget_is_untouched(self):
        md = edition(ORACLE_1215, SKYDIVE_1215)
        out, _ = written.must_diet(md)
        self.assertEqual(fields(out, 2), fields(md, 2))      # Skydive: 121 words with its AGI-forward view

    def test_another_lens_goes_first(self):
        md = edition(ORACLE_1215, SKYDIVE_1215)
        out, cut = written.must_diet(md, 100)
        f = fields(out, 2)
        self.assertNotIn("The AGI-forward view", f)
        for core in ("What happened", "Evidence check", "Our read", "For early-stage", "Sources"):
            self.assertIn(core, f)
        self.assertIn((2, "The AGI-forward view"), [(c["n"], c["label"]) for c in cut])

    def test_core_fields_and_steven_take_never_cut(self):
        take = "- **Steven's take:** " + " ".join(["word"] * 80) + "\n"
        md = edition(ORACLE_1215, SB27_1213 + take)
        out, _ = written.must_diet(md, 10)
        f = fields(out, 2)
        self.assertEqual(set(f), {"What happened", "Evidence check", "Our read", "For early-stage", "Steven's take"})
        self.assertEqual(f["Steven's take"], fields(md, 2)["Steven's take"])
        self.assertIn("*Developing story · day 4", out)       # the byline and developing line stay
        self.assertIn("## Worth knowing\n\n- **6. Item.** Text.", out)

    def test_budget_zero_only_filters_the_agenda(self):
        md = edition(ORACLE_1215, SB27_1213)
        out, cut = written.must_diet(md, 0)
        self.assertEqual({c["label"] for c in cut}, {"Agenda"})
        self.assertIn("Our lean", fields(out, 1))
        self.assertIn("The AGI-forward view", fields(out, 2))

    def test_no_must_read_items_no_change(self):
        md = "# AI Briefing\n\n## Worth knowing\n\n- **Agenda:** WSJ report cited by TechCrunch, neutral stance\n"
        self.assertEqual(written.must_diet(md), (md, []))

    def test_finish_applies_and_logs_it(self):
        md = edition(ORACLE_1215, SKYDIVE_1215)
        logs = []
        out, st = written.finish(md, 5000, logs.append)
        self.assertNotIn("**Agenda:**", out)
        self.assertEqual(len(st["diet"]), 2)
        self.assertTrue(any(x.startswith("must read diet: #1 left out Our lean") for x in logs))
        out2, st2 = written.finish(md, 5000, logs.append, must_words=0)
        self.assertIn("**Our lean:**", out2)

    @unittest.skipUnless((__import__("pathlib").Path(__file__).resolve().parent.parent / "config.yaml").exists(),
                         "needs a checkout with config.yaml (the public export has none)")
    def test_config_sets_the_budget(self):
        import yaml
        from pathlib import Path
        cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yaml").read_text("utf-8"))
        self.assertEqual(cfg["analysis"]["must_words"], written.MUST_WORDS)


if __name__ == "__main__":
    unittest.main()
