"""The written edition's deterministic last pass (quality push 12-15, items 11-12): word cap, sentence splits, links.
Fixtures are lines from real editions (briefings/2026-12-01, 12-03, 12-06, 12-10, 12-11, 12-15)."""
import unittest

from pipeline import quality, written

# 2026-12-15, Must read: 47 words, a safe "; he" boundary
CANADA = ("- **What happened:** Canada's AI minister Evan Solomon called for global cooperation on AI safety, naming AI "
          "misalignment and AI-enabled cyberattacks as his top two concerns; he previously told The Globe and Mail the "
          "government was considering whether Canada should test AI models before public release (BetaKit).")
# 2026-12-10, Top of mind: "; it" after a 30-word clause
HAWLEY = ("- **Data centers become a Republican issue.** Senator Josh Hawley (R-MO) introduced the Moratorium on AI Data "
          "Centers Act, a one-year moratorium on data center construction and the first such bill from a Republican "
          "senator; it diverges from many of his Republican colleagues, and Hawley cites high utility bills for American "
          "families. [2](https://techcrunch.com/2026/12/09/senator-hawley-introduces-a-data-center-moratorium-bill-the-first-from-a-republican/)")
# 2026-12-06, Must read: 41 words and no safe boundary outside the quotation
CRYPTO = ("- **What happened:** Anthropic and OpenAI separately found \"weaknesses in some of the cryptography that "
          "protects the internet\" while using as-yet unreleased models, and said they had shared them with the "
          "maintainers before publishing, a step the labs describe as responsible disclosure.")

PRISM = ("- AI Prism says US tech giants carry $1.6T off-balance-sheet AI obligations "
         "([The AI Prism](https://bsky.app/profile/theaiprism.bsky.social/post/3n3x7qwhrhc2v), "
         "[The AI Prism](https://bsky.app/profile/theaiprism.bsky.social/post/3n3xpfmqfea2q), "
         "[The AI Prism](https://bsky.app/profile/theaiprism.bsky.social/post/3n3xgzffpga2x))")
TAAFT = "- AI Finds 16 Viruses in Museum Freezers ( via TAAFT - There's An AI For That)"
SOURCES = ("- **Sources:** [TechCrunch AI: Anthropic delays model pretraining six weeks amid safety…]"
           "(https://techcrunch.com/2026/11/30/anthropic-delays-its-next-ai-model-as-amodei-calls-for-laws-to-slow-the-frontier/)"
           " · [The Neuron: Anthropic delays training run as OpenAI proposes AI…](https://www.theneuron.ai/news/anthropic-openai-ai-speed-limits/)"
           " ·  via TAAFT - There's An AI For That: Anthropic Pauses New Claude Models for Safety")
LATENT = ("- **Cognition raises $3B at $78B valuation; Baseten raises $3B at $30B.** Cognition raised more than $3B at a "
          "$78B valuation. ([Latent Space](https://lspace.beehiiv.com/p/ainews-bots-drive-cognition-to-78b-baseten-at-30b-bots-are-hot), "
          "[Latent Space](https://latent.space/p/ainews-bots-drive-cognition-to-78b-baseten-at-30b-bots-are-hot/))")
ROGO = ("- **Rogo raises $400M Series E at $3.75B valuation with $100M ARR.** Rogo, an AI tools provider for investment "
        "banks, secured a $400M Series E round at a $3.75B valuation. ([Yahoo](https://finance.yahoo.com/technology/ai/articles/"
        "rogo-raises-400-million-series-140000728.html)) It reported that annual recurring revenue grew approximately six "
        "times from January to over $100M. ([techcrunch.com via Techmeme](https://techcrunch.com/2026/12/10/ai-fintech-rogo-"
        "hits-3-75b-valuation-8-months-after-its-last-mega-raise/))")

TOP = ("- **Anthropic's West Virginia campus stalls.** Nscale paused its Monarch Compute Campus build while it addresses "
       "project financing. [2](https://techcrunch.com/2026/12/10/nscales-anthropic-data-center-on-hold-as-nvidias-austerity-bites/) "
       "[6](https://thein.fo/4lBmuHW)")
MUST = ("- **What happened:** Ai2, with Google Cloud supplying TPUs, pretrained a 72.6B-total, 4.1B-active MoE Olmo on "
        "14T tokens using 3,072 TPU v4 chips in 17.8 days (Hugging Face blog, Ai2).")
