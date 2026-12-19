"""Deep dive back to useful (Steven, 12-19: "get the deep dive going with good quality asap"): explainers over news
reactions, talk lines not fact-checked, contradicted sentences cut, cut-short sentences left out, a failed topic
gives way to the next one. Sentences are from the 12-19 deep dive ("AI Attacks in the Wild: What's Actually Shown?")."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import audit, deepdive

DAY = "2026-12-19"
SRC = ("AP reported AI-assisted attacks on unemployment systems in seven states. Allstate said suspected "
       "AI-powered attacks were behind a service outage.")
WRONG = "AP reported attacks on unemployment systems in 17 states in one week."
SECTIONS = [("why_today", "My first question is simple, Bella. Who has actually shown that AI did any of this? "
                          + WRONG),
            ("evidence", "Allstate said suspected AI-powered attacks were behind a service outage.")]


class Judge:
    label = "fake"

    def __init__(self, fix=""):
        self.fix = fix

    def complete_json(self, system, user, max_tokens=0):
        if "THE SENTENCE" in user:
            return {"sentence": self.fix}
        out = []
        for blk in user.split("CLAIM ")[1:]:
            n = int(blk.split(" ", 1)[0])
            claim = blk.split("SOURCE EXCERPTS")[0]
            v = "contradicted" if "17 states" in claim else "supported"
            out.append({"n": n, "verdict": v, "why": "AP says seven states" if v != "supported" else ""})
        return {"checks": out}


class TalkIsNotAClaim(unittest.TestCase):
    def test_questions_and_lines_to_the_other_voice(self):
        self.assertTrue(audit.dd_framing("Who has actually shown that AI did any of this?", "evidence"))
        self.assertTrue(audit.dd_framing("My first question is simple, Bella.", "why_today", ("Bella",)))
        self.assertFalse(audit.dd_framing(WRONG, "why_today", ("Bella",)))
        self.assertFalse(audit.dd_framing("In November, it reported a run that produced working exploits.",
                                          "evidence", ("Bella",)))


class ContradictedIsCut(unittest.TestCase):
    def test_cut_when_asked_kept_and_held_otherwise(self):
        root = Path(tempfile.mkdtemp())
        new, res, _ = audit.check_sections(root, DAY, SECTIONS, [SRC], Judge(), "sys", log=lambda *a: None,
                                           hosts=("Bella",), cut_contradicted=True)
        self.assertNotIn("17 states", dict(new)["why_today"])
        self.assertEqual([c["claim"] for c in res["cut"]], [WRONG])
        self.assertFalse(any("Bella" in h["claim"] or h["claim"].endswith("?") for h in res["held"]))
        new, res, _ = audit.check_sections(root, DAY, SECTIONS, [SRC], Judge(), "sys", log=lambda *a: None)
        self.assertIn("17 states", dict(new)["why_today"])
        self.assertEqual(res["cut"], [])


class Mix(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        for d in ("briefings", "data/stories"):
            (self.root / d).mkdir(parents=True)
        (self.root / "perspective.md").write_text("# Perspective\n")
        (self.root / f"briefings/{DAY}.md").write_text("# AI Briefing\n")
        story = {"key": "s1", "headline": "AI attacks hit state unemployment systems", "section": "must", "ids": []}
        (self.root / f"data/stories/{DAY}.jsonl").write_text(json.dumps({"stories": [story]}))
        log = self.root / deepdive.LOG
        log.parent.mkdir(parents=True, exist_ok=True)
        rows = [{"day": f"2026-12-1{d}", "status": "published", "pick": {"kind": k}}
                for d, k in ((6, "developing"), (7, "controversy"), (8, "developing"))]
        log.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        self.cfg = {"paths": {"briefings": "briefings", "perspective": "perspective.md"},
                    "deepdive": {"prefer_fresh_hook": False}}

    def test_news_heavy_week_prefers_an_explainer(self):
        self.assertEqual(deepdive.news_count(self.root, DAY), 3)
        self.assertTrue(deepdive.news_heavy(self.root, self.cfg, DAY))

        class Pick:
            def complete_json(self, system, user, max_tokens=0):
                return {"candidates": [
                    {"topic": "AI attacks in the wild: how do we know?", "kind": "developing", "strength": 5,
                     "hook_date": "2026-12-17", "story_numbers": [1]},
                    {"topic": "Lean says it compiles: but is it the right theorem?", "kind": "technical",
                     "strength": 4, "evergreen": True}], "best": 0}
        res = deepdive.suggest(self.root, self.cfg, DAY, Pick(), log=lambda *a: None)
        self.assertEqual(res["best"]["topic"], "Lean says it compiles: but is it the right theorem?")

    def test_prompt_asks_for_the_mix(self):
        from pipeline import stages
        pick, _ = stages.prompt("deepdive_pick")
        self.assertIn("at least four of seven", pick)
        self.assertIn("competes on its merits", pick)


class Fallback(unittest.TestCase):
    def test_next_topic_when_the_first_fails(self):
        root = Path(tempfile.mkdtemp())
        calls = []

        def fake_run(root_, cfg, day, log=print, **kw):
            calls.append(day)
            return {"status": "failed", "reason": "only 0 live source(s), 0 open"} if len(calls) == 1 else \
                {"status": "written", "title": "Lean says it compiles"}
        nxt = {"id": "6424b0ad", "topic": "Lean says it compiles: but is it the right theorem?"}
        with mock.patch.object(deepdive, "run", fake_run), \
                mock.patch.object(deepdive, "ensure_next", lambda *a, **k: nxt), \
                mock.patch.object(deepdive, "set_status", lambda *a, **k: nxt):
            rec = deepdive.run_or_next(root, {}, DAY, log=lambda *a: None, tts=False)
        self.assertEqual(rec["status"], "written")
        self.assertIn("live source", rec["fallback_from"])
        self.assertEqual(len(calls), 2)

    def test_cut_short_sentences_left_out(self):
        secs, notes, _ = deepdive.check_script(
            [("plainly", "Allstate said suspected AI-powered attacks were behind a service outage. "
                         "That is a joke on a recording, not But it matches the numbers.")], [SRC], {})
        self.assertNotIn("not But", secs[0][1])
        self.assertTrue(any("left out" in n for n in notes))


if __name__ == "__main__":
    unittest.main()
