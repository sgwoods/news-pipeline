"""2026-12-12: pronunciations.yaml is live content (edited in production from the dashboard and by the operator), so
it is not a protected release file and the run's archive commit picks it up."""
import inspect
import unittest

from pipeline import archive, release


class PronunciationsLive(unittest.TestCase):
    def test_not_protected(self):
        self.assertNotIn("pronunciations.yaml", release.SENSITIVE)
        self.assertEqual(release.protected_staged(["pronunciations.yaml"], "main", env={}), [])
        self.assertEqual(release.protected_staged(["newsletters.yaml"], "main", env={}), ["newsletters.yaml"])

    def test_in_the_archive_commit(self):
        paths = inspect.signature(archive.Archive.git_commit).parameters["paths"].default
        self.assertIn("pronunciations.yaml", paths)
        self.assertIn("data", paths)


if __name__ == "__main__":
    unittest.main()
