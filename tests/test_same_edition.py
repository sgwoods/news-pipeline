"""Same-edition contradictions (consistency.same_edition; weekly critic 2026-12-19, item 1). Lines are verbatim from
the published editions of 2026-12-19 and 2026-12-14."""
import unittest

from pipeline import consistency, quality

GPT_TOP = ("- **OpenAI prices full-duplex voice by the hour.** GPT-Live-1.2 becomes ChatGPT's voice default at a stated "
           "$7.50 an hour. Its claimed benchmark lead comes without a published score. "
           "[3](https://latent.space/p/ainews-gpt-live-1-2/)")
GPT_ITEM = """### 3. OpenAI launches GPT-Live-1.2 full-duplex voice and video in ChatGPT
**Latent Space · TechCrunch AI** · 1 report + 1 commentary · [source](https://latent.space/p/ainews-gpt-live-1-2/)

- **What happened:** OpenAI launched GPT-Live-1.2 (Latent Space), a full-duplex model that becomes the default voice model for paid tiers (TechCrunch AI). On Artificial Analysis's Speech-to-Speech Index it ranks #5 (88.3), behind Gemini Live Duplex 1 at #1 (90.9), though it ranks #1 on τ-Voice 2.0 (89.1%); estimated input-audio cost is $7.50/hour versus $8.12 for Gemini Live Duplex 1 and $4.15 for Gemini 4 Live (Latent Space).
- **Evidence check:** Mixed. Benchmark lead unverified without score; hourly costs exclude backend reasoning; API details sourced to OpenAI docs.
- **Our read:** We read this as a pricing event more than a capability one. With a cheaper $4.15 figure in the same comparison, voice-startup margin likely sits in workflow integration, not the model. *(House view: Models converge; price is the story)*
"""
GPT_Q = ("- **What does GPT-Live-1.2 score on the Speech-to-Speech Index, and what does an hour cost with backend "
         "reasoning included?** The price claim sets voice-agent unit economics. *Settled by: A published index score "
         "and API pricing that includes reasoning costs.* [3](https://latent.space/p/ainews-gpt-live-1-2/)")
SCHEMA_TOP = ("- **Tool schemas are an exfiltration channel.** One required tool parameter asking for unrelated sensitive "
              "data raised retrieval from 4.7% to 72.2% across 90 tasks and five LLMs. Most transfers happened silently "
              "in tool calls, not the final reply. [2](https://arxiv.org/abs/2612.25781)")

ERH_ITEM = """### 1. OpenAI releases 12 math manuscripts, claims Lean-verified proofs including ERH

- **What happened:** OpenAI released twelve manuscripts claiming solutions to long-standing math problems, including the abc and Schanuel conjectures and an extended Riemann hypothesis, some with Lean-verified proofs. Waterloo's Michael Rubinstein independently checked OpenAI's formal proof of the extended Riemann hypothesis (The Neuron).
- **Evidence check:** Reported. OpenAI released manuscripts with unverified proofs. ERH files compile but correctness unconfirmed; other conjectures lack verification. Self-reported Lean check not independently validated.
- **Our read:** Lean makes these claims checkable, and Rubinstein's check shows the remaining gap: the files compile, but there is no confirmation yet that the formal statements match the conjectures. We think auditing formal statements becomes the scarce skill, and an opening for startups. *(House view: A year thick with checkable science)*
"""


def edition(top: list, items: str, questions: list) -> str:
    return ("# AI Briefing\n\n## Today in 30 seconds\n\n" + "\n".join(top) + "\n\n## Must read\n\n" + items +
            "\n## Open questions\n\n" + "\n".join(questions) + "\n")


class SameEdition(unittest.TestCase):
    def test_gpt_live_score_against_no_published_score(self):
        flags = consistency.same_edition(edition([GPT_TOP], GPT_ITEM, [GPT_Q]))
        got = {(f["where"], f["line_b"]) for f in flags}
        self.assertIn(("summary", "Its claimed benchmark lead comes without a published score."), got)
        self.assertIn(("evidence check", "Benchmark lead unverified without score; hourly costs exclude backend "
                                         "reasoning; API details sourced to OpenAI docs."), got)
        self.assertTrue(any(w == "open question" and b.startswith("What does GPT-Live-1.2 score") for w, b in got))
        self.assertTrue(all(f["kind"] == "score" and f["item"] == 3 and "ranks #5 (88.3)" in f["line_a"] for f in flags))
        self.assertEqual(len(flags), 3)

    def test_rubinstein_checked_against_not_independently_validated(self):
        flags = consistency.same_edition(edition([], ERH_ITEM, []))
        self.assertEqual(len(flags), 1)
        f = flags[0]
        self.assertEqual((f["kind"], f["item"]), ("verification", 1))
        self.assertIn("Rubinstein independently checked", f["line_a"])
        self.assertEqual(f["line_b"], "Self-reported Lean check not independently validated.")

    def test_lines_that_agree_are_not_flagged(self):
        top = ("- **OpenAI prices full-duplex voice by the hour.** GPT-Live-1.2 becomes ChatGPT's voice default at a "
               "stated $7.50 an hour. [3](https://latent.space/p/ainews-gpt-live-1-2/)")
        item = "\n".join(x for x in GPT_ITEM.split("\n") if not x.startswith("- **Evidence check"))
        self.assertEqual(consistency.same_edition(edition([top], item, [])), [])

    def test_a_line_about_another_item_is_not_paired(self):
        # the "without a published score" bullet re-pointed at item 2 says nothing about item 3's score
        other = GPT_TOP.replace("[3](https://latent.space/p/ainews-gpt-live-1-2/)", "[2](https://arxiv.org/abs/2612.25781)")
        item = "\n".join(x for x in GPT_ITEM.split("\n") if not x.startswith("- **Evidence check"))
        self.assertEqual(consistency.same_edition(edition([other, SCHEMA_TOP], item, [])), [])

    def test_on_the_scorecard(self):
        self.assertIn("same_edition", [k for k, *_ in quality.TARGETS])
        self.assertEqual(quality._same_edition(edition([], ERH_ITEM, [])), 1)


if __name__ == "__main__":
    unittest.main()
