"""Spoken-text gaps the 12-19 weekly critic heard (craft: delivery). Every input is a line copied verbatim from the
production scripts (briefings/2026-12-17/18/20.script.md, briefings/deepdives/2026-12-16.parts.json)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import deepdive, speech

TABLE = {"ARR": "[Ay](/ˈA/) R R", "API": "[Ay](/ˈA/) P I"}       # the production entries since 12-19


class RecurringRevenue(unittest.TestCase):
    def test_amount_then_arr_said_in_words(self):          # 12-17: "six hundred million dollars Ay R R"
        line = ("LawSites, Bob Ambrogi's publication, reported yesterday that Clio says it has passed $600M ARR. "
                "That's up from $500M in May.")
        out = speech.spoken(line, TABLE)
        self.assertIn("passed six hundred million dollars in annual recurring revenue. That's up from five hundred "
                      "million dollars in May.", out)
        self.assertNotIn("R R", out)

    def test_amount_arr_mid_sentence(self):
        line = ("For legal AI startups selling to smaller firms, there's now an incumbent claiming $50M ARR for its "
                "AI product.")
        self.assertIn("claiming fifty million dollars in annual recurring revenue for its AI product.",
                      speech.spoken(line, TABLE))

    def test_arr_alone_stays_letters(self):
        line = "The ARR figures are self-reported, though plausible."
        self.assertEqual(speech.spoken(line, TABLE), "The [Ay](/ˈA/) R R figures are self-reported, though plausible.")


class SubDollarPrices(unittest.TestCase):
    def test_three_decimal_price_in_cents(self):           # 12-18: "zero point one zero five dollars" x4
        line = "For a seed-stage app, routing routine work to Nano at $0.105 per million tokens could mean better margins."
        out = speech.spoken(line, TABLE)
        self.assertIn("Nano at ten point five cents per million tokens", out)
        self.assertNotIn("zero point", out)

    def test_range_under_a_dollar(self):
        line = ("At $0.105 to $0.60 per million tokens, resellers of mid-tier API access have less room on price.")
        out = speech.spoken(line, {}, phonemes=True)
        self.assertIn("At ten point five to sixty cents per million tokens", out)
        self.assertIn("mid-tier [Ay](/ˈA/) P I access", out)

    def test_cents_and_dollars_singular(self):
        self.assertEqual(speech.expand("$0.01"), "one cent")
        self.assertEqual(speech.expand("$1.20"), "one dollar twenty")
        self.assertEqual(speech.expand("$0.72"), "seventy-two cents")


class AAcronyms(unittest.TestCase):
    """The voicing paths (pronauto.finalize: briefing and dive; company) call spoken(..., phonemes=True)."""
    @unittest.skipUnless((Path(__file__).resolve().parent.parent / "pipeline" / "company.py").exists(),
                         "company.py is private (not in the public export)")
    def test_voicing_paths_ask_for_phonemes(self):
        root = Path(__file__).resolve().parent.parent
        for f in ("pipeline/pronauto.py", "pipeline/company.py"):   # takes.py: its tests mock spoken() with 2 args
            body = (root / f).read_text("utf-8")
            self.assertNotIn("speech.spoken(t, table)", body, f)
            self.assertNotIn("speech.spoken(s, table)", body, f)

    def test_no_bare_ay(self):                              # 12-19: bare "Ay" was read "eye" ("API" heard "I P I")
        line = ("For any startup that builds its own models with help from a closed API, the stakes are real.")
        out = speech.spoken(line, {}, phonemes=True)
        self.assertIn("a closed [Ay](/ˈA/) P I, the stakes", out)
        self.assertNotIn("Ay P", out.replace("[Ay](/ˈA/) P", ""))

    def test_plural_letter_phonemes(self):
        line = ("Open-weight model providers and second-source APIs may win the teams doing pretraining research.")
        self.assertIn("second-source [Ay](/ˈA/) P [Is](/ˈIz/) may", speech.spoken(line, {}, phonemes=True))
        self.assertIn("second-source Ay P Is may", speech.spoken(line, {}))        # the plain form, as before

    def test_letter_table_matches_pronreview(self):
        try:
            from pipeline import pronreview
            say = pronreview.Speaker()
        except Exception:  # noqa: BLE001 - misaki not installed here
            self.skipTest("misaki unavailable")
        for c, ph in speech.LETTER_PH.items():
            self.assertEqual(pronreview.letter_names(c, say), ph, c)
        self.assertEqual(speech.spell_a_acronyms("APIs", phonemes=True), pronreview.letter_entry("APIs", say))

    def test_techmeme_left_whole(self):                     # misaki reads it /tˈɛkmim/; the split is the table's
        line = "According to Techmeme, he expects rules on verifying chip location within weeks."
        self.assertIn("According to Techmeme,", speech.spoken(line, {}))


TITLE = "OpenAI's enterprise stall: are AI budgets shrinking or switching?"
PARTS = [["Opener", "x"],
         ["evidence~host", "Bella, start with the source. Everyone is quoting the Journal. What did it actually see, "
                           "and has OpenAI confirmed any of it?"],
         ["evidence~sceptic", "The Journal reported figures from internal documents it saw. OpenAI has not publicly "
                              "confirmed them."],
         ["Outro", "y"]]


class DailyDiveOpener(unittest.TestCase):
    """12-16 (a Wednesday) was revoiced after a fact-check choice and opened "the AI Briefing weekly deep dive"."""
    cfg = {"audio": {"host_name": "Michael", "deepdive_host": "Bella"}}

    def test_daily_with_interjections(self):
        first = deepdive.dive_opener("2026-12-16", TITLE, self.cfg, False, PARTS)
        self.assertIn("This is the AI Briefing deep dive for Wednesday, December 16", first)
        self.assertNotIn("weekly", first)
        self.assertTrue(first.endswith("Michael stays on to test the evidence."))

    def test_flagship_keeps_its_opener(self):
        self.assertIn("weekly deep dive", deepdive.dive_opener("2026-12-19", TITLE, self.cfg, True, PARTS))

    def test_revoice_daily_dive(self):
        root = Path(tempfile.mkdtemp())
        (root / deepdive.DIR).mkdir(parents=True)
        (root / "data").mkdir()
        (root / deepdive.DIR / "2026-12-16.parts.json").write_text(json.dumps({"title": TITLE, "parts": PARTS}))
        (root / deepdive.LOG).write_text(json.dumps({"day": "2026-12-16", "status": "published",
                                                     "interjections": 1}) + "\n")
        real = deepdive._render
        deepdive._render = lambda *a, **k: 12
        try:
            deepdive.revoice(root, self.cfg, "2026-12-16", log=lambda *a: None)
        finally:
            deepdive._render = real
        opener = json.loads((root / deepdive.DIR / "2026-12-16.parts.json").read_text())["parts"][0][1]
        self.assertNotIn("weekly", opener)
        self.assertIn("Michael stays on to test the evidence.", opener)


if __name__ == "__main__":
    unittest.main()
