"""The weekly pronunciation review (pipeline/pronreview.py) and its section in the weekly critic email (2026-12-12:
"pretraining" was voiced "prih-training"; the hyphenated form gets "pree-training")."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import critic, pronreview

# A stand-in for misaki: a few dictionary entries, enough to exercise the rules without its model files.
LEX = {"pretraining": "pɹɪtɹˈAnɪŋ", "pre-training": "pɹˌitɹˈAnɪŋ", "training": "tɹˈAnɪŋ",
       "pretrained": "pɹɪtɹˈAnd", "pre-trained": "pɹˌitɹˈAnd", "trained": "tɹˈAnd",
       "postwar": "pˌOstwˈɔɹ", "post-war": "pˈOstwˌɔɹ", "war": "wˈɔɹ",
       "reinvent": "ɹˌiənvˈɛnt", "re-invent": "ɹˌiɪnvˈɛnt", "invent": "ɪnvˈɛnt",
       "prevent": "pɹɪvˈɛnt", "pre-vent": "pɹˌivˈɛnt", "vent": "vˈɛnt",
       "decart": "dᵻkˈɑɹt", "de-cart": "dˌikˈɑɹt", "cart": "kˈɑɹt",
       "the": "ðə", "model": "mˈɑdᵊl", "is": "ɪz", "on": "ɑn", "data": "dˈATə", "said": "sˈɛd", "lab": "lˈæb",
       "built": "bˈɪlt", "by": "bI", "a": "ə", "new": "nˈu", "talks": "tˈɔks", "about": "əbˈWt", "at": "æt",
       "while": "wˈIl", "after": "ˈæftəɹ", "work": "wˈɜɹk", "we": "wi", "and": "ænd", "says": "sˈɛz", "it": "ɪt"}
GOLDS = {"postwar", "reinvent", "prevent", "training", "trained", "war", "invent", "vent", "cart"} | {
    k for k in LEX if k.isalpha() and len(k) < 6}
SILVERS = {"pretraining", "pretrain", "decart"}


class FakePh:
    def __init__(self):
        self.golds, self.silvers, self.fallback = GOLDS, SILVERS, None

    def __call__(self, word):
        return LEX.get(word.lower())

    known = pronreview.Phonemizer.known
    gold = pronreview.Phonemizer.gold
    lexical = pronreview.Phonemizer.lexical

    def guess(self, word):
        return "gɛs"


class PrefixCheck(unittest.TestCase):
    def setUp(self):
        self.ph = FakePh()

    def test_a_reduced_prefix_is_flagged_with_the_hyphenated_form(self):
        hit = pronreview.prefix_check("pretraining", self.ph)
        self.assertEqual(hit["proposed"], "pre-training")
        self.assertEqual(hit["solid"], "pɹɪtɹˈAnɪŋ")
        self.assertEqual(pronreview.prefix_check("Pretraining", self.ph)["proposed"], "Pre-training")

    def test_an_inflection_of_a_derived_word_is_flagged(self):
        self.assertEqual(pronreview.prefix_check("pretrained", self.ph)["proposed"], "pre-trained")

    def test_dictionary_words_stress_only_and_rest_changes_are_not(self):
        for w in ("prevent", "postwar", "reinvent"):
            self.assertIsNone(pronreview.prefix_check(w, self.ph), w)

    def test_stems(self):
        self.assertIn("rely", pronreview.stems("relies"))
        self.assertIn("rank", pronreview.stems("ranking"))
        self.assertIn("train", pronreview.stems("trained"))


class Build(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        b = self.root / "briefings"
        (b / "deepdives").mkdir(parents=True)
        (b / "2026-12-12.spoken.txt").write_text(
            "[Intro]\nThe model is pretrained on data. Pretraining at Decart is new.\n\n[Story 1]\n"
            "Zorblax said the lab built it. [Hwang](/hwɑŋ/) talks about Zorblax.\n", "utf-8")
        (b / "deepdives" / "2026-12-11.spoken.txt").write_text(
            "[Opener]\nWe talk about pretraining, and Zorblax says it.\n", "utf-8")
        (b / "2026-12-01.spoken.txt").write_text("Outside the window: Oldword pretraining.\n", "utf-8")
        t = self.root / "data" / "transcripts"
        t.mkdir(parents=True)
        (t / "2026-12-12.json").write_text(json.dumps({"names": [
            {"word": "Zorblax", "heard": "sore blacks", "entry": False, "acronym": False, "close": False}]}), "utf-8")
        logs = self.root / "logs"
        logs.mkdir()
        (logs / "run-20261211T080000.log").write_text(
            "08:00 INFO pronunciation: check these in pronunciations.yaml: WIRED, v2\n", "utf-8")
        (logs / "run-20261130T080000.log").write_text(
            "08:00 INFO pronunciation: check these in pronunciations.yaml: OLDTOKEN\n", "utf-8")
        (self.root / "pronunciations.yaml").write_text('Huang: "[Hwang](/hwɑŋ/)"\n', "utf-8")

    def build(self):
        return pronreview.build(self.root, {}, days=7, end="2026-12-12", ph=FakePh())

    def test_candidates_are_merged_ranked_and_carry_entries(self):
        rep = self.build()
        by = {c["word"].lower(): c for c in rep["candidates"]}
        pre = by["pretraining"]
        self.assertEqual(rep["candidates"][0]["word"].lower(), "pretraining")     # a ready fix first
        self.assertEqual(pre["sources"], ["prefix"])
        self.assertEqual(pre["days"], ["2026-12-11", "2026-12-12"])               # 12-01 is outside the window
        self.assertEqual(pronreview.entry_lines(pre), ['pretraining: "pre-training"', 'Pretraining: "Pre-training"'])
        self.assertTrue(pre["changes"])
        self.assertIn("pretrained", by)
        z = by["zorblax"]                                                         # misheard and unknown, merged
        self.assertEqual(z["sources"], ["misheard", "unknown"])
        self.assertEqual(z["heard"], "sore blacks")
        self.assertEqual(z["proposed"], "")
        self.assertTrue(z["example"].startswith("Zorblax said the lab built it"))
        self.assertIn("wired", by)
        self.assertEqual(by["wired"]["sources"], ["lint"])
        self.assertNotIn("oldtoken", by)
        self.assertNotIn("oldword", by)
        self.assertNotIn("prefix", by.get("decart", {}).get("sources", []))       # a name, only ever capitalised
        self.assertNotIn("hwang", by)                                             # given as phonemes
        self.assertEqual(rep["counts"]["prefix"], 2)

    def test_markdown_table(self):
        md = pronreview.markdown(self.build())
        self.assertIn("| pretraining | prefix | 2 |", md)
        self.assertIn('pretraining: "pre-training"', md)
        self.assertIn("heard “sore blacks”", md)

    def test_without_misaki_the_other_detectors_still_report(self):
        with mock.patch.object(pronreview, "Phonemizer", side_effect=ImportError("No module named 'misaki'")):
            rep = pronreview.build(self.root, {}, days=7, end="2026-12-12")
        self.assertFalse(rep["misaki"])
        self.assertIn("misaki unavailable", rep["error"])
        self.assertEqual({w for c in rep["candidates"] for w in c["sources"]}, {"misheard", "lint"})
        self.assertIn("misaki unavailable", pronreview.markdown(rep))

    def test_main_prints_the_review(self):
        with mock.patch.object(pronreview, "build", return_value={"end": "2026-12-12", "days": 3, "candidates": [],
                                                                  "counts": {}, "texts": 0}) as b, \
                mock.patch("builtins.print") as p:
            self.assertEqual(pronreview.main(self.root, {}, ["3"]), 0)
        self.assertEqual(b.call_args.args[2], 3)
        self.assertIn("Nothing to review", p.call_args.args[0])


class CriticSection(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        from tests.test_critic import week
        critic.save(self.root, week("2026-12-12", 6))

    def test_the_email_has_a_pronunciation_table(self):
        rep = {"end": "2026-12-12", "days": 7, "misaki": True, "texts": 3, "counts": {"prefix": 1, "misheard": 1},
               "candidates": [
                   {"word": "pretraining", "sources": ["prefix"], "days": ["2026-12-11", "2026-12-12"], "n": 4,
                    "proposed": "pre-training", "changes": True, "heard": "", "note": "", "forms": ["pretraining"]},
                   {"word": "Zorblax", "sources": ["misheard"], "days": ["2026-12-12"], "n": 1, "proposed": "",
                    "changes": None, "heard": "sore blacks", "note": ""}]}
        with mock.patch.object(pronreview, "build", return_value=rep) as b:
            m = critic.render(self.root, cfg={"paths": {}})
        self.assertEqual(b.call_args.kwargs["end"], "2026-12-12")
        self.assertIn("<h2", m["html"])
        self.assertIn("Pronunciation review", m["html"])
        self.assertIn("pretraining: &quot;pre-training&quot;", m["html"])
        self.assertIn('heard &quot;sore blacks&quot;', m["html"])
        self.assertIn("PRONUNCIATION REVIEW", m["text"])
        self.assertIn('pretraining (prefix; 2d): pretraining: "pre-training"', m["text"])
        self.assertIn("Content selection (18)", m["text"])                       # the other sections are unchanged

    def test_no_misaki_says_so(self):
        rep = {"end": "2026-12-12", "days": 7, "misaki": False, "error": "misaki unavailable: ImportError: x",
               "texts": 1, "counts": {}, "candidates": []}
        with mock.patch.object(pronreview, "build", return_value=rep):
            m = critic.render(self.root)
        self.assertIn("the prefix and unknown-word checks were skipped", m["html"])

    def test_an_error_never_breaks_the_email(self):
        with mock.patch.object(pronreview, "build", side_effect=RuntimeError("boom")):
            m = critic.render(self.root)
        self.assertIn("Pronunciation review unavailable: RuntimeError: boom", m["html"])
        self.assertIn("Top suggestions this week", m["html"])


try:
    import misaki  # noqa: F401
    HAVE_MISAKI = True
except Exception:  # noqa: BLE001
    HAVE_MISAKI = False


@unittest.skipUnless(HAVE_MISAKI, "misaki not installed")
class RealMisaki(unittest.TestCase):
    """The voice's real G2P on the words from the 2026-12-12 report."""

    @classmethod
    def setUpClass(cls):
        cls.ph = pronreview.Phonemizer()

    def test_flagged(self):
        for w in ("pretraining", "pretrained", "rerank"):
            hit = pronreview.prefix_check(w, self.ph)
            self.assertIsNotNone(hit, w)
            self.assertNotEqual(self.ph(hit["proposed"]), self.ph(w))

    def test_not_flagged(self):
        for w in ("reinvent", "cooperate", "preview", "prefix", "coauthor", "nonprofit", "postwar", "prevent",
                  "present", "research", "relies", "replied", "deliveries"):
            self.assertIsNone(pronreview.prefix_check(w, self.ph), w)


if __name__ == "__main__":
    unittest.main()
