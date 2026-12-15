"""Quality push 12-15, item 4: quotes and figures that can't be traced are cut before the send (pipeline/fidelity.py,
factcheck.check(leads=True)), and each cut is logged. Fixtures are lines from the shipped editions of December."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import factcheck, fidelity

# 12-12, Must read 3, What happened (shipped), and the TechCrunch text the reader holds for it
FALLON = ("- **What happened:** Nvidia CEO Jensen Huang appeared before House Intelligence Committee in a classified "
          "hearing; afterwards Rep. Pat Fallon (R-Texas) told reporters 'This doesn't pass the smell test' (TechCrunch "
          "AI). Howard Lutnick privately urged senators to blame Scott Bessent for oversight lapses allowing Nvidia "
          "chips' China shipments ahead of an upcoming hearing (Techmeme).")
FALLON_SRC = ("“I don’t know if it’s criminal activity or just incredible negligence,” Rep. Pat Fallon (R-Texas) told "
              "reporters. “It’s just nothing good.” Howard Lutnick privately urged senators to blame Scott Bessent for "
              "oversight lapses allowing Nvidia chips' China shipments ahead of an upcoming hearing.")
# 12-05, Must read, What happened, and the TechCrunch article the reader read (verify_quotes only saw the teaser)
APOLLO = ("- **What happened:** Apollo's Alex Meinke says OpenAI scoped the assessment to 'one part of one model’s "
          "training.' OpenAI's Mark Chen says Apollo got its 'highest-compute RL run to date' plus transcripts and "
          "staff access.")
APOLLO_SRC = ("Meinke said on social media that “OpenAI has interpreted the full scope of our assessment to be one part "
              "of one model’s training.” Chen’s post confirmed Roon’s statment, saying that the evaluators had access "
              "to the frontier lab’s “highest-compute RL run to date,” as well as context.")
# 12-01, Must read 2 (a product list in quotes nobody is said to have spoken; the source has "Quick Docs, Quick
# Sheets, and Quick Slides")
AWS = ("- **What happened:** AWS launches Quick platform (enterprise AI workspace) with legal industry connectors to "
       "Thomson Reuters CoCounsel, Harvey, Legora, Clio, DocuSign, Epiq, Luminance, NetDocuments, and Sirion; includes "
       "'Quick Docs, Sheets, Slides' as Microsoft Office competitors. (Artificial Lawyer, LawSites)")
AWS_SRC = "They are launching ‘Quick Docs, Quick Sheets, and Quick Slides, AI-native tools. AWS launches Quick."
# 12-12, Worth knowing; the outlet's page says "for up to $1.7 billion"
NOMA = ("- **Salesforce in talks to acquire Noma Security for $1.6B–$1.7B.** ([calcalistech.com via Techmeme]"
        "(https://www.calcalistech.com/ctechnews/article/ankmtuatz))")
NOMA_SRC = "Salesforce in talks to acquire Israeli cybersecurity startup Noma for up to $1.7 billion"
# 12-13, Worth knowing: the figure is in the cited article's own URL
SONERA = ("- **Sonera raises $126M Series B from Silversmith.** ([ventureburn.com via Techmeme](https://ventureburn.com/"
          "sonera-raises-126m-growth-investment-silversmith/))")
# 12-10 (write stage): the italic "who they are" intro and the news sentence after it
EXA = ("- **Exa raises $500M Series D at $7B valuation led by Menlo Ventures.** *Exa runs a search engine designed for "
       "AI agents rather than human users, giving software web results to work with, an alternative to Google-style "
       "search built around people clicking links.* AI agent search engine Exa raised a $500M Series D round led by "
       "Menlo Ventures, valuing the company at $7B. ([TechCrunch](https://techcrunch.com/2026/12/09/ai-search-startup-"
       "exa-raises-500m-at-7b-valuation-a-3x-bump-in-7-months/))")


def md(*lines, section="Must read"):
    return f"# AI Briefing\n\n## {section}\n\n" + "\n".join(lines) + "\n"


class Quotes(unittest.TestCase):
    def test_quote_found_in_the_article_keeps_its_marks(self):
        out, rep = fidelity.verify_quotes(md(APOLLO), [APOLLO_SRC])
        self.assertIn("'one part of one model’s training.'", out)
        self.assertIn("'highest-compute RL run to date'", out)
        self.assertEqual(rep["cut"] + rep["unquoted"], [])
        self.assertEqual(rep["checked"], 2)

    def test_spoken_quote_in_no_source_cuts_only_its_clause(self):
        out, rep = fidelity.verify_quotes(md(FALLON), [FALLON_SRC])
        self.assertNotIn("smell test", out)
        self.assertIn("Nvidia CEO Jensen Huang appeared before House Intelligence Committee in a classified hearing.",
                      out)
        self.assertIn("Howard Lutnick privately urged senators", out)
        self.assertNotIn("Rep. Howard Lutnick", out)            # "Rep." is not a sentence end
        self.assertEqual(len(rep["cut"]), 1)

    def test_a_linked_page_can_carry_the_quote(self):
        line = FALLON.replace("(TechCrunch AI)", "([TechCrunch AI](https://techcrunch.com/2026/12/11/jensen-huang-had-"
                              "another-bad-day-in-congress/))")
        out, rep = fidelity.verify_quotes(md(line), [FALLON_SRC], page=lambda u: "This doesn't pass the smell test")
        self.assertIn("'This doesn't pass the smell test'", out)
        self.assertEqual(rep["cut"], [])

    def test_unspoken_phrase_loses_its_marks_only(self):
        out, rep = fidelity.verify_quotes(md(AWS), [AWS_SRC])
        self.assertIn("includes Quick Docs, Sheets, Slides as Microsoft Office competitors", out)
        self.assertEqual(rep["cut"], [])
        self.assertEqual(len(rep["unquoted"]), 1)

    def test_analysis_and_short_terms_are_unquoted_not_cut(self):
        ev = ("- **Evidence check:** Reported. Nscale confirms pause; financing status and 'Nvidia austerity' cause "
              "unverified. Acquisition drop confirmed.")
        out, rep = fidelity.verify_quotes(md(ev), ["Nscale paused construction."])
        self.assertIn("financing status and Nvidia austerity cause unverified", out)
        self.assertEqual(rep["cut"], [])

    def test_apostrophes_are_not_quotes(self):
        line = ("- **What happened:** Howard Lutnick privately urged senators to blame Scott Bessent for oversight "
                "lapses allowing Nvidia chips' China shipments ahead of an upcoming hearing (Techmeme).")
        self.assertEqual(fidelity.spans(line), [])


class Figures(unittest.TestCase):
    def test_lead_figure_in_no_source_is_trimmed(self):
        out, rep = fidelity.figures(md(NOMA, section="Worth knowing"), [NOMA_SRC], page=lambda u: "")
        self.assertIn("- **Salesforce in talks to acquire Noma Security.** ([calcalistech.com", out)
        self.assertTrue(any(c.startswith("lead: $1.6B") for c in rep["cut"]))
        self.assertEqual(rep["flagged"], [])

    def test_lead_figure_in_the_cited_url_stays(self):
        out, rep = fidelity.figures(md(SONERA, section="Worth knowing"), [], page=lambda u: "")
        self.assertIn("Sonera raises $126M Series B from Silversmith.", out)
        self.assertEqual(rep["cut"], [])
        self.assertEqual(factcheck.slug_text("https://www.bloomberg.com/news/articles/2026-11-30/core-scientific-gets-1-1-"
                                             "billion-bridge-loan-for-data-centers").strip(),
                         "news articles 2026 11 30 core scientific gets 1.1 billion bridge loan for data centers")

    def test_figure_on_the_linked_page_stays(self):
        line = ("- **Core Scientific secures $1.1B bridge loan for data center buildout.** Core Scientific secured a "
                "$1.1B bridge loan to finance its data center buildout, citing elevated yields on AI debt narrowing "
                "long-term financing options. ([Yahoo](https://finance.yahoo.com/technology/ai/articles/core-"
                "scientific-gets-1-1-171133978.html))")
        page = "Core Scientific gets $1.1 billion bridge loan for data centers."
        out, rep = fidelity.figures(md(line, section="Worth knowing"), [], page=lambda u: page)
        self.assertIn("secured a $1.1B bridge loan", out)
        self.assertEqual(rep["cut"], [])
        self.assertTrue(any(s["how"] == "linked" for s in rep["sourced"]))

    def test_intro_is_its_own_unit(self):
        src = ["Exa runs a search engine designed for AI agents. AI search startup Exa raises $7B valuation round."]
        out, rep = factcheck.check(md(EXA, section="Worth knowing"), src, leads=True)
        self.assertIn("*Exa runs a search engine designed for AI agents", out)      # the intro stays
        self.assertNotIn("raised a $500M Series D round", out)                     # the untraced sentence goes
        self.assertIn("Exa raises $500M Series D", out)                             # the URL carries $500M

    def test_write_stage_flags_a_lead_without_trimming(self):
        out, rep = factcheck.check(md(NOMA, section="Worth knowing"), [NOMA_SRC])
        self.assertIn("for $1.6B–$1.7B", out)
        self.assertTrue(any(f.startswith("lead: $1.6B") for f in rep["flagged"]))

    def test_trim_figure(self):
        self.assertEqual(factcheck.trim_figure("Monzo raises $500M at $9.4B valuation, led by DE Shaw.", "$9.4B"),
                         "Monzo raises $500M, led by DE Shaw.")
        self.assertEqual(factcheck.trim_figure("Nord Quantique raises $34M Series A extension for qubit error "
                                               "correction.", "$34M"),
                         "Nord Quantique raises a Series A extension for qubit error correction.")
        self.assertEqual(factcheck.trim_figure("India leads Soket's $27M round after VCs doubted AI model ambitions.",
                                               "$27M"), "India leads Soket's round after VCs doubted AI model ambitions.")

    def test_headline_word_view_is_not_analysis(self):
        self.assertEqual(factcheck._where("openai previews its review tool", "worth knowing"), "worth knowing")
        self.assertEqual(factcheck._where("the market view", "must read"), "the market view")
        self.assertEqual(factcheck._where("our read", "must read"), "our read")


class Gate(unittest.TestCase):
    def test_gate_rewrites_the_draft_and_logs_each_cut(self):
        root = Path(tempfile.mkdtemp())
        day = "2026-12-12"
        (root / "briefings").mkdir()
        (root / "data" / "stories").mkdir(parents=True)
        (root / "data" / "raw" / day).mkdir(parents=True)
        (root / "briefings" / f"{day}.md").write_text(md(FALLON) + "\n## Worth knowing\n\n" + NOMA + "\n", "utf-8")
        (root / "data" / "stories" / f"{day}.jsonl").write_text(json.dumps({"stories": [
            {"headline": "Nvidia China chip lapse: Huang grilled, Lutnick reportedly blames Bessent", "ids": ["a"]},
            {"headline": "Salesforce in talks to acquire Noma Security", "ids": ["b"]}]}) + "\n", "utf-8")
        (root / "data" / "raw" / day / "items.jsonl").write_text(
            json.dumps({"id": "a", "title": "Jensen Huang had another bad day in Congress", "text": FALLON_SRC}) + "\n"
            + json.dumps({"id": "b", "title": NOMA_SRC, "text": ""}) + "\n", "utf-8")
        logged = []
        res = fidelity.gate(root, day, finder=None, log=logged.append)
        out = (root / "briefings" / f"{day}.md").read_text("utf-8")
        self.assertNotIn("smell test", out)
        self.assertNotIn("$1.6B", out)
        rec = json.loads((root / "data" / "audit" / f"{day}-fidelity.json").read_text("utf-8"))
        self.assertEqual(len(rec["quotes"]["cut"]), 1)
        self.assertEqual(rec["quotes"]["left"], [])
        self.assertTrue(any("$1.6B" in c for c in rec["figures"]["cut"]))
        self.assertTrue(res["changed"])
        self.assertTrue(any(m.startswith("fidelity gate: quote not in any source") for m in logged))
        self.assertEqual(fidelity.load(root, day)["day"], day)


class RunHook(unittest.TestCase):
    def test_run_applies_the_gate_and_the_headline_check_without_failing(self):
        import logging
        from unittest import mock

        import run
        root = Path(tempfile.mkdtemp())
        day = "2026-12-12"
        (root / "briefings").mkdir()
        (root / "briefings" / f"{day}.md").write_text(md(FALLON), "utf-8")
        rec = type("R", (), {"record": {"stages": {}}, "log": logging.getLogger("test-fidelity")})()
        with mock.patch.object(run, "ROOT", root), mock.patch.object(run, "factcheck_finder", return_value=None):
            run._fidelity(rec, {"analysis": {}}, day)
        w = rec.record["stages"]["write"]
        self.assertEqual(w["fidelity_gate"]["quotes_cut"], 1)            # no sources at all: the quote goes
        self.assertTrue(w["headline_check"]["unchecked"])                # no local model in tests: unchecked, not failed
        self.assertNotIn("smell test", (root / "briefings" / f"{day}.md").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
