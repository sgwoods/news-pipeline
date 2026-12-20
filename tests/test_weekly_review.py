"""The weekly project review (Steven, 12-20: "evaluate the project, its goals and what not at least weekly";
"3. sure" to Sundays after the 15:30 draft)."""
import tempfile
import unittest
from pathlib import Path

from pipeline import weeklyreview as wr


class Fake:
    label = "fake"

    def __init__(self):
        self.user = ""

    def complete_json(self, system, user, max_tokens=0):
        self.user = user
        return {"markdown": "## 1. Summary\n" + "Upgrade Claude Code to 2.1.353 (priority 1). " * 10}


def root_with(review_day: str = "") -> Path:
    r = Path(tempfile.mkdtemp())
    (r / "data" / "critic").mkdir(parents=True)
    (r / "data" / "critic" / "2026-12-19.md").write_text("Accuracy 5: two contradictions inside one edition.")
    (r / "docs" / "research").mkdir(parents=True)
    if review_day:
        (r / "docs" / "research" / f"review-{review_day}.md").write_text("Last week: semantic retrieval, open.")
    (r / "perspective.md").write_text("# Perspective\n")
    (r / "CHANGELOG.md").write_text("# Changelog\n\n## v0.2.74-beta · 2026-12-20\n- **Fact check reads full sources**\n\n## v0.2.73-beta · 2026-12-20\n- x\n")
    return r


class Review(unittest.TestCase):
    def test_due_on_sunday_once_a_week(self):
        cfg = {}
        self.assertTrue(wr.due(root_with(), cfg, "2026-12-27"))                # a Sunday, no review yet
        self.assertFalse(wr.due(root_with(), cfg, "2026-12-26"))               # Saturday
        self.assertFalse(wr.due(root_with("2026-12-20"), cfg, "2026-12-20"))   # today's already written
        self.assertTrue(wr.due(root_with("2026-12-20"), cfg, "2026-12-27"))
        self.assertFalse(wr.due(root_with(), {"project_review": {"enabled": False}}, "2026-12-27"))

    def test_run_reads_the_week_and_writes_the_file(self):
        r, llm, sent = root_with("2026-12-20"), Fake(), []
        out = wr.run(r, {"paths": {"perspective": "perspective.md"}}, "2026-12-27", llm=llm,
                     send=lambda *a: sent.append(a) or True, log=lambda *a: None)
        self.assertEqual((out["status"], out["emailed"]), ("written", True))
        self.assertIn("two contradictions inside one edition", llm.user)
        self.assertIn("semantic retrieval, open", llm.user)
        self.assertIn("Fact check reads full sources", llm.user)
        self.assertIn("2.1.353", (r / "data" / "reviews" / "2026-12-27.md").read_text())


if __name__ == "__main__":
    unittest.main()
