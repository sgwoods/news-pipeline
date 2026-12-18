"""Steven's decisions of 12-15 ("agree with all 1-4 recommendations"): send at ~06:30 with late takes updating the
site until noon; voice speed 1.08 for the briefing only; a ~180-word budget per Must read item; the headline check
unchanged."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import yaml

from pipeline import audio, takes, written

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless((ROOT / "config.yaml").exists(), "needs a checkout with config.yaml (not the public export)")
class Config(unittest.TestCase):
    def test_settings(self):
        cfg = yaml.safe_load((ROOT / "config.yaml").read_text("utf-8"))
        self.assertEqual(cfg["takes"]["cutoff"], "06:30")
        self.assertEqual(cfg["takes"]["late_until"], "12:00")
        self.assertEqual(cfg["schedule"]["morning"], ["06:00"])
        self.assertEqual(cfg["audio"]["speed"], 1.08)
        self.assertEqual(cfg["audio"]["deepdive_speed"], 1.0)
        prof = yaml.safe_load((ROOT / "profiles" / "default.yaml").read_text("utf-8"))
        self.assertEqual(prof["audio"]["speed"], 1.08)
        self.assertTrue(cfg["analysis"].get("headline_check_think", True))

    def test_engine_speed_override(self):
        cfg = {"audio": {"engine": "say", "speed": 1.08}}
        self.assertEqual(audio.engine_from(cfg).wpm, int(175 * 1.08))
        self.assertEqual(audio.engine_from(cfg, speed=1.0).wpm, 175)


class LateTakes(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.cfg = {"takes": {"enabled": True, "late_until": "12:00"}}
        self.day = "2026-12-16"
        self.noon_before = dt.datetime(2026, 12, 16, 9, 0)

    def _state(self, **kw):
        p = self.root / takes.DIR / f"{self.day}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(kw))

    def test_new_take_after_the_send_syncs_until_noon(self):
        self._state(published=[{"slot": "1", "text": "first"}])
        r = [{"takes": {"1": "first", "2": "a new one"}, "received": "2026-12-16T08:40"}]
        self.assertTrue(takes.late_new(self.root, self.cfg, self.day, self.noon_before, r))
        self.assertFalse(takes.late_new(self.root, self.cfg, self.day, dt.datetime(2026, 12, 16, 12, 5), r))

    def test_nothing_new_and_held_or_unknown_takes_do_not_loop(self):
        self._state(published=[{"slot": "1", "text": "Fixed", "original": "fixd"}],
                    held=[{"slot": "2", "text": "x", "original": "held text"}],
                    unknown=[{"slot": "9", "text": "nine", "original": "nine"}])
        r = [{"takes": {"1": "fixd", "2": "held text", "9": "nine", "D": "a deep-dive take"}}]
        self.assertFalse(takes.late_new(self.root, self.cfg, self.day, self.noon_before, r))

    def test_skip_means_no_takes(self):
        self._state(skip=True)
        self.assertFalse(takes.late_new(self.root, self.cfg, self.day, self.noon_before, [{"takes": {"1": "x"}}]))


def item(title, lines):
    return [f"### {title}"] + [f"- **{k}:** " + " ".join(["word"] * n) for k, n in lines]


class MustBudget(unittest.TestCase):
    def md(self):
        lead = item("1. Lead", [("What happened", 60), ("The case for", 30), ("The case against", 30),
                                ("The market view", 30)])
        two = item("2. Second", [("What happened", 70), ("Evidence check", 25), ("Our read", 45),
                                 ("For early-stage", 28), ("The policy view", 30), ("Who they are", 20)])
        three = item("3. Third", [("What happened", 40), ("Our read", 40), ("The market view", 30)])
        return "\n".join(["# Briefing", "", "## Must read"] + lead + [""] + two + [""] + three + [""]) + "\n"

    def test_optional_lines_go_from_long_items_after_the_lead(self):
        md = self.md()
        cap = len(md.split()) - 20
        out, trimmed = written.trim_must(md, cap)
        self.assertNotIn("The policy view", out)          # item 2 is over 180 words
        self.assertIn("The market view", out)              # the lead and the short item 3 keep theirs
        self.assertEqual(out.count("The market view"), 2)
        self.assertIn("Who they are", out)                 # within the cap after one cut
        self.assertEqual([t["section"] for t in trimmed], ["Must read"])

    def test_never_core_lines(self):
        md = self.md()
        out, _ = written.trim_must(md, 10)
        for core in ("What happened", "Evidence check", "Our read", "For early-stage", "The case for"):
            self.assertIn(core, out)
        self.assertNotIn("Who they are", out)


if __name__ == "__main__":
    unittest.main()
