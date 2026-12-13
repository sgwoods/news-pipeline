"""Steven, 12-13: a daily run that is building from the archive because the network is down does not also wait
up to an hour for `claude -p`; it probes once and carries on."""
import unittest
from unittest import mock

import run


class _CC:
    cmd = "claude"

    def __init__(self):
        self.waited = []

    def wait_until_answering(self, minutes, every, log=None):
        self.waited.append(minutes)
        return {"ok": False, "detail": "network unreachable", "ms": 0}


class EditorCheckNetworkDown(unittest.TestCase):
    def _check(self, record):
        cc = _CC()
        r = mock.Mock(record={"stages": {}, **record}, day="2026-12-13", log=mock.Mock())
        cfg = {"llm": {"claude_code": {"wait_minutes": 60, "retry_every_minutes": 10}}}
        with mock.patch("shutil.which", lambda c: "/usr/local/bin/claude"), \
                mock.patch("run._notify"), mock.patch("run._alert"):
            run._editor_check(r, cfg, {"critique": cc})
        return cc.waited

    def test_network_down_probes_once(self):
        self.assertEqual(self._check({"limited": "built from archive: network down"}), [0.0])
        self.assertEqual(self._check({"limited": "built from archive: network down during fetch"}), [0.0])

    def test_network_up_keeps_the_wait(self):
        self.assertEqual(self._check({}), [60.0])


if __name__ == "__main__":
    unittest.main()
