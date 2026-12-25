"""Holiday greetings (Steven, 2026-12-24): email, site page, spoken opening and bells, config-driven."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import audio, deepdive, holiday, mailer, sonic

GREET = "Merry Christmas, and happy holidays to everyone reading. Here is today's AI Briefing."
SAY = "Merry Christmas, and happy holidays to everyone listening."
HOL = {"12-25": {"name": "Christmas", "greeting": GREET, "spoken": SAY, "sound": "bells"}}
CFG = {"holidays": HOL}
DAY = "2026-12-25"

MD = """# AI Briefing · Friday, December 25, 2026

**The day in brief.** Quiet day for the industry.

## Top of mind
- One thing happened.

## Must read
### 1. A headline
*Sources: Reuters*
"""


class TestHoliday(unittest.TestCase):
    def test_match_and_recurs(self):
        self.assertEqual(holiday.greeting(CFG, DAY), GREET)
        self.assertEqual(holiday.greeting(CFG, "2027-12-25"), GREET)
        self.assertEqual(holiday.spoken(CFG, DAY), SAY)
        self.assertEqual(holiday.sound(CFG, DAY), "bells")

    def test_no_match_is_empty(self):
        for cfg, day in ((CFG, "2026-12-24"), ({}, DAY), ({"holidays": None}, DAY), (None, DAY), (CFG, "")):
            self.assertIsNone(holiday.today(cfg, day))
            self.assertEqual(holiday.greeting(cfg, day), "")
            self.assertEqual(holiday.greeting_html(cfg, day), "")

    def test_prefix_parts(self):
        parts = [("Intro", "This is the AI Briefing."), ("Story 1", "x")]
        out = holiday.prefix_parts(parts, CFG, DAY)
        self.assertEqual(out[0][1], SAY + " This is the AI Briefing.")
        self.assertEqual(out[1], parts[1])
        self.assertEqual(holiday.prefix_parts(out, CFG, DAY), out)           # not twice
        self.assertIs(holiday.prefix_parts(parts, CFG, "2026-12-24"), parts)

    def test_email(self):
        base = {"publish": {"site_url": "https://example.org/x/"}}
        plain = mailer.render(DAY, MD, base)
        hol = mailer.render(DAY, MD, {**base, **CFG})
        self.assertNotIn("Merry Christmas", plain["html"] + plain["text"])
        self.assertEqual(hol["subject"], plain["subject"])
        self.assertIn(GREET.replace("'", "&#x27;"), hol["html"])
        self.assertTrue(hol["text"].index(GREET) < hol["text"].index("TOP OF MIND"))
        other = mailer.render("2026-12-24", MD, {**base, **CFG})            # another day: byte-for-byte as without it
        self.assertEqual(other, mailer.render("2026-12-24", MD, base))

    def test_deep_dive_opener(self):
        cfg = {"audio": {"host_name": "Ava"}, **CFG}
        t = "Deep dive: A Topic"
        on = deepdive.dive_opener(DAY, t, cfg, False, [])
        off = deepdive.dive_opener("2026-12-24", t, cfg, False, [])
        self.assertNotIn("Merry", on)               # only the daily briefing carries the greeting (combined episode)
        self.assertNotIn("Merry", off)

    def test_site_greeting_html(self):
        self.assertIn("Merry Christmas", holiday.greeting_html(CFG, DAY))


class TestBells(unittest.TestCase):
    def test_for_audio_unchanged_without_holiday(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertIsNone(sonic.for_audio(root))
            self.assertIsNone(sonic.for_audio(root, CFG, "2026-12-24"))

    def test_bells_synthesised_and_cached(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("numpy missing")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b = sonic.for_audio(root, CFG, DAY)
            self.assertEqual(set(b), {"holiday"})
            p = Path(b["holiday"])
            self.assertTrue(p.is_file())
            first = p.read_bytes()
            p.unlink()
            sonic.holiday_sound(root, "bells")
            self.assertEqual(p.read_bytes(), first)                          # deterministic
            import wave
            w = wave.open(str(p))
            secs = w.getnframes() / w.getframerate()
            self.assertTrue(3.0 <= secs <= 6.0, secs)

    def test_render_puts_bells_before_logo(self):
        calls = []

        class Eng:
            def synth(self, text, out):
                audio._write_wav(out, __import__("numpy").zeros(2400), 24000)

        def fake_run(cmd, **kw):
            calls.append(Path(cmd[cmd.index("-i") + 1]).read_text())
            return mock.Mock()
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy missing")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            for n in ("logo", "holiday"):
                audio._write_wav(td / f"{n}.wav", np.zeros(2400), 24000)
            brand = {"logo": str(td / "logo.wav"), "holiday": str(td / "holiday.wav")}
            with mock.patch("shutil.which", return_value="/usr/bin/ffmpeg"), mock.patch("subprocess.run", fake_run):
                audio.render_mp3(Eng(), [("Intro", "hello")], td / "o.mp3", "t", brand=brand)
                audio.render_mp3(Eng(), [("Intro", "hello")], td / "o.mp3", "t", brand={"logo": brand["logo"]})
        order = [l.split("/")[-1].rstrip("'") for l in calls[0].splitlines()]
        self.assertEqual(order[0], "holiday.wav")
        self.assertEqual(order[2], "logo.wav")
        self.assertNotIn("holiday", calls[1])


class TestConfig(unittest.TestCase):
    def test_real_config_has_christmas(self):
        p = Path(__file__).resolve().parent.parent / "config.yaml"
        if not p.is_file():
            self.skipTest("no config.yaml (public export)")
        import yaml
        h = yaml.safe_load(p.read_text("utf-8")).get("holidays", {}).get("12-25", {})
        self.assertEqual(h.get("sound"), "bells")
        self.assertTrue(h.get("greeting") and h.get("spoken"))


if __name__ == "__main__":
    unittest.main()
