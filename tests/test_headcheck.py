"""Quality push 12-15, item 5: a Must read's headline and summary line may not assert what its own Evidence check
calls overstated, or what its body contradicts (pipeline/headcheck.py). The local model is replaced by a script of
answers; the stories are the shipped 12-11 and 12-12 ones (critic 12-12)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import headcheck, quality

POLARIS_HEAD = "Horizon Surgical Systems' Polaris robot achieves 5-micron precision in cataract surgery"
D12 = f"""# AI Briefing · Saturday, December 12, 2026

## Today in 30 seconds

- **Surgical robot: feasibility, not precision.** Surgeons used Horizon's Polaris in 10 first-in-human cataract cases: five under direct surgeon control, five under supervised autonomy. The 5-micron precision figure is CEO Jean-Pierre Hubschman's own claim. [4](https://www.therobotreport.com/why-cataract-surgery-is-an-eye-opening-challenge-for-robots/)

## Must read

### 4. {POLARIS_HEAD}
**The Robot Report** · report · [source](https://www.therobotreport.com/why-cataract-surgery-is-an-eye-opening-challenge-for-robots/) · 2026-12-11

- **What happened:** Horizon Surgical Systems CEO Jean-Pierre Hubschman says the precision needed to operate inside the eye makes it especially hard to build a robot that improves on what surgeons already do. Separately, he says surgeons finished all 10 first-in-human cataract cases without switching to manual. Five cases used supervised autonomy.
- **Evidence check:** Overstated. The precision and outcome claims are the CEO's own and were not measured in the study. Ten uncontrolled cases show feasibility only.
- **Our read:** We think ten cases without conversion to manual is a real feasibility milestone, and the 5-micron figure is marketing until it is measured. The opening is supervised autonomy in narrow, repetitive procedures. *(House view: Practical and repeatable beats magical)*

## Worth knowing
"""
ANTHROPIC_HEAD = "Anthropic raises its AI R&D and misalignment risk ratings"
D11 = f"""# AI Briefing · Friday, December 11, 2026

## Today in 30 seconds

- **Anthropic raises its own risk ratings.** Its December updates to the August 2026 Risk Report move automated AI R&D risk from 'low' to 'uncertain' and keep misalignment risk at 'low' but say it has increased since August. Next frontier pretraining is delayed until January. All self-assessed. [1](https://www.anthropic.com/news/risk-report-updates)

## Must read

### 1. {ANTHROPIC_HEAD}
**Anthropic · Shared internally today** · primary source + 1 commentary · [source](https://www.anthropic.com/news/risk-report-updates)

- **What happened:** Anthropic published two updates to its August 2026 Risk Report on Dec 10, 2026. AI R&D risk moved from 'low' to 'uncertain', with security, including weight theft, as 'a central reason'. Misalignment risk stays rated 'low'; in August the evidence suggested 'very low', but Anthropic rated it 'low' as a precaution. Next frontier pretraining is delayed to January (Anthropic). The full Alignment and AI R&D Risk Update documents are linked from the public post.
- **Evidence check:** Mixed. Anthropic's self-assessed risk shifts lack external verification; no evidence provided for model self-improvement claims or weight security concerns.
- **Our read:** We think a lab raising its own risk ratings is still a self-report: it reads as candour and as a capability signal, with no evidence shown for either. The January pretraining delay is the one hard fact. *(House view: Weigh the claim by the claimant)*
"""
OK = {"disputed": "", "headline_asserts": "no", "headline_parts": [], "summary_asserts": "no", "summary_parts": []}


class Script:
    """A stand-in for the local model: answers in order, records what it was asked."""
    label = "local:script"

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def complete_json(self, system, user, **k):
        self.asked.append(user)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


class Parse(unittest.TestCase):
    def test_stories_with_their_summary_lines(self):
        s = headcheck.stories(D12)[0]
        self.assertEqual((s["n"], s["heading"], s["verdict"]), (4, POLARIS_HEAD, "overstated"))
        self.assertTrue(s["evidence"].startswith("Overstated. The precision"))
        self.assertEqual(s["top_lead"], "Surgical robot: feasibility, not precision.")
        self.assertTrue(s["top_link"].startswith("[4](https://www.therobotreport.com/"))
        self.assertEqual(headcheck.stories(D11)[0]["verdict"], "mixed")

    def test_deterministic_attribution(self):
        self.assertEqual(headcheck.attribute(POLARIS_HEAD),
                         "Horizon Surgical Systems says its Polaris robot achieves 5-micron precision in cataract surgery")
        self.assertEqual(headcheck.attribute(ANTHROPIC_HEAD), "")      # no "<Company>'s <product>" form


class Check(unittest.TestCase):
    def test_overstated_claim_in_the_headline_is_attributed(self):
        llm = Script({**OK, "disputed": "5-micron precision", "headline_asserts": "yes"}, OK)
        md, rec = headcheck.check(D12, llm, log=lambda m: None)
        self.assertIn("### 4. Horizon Surgical Systems says its Polaris robot achieves 5-micron precision in "
                      "cataract surgery", md)
        self.assertEqual(rec["fixed"][0]["how"], "attributed")
        self.assertEqual(rec["held"], [])
        self.assertEqual(len(llm.asked), 2)                         # the check, then the recheck: no rewrite call

    def test_hedged_headline_passes_even_if_the_model_says_it_asserts(self):
        hedged = D12.replace(POLARIS_HEAD, "OpenAI releases GPT-6.3 Astra, claims Terminal-Bench lead at lower cost")
        md, rec = headcheck.check(hedged, Script({**OK, "headline_asserts": "yes"}), log=lambda m: None)
        self.assertEqual(md, hedged)
        self.assertTrue(rec["stories"][0]["headline_ok"])

    def test_contradicted_headline_is_rewritten_and_rechecked(self):
        contra = {**OK, "headline_parts": [
            {"says": "Anthropic raises its AI R&D risk rating", "body": "AI R&D risk moved from 'low' to 'uncertain'",
             "agrees": "yes"},
            {"says": "Anthropic raises its misalignment risk rating", "body": "Misalignment risk stays rated 'low'",
             "agrees": "no"}]}
        new = "Anthropic raises its AI R&D risk rating; misalignment risk stays rated low"
        llm = Script(contra, {"headline": new}, OK)
        md, rec = headcheck.check(D11, llm, log=lambda m: None)
        self.assertIn(f"### 1. {new}", md)
        self.assertEqual(rec["fixed"][0]["how"], "rewritten")
        self.assertIn("Misalignment risk stays rated 'low'", rec["fixed"][0]["why"])

    def test_a_quote_not_in_the_body_is_not_evidence(self):
        made_up = {**OK, "headline_parts": [{"says": "Anthropic raises its misalignment risk rating",
                                            "body": "misalignment risk was cut to very low", "agrees": "no"}]}
        md, rec = headcheck.check(D11, Script(made_up), log=lambda m: None)
        self.assertEqual(md, D11)
        self.assertTrue(rec["stories"][0]["headline_ok"])

    def test_a_rounded_figure_is_not_a_contradiction(self):
        # 12-11 story 5: the model (thinking) flagged "in 18 days" against "in 17.8 days"
        self.assertTrue(headcheck.rounded("Ai2 pretrains 72.6B MoE Olmo on Google Cloud TPUs in 18 days",
                                          "pretrained a 72.6B-total, 4.1B-active MoE Olmo on 14T tokens using 3,072 "
                                          "TPU v4 chips in 17.8 days"))
        self.assertFalse(headcheck.rounded("Anthropic raises its misalignment risk rating",
                                           "Misalignment risk stays rated 'low'"))
        self.assertFalse(headcheck.rounded("cut attack success by 31%", "cut confirmed objectives by 21%"))

    def test_rewrite_that_adds_a_name_is_refused_and_held(self):
        contra = {**OK, "headline_parts": [{"says": "x", "body": "Misalignment risk stays rated 'low'", "agrees": "no"}]}
        llm = Script(contra, {"headline": "Anthropic and OpenAI raise AI R&D risk ratings"})
        md, rec = headcheck.check(D11, llm, log=lambda m: None)
        self.assertEqual(md, D11)
        self.assertEqual(rec["held"][0]["part"], "headline")

    def test_summary_rewrite_must_keep_its_hedges(self):
        bad = {**OK, "summary_parts": [{"says": "y", "body": "Misalignment risk stays rated 'low'", "agrees": "no"}]}
        llm = Script(bad, {"line": "**Anthropic raises its risk ratings.** AI R&D risk is now uncertain and "
                                    "pretraining slips to January."})
        md, rec = headcheck.check(D11, llm, log=lambda m: None)
        self.assertEqual(md, D11)                                   # "self-assessed" would be lost
        self.assertEqual(rec["held"][0]["part"], "summary")

    def test_model_down_never_blocks(self):
        md, rec = headcheck.check(D12, None)
        self.assertEqual(md, D12)
        self.assertTrue(rec["unchecked"])
        md, rec = headcheck.check(D12, Script(RuntimeError("ollama HTTP 500")), log=lambda m: None)
        self.assertEqual(md, D12)
        self.assertTrue(rec["unchecked"])

    def test_time_budget_leaves_the_rest_unchecked(self):
        t = iter([0, 1000, 1000, 1000])
        md, rec = headcheck.check(D12, Script(OK), log=lambda m: None, budget_s=10, clock=lambda: next(t))
        self.assertEqual((rec["checked"], rec["unchecked"]), (0, True))


class Run(unittest.TestCase):
    def test_run_saves_the_record_and_the_scorecard_counts_what_is_left(self):
        root = Path(tempfile.mkdtemp())
        (root / "briefings").mkdir()
        day = "2026-12-12"
        (root / "briefings" / f"{day}.md").write_text(D12, "utf-8")
        llm = Script({**OK, "disputed": "5-micron precision", "headline_asserts": "yes"}, OK)
        rec = headcheck.run(root, {}, day, llm=llm, log=lambda m: None)
        self.assertEqual(len(rec["fixed"]), 1)
        self.assertIn("says its Polaris robot", (root / "briefings" / f"{day}.md").read_text("utf-8"))
        saved = json.loads((root / "data" / "audit" / f"{day}-headcheck.json").read_text("utf-8"))
        self.assertEqual(saved["fixed"][0]["before"], POLARIS_HEAD)
        (root / "data" / "audit" / f"{day}-fidelity.json").write_text(json.dumps(
            {"quotes": {"cut": ["x"], "unquoted": [], "left": []}, "figures": {"cut": ["y", "z"], "flagged": []}}))
        v = quality.score_day(root, {"paths": {"briefings": "briefings"}}, day)["values"]
        self.assertEqual((v["headline_verdict"], v["headlines_fixed"]), (0, 1))
        self.assertEqual((v["quotes_removed"], v["quotes_cut"], v["untraced"], v["figures_cut"]), (0, 1, 0, 2))


if __name__ == "__main__":
    unittest.main()
