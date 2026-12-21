"""The weekly project review reads Steven's /usage snapshots (Steven, 12-20: "2 yes"). Fixture text is the 12-15
17:53 snapshot as transcribed (docs/research/claude-code-usage-2026-12-15-1753.md)."""
import tempfile
import unittest
from pathlib import Path

from pipeline import weeklyreview

SNAP = "| Current week (all models) | 23% | Dec 19 at 3pm (America/Toronto) |"


class Usage(unittest.TestCase):
    def root(self) -> Path:
        r = Path(tempfile.mkdtemp())
        (r / "docs" / "research").mkdir(parents=True)
        for name in ("claude-code-usage-2026-12-08-1700.md", "claude-code-usage-2026-12-15-1753.md",
                     "claude-code-usage-2026-12-27-1600.md"):
            (r / "docs" / "research" / name).write_text(f"# snapshot {name}\n{SNAP}\n")
        return r

    def test_latest_two_up_to_the_day_oldest_first(self):
        out = weeklyreview.usage_snapshots(self.root(), "2026-12-20")
        self.assertLess(out.index("2026-12-08"), out.index("2026-12-15"))
        self.assertNotIn("2026-12-27", out)
        self.assertIn("23%", out)

    def test_readings_carry_the_section(self):
        self.assertIn("CLAUDE USAGE SNAPSHOTS", weeklyreview.readings(self.root(), "2026-12-20"))
        self.assertIn("(none this week)", weeklyreview.readings(Path(tempfile.mkdtemp()), "2026-12-20"))

    def test_prompt_asks_for_usage(self):
        p = Path(__file__).resolve().parent.parent / "pipeline" / "prompts" / "project_review.md"
        self.assertIn("6. Usage", p.read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
