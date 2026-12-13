import unittest


class ImapTimeout(unittest.TestCase):
    """12-08: the 05:00 fetch hung from 05:24 to 18:12 on an IMAP read with no timeout; no edition that day."""

    def test_connect_passes_a_socket_timeout(self):
        from unittest import mock
        from pipeline import mailsource
        seen = {}

        class Box:
            def __init__(self, host, timeout=None):
                seen["host"], seen["timeout"] = host, timeout
            def login(self, *a):
                return "OK", []
        cfg = {"mail": {"host": "imap.example.test", "account": "a@example.test"}}
        with mock.patch("pipeline.mailsource.imaplib.IMAP4_SSL", Box), \
                mock.patch("pipeline.mailsource.password", lambda: "x"), \
                mock.patch("pipeline.mailsource.mcfg", lambda c: {"host": "imap.example.test", "account": "a@example.test"}), \
                mock.patch("pipeline.mailguard.GuardedIMAP", lambda box, cfg, purpose: box):
            mailsource.connect(cfg, "sources")
        self.assertEqual(seen["timeout"], 120.0)
