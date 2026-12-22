"""12-22: two of four ship rehearsals stopped on a deep dive whose writer answer (19,029 characters) carried no sources
("only 0 live source(s), 0 open"); the run after was fine (1,382 words, 9 live sources). Such an answer is now kept for
diagnosis and the writer is asked once more."""
import inspect
import tempfile
import unittest
from pathlib import Path

from pipeline import deepdive


class NoSources(unittest.TestCase):
    def test_has_sources(self):
        self.assertFalse(deepdive._has_sources({"sections": [{"id": "why_today", "text": "x"}]}))
        self.assertFalse(deepdive._has_sources({"sources": [{"url": "anthropic.com/conjectures"}]}))
        self.assertFalse(deepdive._has_sources("not json"))
        self.assertTrue(deepdive._has_sources({"sources": [{"url": "https://www.anthropic.com/conjectures"}]}))

    def test_raw_answer_is_kept(self):
        root = Path(tempfile.mkdtemp())
        deepdive._keep_raw(root, "2026-12-22", {"sections": []})
        self.assertEqual(len(list((root / "data/deepdives/raw").glob("2026-12-22-*.json"))), 1)

    def test_the_writer_is_asked_again(self):
        src = inspect.getsource(deepdive.run)
        i = src.index("if not _has_sources(out)")
        self.assertIn("stages._ask(llm_write", src[i:i + 400])


if __name__ == "__main__":
    unittest.main()
