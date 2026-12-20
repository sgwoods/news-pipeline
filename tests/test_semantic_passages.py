"""Passages found by meaning for the deep dive's fact check (weekly review 12-20, candidate 2; Steven: "2, yes when
you can"). The CNAS passage is from the CNAS report cited by the 12-21 test draft; the embedder here is a fake
(bag of words), never Ollama."""
import unittest

from pipeline import audit, semantic

CNAS = ("This technique involves placing secure landmark servers in key positions around the globe. Researchers have "
        "estimated that pure-software delay-based location verification could be implemented with less than $1 million "
        "of investment, adding that this implementation seems both feasible and relatively cheap.")
NOISE = " ".join(f"Nvidia said chip shipment {i} went to a customer in Asia." for i in range(40))
VOCAB = ["location", "verification", "million", "software", "investment", "nvidia", "shipment", "customer", "cheap"]


def fake_embed(items):
    return [[t.lower().count(w) for w in VOCAB] for t in items]


class Ranker(unittest.TestCase):
    def test_closest_passage_first_and_cached(self):
        calls = []
        r = semantic.Ranker({}, embed=lambda xs: calls.append(len(xs)) or fake_embed(xs))
        top = r.top([NOISE, CNAS], "Software location checks would cost under $1 million to build.", 2)
        self.assertIn("less than $1 million", top[0])
        r.top([NOISE, CNAS], "Location verification is cheap.", 2)
        self.assertEqual(len(calls), 4)                          # 2 sources once each, then one call per claim

    def test_failure_falls_back_to_words(self):
        def boom(xs):
            raise ConnectionError("ollama down")
        r = semantic.Ranker({}, embed=boom)
        self.assertEqual(r.top([CNAS], "anything"), [])
        self.assertIn("ollama down", r.failed)

    def test_excerpt_puts_meaning_first_when_on(self):
        claim = "Software location checks would cost under $1 million to build."
        try:
            audit.SEMANTIC = semantic.Ranker({}, embed=fake_embed)
            self.assertIn("less than $1 million", audit._excerpt([NOISE, CNAS], claim, 400))
        finally:
            audit.SEMANTIC = None
        self.assertEqual(semantic.scfg({})["enabled"], False)    # off unless config turns it on


if __name__ == "__main__":
    unittest.main()
