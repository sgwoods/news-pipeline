"""Reference reports kept for a year (Steven, 12-15, the Battery Ventures State of AI 2026): the editor gets a short
background block with whose view it is, never as evidence or a source of figures; it drops out when it expires."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path

from pipeline import editorial, reference

META = """name: The State of AI 2026
publisher: Battery Ventures
published: '2026-12-14'
expires: '2027-12-31'
bias: A venture firm's annual outlook; it marks its own portfolio companies.
headlines:
  - Gross margin is migrating up the stack
  - Coding shows where AI applications are headed in 2027
"""


class Reference(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        d = self.root / reference.DIR / "2026-battery-state-of-ai"
        d.mkdir(parents=True)
        (d / "meta.yaml").write_text(META)

    def test_block_names_whose_view_and_forbids_figures(self):
        b = reference.prompt_block(self.root, dt.date(2026, 12, 16))
        self.assertIn('Battery Ventures, "The State of AI 2026" (2026-12-14)', b)
        self.assertIn("    * Gross margin is migrating up the stack", b)
        self.assertIn("never take a figure from it", b)
        self.assertIn("A venture firm's annual outlook", b)

    def test_expired_report_drops_out(self):
        self.assertEqual(reference.prompt_block(self.root, dt.date(2028, 1, 1)), "")

    def test_editorial_can_turn_it_off(self):
        self.assertEqual(editorial._reference_block({"editorial": {"reference": False}}), "")

    def test_no_reports_no_block(self):
        self.assertEqual(reference.prompt_block(Path(tempfile.mkdtemp())), "")


if __name__ == "__main__":
    unittest.main()
