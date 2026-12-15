"""The hub contract (sgwoods/public AI-BRIEFING-EXPORT.md, PUBLIC_STATUS_INTERFACE.md, PROJECT-STATUS-CONTRACT.md),
checked 2026-12-15: field formats, the page's freshness panel from the same payload, no settings or operational
identifiers in the two files, ./np hub status writes nothing, and hub/ records what the hub actually holds."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

for _k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
    os.environ.pop(_k, None)

from pipeline import hub

CFG = {"publish": {"repo": "sgwoods/ai-briefing", "site_url": "https://sgwoods.github.io/ai-briefing/"},
       "code_repo": "sgwoods/news-pipeline"}
SRC = {"source_commit": "b" * 40, "source_commit_at": "2026-12-14T23:19:10Z", "source_ref": "v0.2.66-beta",
       "source_dirty": False}
UTC = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

CHANGELOG = """# Changelog

## Unreleased
- **Not yet released** (the editor, 12-15): never on the page.

## v0.2.66-beta · 2026-12-14
- **Podcast downloads** (the editor, 12-14): enclosures go through OP3 (`podcast.downloads: op3`; production only).
- Slack: #channel-b is read by the bot (`slack.channels`, id C0EXAMPLEA), not the user token.
- Email links carry `?utm_source=email`, so GoatCounter tells email readers from others; active subscribers.
- **Site analytics `analytics.goatcounter.code`** (the editor, 12-14): page views on the public site.

## v0.2.65-beta · 2026-12-14
- Morning check: no longer crashes when a new item carries a written critique.

## v0.2.64-beta · 2026-12-13
- **Older** release: not shown.
"""


def g(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout


class Contract(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "briefings" / "deepdives").mkdir(parents=True)
        (self.root / "briefings" / "2026-12-15.md").write_text("# x\n")
        (self.root / "CHANGELOG.md").write_text(CHANGELOG)

    def test_times_are_utc_z_and_repo_pushed_at_is_the_source_time(self):
        m = hub.manifest(self.root, CFG, {**SRC, "source_commit_at": "2026-12-14T23:19:10Z"})
        for k in ("repo_pushed_at", "status_generated_at", "source_commit_at"):
            self.assertRegex(m[k], UTC)
        self.assertEqual(m["repo_pushed_at"], m["source_commit_at"])
        for k in ("status_sync", "source_build_at", "private_metadata"):     # Star Swarm's / private summaries' only
            self.assertNotIn(k, m)
        self.assertIsInstance(m["active"], bool)
        self.assertEqual(len(m["source_commit"]), 40)

    def test_freshness_panel_carries_the_payloads_commit_and_dirty_flag(self):
        m = hub.manifest(self.root, CFG, SRC)
        pg = hub.page(m, CFG, self.root)
        self.assertIn(f'data-source-commit="{m["source_commit"]}"', pg)
        self.assertIn('data-source-dirty="false"', pg)
        dirty = hub.page({**m, "source_dirty": True}, CFG, self.root)
        self.assertIn('data-source-dirty="true"', dirty)                       # never a hard-coded "false"
        for s in ('class="links"', 'class="button"', 'class="panel"', 'class="eyebrow"'):
            self.assertIn(s, pg)

    def test_release_notes_are_titles_only_without_settings_or_identifiers(self):
        pg = hub.page(hub.manifest(self.root, CFG, SRC), CFG, self.root)
        panel = pg[pg.index("<h2>Release notes</h2>"):]
        panel = panel[:panel.index("</section>")]
        for s in ("<h3>v0.2.66-beta · 2026-12-14</h3>", "<li>Podcast downloads</li>", "<li>Slack</li>",
                  "<li>Site analytics</li>", "<li>and 1 more change</li>", "<h3>v0.2.65-beta · 2026-12-14</h3>",
                  "<li>Morning check</li>", 'href="https://sgwoods.github.io/ai-briefing/releases/index.html"'):
            self.assertIn(s, panel)
        for bad in ("<code>", "op3", "C0EXAMPLEA", "channel-b", "goatcounter", "utm_source", "subscribers",
                    "the editor", "Not yet released", "v0.2.64-beta", "12-14)"):
            self.assertNotIn(bad, panel)

    def test_owner_first_name_never_becomes_a_title(self):
        (self.root / "CHANGELOG.md").write_text("## v0.2.66-beta · 2026-12-14\n- **Asked by Alex**: a change.\n")
        with mock.patch("pipeline.owner.get", return_value={"name": "Alex"}):
            pg = hub.page(hub.manifest(self.root, CFG, SRC), CFG, self.root)
        self.assertNotIn("Alex", pg)
        self.assertIn("<li>1 change</li>", pg)

    def test_status_build_writes_nothing(self):
        with mock.patch.object(hub, "source", return_value=SRC):
            b = hub.build(self.root, CFG, remote_check=False)
        self.assertEqual(set(b["files"]), set(hub.ALLOW))
        self.assertFalse((self.root / "hub").exists())


class PushRecord(unittest.TestCase):
    """push() against a local bare repository standing in for sgwoods/public."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "root"
        (self.root / "briefings" / "deepdives").mkdir(parents=True)
        (self.root / "briefings" / "2026-12-15.md").write_text("# x\n")
        self.origin = self.tmp / "public.git"
        g(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        seed = self.tmp / "seed"
        g(self.tmp, "clone", "-q", str(self.origin), str(seed))
        (seed / "index.html").write_text("hub\n")
        (seed / "data" / "projects").mkdir(parents=True)
        (seed / "data" / "projects" / "other.json").write_text("{}\n")
        g(seed, "add", "index.html", "data/projects/other.json")
        g(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "seed")
        g(seed, "push", "-q", "origin", "HEAD:main")
        g(self.tmp, "clone", "-q", str(self.origin), str(self.root / hub.HUB_DIR))
        self.seed = seed

    def _push(self):
        with mock.patch.object(hub, "source", return_value=SRC), mock.patch("pipeline.release.require"):
            return hub.push(self.root, CFG, log=lambda *_: None)

    def test_push_commits_only_the_two_files_and_records_them(self):
        sha = self._push()
        self.assertEqual(len(sha), 40)
        clone = self.root / hub.HUB_DIR
        self.assertEqual(g(clone, "log", "-1", "--format=%s").strip(), hub.MESSAGE)
        self.assertEqual(sorted(g(clone, "show", "--name-only", "--format=", "HEAD").split()), sorted(hub.ALLOW))
        self.assertEqual(g(self.origin, "rev-parse", "main").strip(), sha)          # pushed, no force needed
        for rel in hub.ALLOW:
            self.assertEqual((self.root / "hub" / rel).read_text(), (self.root / hub.HUB_DIR / rel).read_text())

    def test_no_op_records_what_the_hub_holds(self):
        self._push()
        held = {rel: (self.root / hub.HUB_DIR / rel).read_text() for rel in hub.ALLOW}
        with mock.patch.object(hub, "_utc", side_effect=lambda t=None: "2030-01-01T00:00:00Z"):
            out = self._push()
        self.assertIn("already current", out)
        for rel in hub.ALLOW:                       # the record keeps the hub's export time, not the unpushed one
            self.assertEqual((self.root / "hub" / rel).read_text(), held[rel])


if __name__ == "__main__":
    unittest.main()
