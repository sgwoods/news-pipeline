"""Weekly review 12-25, problem 3: inbox, pipeline and link debris never reaches readers.
Every line below is copied from the published editions (briefings/2026-12-19 ... 2026-12-24)."""
import unittest

from pipeline import chartday, links, written

LINKEDIN = ("https://www.linkedin.com/posts/sanjana-basu_another-icon-were-proud-to-partner-with-share-"
            "7540855101863878658-HkeR/?rcm=ACoAAAAA42ABO3wQd8p4U_c884hX7xuwSZiDGlQ")
OAK = ("- **Rich Sutton's Oak Lab secures seed funding from Radical Ventures.** Rich Sutton (Amii Chief Scientific Advisor, "
       "Turing Award winner) and Khurram Javed secured seed funding for Oak Lab, co-led by Radical Ventures, Sequoia "
       f"Capital, and Amplify Partners. ([Shared internally today]({LINKEDIN}))")
NEURON = "https://www.theneuron.ai/newsletter/current-november-19-2026-template-duplicate-dont-replace-d0c090a5c72debed/"
BETAKIT = "https://betakit.com/whats-in-your-digital-go-bag/"
THEINFO = "https://thein.fo/4D5E9hr"


def doc(*lines, section="Worth knowing"):
    return "\n".join(["# AI Briefing", "", f"## {section}", "", *lines, ""])


class Tracking(unittest.TestCase):
    def test_rcm_and_utm_stripped(self):
        self.assertEqual(links.strip_tracking(LINKEDIN.split("?")[0] + "?rcm=ACoAAAAA42ABO3wQd8p4U"),
                         LINKEDIN.split("?")[0])
        u = "https://techcrunch.com/2026/12/23/x/?utm_source=nl&utm_medium=email&mc_cid=ab&mc_eid=cd&ref_src=twsrc&fbclid=1&gclid=2&id=7"
        self.assertEqual(links.strip_tracking(u), "https://techcrunch.com/2026/12/23/x/?id=7")

    def test_applied_to_every_link(self):
        md = doc("- **Edmonton proptech Levven secures $6.5M Series A.** ([BetaKit](https://betakit.com/edmonton-housing-tech-company-raises-6-5-million-series-a/?utm_source=x&mc_cid=9))")
        out, c = written.lint_debris(md)
        self.assertNotIn("utm_", out)
        self.assertNotIn("mc_cid", out)
        self.assertEqual(c["tracking"], 1)


class PrivateLinks(unittest.TestCase):
    def test_linkedin_and_shared_internally(self):
        self.assertTrue(links.private_link(LINKEDIN))
        self.assertTrue(links.private_link("https://example.com/a", "Shared internally today"))
        self.assertFalse(links.private_link("https://www.linkedin.com/pulse/some-article-by-a-writer/"))

    def test_citation_dropped_not_the_story(self):
        out, c = written.lint_debris(doc(OAK))
        self.assertNotIn("linkedin", out)
        self.assertNotIn("Shared internally", out)
        self.assertNotIn("()", out)
        self.assertIn("Amplify Partners.", out)
        self.assertEqual(c["private"], 1)

    def test_next_good_link_in_the_same_citation_survives(self):
        md = doc(f"- **Anthropic commits up to $100M.** Text. ([The Neuron](https://www.theneuron.ai/digest/everything-that-happened-in-ai-today-december-16-2026/), [Shared internally today]({LINKEDIN}))")
        out, _ = written.lint_debris(md)
        self.assertIn("([The Neuron](https://www.theneuron.ai/digest/everything-that-happened-in-ai-today-december-16-2026/))", out)

    def test_must_read_source_swaps_to_next_good_link(self):
        md = doc("### 1. Heading", f"**Someone** · report · [source]({LINKEDIN}) · 2026-12-19", "",
                 "- **Sources:** [TechCrunch AI: A story](https://techcrunch.com/2026/12/14/openais-skydive-offers-high-speed-voice-controlled-computer-use/)",
                 section="Must read")
        out, _ = written.lint_debris(md)
        self.assertNotIn("linkedin", out)
        self.assertIn("[source](https://techcrunch.com/2026/12/14/openais-skydive", out)


class Shorteners(unittest.TestCase):
    LINE = f"- Anthropic, Google, Meta agents fail Scale AI benchmark on honesty and memory ([thein.fo via The Information]({THEINFO}))"

    def test_known_target_expands(self):
        out, c = written.lint_debris(doc(self.LINE), {THEINFO: "https://www.theinformation.com/articles/x"})
        self.assertIn("(https://www.theinformation.com/articles/x)", out)
        self.assertEqual(c["shortener"], 1)

    def test_prefers_another_source_link(self):
        md = doc(f"- **5. OpenAI charges for GPT-Ada.** Text. ([thein.fo via The Information]({THEINFO}), [Techmeme](https://techmeme.com/261224/p1))")
        out, c = written.lint_debris(md)
        self.assertNotIn("thein.fo", out)
        self.assertIn("techmeme.com", out)

    def test_only_source_is_kept_and_reported(self):
        out, c = written.lint_debris(doc(self.LINE))
        self.assertIn(THEINFO, out)
        self.assertEqual(c["shortener_kept"], 1)

    def test_thein_fo_is_a_known_shortener(self):
        self.assertIn("thein.fo", links.SHORTENERS)


