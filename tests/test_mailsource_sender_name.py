"""2026-12-12: TLDR editions (all from dan@tldrnewsletter.com) dropped the "TLDR" subject prefix; newsletters.yaml
`sender_name:` (a regex on the From display name) picks the edition instead."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path

from pipeline import mailsource

NOW = dt.datetime(2026, 12, 12, 12, 0, tzinfo=dt.timezone.utc)
YAML = ("- name: TLDR AI\n  from: [tldr.tech, dan@tldrnewsletter.com]\n  sender_name: \"^TLDR AI$\"\n"
        "  subject: \"^TLDR AI\"\n  web: https://tldr.tech/ai\n  tier: wire\n"
        "- name: TLDR Tech\n  from: [tldr.tech, dan@tldrnewsletter.com]\n  sender_name: \"^TLDR$\"\n"
        "  web: https://tldr.tech/\n  tier: wire\n"
        "- name: The Rundown AI\n  from: [therundown.ai]\n  web: https://www.therundown.ai/\n")


def raw(frm: str, subject: str = "OpenAI ships a new model, Nvidia earnings") -> bytes:
    return (f"From: {frm}\nTo: you+briefing@example.com\nSubject: {subject}\n"
            "Date: Sat, 12 Dec 2026 10:00:00 +0000\nMessage-ID: <x{abs(hash(frm + subject))}@tldrnewsletter.com>\n"
            "Content-Type: text/plain\n\nHeadlines today.\n").encode()


class SenderName(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "newsletters.yaml").write_text(YAML, "utf-8")
        self.nl = mailsource.load_newsletters(self.root)

    def test_loaded(self):
        self.assertEqual(self.nl[0]["sender_name"], "^TLDR AI$")
        self.assertEqual(self.nl[2]["sender_name"], "")

    def test_match_sender_by_display_name(self):
        ms = mailsource.match_sender
        self.assertEqual(ms("dan@tldrnewsletter.com", self.nl, "Gemini 4 is here", "TLDR AI")["name"], "TLDR AI")
        self.assertEqual(ms("dan@tldrnewsletter.com", self.nl, "Apple buys a chip firm", "TLDR")["name"], "TLDR Tech")
        self.assertEqual(ms("dan@tldrnewsletter.com", self.nl, "Rust 2.0", "tldr")["name"], "TLDR Tech")  # case-insensitive
        self.assertEqual(ms("dan@tldrnewsletter.com", self.nl, "Rust 2.0", "TLDR Dev"), "skip")
        self.assertEqual(ms("dan@tldrnewsletter.com", self.nl, "CSS tricks", "TLDR Web Dev"), "skip")
        self.assertEqual(ms("dan@tldrnewsletter.com", self.nl, "", ""), "skip")

    def test_subject_still_picks(self):
        self.assertEqual(mailsource.match_sender("dan@tldrnewsletter.com", self.nl, "TLDR AI 2026-10-01", "")["name"],
                         "TLDR AI")

    def test_unpatterned_entries_unchanged(self):
        self.assertEqual(mailsource.match_sender("news@therundown.ai", self.nl, "x", "Rundown")["name"], "The Rundown AI")
        self.assertIsNone(mailsource.match_sender("a@b.example", self.nl, "x", "TLDR AI"))

    def test_parse_message_uses_the_from_display_name(self):
        m = mailsource.mcfg({})
        it = mailsource.parse_message(raw('"TLDR AI" <dan@tldrnewsletter.com>'), self.nl, m, "r", NOW)
        self.assertEqual(it["person"], "TLDR AI")
        it = mailsource.parse_message(raw("TLDR <dan@tldrnewsletter.com>"), self.nl, m, "r", NOW)
        self.assertEqual(it["person"], "TLDR Tech")
        self.assertIsNone(mailsource.parse_message(raw("TLDR Dev <dan@tldrnewsletter.com>"), self.nl, m, "r", NOW))


if __name__ == "__main__":
    unittest.main()
