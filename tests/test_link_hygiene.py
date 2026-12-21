"""Link hygiene (weekly critic 12-19, suggestion 3): junk source links never reach readers.

Every URL and headline below is copied from the production editions named next to it (briefings/2026-12-*.md).
"""
import datetime as dt
import tempfile
import unittest
from pathlib import Path

from pipeline import editorial, linkhygiene as lh

NEURON_TEMPLATE = "https://www.theneuron.ai/newsletter/current-november-19-2026-template-duplicate-dont-replace-d0c090a5c72debed/"  # 12-19
LATENT_TEMPLATE = "https://latent.space/p/ainews-template-substack-style-6ccd999f58f86e89/"     # 12-15
DAILY_BRIEF_HOME = "https://aidailybrief.ai/"                                                    # 12-18
DEALROOM_EMAIL = "email:010201a282dbc683-f39f2928-a935-40aa-965a-764eee3453ed-000000@eu-west-1.amazonses.com"  # 12-17
IJR_DATABRICKS = "https://ijr.com/discover/databricks-reportedly-raises-4-billion-at-236-billion-valuation-6c8cc17a"  # 12-17
MIT_AUG = "https://www.technologyreview.com/2026/08/18/1142188/ai-recursive-self-improvement/"  # 12-14
MIT_SEP = "https://www.technologyreview.com/2026/09/14/1144048/the-ai-industry-has-taken-a-doomer-turn-what-now/"  # 12-20
TC_SKYDIVE = "https://techcrunch.com/2026/12/14/openais-skydive-offers-high-speed-voice-controlled-computer-use/"  # 12-15
QWEN_BLOG = "https://qwen.ai/blog?id=qwen4-max"                                                  # 11-16
GOOD = [TC_SKYDIVE, IJR_DATABRICKS, QWEN_BLOG,
        "https://www.theneuron.ai/news/gemini-titanium-software-security-flaws/",                # 12-17
        "https://podcasters.spotify.com/pod/show/nlw/episodes/AI-Is-Moving-Faster-Than-Science-Can-Keep-Up-e3ui0rh",  # 12-19
        "https://www.businessinsider.com/openai-math-solutions-list-2026-12",                   # 12-07..12-20
        "https://institute.anthropic.com/your-thoughts-on-ai/",
        "https://note.com/hacklog_stealth/n/nc42f5fc5c8a5?hl=en",
        "https://thein.fo/4D3xC6W"]


class Junk(unittest.TestCase):
    def test_critic_examples_are_junk(self):
        self.assertIn("template", lh.junk(NEURON_TEMPLATE))
        self.assertIn("template", lh.junk(LATENT_TEMPLATE))
        self.assertIn("homepage", lh.junk(DAILY_BRIEF_HOME))
        self.assertIn("homepage", lh.junk("https://www.superhuman.ai/"))
        self.assertIn("not a web link", lh.junk(DEALROOM_EMAIL))

    def test_section_fronts_and_redirects(self):
        self.assertIn("section front", lh.junk("https://www.anthropic.com/news"))
        self.assertIn("section front", lh.junk("https://www.theneuron.ai/newsletter/"))
        self.assertIn("redirect", lh.junk("https://www.google.com/url?q=" + TC_SKYDIVE))
        self.assertIn("redirect", lh.junk("https://substack.com/redirect/2/abc"))

    def test_articles_are_not_junk(self):
        for u in GOOD:
            self.assertEqual(lh.junk(u), "", u)
        self.assertEqual(lh.junk(""), "")


class Stale(unittest.TestCase):
    def test_url_date_older_than_three_weeks(self):
        self.assertIn("2026-08-18", lh.stale(MIT_AUG, "2026-12-14"))
        self.assertIn("2026-09-14", lh.stale(MIT_SEP, "2026-12-20"))
        self.assertEqual(lh.stale(TC_SKYDIVE, "2026-12-15"), "")
        self.assertEqual(lh.stale(MIT_AUG, "2026-09-01"), "")      # 14 days: still news
        self.assertEqual(lh.stale(IJR_DATABRICKS, "2026-12-17"), "")
        self.assertEqual(lh.stale(MIT_AUG, "2026-12-14", max_days=200), "")

    def test_config(self):
        self.assertEqual(lh.max_days({}), 21)
        self.assertEqual(lh.max_days({"link_hygiene": {"stale_days": 30}}), 30)


def _story(headline, recs, **kw):
    return {"headline": headline, "records": recs, "lead": recs[0], "ids": [], "names": [r.get("source_label", "") for r in recs],
            **kw}


