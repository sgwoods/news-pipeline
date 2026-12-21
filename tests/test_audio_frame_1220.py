"""Weekly critic 12-19, suggestions 5 and 7 (craft: repetition and clarity): the fixed lines rotate by day, a cold
open that the intro repeats is dropped, and the spoken story order puts why it matters before the caveats.
Fixtures are real lines from the production scripts (briefings/2026-12-17/18/19.script.md)."""
import datetime as dt
import unittest
from pathlib import Path

from pipeline import audio, scriptcraft

# briefings/2026-12-19.md, verbatim lines (title, Must read 1)
MD_1219 = "# AI Briefing · Saturday, December 19, 2026\n\n## Must read\n\n### 1. Anthropic passes $2T market cap; underwriters project $1T revenue by 2031\n**TechCrunch AI · Techmeme** · 2 reports · [source](https://techcrunch.com/2026/12/18/anthropic-wants-to-pace-ai-development-wall-street-is-betting-on-acceleration/)\n\n- **Evidence check:** Reported. The $1T revenue forecast is a projection by underwriters; the $400B compute spend model is Wells Fargo's estimate. The stock surge and market cap are factual but not verified against actual trading data.\n- **Our read:** We think the $1T figure is a sales case from the IPO's own underwriters, not a forecast. The number worth tracking is revenue against Wells Fargo's own $400B-a-year compute model. *(House view: Weigh the claim by the claimant)*\n- **For early-stage:** Seed apps priced per token on a single lab's API carry concentration risk if a newly public Anthropic reprices to close a $400B compute gap.\n"

# briefings/2026-12-19.script.md, verbatim
COLD_1219 = ("Anthropic is reportedly worth more than $2T after a 12.78% jump in a single day. The banks that took it "
             "public say revenue could reach $1T by 2031.")
INTRO_1219 = ("This is the AI Briefing for Saturday, December 19. I'm Michael. Like everything here, this briefing is "
              "written and read by AI, from public sources. Today, Anthropic is reportedly valued at more than $2T, and "
              "the banks behind its IPO are modelling $1T in annual revenue by 2031. One of those same banks also models "
              "$400B a year in compute spend.")
# briefings/2026-12-17.script.md, verbatim: 140 comes back, but only in the intro's third sentence
COLD_1217 = ("Google says a new AI model helped its Chrome team find 140 Chromium vulnerabilities nobody knew existed. "
             "The question is whether anyone outside Google can confirm it.")
INTRO_1217 = ("This is the AI Briefing for Thursday, December 17. I'm Michael. Like everything here, this briefing is "
              "written and read by AI, from public sources. Today: a security model from Google, sworn testimony about "
              "two frontier labs, a record year for robotics money, and a legal software company posting big AI "
              "numbers. Google has launched Gemini Titanium, a model built for cybersecurity work. It says its Chrome "
              "team used it to find 140 previously unknown Chromium vulnerabilities.")
# briefings/2026-12-18.script.md, verbatim: no figures in the teaser
COLD_1218 = ("The US Commerce Secretary wants export-restricted chips that reach China to be bricked remotely. He expects "
             "rules on where chips are located within weeks.")


def days(start="2026-12-13", n=14):
    d0 = dt.date.fromisoformat(start)
    return [(d0 + dt.timedelta(days=k)).isoformat() for k in range(n)]