WORTH6 = ("- **6. Congress passes permitting reform amid AI data center power demand.** Backlash over rising electricity "
          "bills and data center power demand helped get a long-stalled permitting bill through Congress. "
          "([thein.fo via The Information](https://thein.fo/4lBmuHW))")
WORTH7 = ("- **7. Waymo's safety claims backed by Swiss Re analysis.** Swiss Re analyzed 220 million miles of Waymo "
          "driving. ([Ethan Mollick (One Useful Thing)](https://bsky.app/profile/emollick.bsky.social/post/3n4dils5s5s2v))")
BRIEF = "- Google pauses work with data labeling startup Mercor ([TechCrunch AI](https://techcrunch.com/2026/12/12/google-may-have-paused-its-work-with-data-labeling-startup-mercor/))"
OQ = ("- **Does Nscale close Monarch financing?** It tests whether neocloud builds for labs can be financed. "
      "[2](https://techcrunch.com/2026/12/10/nscales-anthropic-data-center-on-hold-as-nvidias-austerity-bites/)")
FOOT = "*142 items analyzed from 51 sources · 7 filtered as off-topic · 126 more stories in the dashboard.*"


def edition(must=4, brief=3, money=2, oq=2, worth6=1):
    L = ["# AI Briefing · Friday, December 11, 2026", "", "## Today in 30 seconds", "", TOP, "", "## Must read", ""]
    L += [MUST] * must + ["", "## Worth knowing", ""] + [WORTH6] * worth6 + [WORTH7, "", "## Money", ""] + [ROGO] * money
    L += ["", "## In brief", ""] + [BRIEF] * brief + ["", "## Open questions", ""] + [OQ] * oq + ["", "---", FOOT, ""]
    return "\n".join(L)


class Split(unittest.TestCase):
    def test_semicolon_split_keeps_every_word(self):
        out, st = written.split_long(CANADA + "\n")
        self.assertEqual(st["split"], 1)
        self.assertIn("top two concerns. He previously told The Globe and Mail", out)
        self.assertEqual(out.split(), CANADA.replace("concerns;", "concerns.").replace(" he previously", " He previously").split())

    def test_split_after_a_bold_lead_and_before_a_citation(self):
        out, _ = written.split_long(HAWLEY)
        self.assertTrue(out.startswith("- **Data centers become a Republican issue.** Senator Josh Hawley"))
        self.assertIn("from a Republican senator. It diverges", out)
        self.assertTrue(out.endswith("-from-a-republican/)"))

    def test_no_safe_boundary_is_left_for_the_model(self):
        out, st = written.split_long(CRYPTO)
        self.assertEqual(out, CRYPTO)
        self.assertEqual(len(st["left"]), 1)

    def test_never_inside_quotes_or_links_and_never_a_fragment(self):
        s = ("Ai2 released MolmoWeb 2, with models and data on Hugging Face; 95.5% of harmful requests are refused on "
             "WebTailBench-Refusals, ahead of Claude Opus 4.6's reported 44.5% on the same tasks and well ahead of the rest.")
        self.assertEqual(written.split_sentence(s), [s])              # "; 95.5%" can't start a sentence

    def test_which_only_for_a_clause_subject(self):
        s = ("London-based Nscale is behind the Monarch Compute Campus in West Virginia, which will support Anthropic "
             "and which has been described by the company as the largest AI campus planned anywhere in the United States so far.")
        self.assertEqual(written.split_sentence(s), [s])

    def test_short_lines_untouched(self):
        md = edition()
        self.assertEqual(written.split_long(md)[0], md)


class Links(unittest.TestCase):
    def test_repeated_link_text_collapses(self):                   # 12-06: six "The AI Prism" links in one bullet
        out, notes = written.lint_links("## In brief\n\n" + PRISM + "\n")
        self.assertEqual(out.count("[The AI Prism]"), 1)
        self.assertEqual(len(notes), 2)

    def test_empty_citation_drops_the_in_brief_item(self):         # 12-06: "( via TAAFT - There's An AI For That)"
        out, notes = written.lint_links("## In brief\n\n" + BRIEF + "\n" + TAAFT + "\n")
        self.assertNotIn("TAAFT", out)
        self.assertIn("Mercor", out)
        self.assertTrue(any("dropped" in n for n in notes))

    def test_unlinked_entry_leaves_a_sources_line(self):          # 12-01
        out, _ = written.lint_links(SOURCES)
        self.assertNotIn("TAAFT", out)
        self.assertEqual(out.count("]("), 2)
        self.assertFalse(out.rstrip().endswith("·"))

    def test_two_groups_from_one_outlet_stay(self):
        out, notes = written.lint_links(ROGO)
        self.assertEqual((out, notes), (ROGO, []))

    def test_same_outlet_twice_in_one_group(self):
        out, _ = written.lint_links(LATENT)
        self.assertEqual(out.count("[Latent Space]"), 1)
        self.assertTrue(out.endswith("-bots-are-hot))"))

    def test_ordinary_parentheses_untouched(self):
        self.assertEqual(written.lint_links(MUST)[0], MUST)
        self.assertEqual(written.link_problems(edition()), 0)


