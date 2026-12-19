"""The write-time claim check (pipeline/claimcheck.py, experiments 2026-12-17): the top section and What happened
are checked against their own sources before the edition is assembled, and an unsupported part is rewritten (under
the pre-send check's guards) or dropped. Analysis lines (Our read, the case lines, Our lean, For early-stage, the
other-lens views) are checked only for their specifics, act only on "partly" or "contradicted", and are only narrowed,
never rewritten to another point or dropped. Text below is from the published 2026-12-17 edition."""
import unittest
from pathlib import Path

import yaml

from pipeline import claimcheck

URL = ("https://www.lawnext.com/2026/12/clio-reaches-600m-in-arr-up-20-in-seven-months-exceeding-harvey-legora-and-"
       "other-legal-tech-leaders.html")
HEAD = "Clio surpasses $600M ARR with 20% growth in seven months"
WHAT = ("- **What happened:** Clio says it passed $600M ARR, up from $500M in May, and that Clio Work went from zero to "
        "$50M ARR since launching last year. Beating Harvey and Legora rests on Clio's claim and a ChatGPT query.")
OUR = ("- **Our read:** We think Clio Work's reported $50M ARR in about a year shows what an installed base can do for an "
       "AI product. The figures are Clio's own, and the comparison with Harvey and Legora is unsupported.")
EARLY = ("- **For early-stage:** Legal AI startups selling to smaller firms now face an incumbent claiming $50M ARR for "
         "its AI product, so customer acquisition cost becomes the number to check.")
TOP = (f"- **Clio reports $600M ARR.** Clio says ARR rose from $500M in May and Clio Work reached $50M. Its "
       f"lead-over-rivals claim rests on a ChatGPT query. [1]({URL})")
MD = f"""# AI Briefing

## Today in 30 seconds

{TOP}

## Must read

### 1. {HEAD}

{WHAT}
- **Evidence check:** Mixed. ARR figure is self-reported but plausible.
{OUR}
{EARLY}
- **Sources:** [LawSites]({URL})

## Worth knowing
"""
SRC = ("Clio says it passed $600M ARR, up from $500M in May, and that Clio Work went from zero to $50M ARR since "
       "launching last year.")
STORIES = [{"headline": HEAD, "ids": ["28c4cdea32da80f2"]}]


class Fake:
    """Judges a sentence naming Harvey or ChatGPT as not found (and one in self.wrong as contradicted); answers a
    rewrite request with self.line."""
    label = "fake"

    def __init__(self, line="", wrong=()):
        self.line, self.wrong, self.asked = line, wrong, []

    def complete_json(self, system, user, max_tokens=0):
        self.asked.append(user)
        if "THE LINE" in user:
            return {"line": self.line}
        out = []
        for blk in user.split("CLAIM ")[1:]:
            n = int(blk.split(" ", 1)[0])
            claim = blk.split("SOURCE EXCERPTS")[0]
            if any(w in claim for w in self.wrong):
                out.append({"n": n, "verdict": "contradicted", "why": "the sources give another figure"})
                continue
            bad = "Harvey" in claim or "ChatGPT" in claim
            out.append({"n": n, "verdict": "not found" if bad else "supported", "why": "not in the sources" if bad else ""})
        return {"checks": out}

    def rewrites(self):
        return [u for u in self.asked if "THE LINE" in u]


def corpus(_ids):
    return [SRC]


class Claims(unittest.TestCase):
    def test_lines_and_opinions(self):
        cl = claimcheck.claims(MD, STORIES)
        texts = [c["text"] for c in cl]
        self.assertTrue(any(t.startswith("Clio says it passed $600M ARR") for t in texts))       # What happened
        self.assertTrue(any(t.startswith("The figures are Clio's own") for t in texts))         # Our read, factual
        self.assertFalse(any(t.startswith("We think") for t in texts))                          # opinion: not a claim
        self.assertTrue(any(c["line"] == TOP for c in cl))                                      # the top section
        self.assertFalse(any("Evidence check" in c["line"] for c in cl))

    def test_analysis_lines_by_section(self):
        cl = claimcheck.claims(MD, STORIES)
        self.assertEqual({c["section"] for c in cl if c["line"] == EARLY}, {"early"})
        self.assertEqual({c["section"] for c in cl if c["line"] == OUR}, {"our_read"})
        self.assertEqual(cl[0]["section"], "what_happened")                                     # facts first

    def test_specific(self):
        self.assertTrue(claimcheck.specific("Defense at about $16B and AVs at $18.7B show buyers and governments "
                                            "ready to pay at scale."))
        self.assertTrue(claimcheck.specific("The figures are Clio's own, and the comparison with Harvey and Legora "
                                            "is unsupported."))
        self.assertFalse(claimcheck.specific("Defenders who adopt it first gain a real edge."))
        self.assertFalse(claimcheck.specific("Exits often trail deployment, and this capital may be early, not wrong."))

    def test_sections_choose_lines(self):
        cl = claimcheck.claims(MD, STORIES, sections=("our_read",))
        self.assertTrue(cl and all(c["line"] == OUR for c in cl))


