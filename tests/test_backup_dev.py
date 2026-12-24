"""Unshipped work off the Mac (Steven, 12-15): ./np backup dev pushes every local branch but main to the PRIVATE
remote as backup/<branch>, only from production, only after confirming the remote is private."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import publish, release


def done(out="", code=0):
    return subprocess.CompletedProcess([], code, out, "")


class BackupDev(unittest.TestCase):
    def run_with(self, branches, visibility="PRIVATE"):
        calls = []

        def fake(cmd, cwd=None, check=True, timeout=None):
            calls.append(cmd)
            if cmd[:3] == ["git", "remote", "get-url"]:
                return done("https://github.com/example/private-repo.git\n")
            if cmd[:3] == ["gh", "repo", "view"]:
                return done(visibility + "\n")
            if cmd[:2] == ["git", "for-each-ref"]:
                return done("\n".join(branches) + "\n")
            return done()
        with mock.patch.object(publish, "_run", side_effect=fake), mock.patch.object(release, "require"), \
                mock.patch("shutil.which", return_value="/usr/bin/gh"):
            msg = publish.backup_dev(Path(tempfile.mkdtemp()), {})
        return msg, calls

    def test_pushes_every_branch_but_main_as_backup(self):
        msg, calls = self.run_with(["main", "dev", "charts", "backup/old"])
        push = [c for c in calls if c[:2] == ["git", "push"]][0]
        self.assertEqual(push[-2:], ["dev:refs/heads/backup/dev", "charts:refs/heads/backup/charts"])
        self.assertNotIn("main", " ".join(push[5:]).replace("refs/heads", ""))
        self.assertIn("backed up 2 branch(es)", msg)

    def test_refuses_a_remote_that_is_not_private(self):
        with self.assertRaises(RuntimeError):
            self.run_with(["dev"], visibility="PUBLIC")

    def test_refused_in_staging(self):
        with mock.patch("pipeline.env.staging", return_value=True):
            with self.assertRaises(release.ReleaseBlocked):
                publish.backup_dev(Path(tempfile.mkdtemp()), {})

    def test_nightly_after_the_rehearsal_record(self):
        src = (Path(__file__).resolve().parent.parent / "run.py").read_text("utf-8")
        body = src.split("def _rehearsal_record", 1)[1].split("local = {", 1)[0]
        self.assertIn("record_rehearsal", body)
        self.assertIn("publish.backup_dev", body)
        self.assertLess(body.index("record_rehearsal"), body.index("publish.backup_dev"))   # the record comes first


if __name__ == "__main__":
    unittest.main()
