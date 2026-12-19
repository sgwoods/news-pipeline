"""Acronyms said as their letters (Steven, 12-19: "API" was spoken "I P I"; "watch for these on acronyms").
pronunciations.yaml had "API: Ay P I"; misaki has no "Ay" and Kokoro's espeak fallback reads it "eye"."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import listen

try:
    from pipeline import pronreview
    SAY = pronreview.Speaker()
except Exception:  # noqa: BLE001 - misaki not installed in this environment
    SAY = None


@unittest.skipUnless(SAY, "misaki not installed")
class Lint(unittest.TestCase):
    def test_bare_ay_is_flagged_with_a_fix(self):
        bad = pronreview.lint_table({"API": "Ay P I"}, SAY)
        self.assertEqual([b["key"] for b in bad], ["API"])
        self.assertEqual(bad[0]["proposed"], "[Ay](/ˈA/) P I")
        self.assertEqual(pronreview.lint_table({"API": bad[0]["proposed"]}, SAY), [])

    def test_plural_and_article_a(self):
        bad = {b["key"]: b["proposed"] for b in pronreview.lint_table(
            {"GPUs": "G P Us", "FDA": "F D A", "AMD": "[Ay](/ˈA/) M D"}, SAY)}
        self.assertEqual(set(bad), {"GPUs", "FDA"})
        self.assertEqual(bad["FDA"], "F D [Ay](/ˈA/)")
        self.assertEqual(pronreview.lint_table(bad, SAY), [])

    def test_word_respellings_are_left_alone(self):
        self.assertEqual(pronreview.lint_table({"NACO": "nay-ko", "NVIDIA": "En-vidia", "Qwen": "Kwen"}, SAY), [])


@unittest.skipUnless(SAY, "misaki not installed")
class Voicing(unittest.TestCase):
    def test_wrong_entry_voiced_as_letters_file_untouched(self):
        from pipeline import pronauto
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            logs = []
            t = pronauto.checked_table(root, {"API": "Ay P I", "Qwen": "Kwen"}, log=logs.append, say=SAY)
            self.assertEqual(t, {"API": "[Ay](/ˈA/) P I", "Qwen": "Kwen"})
            self.assertTrue(any("API" in m for m in logs))
            saved = json.loads((root / pronauto.LINT).read_text("utf-8"))
            self.assertEqual([p["key"] for p in saved["problems"]], ["API"])


class Listen(unittest.TestCase):
    def test_respelled_acronym_heard_wrong_is_reported(self):
        table = {"API": "[Ay](/ˈA/) P I"}
        spoken = "Developers reach the model through an [Ay](/ˈA/) P I with a price per call."
        heard = "Developers reach the model through an IPI with a price per call."
        got = {x["word"]: x for x in listen.names_check(spoken, heard, table)}
        self.assertIn("API", got)
        self.assertEqual(got["API"]["heard"], "ipi")
        self.assertTrue(got["API"]["entry"])

    def test_heard_right_is_quiet(self):
        table = {"API": "[Ay](/ˈA/) P I"}
        spoken = "Developers reach the model through an [Ay](/ˈA/) P I with a price per call."
        heard = "Developers reach the model through an API with a price per call."
        self.assertEqual(listen.names_check(spoken, heard, table), [])

    def test_unrespell(self):
        self.assertEqual(listen.unrespell("Dario Amoh-day and Amoh-day", {"Dario Amodei": "Dario Amoh-day",
                                                                          "Amodei": "Amoh-day"}),
                         "Dario Amodei and Amodei")


if __name__ == "__main__":
    unittest.main()