class CleanSelection(unittest.TestCase):
    def test_replace_drop_and_flag(self):
        # 12-17 Money: Dealroom Daily Deal was cited by its email id; 12-19: The Neuron by its template page
        dealroom = {"url": DEALROOM_EMAIL, "read_url": IJR_DATABRICKS, "source_label": "Dealroom Daily Deal",
                    "source_kind": "email"}
        neuron = {"url": NEURON_TEMPLATE, "source_label": "The Neuron", "source_kind": "email"}
        mit = {"url": MIT_AUG, "source_label": "MIT Technology Review", "claim": "Researchers set Anthropic's Claude "
               "Opus 4.8, running on open-source software called OpenClaw, to tackle research questions."}
        sel = {"must": [], "brief": [], "more": 0,
               "money": [_story("Databricks raises $4B at $236B valuation, says run-rate passed $8B", [dealroom])],
               "worth": [_story("Anthropic commits up to $100M to test Claude-generated biology conjectures", [neuron]),
                         _story("MIT Tech Review: AI Agents Lack Creativity for Open-Ended Research", [mit])]}
        rep = lh.clean_selection(sel, "2026-12-14", {})
        self.assertEqual(editorial._cite_url(dealroom), IJR_DATABRICKS)
        self.assertEqual(editorial._cite_url(neuron), "")
        self.assertEqual(editorial._link(neuron), "The Neuron")           # the text stays, the link goes
        self.assertEqual(editorial._cite_label(neuron), "The Neuron")
        self.assertEqual([len(rep[k]) for k in ("replaced", "dropped", "stale")], [1, 1, 1])
        self.assertEqual(sel["worth"][1]["stale_from"], "2026-08-18")
        md, _ = editorial.render("2026-12-14", sel, {}, {})
        self.assertNotIn("email:", md)
        self.assertNotIn("template-duplicate", md)
        self.assertIn("(Tue Aug 18)", md)                               # the old item carries its date
        self.assertEqual(lh.problems(md, "2026-12-14"), [])

    def test_clean_records_untouched(self):
        tc = {"url": TC_SKYDIVE, "source_label": "TechCrunch AI"}
        sel = {"must": [], "worth": [_story("OpenAI Skydive speeds up Mac computer use 17x-26x", [tc])], "brief": []}
        rep = lh.clean_selection(sel, "2026-12-15")
        self.assertNotIn("hygiene_url", tc)
        self.assertEqual(rep, {"replaced": [], "dropped": [], "stale": []})


class Markdown(unittest.TestCase):
    LINE = ("- **Databricks raises $4B at $236B valuation, says run-rate passed $8B.** Databricks raised $4B, led by TPG, "
            f"at a $236B valuation (24% above August's $190B). ([Ijr]({IJR_DATABRICKS})) It says annualised revenue "
            f"passed $8B, growing over 70% a year. ([Dealroom Daily Deal]({DEALROOM_EMAIL}))")

    def test_scrub_keeps_label(self):
        md, gone = lh.scrub_md(self.LINE)
        self.assertNotIn("email:", md)
        self.assertIn("(Dealroom Daily Deal)", md)
        self.assertIn(f"[Ijr]({IJR_DATABRICKS})", md)
        self.assertEqual(len(gone), 1)

    def test_problems(self):
        stale_line = ("- **5. MIT Tech Review: AI Agents Lack Creativity for Open-Ended Research.** Researchers set "
                      f"Anthropic's Claude Opus 4.8. ([technologyreview.com via MIT Technology Review]({MIT_AUG}))")
        self.assertEqual(len(lh.problems(self.LINE, "2026-12-17")), 1)
        self.assertEqual(len(lh.problems(stale_line, "2026-12-14")), 1)
        self.assertEqual(lh.problems(stale_line.replace("Research.**", "Research.** *(Tue Aug 18)*"), "2026-12-14"), [])


class AgeAndAudit(unittest.TestCase):
    def test_year_shown_when_it_differs(self):
        self.assertEqual(editorial._age("2025-08-18", "2026-12-14"), "from Mon Aug 18, 2025")
        self.assertEqual(editorial._age("2026-08-18", "2026-12-14"), "from Tue Aug 18")

    def test_audit_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            lh.save(Path(d), "2026-12-17", {"dropped": [{"url": DEALROOM_EMAIL, "why": "not a web link (email)"}]})
            self.assertEqual(lh.load(Path(d), "2026-12-17")["dropped"][0]["url"], DEALROOM_EMAIL)
            self.assertEqual(lh.load(Path(d), "2026-12-18"), {})


if __name__ == "__main__":
    unittest.main()
