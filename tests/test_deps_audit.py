"""The advisory dependency audit (pip-audit) in the release check: parsing, and that it never blocks the gate."""
import json
import unittest
from unittest import mock

from pipeline import release

# Shape of `pip-audit -f json`; the setuptools advisory is the one found on this machine on 2026-12-17.
AUDIT = {"dependencies": [
    {"name": "setuptools", "version": "84.0.0",
     "vulns": [{"id": "GHSA-xmj3-9gf7-h52w", "fix_versions": ["84.1.0"]}]},
    {"name": "pypdf", "version": "7.4.0", "vulns": []},
]}


class ParseAudit(unittest.TestCase):
    def test_lists_vulnerable_packages_with_fix(self):
        ok, d = release.parse_audit(json.dumps(AUDIT))
        self.assertFalse(ok)
        self.assertIn("setuptools 84.0.0: 1 known (fixed in 84.1.0)", d)
        self.assertNotIn("pypdf", d)

    def test_clean(self):
        ok, d = release.parse_audit(json.dumps({"dependencies": [{"name": "pypdf", "version": "7.4.1", "vulns": []}]}))
        self.assertTrue(ok)
        self.assertIn("no known vulnerabilities in 1 packages", d)

    def test_unparseable_output_is_a_skip_not_a_failure(self):
        ok, d = release.parse_audit("", "network unreachable")
        self.assertTrue(ok)
        self.assertIn("audit skipped", d)


class NeverBlocks(unittest.TestCase):
    def test_vulnerable_audit_does_not_fail_the_gate(self):
        good = (True, "fine")
        with mock.patch.object(release, "check_tests", return_value=good), \
             mock.patch.object(release, "check_secrets", return_value=good), \
             mock.patch.object(release, "check_invariants", return_value=good), \
             mock.patch.object(release, "check_outputs", return_value=good), \
             mock.patch.object(release, "check_approval", return_value=good), \
             mock.patch.object(release, "check_deps", return_value=(False, "setuptools 84.0.0: 1 known")), \
             mock.patch.object(release, "passed_before", return_value=True), \
             mock.patch.object(release, "fingerprint", return_value="x"), \
             mock.patch.object(release, "STATE", "logs/test-release-state.json"):
            import tempfile
            from pathlib import Path
            with tempfile.TemporaryDirectory() as td:
                rec = release.run(Path(td), {}, log=lambda *_: None)
        self.assertTrue(rec["passed"])
        self.assertFalse(rec["advisory"]["deps"]["ok"])


if __name__ == "__main__":
    unittest.main()