class Rotation(unittest.TestCase):
    def test_pools_are_small_and_distinct(self):
        for pool in (audio.DISCLOSURES, audio.OUTROS, audio.HANDOFFS):
            self.assertTrue(6 <= len(pool) <= 8)
            self.assertEqual(len(set(pool)), len(pool))

    def test_no_repeat_within_seven_days(self):
        for pool in (audio.DISCLOSURES, audio.OUTROS, audio.HANDOFFS):
            picks = [audio.rotate(pool, d) for d in days()]
            for i in range(len(picks)):
                window = picks[i:i + 7]
                self.assertEqual(len(set(window)), len(window))

    def test_deterministic_and_default(self):
        self.assertEqual(audio.rotate(audio.OUTROS, "2026-12-19"), audio.rotate(audio.OUTROS, "2026-12-19"))
        self.assertEqual(audio.rotate(audio.OUTROS, ""), audio.OUTRO)
        self.assertEqual(audio.rotate(audio.OUTROS, "not a day"), audio.OUTRO)

    def test_every_opener_keeps_the_disclosure(self):
        seen = set()
        for d in days():
            title = "AI Briefing · " + dt.date.fromisoformat(d).strftime("%A, %B %-d, %Y")
            op = audio.opener(title, {"host_name": "Michael"})
            day = dt.date.fromisoformat(d).strftime("%A, %B %-d")
            self.assertTrue(op.startswith(f"This is the AI Briefing for {day}. I'm Michael. "))
            self.assertIn("written and read by AI", op)
            self.assertIn("public sources", op)
            seen.add(op.split("I'm Michael. ", 1)[1])
        self.assertEqual(len(seen), len(audio.DISCLOSURES))

    def test_every_handoff_still_joins_the_dive(self):
        for d in days():                          # deepdive.make_podcast looks for this phrase
            t = audio.outro_for({"_handoff": "AI science", "deepdive_host": "Bella"}, d)
            self.assertIn("Bella takes you through today's deep dive, on AI science", t)
            self.assertIn("show notes", t)
        for d in days():
            t = audio.outro_for({}, d)
            self.assertNotIn("deep dive, on", t)
            self.assertIn("show notes", t)
            self.assertIn("AI Briefing web page", t)

    def test_stay_with_me_is_not_daily(self):
        outs = [audio.outro_for({"_handoff": "AI science", "deepdive_host": "Bella"}, d) for d in days(n=7)]
        self.assertLessEqual(sum("Stay with me" in o for o in outs), 1)

    def test_fixed_text_is_not_counted_as_the_models(self):
        for d in days(n=8):
            title = "AI Briefing · " + dt.date.fromisoformat(d).strftime("%A, %B %-d, %Y")
            parts = [("Cold open", f"On today's AI Briefing. {COLD_1218}"),
                     ("Intro", audio.opener(title, {"host_name": "Michael"}) + " Washington is weighing a kill switch for AI chips.")]
            text = " ".join(t for _, t in scriptcraft._model_text(parts))
            self.assertNotIn("AI Briefing", text)
            self.assertNotIn("written and read by AI", text)
            self.assertIn("Washington is weighing a kill switch", text)


class ColdOpenRepeat(unittest.TestCase):
    def test_1219_cold_open_is_dropped(self):
        rep = audio.cold_open_repeats(COLD_1219, [("Intro", INTRO_1219)])
        self.assertIn("$2T", rep)
        self.assertIn("$1T", rep)
        self.assertNotIn("2031", rep)             # a year alone is not a figure

    def test_figure_later_in_the_intro_is_fine(self):
        self.assertEqual(audio.cold_open_repeats(COLD_1217, [("Intro", INTRO_1217)]), [])

    def test_teaser_without_figures_is_kept(self):
        self.assertEqual(audio.cold_open_repeats(COLD_1218, [("Intro", INTRO_1217)]), [])

    def test_intro_lead_skips_the_opener(self):
        self.assertTrue(audio.intro_lead([("Intro", INTRO_1219)]).startswith("Today, Anthropic is reportedly valued"))

    def test_run_py_drops_it(self):
        src = (Path(__file__).resolve().parent.parent / "run.py").read_text("utf-8")
        self.assertIn("audio.cold_open_repeats(cold, parts)", src)


class StoryOrder(unittest.TestCase):
    def test_episode_prompt_orders_the_story(self):
        tmpl, _ = audio.prompt("script_episode")
        line = next(ln for ln in tmpl.splitlines() if ln.startswith("- Main stories, in this order"))
        order = ["what happened", "investors or builders", "how well it holds up", "our view", "early-stage"]
        pos = [line.index(k) for k in order]
        self.assertEqual(pos, sorted(pos))

    def test_spec_plan_role_orders_the_story(self):
        md = MD_1219
        b = audio.parse_briefing(md)
        if not b["stories"]:
            self.skipTest("fixture did not parse as a story")
        plan = audio._plan_spec(b, {"audio": {}})
        role = next(r for n, _, _, r in plan if n == "Story 1")
        order = ["what happened", "investors or builders", "how well it holds up", "our view", "early-stage"]
        pos = [role.index(k) for k in order]
        self.assertEqual(pos, sorted(pos))


if __name__ == "__main__":
    unittest.main()
