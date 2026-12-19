"""The daily mini-critic (pipeline/minicritic.py): the local model is replaced by a fake; editions are plain
placeholders written to a temporary folder."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import compare, critic, minicritic as mc

MD = """# AI Briefing · Tuesday, December 15, 2026

## Today in 30 seconds

- **Placeholder lead.** A placeholder sentence about one placeholder story. [1](https://example.com/a)

## Must read

### 1. Placeholder headline one
- **What happened:** A placeholder sentence about what happened. It is short.
- **Evidence check:** Holds. A placeholder sentence about the evidence.
- **Our read:** We think a placeholder sentence is enough here.

## Worth knowing

- **Placeholder item.** A short placeholder sentence. [2](https://example.com/b)
"""
SCRIPT = "Good morning. This is a placeholder script for the test. " * 40


class Fake:
    label = "fake:model"

    def __init__(self, score=7, quote="placeholder sentence"):
        self.score, self.quote, self.calls = score, quote, 0

    def complete_json(self, system, user, retries=1, max_tokens=None):
        self.calls += 1
        sec = {k: {"score": self.score, "reason": f'has "{self.quote}" in it'} for k in mc.KEYS}
        return {"written": sec, "podcast": sec if "(none)" not in user.split("THE PODCAST SCRIPT:")[1][:20] else {}}


def make_root(day="2026-12-15", sent="2026-12-15T06:10:00", script=True):
    d = Path(tempfile.mkdtemp())
    (d / "briefings").mkdir()
    (d / "data").mkdir()
    (d / "briefings" / f"{day}.md").write_text(MD, "utf-8")
    if script:
        (d / "briefings" / f"{day}.spoken.txt").write_text(SCRIPT, "utf-8")
    if sent:
        (d / "data" / "email-log.jsonl").write_text(json.dumps({"day": day, "at": sent, "ok": True, "sent": 9,
                                                               "test": False}) + "\n", "utf-8")
    return d


class Rubric(unittest.TestCase):
    def test_same_weights_and_overall_as_the_weekly_critic(self):
        self.assertEqual({k: w for k, _, w in critic.DIMS}, mc.WEIGHT)
        s = {k: 6.5 for k in mc.KEYS}
        self.assertEqual(mc.overall(s), critic.overall(s))

    def test_quote_must_be_in_the_text(self):
        self.assertTrue(mc._quote_ok('has "placeholder sentence" in it', MD))
        self.assertFalse(mc._quote_ok('has "a made up phrase" in it', MD))
        self.assertFalse(mc._quote_ok("no quote at all", MD))


class Measures(unittest.TestCase):
    def test_timeliness_from_the_send_time(self):
        early, late, none = make_root(), make_root(sent="2026-12-15T13:00:00"), make_root(sent="")
        self.assertEqual(mc.m_timeliness(early, "2026-12-15")[0], 9.0)
        self.assertEqual(mc.m_timeliness(late, "2026-12-15")[0], 4.0)
        self.assertEqual(mc.m_timeliness(none, "2026-12-15")[0], 1.0)

    def test_test_sends_do_not_count(self):
        d = make_root(sent="")
        (d / "data" / "email-log.jsonl").write_text(json.dumps({"day": "2026-12-15", "at": "2026-12-15T05:30:00",
                                                               "ok": True, "sent": 1, "test": True}) + "\n", "utf-8")
        self.assertIsNone(mc.send_time(d, "2026-12-15"))

    def test_structure_penalises_a_missing_section(self):
        full = mc.m_structure(MD)[0]
        cut = mc.m_structure(MD.replace("## Worth knowing", "## Elsewhere"))[0]
        self.assertGreater(full, cut)

    def test_accuracy_from_the_presend_audit(self):
        d = make_root()
        self.assertIsNone(mc.m_accuracy(d, "2026-12-15")[0])
        (d / "data" / "audit").mkdir()
        (d / "data" / "audit" / "2026-12-15-presend.json").write_text(json.dumps({"checked": 10, "flagged": 5, "held": []}))
        self.assertLess(mc.m_accuracy(d, "2026-12-15")[0], 9.0)


class Scoring(unittest.TestCase):
    def test_blend_and_correction(self):
        model = {"written": {"timeliness": {"score": 8, "reason": "r", "quote_ok": True}}, "podcast": {}}
        meas = {"written": {"timeliness": (4.0, "late")}, "podcast": {}}
        r = mc.combine(model, meas)
        self.assertAlmostEqual(r["written"]["scores"]["timeliness"], 0.8 * 4 + 0.2 * 8)
        calib = {"fit": {"timeliness": {"use": True, "a": 1.0, "b": 0.5}}}
        self.assertAlmostEqual(mc.combine(model, meas, calib)["written"]["scores"]["timeliness"], 1 + 0.5 * 4.8)

    def test_score_saves_and_caches(self):
        d, f = make_root(), Fake()
        r = mc.score(d, {}, "2026-12-15", llm=f, log=lambda *_: None)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(set(r["scores"]), set(mc.KEYS))
        self.assertTrue(0 < r["overall"] <= 100)
        self.assertEqual(mc.load(d, "2026-12-15")["overall"], r["overall"])
        self.assertEqual(r["quotes_checked"]["written"].count("selection"), 1)
        again = mc.score(d, {}, "2026-12-15", log=lambda *_: None)          # same text, no model needed
        self.assertEqual(again["overall"], r["overall"])

    def test_no_podcast_script(self):
        d = make_root(script=False)
        r = mc.score(d, {}, "2026-12-15", llm=Fake(), log=lambda *_: None)
        self.assertEqual(r["status"], "ok")
        self.assertFalse(r["podcast_scored"])

    def test_no_model_in_tests_is_not_an_error(self):
        r = mc.score(make_root(), {}, "2026-12-15", log=lambda *_: None)
        self.assertEqual(r["status"], "model unavailable")

    def test_no_edition(self):
        self.assertEqual(mc.score(tempfile.mkdtemp(), {}, "2026-12-15", llm=Fake())["status"], "no edition")

    def test_info_line_is_informational(self):
        d = make_root()
        r = mc.score(d, {}, "2026-12-15", llm=Fake(), log=lambda *_: None)
        i = mc.info(r)
        self.assertEqual(i["label"], "Mini-critic (daily)")
        self.assertIsNone(i["ok"])
        q = d / "data" / "quality"
        q.mkdir()
        (q / "2026-12-15.json").write_text(json.dumps({"day": "2026-12-15", "passed": 3, "total": 4}))
        mc.score(d, {}, "2026-12-15", llm=Fake(score=8), log=lambda *_: None)
        rec = json.loads((q / "2026-12-15.json").read_text())
        self.assertEqual(rec["info"][0]["key"], "minicritic")
        self.assertEqual(rec["total"], 4)


class Noise(unittest.TestCase):
    def test_spread_and_verdict(self):
        d = make_root()
        scores = iter([6, 7, 8])

        class Wobble(Fake):
            def complete_json(self, *a, **k):
                self.score = next(scores)
                return super().complete_json(*a, **k)
        rec = mc.noise(d, {}, "2026-12-15", runs=3, llm=Wobble(), log=lambda *_: None)
        self.assertEqual(len(rec["overalls"]), 3)
        self.assertGreater(rec["overall_sd"], 0)
        self.assertEqual(mc.noise_floor(d), rec["overall_sd"])
        self.assertEqual(mc.verdict(60.0, 61.5), "within noise")
        self.assertEqual(mc.verdict(60.0, 66.0), "better")
        self.assertEqual(mc.verdict(60.0, 54.0), "worse")

    def test_compare_line(self):
        a, b = {"status": "ok", "overall": 62.0}, {"status": "ok", "overall": 65.5}
        line = mc.compare_line(a, b, 3.0)
        self.assertIn("production 62.0 · dev 65.5", line)
        self.assertIn("+3.5", line)
        self.assertIn("better", line)
        self.assertIn("not scored", mc.compare_line({"status": "model unavailable"}, b))


class Calibration(unittest.TestCase):
    def test_correlation_and_fit(self):
        self.assertEqual(mc.corr([1, 2, 3, 4], [2, 4, 6, 8]), 1.0)
        self.assertIsNone(mc.corr([1, 1, 1], [1, 2, 3]))
        f = mc.fit([(6.0, 4.0), (7.0, 5.0), (8.0, 6.0), (7.5, 5.5), (6.5, 4.5)])
        self.assertEqual(f["bias"], 2.0)
        self.assertTrue(f["use"])
        self.assertAlmostEqual(f["a"] + f["b"] * 7.0, 5.0, places=1)
        self.assertFalse(mc.fit([(6.0, 4.0), (7.0, 5.0)])["use"])           # too few weeks to correct

    def test_pick_days(self):
        wk = {"ours": {"edition_days": [f"2026-12-0{i}" for i in range(1, 8)]}}
        self.assertEqual(mc.pick_days(wk, 2), ["2026-12-01", "2026-12-07"])
        self.assertEqual(mc.pick_days({"ours": {"edition_days": ["2026-10-24"]}}), ["2026-10-24"])

    def test_calibrate_over_critic_weeks(self):
        d = make_root(day="2026-12-14")
        (d / "briefings" / "2026-12-15.md").write_text(MD, "utf-8")
        (d / "data" / "critic").mkdir()
        for n, base in enumerate((4.0, 5.0, 6.0, 7.0, 5.5)):
            sc = {k: base for k in mc.KEYS}
            (d / "data" / "critic" / f"2026-11-0{n + 1}.json").write_text(json.dumps(
                {"date": f"2026-11-0{n + 1}", "ours": {"scores": sc, "overall": critic.overall(sc),
                                                       "edition_days": ["2026-12-14", "2026-12-15"]}}))
        out = Path(tempfile.mkdtemp())
        cal = mc.calibrate(d, {}, out, llm=Fake(), log=lambda *_: None)
        self.assertEqual(len(cal["weeks"]), 5)
        self.assertEqual(cal["fit"]["selection"]["n"], 5)
        self.assertIn("selection", mc.table(cal))
        self.assertTrue((out / "data" / "minicritic" / "calibration.json").exists())


class CompareWiring(unittest.TestCase):
    def test_compare_line_is_reported_not_blocking(self):
        prod, dev = make_root(), make_root()
        line = compare._minicritic(dev, prod, "2026-12-15", {}, {"exists": True}, {"exists": True})
        self.assertTrue(line.startswith("mini-critic:"))                    # no model in tests: "not scored"
        self.assertEqual(compare._minicritic(dev, prod, "2026-12-15", {}, {"exists": False}, {"exists": True}), "")


if __name__ == "__main__":
    unittest.main()


class Averaging(unittest.TestCase):
    def test_samples_are_averaged_and_recorded(self):
        d = make_root()
        scores = iter([5, 7, 9])

        class Seq(Fake):
            def complete_json(self, *a, **k):
                self.score = next(scores)
                return super().complete_json(*a, **k)
        r = mc.score(d, {"minicritic": {"samples": 3}}, "2026-12-15", llm=Seq(), log=lambda *_: None)
        self.assertEqual(r["samples"], 3)
        self.assertEqual(len(r["sample_overalls"]), 3)
        self.assertGreater(r["sample_sd"], 0)
        self.assertAlmostEqual(r["noise"], round(mc.DEFAULT_SD / 3 ** 0.5, 2))
        self.assertEqual(r["raw"]["model"]["written"]["selection"], 7.0)

    def test_correction_is_off_unless_configured(self):
        d = make_root()
        (d / "data" / "minicritic").mkdir(parents=True)
        (d / "data" / "minicritic" / "calibration.json").write_text(json.dumps(
            {"fit": {"selection": {"use": True, "a": 1.0, "b": 0.5}}}))
        off = mc.score(d, {"minicritic": {"samples": 1}}, "2026-12-15", llm=Fake(), log=lambda *_: None)
        on = mc.score(d, {"minicritic": {"samples": 1, "correct": True}}, "2026-12-15", llm=Fake(), log=lambda *_: None)
        self.assertGreater(off["scores"]["selection"], on["scores"]["selection"])
        self.assertEqual(mc.settings({})[0], 3)
