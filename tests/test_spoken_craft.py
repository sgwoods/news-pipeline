"""Spoken craft (quality push 12-15, items 7-9): paragraph splitter, stock phrases and cold-open teaser, normaliser
gaps. Fixtures are real lines from the briefing and deep-dive scripts the 12-12 critic quoted."""
import json
import logging
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from pipeline import audio, quality, scriptcraft, speech

# briefings/2026-12-11.script.md, Story 1: the critic's "one 280-word block"
STORY_1211 = (
    "First story: Anthropic has graded its own risks, and two of the grades moved. Yesterday the lab published two "
    "updates to the Risk Report it released in August. The bigger change is AI R&D risk, which moved from 'low' to "
    "'uncertain'. Security, including theft of model weights, is what Anthropic describes as 'a central reason'. "
    "Misalignment risk stays rated 'low'. Back in August, Anthropic says, the evidence pointed to 'very low', and it "
    "chose the higher rating as a precaution. Then there is the operational change: its next frontier pretraining run "
    "is delayed to January. How well does this hold up? The evidence is mixed. These are self-assessed risk shifts "
    "with no outside verification. No evidence is shown for the self-improvement concerns or the weight-security "
    "worries. Our read is that a lab raising its own risk ratings is still a self-report. It reads as candour and as a "
    "signal of capability, with no evidence offered for either. The January delay is the one hard fact. There is a "
    "fair case the other way. Raising your own ratings while delaying a frontier run is a costly disclosure. On that "
    "reading, it fits internal evidence that automated research is moving faster than controls. Against that, higher "
    "risk ratings serve both Anthropic's safety brand and its capability story. What would decide it is whether "
    "Anthropic publishes the evidence behind the 'uncertain' rating for outsiders to check. Until then, we discount "
    "it: the claimant is the lab whose models are being rated. For early-stage companies, the practical point is the "
    "calendar. A startup whose roadmap assumes Anthropic's next frontier model now carries date risk, because "
    "pretraining has not started and is slated for January.")

# briefings/deepdives/2026-12-11.script.md, watch (under 90 words: left as written)
WATCH_1211 = (
    "Three things would settle this. First, named experts in four-dimensional topology could publish a review of the "
    "Khovanov argument, and someone outside OpenAI could reproduce a clean Lean build. Our guess is that the formal "
    "part could take weeks and the paper could take months.")

COLD_1211 = ("On today's AI Briefing. We think a lab raising its own risk ratings is still a self-report: it reads as "
             "candour and as a capability signal, with no evidence shown for either.")


def _script(day, cold, sections):
    return (f"# Spoken script · AI Briefing · {day}\n\n*~1 words*\n\n## Cold open\n\n{cold}\n\n"
            + "".join(f"## {n}\n\n{t}\n\n" for n, t in sections))


