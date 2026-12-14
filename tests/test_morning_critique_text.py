"""12-14: the 08:00 check crashed when an analysis record's critique was a string (stages.critique_text)."""
import unittest

from pipeline import morning


class CritiqueAsText(unittest.TestCase):
    def test_string_critique(self):
        b = morning._block({"headline": "H", "importance": 4, "critique": "overstated: the claim is the vendor's own"})
        self.assertIn("critique: overstated", b)

    def test_dict_and_missing(self):
        self.assertIn("critique: holds", morning._block({"headline": "H", "critique": {"verdict": "holds"}}))
        self.assertNotIn("critique", morning._block({"headline": "H"}))


if __name__ == "__main__":
    unittest.main()
