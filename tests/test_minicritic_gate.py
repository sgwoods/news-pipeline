"""The mini-critic stops a ship only on a dramatic drop (Steven, 12-19: "no dont gate it unless its dramatic. We def
want to avoid it of course."): dev 8+ points below production on the same day, past the noise."""
import unittest
from pathlib import Path
from unittest import mock

from pipeline import compare
from pipeline import minicritic as mc

PROD = {"status": "ok", "overall": 60.5, "noise": 1.0}


class Gate(unittest.TestCase):
    def test_only_a_dramatic_drop_stops(self):
        self.assertEqual(mc.gate(PROD, {**PROD, "overall": 55.0}), "")           # 5.5 down: reported only
        self.assertEqual(mc.gate(PROD, {**PROD, "overall": 70.0}), "")
        why = mc.gate(PROD, {**PROD, "overall": 51.0})
        self.assertIn("dropped 9.5 points", why)
        self.assertEqual(mc.gate(PROD, {**PROD, "overall": 51.0, "noise": 5.0}), "")   # within ±10 noise
        self.assertEqual(mc.gate(PROD, {"status": "model unavailable"}), "")
        self.assertEqual(mc.gate(PROD, {**PROD, "overall": 40.0}, {"minicritic": {"gate_drop": 0}}), "")

    def test_compare_puts_the_drop_in_review(self):
        import tempfile
        roots = []
        for _ in range(2):
            d = Path(tempfile.mkdtemp())
            (d / "briefings").mkdir()
            (d / "briefings" / "2026-12-19.md").write_text("# AI Briefing\n\n## Must read\n\n- one\n", "utf-8")
            roots.append(d)
        stop = mc.gate(PROD, {**PROD, "overall": 51.0})
        with mock.patch.object(compare, "_minicritic_scored", lambda *a: ("mini-critic: line", stop)):
            res = compare.write(roots[0], roots[1], "2026-12-19", {})
        self.assertIn(stop, res["review"])
        self.assertTrue(res["summary"].startswith("NEEDS REVIEW"))
        with mock.patch.object(compare, "_minicritic_scored", lambda *a: ("mini-critic: line", "")):
            self.assertNotIn(stop, compare.write(roots[0], roots[1], "2026-12-19", {})["review"])

if __name__ == "__main__":
    unittest.main()
