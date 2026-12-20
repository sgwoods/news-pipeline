"""Steven, 12-20: three explainers always waiting in Up next ("yes and do this always"), a wider topic search
("there is more than enough topical advances and news daily to do dozens of deep dives"), and the mini-critic gate
as a % drop ("1. yes"). Topics are real suggestions from the 12-18..12-19 queue."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import deepdive
from pipeline import minicritic as mc


def item(qid, topic, kind, strength, day):
    return {"id": qid, "topic": topic, "kind": kind, "strength": strength, "status": "suggested", "source_day": day,
            "created": day + "T15:30:00"}


class TopUp(unittest.TestCase):
    def test_three_explainers_ahead_strong_newest_first(self):
        root = Path(tempfile.mkdtemp())
        items = [item("a1", "Kill switches on chips: can exports be bricked remotely?", "technical", 4, "2026-12-17"),
                 item("a2", "4 of 270: how to grade AI-generated science hypotheses", "concept", 4, "2026-12-19"),
                 item("a3", "Tool schemas as a leak: how agents fill required fields", "technical", 4, "2026-12-19"),
                 item("a4", "Full-duplex voice AI: why time to first speech decides", "technical", 3, "2026-12-18"),
                 item("a5", "Distillation wars: can labs protect their outputs?", "controversy", 5, "2026-12-19"),
                 item("a6", "Flat loss, rising capability: is pretraining scaling still the clock?", "technical", 4,
                      "2026-12-05")]
        items[0]["status"], items[0]["order"] = "queued", 1
        deepdive.save_queue(root, items)
        added = deepdive.top_up_explainers(root, log=lambda *a: None, cfg={})
        self.assertEqual(added, ["4 of 270: how to grade AI-generated science hypotheses",
                                 "Tool schemas as a leak: how agents fill required fields"])
        self.assertEqual(deepdive.queued(root)[0]["id"], "a1")             # Steven's order is kept; new ones go last
        self.assertEqual(deepdive.top_up_explainers(root, log=lambda *a: None, cfg={}), [])
        self.assertEqual(deepdive.ensure_next(root, log=lambda *a: None, cfg={})["id"], "a1")

    def test_prompt_asks_for_three_explainers_and_looks_widely(self):
        from pipeline import stages
        pick, _ = stages.prompt("deepdive_pick")
        self.assertIn("at least three explainer candidates", pick)
        self.assertIn("up to eight", pick)


class GatePct(unittest.TestCase):
    def test_twelve_percent(self):
        prod = {"status": "ok", "overall": 60.0, "noise": 1.0}
        self.assertEqual(mc.gate(prod, {**prod, "overall": 53.5}), "")        # 10.8%
        self.assertIn("13%", mc.gate(prod, {**prod, "overall": 52.0}))
        self.assertEqual(mc.gate(prod, {**prod, "overall": 40.0}, {"minicritic": {"gate_pct": 0}}), "")


if __name__ == "__main__":
    unittest.main()