class Splitter(unittest.TestCase):
    def test_280_word_story_splits_at_the_beats(self):
        out = scriptcraft.split_paragraphs(STORY_1211)
        paras = out.split("\n\n")
        self.assertTrue(all(len(p.split()) <= scriptcraft.CAP for p in paras), [len(p.split()) for p in paras])
        self.assertGreaterEqual(len(paras), 4)
        starts = [p.split(".")[0] for p in paras]
        self.assertTrue(any(p.startswith("How well does this hold up?") for p in paras))
        self.assertTrue(any(s.startswith("Our read is") for s in starts))
        self.assertTrue(any(s.startswith("For early-stage companies") for s in starts))
        self.assertEqual(" ".join(out.split()), " ".join(STORY_1211.split()))      # not a word changed
        self.assertEqual(out, scriptcraft.split_paragraphs(STORY_1211))            # deterministic

    def test_short_paragraph_and_takes_left_alone(self):
        self.assertEqual(scriptcraft.split_paragraphs(WATCH_1211), WATCH_1211)
        take = ("steven_take", "Here's Steven's take. " + STORY_1211)
        self.assertEqual(scriptcraft.split_parts([take])[0], take)

    def test_no_split_after_abbreviation(self):
        s = scriptcraft.sentences("Microsoft's Brad Smith says AI agents are, in his words, \"beginning to "
                                  "communicate\" in a language humans don't understand. U.S. officials vs. OpenAI.")
        self.assertEqual(len(s), 2)

    def test_real_dive_blocks_come_out_under_the_cap(self):
        dive = " ".join([STORY_1211, STORY_1211])                                    # a 400-word dive block
        lens = scriptcraft.paragraph_lengths(scriptcraft.split_parts([("evidence", dive)]))
        self.assertTrue(max(lens) <= 90 and len(lens) >= 5, lens)

    def test_paragraph_break_is_a_longer_pause_in_kokoro(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not installed")
        calls = []

        def pipe(text, voice=None, speed=None, split_pattern=None):
            calls.append(text)
            yield None, None, np.ones(1000, dtype="float32")

        k = audio.Kokoro("am_michael")
        k._pipe = pipe
        with tempfile.TemporaryDirectory() as td:
            w = Path(td) / "x.wav"
            k.synth("First paragraph.\n\nSecond paragraph.", w)
            n = wave.open(str(w)).getnframes()
        self.assertEqual(calls, ["First paragraph.", "Second paragraph."])
        self.assertEqual(n, 2000 + int(24000 * 0.25) * 2 + int(24000 * (audio.PARA_PAUSE - 0.25)))
        self.assertGreater(audio.PARA_PAUSE, 0.25)


class StockPhrases(unittest.TestCase):
    def setUp(self):
        self.b = Path(tempfile.mkdtemp()) / "briefings"
        self.b.mkdir()
        # real lines: 12-08 / 12-09 cold opens, 12-09 quick hit, 12-11 intro and close
        (self.b / "2026-12-08.script.md").write_text(_script(
            "Tuesday, December 8, 2026",
            "On today's AI Briefing. We think the sealing ruling matters more than the dismissal motion.",
            [("Intro", "The main stories first, then a few quick hits."),
             ("Close", "One question worth asking in diligence this week: what runs if that slips a quarter?"),
             ("Outro", audio.outro_for({"_handoff": "AI science", "deepdive_host": "Bella"}))]))
        (self.b / "2026-12-09.script.md").write_text(_script(
            "Wednesday, December 9, 2026",
            "On today's AI Briefing. We think the sealing loss matters more than the dismissal motion.",
            [("Quick hits", "It adds embedded evaluators and enforcement to SB 53, with a 10^25 FLOP threshold. "
                            "It matters because these rules would reach directly into how labs train.")]))

    def test_hits_and_fixed_text(self):
        parts = scriptcraft.script_sections((self.b / "2026-12-08.script.md").read_text())
        hits = scriptcraft.stock_hits(parts)
        self.assertIn("matters more than", hits)
        self.assertIn("One question worth asking in diligence this week", hits)
        self.assertIn("The main stories first, then a few quick hits", hits)
        self.assertNotIn("Stay with me: right after this", hits)       # the fixed hand-off is not the model's line
        # "matters more than" counts in the cold open only
        self.assertEqual(scriptcraft.stock_hits([("Story 1", "The margin matters more than the headline.")]), [])

    def test_avoid_note_and_repeats(self):
        ph = scriptcraft.repeated_phrases(self.b, "2026-12-10")
        self.assertIn("It matters because", ph)
        note = scriptcraft.avoid_note(ph)
        self.assertIn('"matters more than"', note)
        self.assertEqual(scriptcraft.avoid_note([]), "")
        self.assertEqual(scriptcraft.repeated_phrases(self.b, "2026-12-01"), [])
        # 12-09 repeats 12-08's cold-open formula
        self.assertEqual(scriptcraft.stock_repeats(self.b, "2026-12-09"), (1, ["matters more than"]))
        self.assertEqual(scriptcraft.stock_repeats(self.b, "2026-12-10"), (None, []))

    def test_quality_check(self):
        root = self.b.parent
        (self.b / "2026-12-09.md").write_text("# AI Briefing · Wednesday, December 9, 2026\n" + " word" * 1000)
        (root / "data").mkdir()
        r = quality.score_day(root, {}, "2026-12-09")
        self.assertEqual(r["values"]["stock_phrases"], 1)
        self.assertFalse(next(c for c in r["checks"] if c["key"] == "stock_phrases")["ok"])
        self.assertTrue(json.loads((root / quality.DIR / "2026-12-09.json").read_text())["values"]["stock_phrase_list"])


# a lead story built from the real 12-11 Must read 1
MD = """# AI Briefing · Friday, December 11, 2026

**The day in brief.** Anthropic raises its own risk ratings. A question worth asking in diligence this week: what runs if that slips a quarter?

## Must read

### 1. Anthropic raises its AI R&D and misalignment risk ratings
**Anthropic** · primary source · [source](https://www.anthropic.com/news/risk-report-updates)

- **What happened:** AI R&D risk moved from 'low' to 'uncertain'. Next frontier pretraining is delayed to January (Anthropic).
- **Evidence check:** Mixed. Anthropic's self-assessed risk shifts lack external verification.
- **Our read:** We think a lab raising its own risk ratings is still a self-report: it reads as candour and as a capability signal, with no evidence shown for either.
"""


class Fake:
    label = "fake"

    def __init__(self, cold):
        self.cold, self.prompts = cold, []

    def complete_json(self, system, user, retries=1, max_tokens=None):
        import re
        self.prompts.append(user)
        if "<section id=" in user:
            ids = re.findall(r'<section id="(s\d+)"', user)
            return {"cold_open": self.cold, "sections": [{"id": i, "text": "Anthropic says the risk moved."} for i in ids]}
        return {"text": "Anthropic says the risk moved."}


class Teaser(unittest.TestCase):
    def build(self, cold):
        llm = Fake(cold)
        with mock.patch.object(scriptcraft, "repeated_phrases", return_value=["It matters because"]):
            audio.build_script(llm, MD, "sys", {"audio": {"format": "spec"}}, logging.getLogger("t"))
        return llm

    def test_teaser_is_the_cold_open(self):
        t = "Anthropic has raised its rating for AI R&D risk, and pushed its next frontier pretraining run to January."
        llm = self.build(t)
        self.assertEqual(audio.cold_open(MD), t)
        self.assertIn('"It matters because"', llm.prompts[0])          # the avoid list reaches the prompt
        self.assertIn('"cold_open"', llm.prompts[0])
        self.assertNotIn("{{avoid}}", llm.prompts[0])

    def test_verdict_teaser_falls_back(self):
        self.build(COLD_1211.replace("On today's AI Briefing. ", ""))
        self.assertTrue(audio.cold_open(MD).startswith("We think a lab"))   # the older line, as before
        self.assertIn("verdict", scriptcraft.teaser_problem("We think the sealing loss matters more than the dismissal motion."))
        self.assertIn("verdict", scriptcraft.teaser_problem("Its English figure is 4.39% WER, and that is overstated."))
        self.assertEqual(scriptcraft.teaser_problem("Can Anthropic's next frontier model still arrive in January?"), "")


class Normaliser(unittest.TestCase):
    """The lines the 12-12 critic heard voiced raw."""
    def say(self, s):
        return speech.spoken(s, {})

    def test_power(self):
        self.assertIn("with a ten to the twenty-fifth FLOP threshold",
                      self.say("It adds embedded evaluators and enforcement to SB 53, with a 10^25 FLOP threshold."))
        self.assertEqual(speech.ordinal_words(26), "twenty-sixth")
        self.assertEqual(speech.ordinal_words(20), "twentieth")

    def test_gigawatt_compound(self):
        self.assertIn("its eight-gigawatt Monarch campus",
                      self.say("TechCrunch reports that Nscale has paused construction at its 8-GW Monarch campus "
                               "in West Virginia."))
        self.assertIn("one point three eight gigawatts",
                      self.say("Nscale was to supply about a third of Monarch's initial 1.38GW to Anthropic."))

    def test_vla_wer_4d_rd(self):
        self.assertIn("the V A M versus V L A framing",
                      self.say("Numbers from the Audi tasks would tell us more than the VAM-versus-VLA framing."))
        self.assertIn("four point three nine percent word error rate", self.say("Its English figure is 4.39% WER."))
        self.assertIn("the smooth four D generalized Poincaré conjecture",
                      self.say("And OpenAI says its model disproved the smooth 4D generalized Poincaré conjecture."))
        self.assertIn("AI R and D work", self.say("It also says they lead 26% of its AI R&D work."))

    def test_dollars_usd(self):
        out = self.say("The company is two years old and has now raised more than $250M USD in total.")
        self.assertIn("two hundred fifty million dollars in total", out)
        self.assertNotIn("USD", out)

    def test_raw_take(self):
        # briefings/2026-12-10.spoken-takes.txt
        self.assertEqual(self.say("And Steven's take on the top of the day. pretraining is an ongoing challenge not a "
                                  "fading one as alignment, data quality and provenance and other concerns compound …"),
                         "And Steven's take on the top of the day. Pretraining is an ongoing challenge not a fading one "
                         "as alignment, data quality and provenance and other concerns compound.")
        self.assertEqual(self.say("Here's Steven's take. commitments so far ahead of revenue is wildly brittle … for the "
                                  "market obviously now"),
                         "Here's Steven's take. Commitments so far ahead of revenue is wildly brittle, for the market "
                         "obviously now")
        self.assertEqual(self.say("Steven's take on the quick hits. this one requires some thought"),
                         "Steven's take on the quick hits. This one requires some thought")

    def test_tidy_leaves_abbreviations_and_handles_long_ellipsis(self):
        # briefings/deepdives/2026-12-05 and 2026-12-15 (steven_take)
        self.assertEqual(speech.tidy("Amazon pitches Ergo as a U.S. model, not a Chinese one."),
                         "Amazon pitches Ergo as a U.S. model, not a Chinese one.")
        self.assertIn("and when, and how, what data is needed",
                      speech.tidy("with an eye to whats real and when, and how .... what data is needed"))

    def test_paragraphs_survive_speech(self):
        self.assertIn("\n\n", self.say(scriptcraft.split_paragraphs(STORY_1211)))


if __name__ == "__main__":
    unittest.main()