class Apply(unittest.TestCase):
    def test_rewrite_taken(self):
        new = "- **What happened:** Clio says it passed $600M ARR, up from $500M in May, and that Clio Work reached $50M ARR."
        md, rep = claimcheck.apply(MD, STORIES, corpus, Fake(new), "sys", log=lambda *a: None, sections=("what_happened",))
        self.assertIn(new, md)
        self.assertNotIn(WHAT, md)
        self.assertEqual(len(rep["rewritten"]), 1)

    def test_bad_rewrite_drops_the_sentence(self):
        added = "- **What happened:** Clio says it passed $700M ARR."              # a figure the sources don't have
        md, rep = claimcheck.apply(MD, STORIES, corpus, Fake(added), "sys", log=lambda *a: None,
                                   sections=("what_happened",))
        self.assertNotIn(added, md)
        self.assertIn("- **What happened:** Clio says it passed $600M ARR, up from $500M in May", md)
        self.assertNotIn("Beating Harvey and Legora", md)
        self.assertEqual(len(rep["dropped"]), 1)

    def test_sentence_with_the_link_is_kept(self):
        md, rep = claimcheck.apply(MD, STORIES, corpus, Fake(""), "sys", log=lambda *a: None, sections=("top",))
        self.assertIn(URL, md.split("## Must read")[0])
        self.assertTrue(rep["kept"])

    def test_model_failure_leaves_the_text(self):
        class Down(Fake):
            def complete_json(self, *a, **k):
                raise RuntimeError("down")
        md, rep = claimcheck.apply(MD, STORIES, corpus, Down(), "sys", log=lambda *a: None)
        self.assertEqual(md, MD)
        self.assertEqual(rep["bad"], 0)


NARROW = ("- **For early-stage:** Legal AI startups selling to smaller firms now face an incumbent with its own AI "
          "product, so customer acquisition cost becomes the number to check.")
SWAP = "- **For early-stage:** Customer acquisition cost is the number to check for legal AI startups."


class Analysis(unittest.TestCase):
    def test_not_found_is_left_alone(self):
        fake = Fake("- **Our read:** We think Clio Work's reported $50M ARR in about a year shows what an installed base "
                    "can do for an AI product.")
        md, rep = claimcheck.apply(MD, STORIES, corpus, fake, "sys", log=lambda *a: None, sections=("our_read",))
        self.assertEqual(md, MD)
        self.assertEqual(fake.rewrites(), [])
        self.assertEqual(rep["bad"], 0)
        self.assertEqual(rep["analysis_not_found"], 1)

    def test_contradicted_specific_is_narrowed(self):
        fake = Fake(NARROW, wrong=("$50M ARR for its AI product",))
        md, rep = claimcheck.apply(MD, STORIES, corpus, fake, "sys", log=lambda *a: None, sections=("early",))
        self.assertIn(NARROW, md)
        self.assertNotIn(EARLY, md)
        self.assertEqual(len(rep["narrowed"]), 1)
        self.assertIn("claiming $50M ARR", fake.rewrites()[0])                 # the narrow prompt names the specific
        self.assertIn("Change only that specific", fake.rewrites()[0])

    def test_a_different_point_is_refused_and_nothing_dropped(self):
        fake = Fake(SWAP, wrong=("$50M ARR for its AI product",))
        md, rep = claimcheck.apply(MD, STORIES, corpus, fake, "sys", log=lambda *a: None, sections=("early",))
        self.assertEqual(md, MD)
        self.assertEqual(rep["narrowed"], [])
        self.assertEqual(rep["dropped"], [])
        self.assertEqual(len(rep["kept"]), 1)

    def test_narrowed(self):
        self.assertTrue(claimcheck.narrowed(EARLY, NARROW))
        self.assertFalse(claimcheck.narrowed(EARLY, SWAP))
        self.assertFalse(claimcheck.narrowed(EARLY, EARLY[:-1] + ", and Clio Work's growth shows what an installed "
                                                                 "base can do."))     # longer: a point added


@unittest.skipUnless((Path(__file__).resolve().parent.parent / "config.yaml").exists(),
                     "config.yaml is private (not in the public export)")
class Config(unittest.TestCase):
    def test_on(self):                    # Steven 12-18: "do as you recommend" (on, changes listed in the takes email)
        cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yaml").read_text("utf-8"))
        self.assertIs(cfg["analysis"].get("claim_check"), True)


if __name__ == "__main__":
    unittest.main()