class Cap(unittest.TestCase):
    def test_in_brief_first_then_worth_never_must_or_top(self):
        md = edition(brief=3)
        cap = len(md.split()) - 30                                   # one In brief item is about 10 words
        out, st = written.enforce_cap(md, cap)
        self.assertLessEqual(len(out.split()), cap)
        self.assertEqual({t["section"] for t in st["trimmed"]}, {"In brief"})
        self.assertEqual(out.count(MUST), 4)
        self.assertIn(TOP, out)

    def test_worth_lowest_first_and_not_one_the_top_cites(self):
        md = edition(brief=0, worth6=2)                              # 3 items: the cap keeps at least 2 (12-24)
        out, st = written.enforce_cap(md, len(md.split()) - 15)       # item 7 is about 20 words
        self.assertNotIn("## In brief", out)
        self.assertNotIn(WORTH7, out)
        self.assertIn(WORTH6, out)                                   # Today in 30 seconds cites [6]
        self.assertEqual(st["trimmed"][0]["n"], 7)
        self.assertIn("127 more stories in the dashboard", out)

    def test_money_and_questions_only_when_that_reaches_the_cap(self):
        md = edition(brief=0, money=3, oq=3)
        n = len(md.split())
        out, st = written.enforce_cap(md, n - 120)                    # reachable: Money, then questions (Worth keeps 2)
        self.assertLessEqual(len(out.split()), n - 120)
        self.assertGreaterEqual(out.count(ROGO), 1)
        self.assertGreaterEqual(out.count(OQ), 1)
        out, st = written.enforce_cap(md, 150)                        # unreachable: In brief and Worth only
        self.assertEqual(out.count(ROGO), 3)
        self.assertEqual(out.count(OQ), 3)
        self.assertEqual(out.count(MUST), 4)
        self.assertGreater(st["over_by"], 0)

    def test_within_the_cap_nothing_changes(self):
        md = edition()
        self.assertEqual(written.enforce_cap(md, 1500), (md, {"words_before": len(md.split()), "words": len(md.split()),
                                                              "trimmed": [], "over_by": 0}))

    def test_finish_logs_each_cut(self):
        logs = []
        md = edition(brief=2)
        written.finish(md, len(md.split()) - 15, logs.append)
        self.assertTrue(any(x.startswith("word cap: left out In brief") for x in logs))

    def test_prune_drops_left_out_stories(self):
        lead = {"id": "b1", "url": "https://techcrunch.com/2026/12/12/google-may-have-paused-its-work-with-data-labeling-startup-mercor/"}
        sel = {"brief": [{"lead": lead, "records": [lead], "ids": ["b1"]}], "worth": [], "money": []}
        srec = {"stories": [{"ids": ["m1"]}, {"ids": ["b1"]}], "more": 5}
        order = written.prune(["m1", "b1"], srec, sel, [{"section": "In brief", "urls": [lead["url"]]}])
        self.assertEqual((order, [s["ids"] for s in srec["stories"]], srec["more"]), (["m1"], [["m1"]], 6))


class Scorecard(unittest.TestCase):
    def test_lines_do_not_merge(self):
        # craft.sentences joins a byline with no full stop to the next line; counted line by line it is short
        md = "## Must read\n\n**TechCrunch AI · Sifted** · 2 reports · [source](https://sifted.eu/x)\n\n" + MUST + "\n" + CANADA + "\n"
        self.assertEqual(written.long_sentences(md), (1, 2))

    def test_quality_has_the_checks(self):
        keys = [k for k, *_ in quality.TARGETS]
        self.assertIn("long_sents", keys)
        self.assertIn("link_problems", keys)
        self.assertEqual(quality._written("## In brief\n\n" + PRISM + "\n")["link_problems"], 2)


if __name__ == "__main__":
    unittest.main()
