"""Repeated figures said shorter after their first mention, in the spoken script only (weekly critic 12-19, 6B).

Every fixture line is copied verbatim from a production script (briefings/2026-12-15/16/17/19.script.md)."""
import unittest

from pipeline import numround, pronauto, speech

# briefings/2026-12-16.script.md
COLD_1216 = ("On today's AI Briefing. A worm that rewrites the files coding agents obey has reached 385 repositories, "
             "spreading without a single developer doing anything. So who checks what the agents read?")
S1_A_1216 = ("By the firm's count, it has infected 385 repositories across 50 accounts. And it spreads through shared "
             "repositories with no developer doing anything. That is the new part.")
S1_B_1216 = ("What would settle it is outside researchers reproducing the spread and confirming those 385 "
             "repositories.")
# briefings/2026-12-15.script.md
COLD_1215 = ("On today's AI Briefing. We think 'fully funded' means Oracle has moved leverage onto counterparties, not "
             "removed it: $45B of customer hardware and $25B of vendor financing are debt by another name.")
S1_1215 = "That is $40B of customer prepayments and $45B of hardware that customers supply themselves."
CLOSE_1215 = ("And one to watch: who is supplying Oracle's $45B of customer hardware and $25B of vendor financing, and "
              "on what terms?")
# briefings/2026-12-17.script.md
ARR_A = "Clio also says its AI product, Clio Work, went from zero to $50M ARR since launching last year."
ARR_B = "If the $50M figure is right, Clio Work shows what an installed base can do for an AI product."
ARR_C = ("For legal AI startups selling to smaller firms, there's now an incumbent claiming $50M ARR for its AI "
         "product.")
AV_A = "This year they rebounded to $18.7B, driven largely by Waymo's $16B round."
AV_B = "Defense at about $16B and autonomous vehicles at $18.7B show buyers and governments ready to pay at scale."
# briefings/2026-12-19.script.md
PRICE_A = "Latent Space estimates input audio at $7.50/hour for the new model."
PRICE_B = "A voice-agent startup reselling a frontier model by the minute now faces a stated $7.50 per hour reference cost."
YEAR_A = "Alongside it, two major banks are modelling $1T in annual revenue by 2031."
THAT_1219 = "So we lean against taking that $1T at face value."
INTRO_1219 = ("Today, Anthropic is reportedly valued at more than $2T, and the banks behind its IPO are modelling $1T in "
              "annual revenue by 2031.")


def short(parts):
    return numround.shorten(parts)[0]


class Rounding(unittest.TestCase):
    def test_first_mention_exact_later_rounded(self):
        out = short([("Story 1", S1_A_1216 + " " + S1_B_1216)])[0][1]
        self.assertIn("infected 385 repositories", out)
        self.assertIn("confirming those nearly 400 repositories.", out)
        self.assertIn("nearly four hundred repositories", speech.expand(out))

    def test_each_story_is_its_own_scope(self):
        out = short([("Cold open", COLD_1216), ("Story 1", S1_A_1216), ("Story 2", S1_B_1216)])
        self.assertEqual(out[0][1], COLD_1216)
        self.assertEqual(out[1][1], S1_A_1216)                 # a story's first mention is exact
        self.assertEqual(out[2][1], S1_B_1216)

    def test_frame_sections_share_one_scope(self):
        out = short([("Cold open", COLD_1216), ("Intro", S1_A_1216)])
        self.assertIn("infected nearly 400 repositories", out[1][1])

    def test_round_figure_twice_is_left_alone(self):
        parts = [("Story 1", AV_A + " " + AV_B)]
        out = short(parts)[0][1]
        self.assertIn("Defense at about $16B", out)            # hedged, and only twice
        self.assertIn("autonomous vehicles at nearly $19B", out)

    def test_round_figure_three_times_loses_its_currency(self):
        parts = [("Cold open", COLD_1215), ("Story 1", S1_1215), ("Close", CLOSE_1215)]
        out, changes = numround.shorten(parts)
        self.assertEqual(out[0][1], COLD_1215)
        self.assertEqual(out[1][1], S1_1215)                    # first in its story
        self.assertIn("Oracle's 45 billion of customer hardware", out[2][1])
        self.assertIn("forty-five billion of customer hardware", speech.expand(out[2][1]))
        self.assertIn(("Close", "$45B", "45 billion"), changes)

    def test_round_figure_after_that(self):
        out = short([("Intro", INTRO_1219), ("Story 1", YEAR_A + " " + THAT_1219)])
        self.assertIn("modelling $1T in annual revenue by 2031", out[1][1])     # first in its story
        self.assertIn("taking that 1 trillion at face value", out[1][1])
        self.assertIn("that one trillion at face value", speech.expand(out[1][1]))
        self.assertIn("more than $2T", out[0][1])
        self.assertIn("by 2031", out[1][1])                                   # the year is untouched

    def test_arr_and_prices_stay(self):
        out = short([("Story 4", " ".join([ARR_A, ARR_B, ARR_C]))])[0][1]
        self.assertIn("claiming $50M ARR", out)                # speech.recurring still sees it
        out = short([("Story 3", PRICE_A + " " + PRICE_B)])[0][1]
        self.assertIn("stated $7.50 per hour", out)

    def test_takes_untouched_and_not_counted(self):
        parts = [("Story 1", S1_A_1216), ("steven_take", S1_B_1216)]
        self.assertEqual(short(parts), parts)
        self.assertEqual(numround.figure_repeats(parts)["repeats"], 0)

    def test_metric(self):
        parts = [("Story 1", S1_A_1216 + " " + S1_B_1216)]
        self.assertEqual(numround.figure_repeats(parts)["repeats"], 1)
        self.assertEqual(numround.figure_repeats(short(parts))["repeats"], 0)

    def test_rounding_helper(self):
        self.assertEqual(str(numround._round("385")), "4E+2")
        self.assertEqual(str(numround._round("18.7")), "19")
        self.assertIsNone(numround._round("45"))               # already round

    def test_finalize_hook_and_switch(self):
        parts = [("Story 1", S1_A_1216 + " " + S1_B_1216)]
        self.assertIn("nearly 400", pronauto.rounded({}, parts, log=lambda *_: None)[0][1])
        self.assertEqual(pronauto.rounded({"audio": {"round_repeats": False}}, parts), parts)


if __name__ == "__main__":
    unittest.main()
