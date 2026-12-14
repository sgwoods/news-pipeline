"""speech.pronounce leaves text inside phoneme markup alone (12-14: `Marietje Schaake: "[Marietje](/…/) [Schaake](/…/)"`
and `Schaake: "[Schaake](/…/)"` gave `[[Schaake](/…/)](/…/)`)."""
import unittest

from pipeline import speech

TABLE = {"Marietje Schaake": "[Marietje](/mɑɹˈitʃə/) [Schaake](/skˈɑkə/)", "Schaake": "[Schaake](/skˈɑkə/)",
         "Huang": "[Hwang](/hwɑŋ/)", "Hwang": "Hwahng"}


class MarkupUntouched(unittest.TestCase):
    def test_a_shorter_entry_does_not_nest_inside_a_longer_ones_markup(self):
        out, hits = speech.pronounce("Marietje Schaake spoke. Later Schaake said more.", TABLE)
        self.assertEqual(out, "[Marietje](/mɑɹˈitʃə/) [Schaake](/skˈɑkə/) spoke. Later [Schaake](/skˈɑkə/) said more.")
        self.assertNotIn("[[", out)
        self.assertEqual(hits, ["Marietje Schaake", "Schaake"])

    def test_markup_in_the_script_is_left_alone(self):
        out, hits = speech.pronounce("[Schaake](/ʃˈɑk/) and Huang.", TABLE)
        self.assertEqual(out, "[Schaake](/ʃˈɑk/) and [Hwang](/hwɑŋ/).")
        self.assertEqual(hits, ["Huang"])                 # "Hwang" inside Huang's markup is not replaced

    def test_plain_entries_unchanged(self):
        self.assertEqual(speech.pronounce("Andrew Ng said", {"Andrew Ng": "Andrew Eng", "Ng": "Eng"})[0],
                         "Andrew Eng said")
        self.assertEqual(speech.spoken("Schaake", TABLE), "[Schaake](/skˈɑkə/)")


if __name__ == "__main__":
    unittest.main()
