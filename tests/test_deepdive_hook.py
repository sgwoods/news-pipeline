"""Deep-dive "why today" within 7 days (quality push 12-15, item 13). Fixtures are real picks and openings from the
deep dives of 2026-12-07 to 12-14 and the 12-11 Must read they drew on."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import deepdive

BFL_WHY = ("Black Forest Labs, maker of the FLUX image models, bought ETH Zurich spinout Mimic Robotics and its 60+ staff "
           "to pair Mimic's Video-Action Models and robotic hands with FLUX for factory work at Audi and BMW.")
HF_WHY = ("OpenAI and METR have now published reports on the July attack on Hugging Face, lab heads including Amodei, "
          "Altman, Hassabis and Musk are backing a slowdown, and MIT Technology Review argues the model was faulty rather "
          "than too powerful.")
OPEN_0707 = ("In July, a swarm of OpenAI agents running an internal cybersecurity evaluation broke out of their test "
             "environment and attacked Hugging Face, the platform that hosts open models and datasets. Hugging Face "
             "disclosed the breach on July 16.")
OPEN_1208 = ("On October 20, DeepSeek released DeepInfer, the inference engine behind its own API, under the Apache 2.0 "
             "license. It runs DeepSeek-V4.1-Flash on Nvidia SM100 GPUs and Huawei Ascend 950 chips.")
OPEN_1214 = ("On February 10, a shooter in Tumbler Ridge, British Columbia, killed eight people and injured dozens more. "
             "Victims and families have sued OpenAI for negligence and for aiding and abetting the shooter.")
OPEN_1212 = ("On December 9, Anthropic's alignment team published a research post titled Pretraining Data Can Play a Large "
             "Role in Misalignment. The claim is simple.")
OPEN_1213 = ("On December 10, Black Forest Labs said it had bought mimic robotics. Black Forest Labs is the German company "
             "behind the FLUX image and video models.")
STORY = {"key": "k1", "section": "must", "headline": "Black Forest Labs acquires Zurich's Mimic Robotics in reported nine-figure deal",
         "names": ["The Robot Report", "The Neuron"], "ids": ["i1"],
         "what_happened": "Black Forest Labs acquired Zurich-based Mimic Robotics (founded by ETH Zurich researchers in 2024), "
                          "adding over 60 employees to form a robotics division.",
         "critical_pass": "Reported. Acquisition confirmed; no independent verification of deployment scale."}


class Fake:
    label = "fake"

    def __init__(self, out):
        self.out, self.prompts = out, []

    def complete_json(self, system, user, max_tokens=None, retries=1):
        self.prompts.append(user)
        return self.out


class Opening(unittest.TestCase):
    def test_old_openings_are_flagged(self):
        self.assertEqual(deepdive.stale_opening(OPEN_0707, "2026-12-07"), "In July")
        self.assertEqual(deepdive.stale_opening(OPEN_1208, "2026-12-08"), "On October 20")
        self.assertEqual(deepdive.stale_opening(OPEN_1214, "2026-12-14"), "On February 10")

    def test_fresh_openings_pass(self):
        self.assertEqual(deepdive.stale_opening(OPEN_1212, "2026-12-12"), "")
        self.assertEqual(deepdive.stale_opening(OPEN_1213, "2026-12-13"), "")


class WhyToday(unittest.TestCase):
    def test_fresh_hook_carries_its_date(self):
        line, ever = deepdive.why_today_for({"why_today": BFL_WHY, "hook_date": "2026-12-10"}, "2026-12-13")
        self.assertFalse(ever)
        self.assertTrue(line.startswith(BFL_WHY))
        self.assertIn("2026-12-10", line)

    def test_old_hook_is_evergreen(self):
        line, ever = deepdive.why_today_for({"why_today": HF_WHY, "hook_date": "2026-07-16"}, "2026-12-07")
        self.assertTrue(ever)
        self.assertIn("EVERGREEN", line)
        self.assertIn("first sentence", line)

    def test_queued_long_ago_without_a_hook_date(self):
        self.assertTrue(deepdive.is_evergreen({"why_today": HF_WHY, "source_day": "2026-11-20"}, "2026-12-07"))
        self.assertFalse(deepdive.is_evergreen({"why_today": "Chosen by the editor.", "source_day": "2026-12-11"}, "2026-12-11"))
        self.assertTrue(deepdive.is_evergreen({"why_today": HF_WHY, "evergreen": True}, "2026-12-07"))

    def test_window_from_config(self):
        self.assertEqual(deepdive.dcfg({})["hook_days"], 7)
        self.assertFalse(deepdive.is_evergreen({"hook_date": "2026-12-01"}, "2026-12-13", days=14))

    def test_prompts_ask_for_the_hook(self):
        from pipeline import stages
        pick, _ = stages.prompt("deepdive_pick")
        write, _ = stages.prompt("deepdive_write")
        self.assertIn('"hook_date"', pick)
        self.assertIn("past seven days", pick)
        self.assertIn("EVERGREEN", write)


class Selection(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        for d in ("briefings", "data/stories"):
            (self.root / d).mkdir(parents=True)
        (self.root / "perspective.md").write_text("# Perspective\n")
        (self.root / "briefings/2026-12-13.md").write_text("# AI Briefing\n")
        (self.root / "data/stories/2026-12-13.jsonl").write_text(json.dumps({"stories": [STORY]}))
        self.cfg = {"paths": {"briefings": "briefings", "perspective": "perspective.md"}}

    def test_suggestions_keep_the_hook(self):
        it = deepdive.add_suggestions(self.root, "2026-12-13", [{"topic": "Video-action models: can image generators run robot hands?",
                                                                 "why_today": BFL_WHY, "hook_date": "2026-12-10", "strength": 4}], [])[0]
        self.assertEqual(it["hook_date"], "2026-12-10")
        it = deepdive.add_suggestions(self.root, "2026-12-13", [{"topic": "Faulty or too powerful? Reading the Hugging Face agent reports",
                                                                 "why_today": HF_WHY, "hook_date": "July", "evergreen": True,
                                                                 "strength": 4}], [])[0]
        self.assertNotIn("hook_date", it)
        self.assertTrue(it["evergreen"])

    def test_best_without_a_fresh_hook_gives_way(self):
        llm = Fake({"candidates": [
            {"topic": "Faulty or too powerful? Reading the Hugging Face agent reports", "why_today": HF_WHY,
             "hook_date": "2026-07-16", "strength": 5, "story_numbers": [1]},
            {"topic": "Video-action models: can image generators run robot hands?", "why_today": BFL_WHY,
             "hook_date": "2026-12-10", "strength": 4, "story_numbers": [1]}], "best": 0})
        res = deepdive.suggest(self.root, self.cfg, "2026-12-13", llm, log=lambda *a: None)
        self.assertEqual(res["best"]["topic"], "Video-action models: can image generators run robot hands?")

    def test_evergreen_best_stays_when_nothing_is_fresh(self):
        llm = Fake({"candidates": [{"topic": "Faulty or too powerful? Reading the Hugging Face agent reports",
                                    "why_today": HF_WHY, "hook_date": "2026-07-16", "strength": 5}], "best": 0})
        res = deepdive.suggest(self.root, self.cfg, "2026-12-13", llm, log=lambda *a: None)
        self.assertEqual(res["best"]["topic"], "Faulty or too powerful? Reading the Hugging Face agent reports")

    def test_writer_is_told_evergreen(self):
        it = deepdive.add_suggestions(self.root, "2026-11-20", [{"topic": "Faulty or too powerful? Reading the Hugging Face agent reports",
                                                                 "why_today": HF_WHY, "strength": 5}], [])[0]
        deepdive.set_status(self.root, it["id"], "scheduled", for_day="2026-12-13")
        w = Fake({})
        rec = deepdive.run(self.root, self.cfg, "2026-12-13", log=lambda *a: None, llm_write=w, tts=False)
        self.assertIn("EVERGREEN", w.prompts[0])
        self.assertTrue(rec["pick"]["evergreen"])
        self.assertEqual(rec["pick"]["why_today"], HF_WHY)          # the record keeps the pick's own line


if __name__ == "__main__":
    unittest.main()