class JunkSlugs(unittest.TestCase):
    def test_template_and_column_slugs(self):
        self.assertTrue(links.junk_slug(NEURON))
        self.assertTrue(links.junk_slug(BETAKIT))
        self.assertFalse(links.junk_slug("https://www.theneuron.ai/newsletter/anthropic-has-43-000-ai-agents-at-work/"))
        self.assertFalse(links.junk_slug("https://latent.space/p/prompt-templates-for-agents"))

    def test_dropped_from_a_line(self):
        md = doc(f"- **Cohere enters coding.** Cohere launched North Code as a separate subscription with model choice. BetaKit gives no pricing, model list or adoption figures. [3]({BETAKIT})")
        out, c = written.lint_debris(md)
        self.assertNotIn("digital-go-bag", out)
        self.assertEqual(c["slug"], 1)

    def test_bold_headline_keeps_its_words(self):
        md = doc(f"**[OpenAI Skydive speeds up Mac computer use 17x-26x](https://latent.space/p/ainews-template-substack-style-6ccd999f58f86e89/)** · Latent Space · analysis",
                 section="Recommended reading")
        out, _ = written.lint_debris(md)
        self.assertIn("**OpenAI Skydive speeds up Mac computer use 17x-26x** · Latent Space", out)


class PipelinePhrases(unittest.TestCase):
    def test_house_view_tag_and_item_is(self):
        md = doc("### 2. Heading", "**Techmeme** · report · [source](https://example.com/a)", "",
                 "- **What happened:** The item is a Zurich ecosystem dispatch. The acquisition appears only as a linked headline: Black Forest Labs acquires ETH spinout Mimic Robotics in a nine-figure deal.",
                 "- **Our read:** We think the lesson is about the control plane, not model drift. *(House view: A security reckoning, then regulation)*",
                 section="Must read")
        out, c = written.lint_debris(md)
        self.assertNotIn("House view", out)
        self.assertNotIn("The item is", out)
        self.assertIn("- **What happened:** The acquisition appears only as a linked headline", out)
        self.assertTrue(out.count("not model drift."), 1)
        self.assertEqual((c["house_view"], c["item_is"]), (1, 1))

    def test_finish_runs_it(self):
        md = doc("- **Our read:** We read this as a pricing event. *(House view: Models converge; price is the story)*")
        out, st = written.finish(md, 5000, lambda *_: None)
        self.assertNotIn("House view", out)
        self.assertEqual(st["debris"]["house_view"], 1)


class Bylines(unittest.TestCase):
    MD = doc("### 3. METR's embedded audit finds gaps in Anthropic's internal agent controls",
             "**TLDR AI · idavidrein · TechCrunch AI · Elon Musk · @dummerspast39 · Futurism · saprmarks · Nathan Lambert · @zephyr_z9** · 1 report + 8 commentaries · [source](https://techcrunch.com/2026/12/23/inside-anthropic-ai-agents-run-the-show-and-humans-try-to-catch-up/) · [via TLDR AI](https://tldr.tech/ai/)",
             "",
             "- **Sources:** [techcrunch.com via TLDR AI: Anthropic embeds METR researchers](https://techcrunch.com/2026/12/23/inside-anthropic-ai-agents-run-the-show-and-humans-try-to-catch-up/) · [idavidrein: Anthropic internal agents could bypass security without detection](https://x.com/idavidrein/status/2135455186005205441) · [Elon Musk: Elon Musk reposts Anthropic alignment assessment findings](https://x.com/elonmusk/status/2135562065960137127)",
             section="Must read")

    def test_outlets_only_and_capped(self):
        out, c = written.lint_debris(self.MD)
        by = [x for x in out.splitlines() if x.startswith("**")][0]
        names = by.split("**")[1].split(" · ")
        self.assertLessEqual(len(names), 4)
        self.assertNotIn("Elon Musk", names)
        self.assertNotIn("idavidrein", names)
        self.assertFalse(any(n.startswith("@") for n in names))
        self.assertEqual(names[:3], ["TLDR AI", "TechCrunch AI", "Futurism"])
        self.assertEqual(c["byline"], 1)

    def test_social_via_credit_dropped(self):
        md = doc("### 1. H", "**Techmeme** · report · [source](https://example.com/a) · [via @sama](https://x.com/sama/status/2135841878721589325)", section="Must read")
        out, _ = written.lint_debris(md)
        self.assertNotIn("via @sama", out)

    def test_in_brief_two_per_outlet(self):
        rows = ["- The AI Prism argues benchmark wins increasingly fail to win customers ([The AI Prism](https://bsky.app/profile/theaiprism.bsky.social/post/3n526yaokhv2t))",
                "- The AI Prism likens AI datacenter debt financing to Enron-era accounting ([The AI Prism](https://bsky.app/profile/theaiprism.bsky.social/post/3n52y4wgcbq2n))",
                "- The AI Prism says LLM calibration is critical but hard to hire for ([The AI Prism](https://bsky.app/profile/theaiprism.bsky.social/post/3n52a3zu66e2o))",
                "- Gemini Robotics 2 achieves full-body humanoid control ([The AI Prism](https://bsky.app/profile/theaiprism.bsky.social/post/3n536bmxb5z2o))"]
        out, c = written.lint_debris(doc(*rows, section="In brief"))
        self.assertEqual(out.count("The AI Prism]("), 2)
        self.assertEqual(c["brief_cap"], 2)


