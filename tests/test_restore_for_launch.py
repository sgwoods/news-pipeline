"""The daily launch comes first (Steven, 12-20: "4. yes asap"): protected files changed outside a release no longer
hold the morning edition; they are set aside and the last release's versions put back (2026-11-01: a house-views
edit committed in production held the edition)."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import release


def git(root, *a):
    subprocess.run(["git", *a], cwd=root, check=True, capture_output=True)


class Restore(unittest.TestCase):
    def setUp(self):
        self.root = r = Path(tempfile.mkdtemp())
        git(r, "init", "-q")
        git(r, "config", "user.email", "t@example.com")
        git(r, "config", "user.name", "t")
        (r / "pipeline").mkdir()
        (r / "pipeline" / "stages.py").write_text("X = 1\n")
        (r / "house_views.md").write_text("# House views\n")
        git(r, "add", ".")
        git(r, "commit", "-qm", "release")
        git(r, "tag", "v0.2.74-beta")
        (r / "data" / "state").mkdir(parents=True)
        (r / "data" / "state" / "releases.jsonl").write_text(json.dumps({"kind": "release", "version": "0.2.74-beta"}) + "\n")
        (r / "docs" / "security").mkdir(parents=True)
        (r / release.APPROVALS).write_text(json.dumps([{"sensitive": release.fingerprint(release.SENSITIVE, r)}]))

    def test_changed_and_new_files_set_aside_and_released_code_back(self):
        r = self.root
        (r / "house_views.md").write_text("# House views\nAn edit made in production.\n")
        (r / "pipeline" / "extra.py").write_text("Y = 2\n")
        self.assertFalse(release.check_approval(r)[0])
        with mock.patch("pipeline.env.staging", return_value=False):
            out = release.restore_released(r, log=lambda *a: None)
        self.assertTrue(out["ok"])
        self.assertEqual((out["restored"], out["removed"]), (["house_views.md"], ["pipeline/extra.py"]))
        self.assertEqual((r / "house_views.md").read_text(), "# House views\n")
        self.assertIn("An edit made in production.", (r / out["saved"] / "house_views.md").read_text())
        self.assertTrue((r / out["saved"] / "pipeline" / "extra.py").exists())
        self.assertFalse((r / "pipeline" / "extra.py").exists())

    def test_nothing_to_do_when_approved_or_inside_a_release(self):
        with mock.patch("pipeline.env.staging", return_value=False):
            self.assertEqual(release.restore_released(self.root, log=lambda *a: None), {})
            (self.root / "house_views.md").write_text("changed\n")
            with mock.patch.dict("os.environ", {"NP_RELEASE": "1"}):
                self.assertEqual(release.restore_released(self.root, log=lambda *a: None), {})
        self.assertEqual(release.last_release(self.root), "v0.2.74-beta")


if __name__ == "__main__":
    unittest.main()
