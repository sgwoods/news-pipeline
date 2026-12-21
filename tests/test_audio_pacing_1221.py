"""Pauses as heard (Steven, 12-21: "inappropriate breaks"): Kokoro pads every clip with ~0.4 s of silence at both
ends, so on top of the pauses we add, a change of speaker in the 12-21 deep dive was ~2.1 s of dead air and a
paragraph ~1.5 s. Clips are trimmed to EDGE_KEEP, and two turns of one exchange get TURN_PAUSE, not the 0.9 s
section pause. Also: the dive prompts keep names to the start of a turn."""
import tempfile
import unittest
import wave
from pathlib import Path

from pipeline import audio, deepdive


class Pacing(unittest.TestCase):
    def test_trim_edges_keeps_the_speech_and_a_little_air(self):
        import numpy as np
        a = np.concatenate([np.zeros(9600), np.full(4800, 0.2), np.zeros(9600)]).astype("float32")
        t = audio.trim_edges(a, 24000)
        keep = int(24000 * audio.EDGE_KEEP)
        self.assertEqual(len(t), 4800 + 2 * keep)
        self.assertEqual(len(audio.trim_edges(np.zeros(100, dtype="float32"))), 100)     # all silence: unchanged

    def test_kokoro_clips_are_trimmed(self):
        import numpy as np

        def pipe(text, voice=None, speed=None, split_pattern=None):
            yield None, None, np.concatenate([np.zeros(9600), np.full(2400, 0.2), np.zeros(9600)]).astype("float32")
        k = audio.Kokoro("af_bella")
        k._pipe = pipe
        with tempfile.TemporaryDirectory() as td:
            w = Path(td) / "x.wav"
            k.synth("One sentence.", w)
            n = wave.open(str(w)).getnframes()
        self.assertEqual(n, 2400 + 2 * int(24000 * audio.EDGE_KEEP) + int(24000 * 0.25))

    def test_turns_of_one_exchange_get_the_short_pause(self):
        parts = [("why_today", "a"), ("evidence~host", "b"), ("evidence~sceptic", "c"), ("evidence~host", "d"),
                 ("readings~host", "e"), ("so_what", "f")]
        self.assertEqual([audio.is_turn_change(parts, i) for i in range(len(parts))],
                         [False, True, True, False, False, False])
        self.assertLess(audio.TURN_PAUSE + 0.25, 0.9)

    def test_names_only_at_the_start_of_a_turn(self):
        self.assertIn("only as the first word of a turn", deepdive.INTERJECTIONS)
        self.assertNotIn("now and then", deepdive.INTERJECTIONS)
        flag = (Path(deepdive.__file__).parent / "prompts" / "deepdive_flagship.md").read_text("utf-8")
        self.assertIn("only as the first word of a turn", flag)


if __name__ == "__main__":
    unittest.main()