class ChartOfTheDay(unittest.TestCase):
    GETTY = ("## Chart of the day\n\n![A chart from TechCrunch](https://techcrunch.com/wp-content/uploads/2026/11/GettyImages-2264644532.jpg?w=563)\n\n"
             "Chart: TechCrunch, [techcrunch.com/2026/12/20/us-senate-passes-new-chip-expor…](https://techcrunch.com/2026/12/20/us-senate-passes-new-chip-export-controls/)\n\n"
             "*What it shows:* see the source. Relates to Must read 2: US Senate unanimously passes tighter AI chip export controls on China.\n")
    PODCAST = ("## Chart of the day\n\n![Clio’s Joshua Lenon on what the 2026 Legal Trends Report Reveals about AI’s ROI for Law Firms](https://www.lawnext.com/wp-content/uploads/2026/12/LawNext-podcast_-AIs-return.png)\n\n"
               "Chart: Lawnext, [lawnext.com/2026/12/clios-joshua-lenon-on-what-the-2026-l…](https://www.lawnext.com/2026/12/clios-joshua-lenon-on-what-the-2026-legal-trends-report-reveals-about-ais-roi-for-law-firms.html)\n\n"
               "*What it shows:* Clio’s Joshua Lenon on what the 2026 Legal Trends Report Reveals about AI’s ROI for Law Firms. Relates to Must read 3: Clio's 2026 Legal Trends Report Shows AI Boosts Revenue Per Lawyer.\n")
    PHOTO = ("## Chart of the day\n\n![Palo Alto Network, cybersecurity, CyberArk](https://techcrunch.com/wp-content/uploads/2025/07/GettyImages-2215666246.jpg?w=563)\n\n"
             "Chart: TechCrunch, [techcrunch.com/2026/12/23/palo-alto-networks-to-acquire-t…](https://techcrunch.com/2026/12/23/palo-alto-networks-to-acquire-terra-security-to-tackle-ai-security-threats/)\n\n"
             "*What it shows:* Palo Alto Network, cybersecurity, CyberArk. Relates to Must read 2: Palo Alto Networks acquires Terra Security for $550M.\n")
    REAL = ("## Chart of the day\n\n![UK AI Security Institute Zero Energy results by cumulative tokens spent. GPT-6.2 Astra succeeded in 12 of 12 runs, GPT-6 Astra in 11 of 11, and GPT-5.6 Sol in 0 of 12.](https://images.ctfassets.net/kftzwdyauwt9/2l8kytn7TT6XHnGk6Zghgd/a21f1f6b424a28cf490507469dcfeb98/uk-aisi-zero-energy.png?w=3840&q=90)\n\n"
            "Chart: OpenAI, [openai.com/index/introducing-gpt-6-2-cyber](https://openai.com/index/introducing-gpt-6-2-cyber)\n\n"
            "*What it shows:* UK AI Security Institute Zero Energy results by cumulative tokens spent. GPT-6.2 Astra succeeded in 12 of 12 runs, GPT-6 Astra in 11 of 11, and GPT-5.6 Sol in 0 of 12. Relates to Must read 1: OpenAI releases GPT-6.2 Cyber with looser guardrails for vetted teams.\n")

    def md(self, sec):
        return "# AI Briefing\n\n## Must read\n\n### 1. X\n\n- a\n\n" + sec + "\n## Worth knowing\n\n- b\n"

    def test_stock_promo_and_photo_rejected(self):
        for sec in (self.GETTY, self.PODCAST, self.PHOTO):
            md = self.md(sec)
            self.assertFalse(chartday.section_ok(md))
            out, why = chartday.drop_unreal(md)
            self.assertTrue(why)
            self.assertIsNone(chartday.parse(out))
            self.assertIn("## Worth knowing", out)

    def test_real_chart_kept(self):
        md = self.md(self.REAL)
        self.assertTrue(chartday.section_ok(md))
        self.assertEqual(chartday.drop_unreal(md), (md, ""))

    def test_lint_drops_it_so_audio_says_nothing(self):
        out, c = written.lint_debris(self.md(self.GETTY))
        self.assertEqual(c["chart"], 1)
        self.assertIsNone(chartday.parse(out))
        self.assertFalse(chartday.section_ok(out))

    def test_no_section_is_not_ok(self):
        self.assertFalse(chartday.section_ok("# AI Briefing\n"))


if __name__ == "__main__":
    unittest.main()
