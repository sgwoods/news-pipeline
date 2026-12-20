"""Claude Code pinned to a version the pipeline was rehearsed on (12-20: 2.1.353 passed a no-send rebuild and
compare; Homebrew carries only 2.1.345). A missing pinned install never stops a run: `claude` on PATH instead."""
import os
import stat
import tempfile
import unittest
from pathlib import Path

from pipeline import llm


class Pin(unittest.TestCase):
    def test_pinned_when_present_else_path(self):
        d = Path(tempfile.mkdtemp())
        exe = d / "claude"
        exe.write_text("#!/bin/sh\necho 2.1.353\n")
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        self.assertEqual(llm.ClaudeCode({"command": str(exe)}).cmd, str(exe))
        self.assertEqual(llm.ClaudeCode({"command": str(d / "missing" / "claude")}).cmd, "claude")
        self.assertEqual(llm.ClaudeCode({"command": "claude"}).cmd, "claude")
        self.assertEqual(llm.ClaudeCode.resolve("~/no/such/claude"), "claude")
        self.assertTrue(llm.ClaudeCode.resolve("~/x").startswith("claude") or os.sep in llm.ClaudeCode.resolve("~/x"))


if __name__ == "__main__":
    unittest.main()
