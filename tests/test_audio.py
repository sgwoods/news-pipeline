import logging
import unittest

from pipeline import audio

MD = """# AI Briefing · Monday, October 5, 2026

**The day in brief.** Agent security went legal.

## Top of mind

- **Lead.** Text. [1](https://x.com/a)

## Must read

### 1. OpenAI pauses training
**The Batch · Gary Marcus** · 2 sources · [source](https://x.com/a)

- **What happened:** OpenAI paused training ([The Batch](https://x.com/a)).
- **Critical pass:** Pause is reported; details thin.
- **Editor's view:** Ask about containment.
- **Sources:** [The Batch: x](https://x.com/a) · [Marcus: y](https://x.com/b)

## Worth knowing

- **2. DeepSeek cuts prices.** Half price off-peak. ([The Batch (DeepLearning.AI)](https://x.com/c), [Willison](https://x.com/d))
"""


class Fake:
    label = "fake"

    def __init__(self):
        self.prompts = []

    def complete_json(self, system, user, retries=1, max_tokens=None):
        self.prompts.append(user)
        return {"text": "Spoken text. See https://x.com/a for more."}


class TestAudio(unittest.TestCase):
    def test_parse(self):
        b = audio.parse_briefing(MD)
        self.assertEqual(b["title"], "AI Briefing · Monday, October 5, 2026")
        self.assertEqual(b["day_in_brief"], "Agent security went legal.")
        s = b["stories"][0]
        self.assertEqual(s["headline"], "OpenAI pauses training")
        self.assertEqual(s["What happened"], "OpenAI paused training (The Batch).")
        self.assertNotIn("Sources", s)
        self.assertEqual(b["worth"], ["DeepSeek cuts prices. Half price off-peak."])

    def test_script_sections_and_no_urls(self):
        llm = Fake()
        parts, _, errs = audio.build_script(llm, MD, "sys", {"audio": {"minutes": 5}}, logging.getLogger("t"))
        self.assertEqual([p[0] for p in parts], ["Intro", "Story 1", "Worth knowing", "Outro"])
        self.assertTrue(all("http" not in t for _, t in parts))
        # one call writes the whole episode; this fake returns no sections, so each section is then written alone
        self.assertIn("<section id=", llm.prompts[0])
        self.assertIn("Critical pass", llm.prompts[0])
        self.assertTrue(all("https://" not in p for p in llm.prompts))
        self.assertTrue(parts[0][1].startswith("This is the AI Briefing for Monday, October 5."))
        md = audio.script_markdown("T", parts, {"voice": "kokoro:af_heart"})
        self.assertIn("## Story 1", md)


if __name__ == "__main__":
    unittest.main()


class EpisodeFloor(unittest.TestCase):
    """12-01: 11-22 → 11-30 shipped seven 40-second shells: every story section lost to `claude -p` errors."""

    def test_a_script_with_no_story_sections_is_not_voiced(self):
        errs = ["script Story 1: left out of the episode (LLMError: claude -p failed (1): login)",
                "script Quick hits: left out of the episode (LLMError: claude -p failed (1): login)"]
        parts = [("Cold open", "On today's AI Briefing."), ("Intro", "This is the AI Briefing."), ("Outro", "That's the briefing.")]
        why = audio.episode_floor(MD, parts, errs)
        self.assertIn("episode floor", why)
        self.assertIn("2 lost to model errors", why)

    def test_one_story_left_after_model_losses_is_still_too_thin(self):
        errs = ["script Story 2: left out of the episode (LLMError: claude -p failed (1): x)"]
        parts = [("Intro", "i"), ("Story 1", "OpenAI paused training."), ("Outro", "o")]
        self.assertIn("1 story section kept", audio.episode_floor(MD, parts, errs))

    def test_a_normal_script_passes_and_so_does_an_editorial_drop(self):
        parts = [("Intro", "i"), ("Story 1", "a"), ("Story 2", "b"), ("Outro", "o")]
        self.assertEqual(audio.episode_floor(MD, parts, []), "")
        errs = ["script Story 3: left out of the episode (figure mismatch: 5%)"]    # a quality drop, not an outage
        self.assertEqual(audio.episode_floor(MD, [("Intro", "i"), ("Story 1", "a"), ("Outro", "o")], errs), "")

    def test_a_day_with_no_stories_has_no_floor(self):
        self.assertEqual(audio.episode_floor("# AI Briefing\n\n**The day in brief.** Quiet.\n", [("Intro", "i"), ("Outro", "o")], []), "")
