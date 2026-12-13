import os
import unittest
from unittest import mock

from pipeline import llm


class ClaudeIsolation(unittest.TestCase):
    def setUp(self):
        llm.ClaudeCode._help = "--strict-mcp-config --mcp-config --tools --allowedTools --disallowedTools"

    def tearDown(self):
        llm.ClaudeCode._help = None

    def test_no_tools_no_mcp(self):
        a = llm.ClaudeCode({}).build_args("sys")
        self.assertEqual(a[a.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", a)
        self.assertEqual(a[a.index("--mcp-config") + 1], '{"mcpServers": {}}')
        dis = a[a.index("--disallowedTools") + 1].split(",")
        for t in ("Bash", "Read", "WebFetch", "WebSearch", "Agent", "Task", "mcp__*"):
            self.assertIn(t, dis)
        self.assertNotIn("--allowedTools", a)

    def test_web_stage_gets_only_search_and_fetch(self):
        c = llm.ClaudeCode({})
        c.web = True
        a = c.build_args("sys")
        self.assertEqual(a[a.index("--tools") + 1], "WebSearch,WebFetch")
        self.assertEqual(a[a.index("--allowedTools") + 1], "WebSearch,WebFetch")
        self.assertIn("Bash", a[a.index("--disallowedTools") + 1])

    def test_secrets_never_reach_the_cli(self):
        os.environ["GMAIL_APP_PASSWORD"] = "abcdabcdabcdabcd"
        os.environ["SLACK_USER_TOKEN"] = "xoxp-1"
        try:
            env = llm.ClaudeCode.safe_env()
            self.assertNotIn("GMAIL_APP_PASSWORD", env)
            self.assertNotIn("SLACK_USER_TOKEN", env)
            self.assertIn("PATH", env)
        finally:
            del os.environ["GMAIL_APP_PASSWORD"], os.environ["SLACK_USER_TOKEN"]


if __name__ == "__main__":
    unittest.main()


class WaitForClaude(unittest.TestCase):
    """12-01: when `claude -p` is down at run start, wait for the login / usage window instead of shipping a shell."""

    def test_waits_then_answers(self):
        c = llm.ClaudeCode({})
        answers = iter([{"ok": False, "detail": "OAuth session expired", "ms": 5},
                        {"ok": False, "detail": "OAuth session expired", "ms": 5},
                        {"ok": True, "detail": "ok", "ms": 600}])
        slept, said = [], []
        c.probe = lambda: next(answers)
        r = c.wait_until_answering(60, 10, log=said.append, sleep=slept.append)
        self.assertTrue(r["ok"])
        self.assertEqual(len(said), 2)                   # two waits, each announced
        self.assertIn("OAuth session expired", said[0])

    def test_gives_up_after_the_window(self):
        c = llm.ClaudeCode({})
        c.probe = lambda: {"ok": False, "detail": "expired", "ms": 1}
        clock = iter([0, 0, 601, 1202, 3601, 3700, 3800])   # monotonic: start, loop checks
        with mock.patch("time.monotonic", lambda: next(clock)):
            r = c.wait_until_answering(60, 10, sleep=lambda s: None)
        self.assertFalse(r["ok"])
