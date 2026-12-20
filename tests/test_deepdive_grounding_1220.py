"""The deep dive's fact check finds what its sources say (Steven, 12-20: "3. yes" to a source-backed dive). On
12-20 sentences were held as "not found" though their sources said them: the excerpts matched only capitalised words
and figures, and only 8 of 12 sources were read. Passages are from the 12-20 sources (math.mit.edu/~drew/erh,
the-decoder.com)."""
import unittest

from pipeline import audit

SORRY = ("The Lean files were compiled with Lean 4. A sorry is a placeholder that stands in for a missing proof, "
         "and Lean reports it only as a warning. The repository has 2008 modules.")
NOISE = " ".join(f"Lean module {i} was compiled and the Lean kernel accepted it." for i in range(60))
QUOTE = ("Abhishek Saha said the proof reads like a psychedelic dream conjured up by a superhuman AI. "
         "The Clay Mathematics Institute did not comment.")


class Excerpts(unittest.TestCase):
    def test_lowercase_words_find_the_right_paragraph(self):
        ex = audit._excerpt([NOISE, SORRY], "A placeholder called sorry can stand in for a missing proof, and Lean "
                                            "only warns about it.", 600)
        self.assertIn("placeholder", ex[:300])

    def test_a_quoted_phrase_ranks_first(self):
        ex = audit._excerpt([NOISE, QUOTE], "Abhishek Saha said the ERH proof 'reads like a psychedelic dream "
                                            "conjured up by a superhuman AI.'", 400)
        self.assertTrue(ex.startswith("Abhishek Saha said"))

    def test_footnote_numbers_and_long_sentences(self):
        cnas = ("The core functionality could already be available in NVIDIA's attestation interface for H100 GPUs, "
                "which helps applications verify that a device has not been compromised.69 Researchers have estimated "
                "that pure-software delay-based location verification could be implemented with less than $1 million "
                "of investment, adding that this implementation seems both feasible and relatively cheap.70 Bandwidth")
        ex = audit._excerpt([NOISE, cnas * 1], "CNAS puts software-only location checks at under $1 million.", 400)
        self.assertIn("$1 million", ex)

    def test_arxiv_abstract_reads_the_paper(self):
        from pipeline import deepdive
        seen = []
        got = deepdive.source_text("https://arxiv.org/abs/2509.07637", {},
                                   fetch=lambda u, c, n: seen.append(u) or ("x" * 5000 if "/html/" in u else "abs"))
        self.assertEqual((seen, len(got)), (["https://arxiv.org/html/2509.07637"], 5000))

    def test_writer_is_told_to_mark_its_own_conclusions(self):
        from pipeline import stages
        for name in ("deepdive_write", "deepdive_flagship"):
            self.assertIn("never state it as a sourced fact", stages.prompt(name)[0])


if __name__ == "__main__":
    unittest.main()
