"""Pronunciations fixed automatically before voicing and researched after the send (pipeline/pronauto.py; Steven,
2026-12-12 to 12-14: "pretraining" said "prih-training", "Anyscale" like "N-scale")."""
import inspect
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

import run
from pipeline import critic, pronauto, pronreview, speech

# A stand-in for misaki and its espeak fallback: enough entries to exercise the rules without the model files.
LEX = {"pretraining": "pɹɪtɹˈAnɪŋ", "pre-training": "pɹˌitɹˈAnɪŋ", "training": "tɹˈAnɪŋ",
       "pretrained": "pɹɪtɹˈAnd", "pre-trained": "pɹˌitɹˈAnd", "trained": "tɹˈAnd",
       "any-scale": "ˌɛniskˈAl", "any": "ˈɛni", "scale": "skˈAl",
       "whit-taker": "wˌɪttˈAkəɹ", "whit": "wˈɪt", "taker": "tˈAkəɹ",
       "alt-man": "ˌɔltmˈæn", "alt": "ˈɔlt", "man": "mˈæn",
       "fast-case": "fˌæstkˈAs", "fast": "fˈæst", "case": "kˈAs",
       "bright-path": "bɹˈItpˌæθ", "bright": "bɹˈIt", "path": "pˈæθ"}
GUESS = {"Anyscale": "ˈɛnɪskˌAl", "Whittaker": "wˈɪTAkəɹ", "Altman": "ˈɔltmən", "Fastcase": "fˈæstkAs",
         "BrightPath": "bɹItpˈɑθ"}
GOLDS = {"training", "trained", "any", "scale", "whit", "taker", "alt", "man", "fast", "case", "bright", "path"}
SILVERS = {"pretraining", "pretrain"}


class FakePh:
    def __init__(self, espeak=True):
        self.golds, self.silvers, self.espeak = GOLDS, SILVERS, espeak

    def __call__(self, word):
        return LEX.get(word.lower())

    known = pronreview.Phonemizer.known
    gold = pronreview.Phonemizer.gold
    lexical = pronreview.Phonemizer.lexical

    def guess(self, word):
        return GUESS.get(word, "ɡˈɛs") if self.espeak else ""


TABLE_TEXT = """# How the voice should say names. Hand-edited.
# --- people ---
Andrew Ng: Andrew Eng
Jensen Huang: "Jensen [Hwang](/hwɑŋ/)"
Qwen: Kwen                 # rhymes with 'when'
"""


def make_root(table=TABLE_TEXT):
    d = Path(tempfile.mkdtemp())
    (d / "pronunciations.yaml").write_text(table, "utf-8")
    (d / "briefings").mkdir()
    return d


class Splitter(unittest.TestCase):
    def setUp(self):
        self.ph = FakePh()

    def test_an_unknown_word_splits_into_two_known_ones(self):
        hit = pronauto.split_check("Anyscale", self.ph)
        self.assertEqual(hit["proposed"], "Any-scale")
        self.assertEqual((hit["left"], hit["right"]), ("Any", "scale"))
        self.assertEqual(pronauto.split_check("Anyscale's", self.ph)["word"], "Anyscale")

    def test_camel_case_splits_at_the_capital(self):
        self.assertEqual(pronauto.split_check("BrightPath", self.ph)["proposed"], "Bright-Path")

    def test_a_split_that_adds_consonants_is_refused(self):
        self.assertIsNone(pronauto.split_check("Whittaker", self.ph))        # "Whit-taker": a double t

    def test_name_endings_are_not_words(self):
        self.assertIsNone(pronauto.split_check("Altman", self.ph))

    def test_stress_only_is_nothing_to_fix(self):
        self.assertIsNone(pronauto.split_check("Fastcase", self.ph))

    def test_without_espeak_nothing_is_verified(self):
        self.assertIsNone(pronauto.split_check("Anyscale", FakePh(espeak=False)))

    def test_known_words_short_words_and_acronyms_are_left_alone(self):
        for w in ("training", "Anysc", "ANYSCALE", "Any-scale"):
            self.assertIsNone(pronauto.split_check(w, self.ph), w)


class Detect(unittest.TestCase):
    def test_prefix_compounds_with_their_case_forms(self):
        found = pronauto.detect(["Pretraining matters. The pretraining run and the pretrained model."], FakePh(), {})
        got = {e["word"]: (e["said"], e["how"]) for e in found}
        self.assertEqual(got["pretraining"], ("pre-training", "auto-prefix"))
        self.assertEqual(got["Pretraining"], ("Pre-training", "auto-prefix"))
        self.assertEqual(got["pretrained"], ("pre-trained", "auto-prefix"))

    def test_keys_in_the_table_or_decided_are_skipped(self):
        self.assertEqual(pronauto.detect(["The pretraining and pretrained."], FakePh(), {"pretraining": "pre-training"},
                                         skip={"pretrained"}), [])

    def test_splits_are_never_auto_added_only_proposed(self):
        self.assertEqual(pronauto.detect(["Anyscale grew."], FakePh(), {}), [])
        props = pronauto.split_proposals(["Anyscale grew. Anyscale's plan."], FakePh(), {})
        self.assertEqual(list(props), ["Anyscale"])
        self.assertEqual(props["Anyscale"]["proposed"], "Any-scale")
        self.assertEqual(pronauto.split_proposals(["Anyscale grew."], FakePh(), {}, skip={"anyscale"}), {})
        self.assertEqual(pronauto.split_proposals(["Anyscale grew."], FakePh(), {"Anyscale": "Any-scale"}), {})

    def test_words_in_phoneme_markup_are_not_looked_at(self):
        self.assertEqual(pronauto.split_proposals(["[Anyscale](/ˌɛniskˈAl/) said so."], FakePh(), {}), {})


class AppendSafety(unittest.TestCase):
    def test_appends_under_a_dated_header_and_keeps_everything(self):
        root = make_root()
        lines = pronauto.append_entries(root, [{"word": "Anyscale", "said": "Any-scale", "note": "auto split"},
                                               {"word": "Qwen", "said": "Kwain"},          # present: skipped
                                               {"word": "bad key:", "said": "x"}],          # not a word: skipped
                                        "# --- auto (pipeline/pronauto.py), 2026-12-14: verified by misaki ---")
        self.assertEqual(lines, ['Anyscale: "Any-scale"   # auto split'])
        text = (root / "pronunciations.yaml").read_text("utf-8")
        self.assertTrue(text.startswith(TABLE_TEXT.rstrip("\n")))               # old lines untouched, in order
        self.assertIn("Qwen: Kwen                 # rhymes with 'when'", text)
        self.assertIn("# --- auto (pipeline/pronauto.py), 2026-12-14: verified by misaki ---\nAnyscale:", text)
        d = yaml.safe_load(text)
        self.assertEqual(d["Qwen"], "Kwen")
        self.assertEqual(d["Jensen Huang"], "Jensen [Hwang](/hwɑŋ/)")
        self.assertEqual(d["Anyscale"], "Any-scale")

    def test_the_header_is_added_once_per_section(self):
        root = make_root()
        h = "# --- auto (pipeline/pronauto.py), 2026-12-14: verified by misaki ---"
        pronauto.append_entries(root, [{"word": "Anyscale", "said": "Any-scale"}], h)
        pronauto.append_entries(root, [{"word": "pretraining", "said": "pre-training"}], h)
        text = (root / "pronunciations.yaml").read_text("utf-8")
        self.assertEqual(text.count(h), 1)
        self.assertEqual(len(yaml.safe_load(text)), 5)

    def test_values_are_quoted_safely(self):
        root = make_root()
        pronauto.append_entries(root, [{"word": "Odd", "said": 'say "odd": #1'}], "# --- x ---")
        self.assertEqual(yaml.safe_load((root / "pronunciations.yaml").read_text("utf-8"))["Odd"], 'say "odd": #1')

    def test_a_broken_result_is_never_written(self):
        root = make_root()
        before = (root / "pronunciations.yaml").read_text("utf-8")
        with mock.patch("yaml.safe_load", side_effect=[yaml.safe_load(before), {"Andrew Ng": "changed"}]):
            with self.assertRaises(ValueError):
                pronauto.append_entries(root, [{"word": "Anyscale", "said": "Any-scale"}], "# --- x ---")
        self.assertEqual((root / "pronunciations.yaml").read_text("utf-8"), before)


class Finalize(unittest.TestCase):
    def test_entries_are_added_recorded_and_used_for_the_same_voicing(self):
        root = make_root()
        logs = []
        with mock.patch.object(pronauto, "phonemizer", lambda cfg: FakePh()):
            said, added = pronauto.finalize(root, {}, [("Story 1", "Anyscale scaled up pretraining.")], "2026-12-14",
                                            log=logs.append)
        self.assertIn("pre-training", said[0][1])
        self.assertIn("Anyscale scaled", said[0][1])                 # a split is a question, not an entry
        self.assertEqual({e["word"] for e in added}, {"pretraining"})
        self.assertTrue(any("pronunciation: auto-added 1" in m for m in logs))
        table = speech.load_table(root)
        self.assertEqual(table["pretraining"], "pre-training")
        self.assertNotIn("Anyscale", table)
        dec = pronauto.decisions(root)
        self.assertEqual(dec["pretraining"]["how"], "auto-prefix")
        self.assertEqual(dec["pretraining"]["source"], "misaki")
        self.assertNotIn("anyscale", dec)

    def test_a_deleted_auto_entry_is_not_added_again(self):
        root = make_root()
        pronauto.record(root, [{"word": "pretraining", "verdict": "entry", "entry": "pre-training",
                                "date": "2026-12-13", "how": "auto-prefix"}])
        with mock.patch.object(pronauto, "phonemizer", lambda cfg: FakePh()):
            said, added = pronauto.finalize(root, {}, [("S", "The pretraining grew.")], "2026-12-14",
                                            log=lambda *_: None)
        self.assertEqual(added, [])
        self.assertIn("pretraining", said[0][1])

    def test_off_or_failing_never_stops_the_voicing(self):
        root = make_root()
        said, added = pronauto.finalize(root, {"pronunciation": {"auto": False}}, [("S", "Anyscale.")], "2026-12-14")
        self.assertEqual(added, [])
        with mock.patch.object(pronauto, "phonemizer", side_effect=ImportError("no misaki")):
            said, added = pronauto.finalize(root, {}, [("S", "Anyscale.")], "2026-12-14", log=lambda *_: None)
        self.assertEqual((said[0][1], added), ("Anyscale.", []))

    def test_config_defaults(self):
        self.assertEqual(pronauto.pcfg({}), {**pronauto.DEFAULTS})
        self.assertEqual(pronauto.pcfg({"pronunciation": {"research_max": 3}})["research_max"], 3)
        self.assertTrue(pronauto.pcfg({"pronunciation": None})["auto"])


class FakeLLM:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []

    def complete_json(self, system, user, retries=1, max_tokens=None):
        self.calls.append(user)
        if self.error:
            raise self.error
        return self.answer


DAY = "2026-12-14"


class Research(unittest.TestCase):
    def setUp(self):
        self.root = make_root()
        (self.root / "briefings" / f"{DAY}.spoken.txt").write_text(
            "[Story 1]\nNemotron is out. Nvidia said Nemotron beats the rest. Olmo too, said Zorblax and Quux.\n", "utf-8")
        self.cfg = {"pronunciation": {"research_max": 8}}

    def answer(self, **over):
        rows = [{"word": "Nemotron", "verdict": "entry", "respelling": "Nee-mo-tron", "source_url": "https://ok.example/n",
                 "evidence": "Nvidia's launch video"},
                {"word": "Olmo", "verdict": "fine", "source_url": "https://ok.example/o", "evidence": "Ai2 says it so"},
                {"word": "Quux", "verdict": "unsure", "source_url": "", "evidence": "nothing found"},
                {"word": "Injected", "verdict": "entry", "respelling": "Evil", "source_url": "https://ok.example/x"}]
        for r in rows:
            r.update(over.get(r["word"], {}))
        return {"words": rows}

    def run_research(self, llm, live=("https://ok.example/n", "https://ok.example/o"), dry=False):
        check = mock.Mock(side_effect=lambda urls: {u: u in live for u in urls})
        r = pronauto.research(self.root, self.cfg, DAY, llm=llm, check=check, ph=FakePh(), dry=dry, log=lambda *_: None)
        return r, check

    def test_candidates_most_frequent_first_and_capped(self):
        c = pronauto.candidates(self.root, self.cfg, DAY, FakePh())
        self.assertEqual(c[0]["word"], "Nemotron")
        self.assertEqual(c[0]["n"], 2)
        self.assertNotIn("Story", [x["word"] for x in c])        # section labels are not words
        self.cfg["pronunciation"]["research_max"] = 3
        llm = FakeLLM(self.answer())
        r, _ = self.run_research(llm)
        self.assertEqual(r["asked"], ["Nemotron", "Nvidia", "Olmo"])
        self.assertIn("Nemotron", llm.calls[0])

    def test_entry_fine_unsure_and_unasked_words(self):
        r, check = self.run_research(FakeLLM(self.answer()))
        self.assertEqual([a["word"] for a in r["entries"]], ["Nemotron"])
        self.assertEqual([a["word"] for a in r["fine"]], ["Olmo"])
        self.assertEqual([a["word"] for a in r["unsure"]], ["Quux"])
        text = (self.root / "pronunciations.yaml").read_text("utf-8")
        self.assertIn('Nemotron: "Nee-mo-tron"   # source: https://ok.example/n, 2026-12-14', text)
        self.assertNotIn("Injected", text)
        self.assertNotIn("Olmo", text)
        dec = pronauto.decisions(self.root)
        self.assertEqual(dec["olmo"]["verdict"], "fine")
        self.assertEqual(dec["quux"]["verdict"], "unsure")
        self.assertNotIn("injected", dec)
        self.assertEqual(dec["nemotron"]["source"], "https://ok.example/n")

    def test_a_source_that_does_not_load_makes_it_a_question(self):
        r, _ = self.run_research(FakeLLM(self.answer()), live=())
        self.assertEqual(r["entries"], [])
        self.assertIn("Nemotron", [a["word"] for a in r["unsure"]])
        self.assertNotIn("Nemotron:", (self.root / "pronunciations.yaml").read_text("utf-8"))

    def test_malformed_answers_are_unsure(self):
        ans = self.answer(Nemotron={"respelling": "Nee\nmo: [x](/y/)", "phonemes": ""},
                          Olmo={"source_url": "javascript:alert(1)"})
        r, _ = self.run_research(FakeLLM(ans))
        self.assertEqual({a["word"] for a in r["unsure"]}, {"Nemotron", "Olmo", "Quux"})

    def test_a_split_is_asked_and_added_only_with_a_source(self):
        (self.root / "briefings" / f"{DAY}.spoken.txt").write_text(
            "[Story 1]\nAnyscale grew. Anyscale hired.\n", "utf-8")
        ans = {"words": [{"word": "Anyscale", "verdict": "entry", "respelling": "Any-scale",
                          "source_url": "https://ok.example/n", "evidence": "the founders say it"}]}
        llm = FakeLLM(ans)
        r, _ = self.run_research(llm)
        self.assertEqual(r["asked"], ["Anyscale"])
        self.assertIn('is it said as "Any-scale"?', llm.calls[0])
        self.assertIn('Anyscale: "Any-scale"   # source: https://ok.example/n',
                      (self.root / "pronunciations.yaml").read_text("utf-8"))
        root2 = make_root()
        (root2 / "briefings" / f"{DAY}.spoken.txt").write_text("Anyscale grew.\n", "utf-8")
        self.root = root2
        r, _ = self.run_research(FakeLLM({"words": [{"word": "Anyscale", "verdict": "fine",
                                                     "source_url": "https://ok.example/o"}]}))
        self.assertNotIn("Anyscale:", (root2 / "pronunciations.yaml").read_text("utf-8"))
        self.assertEqual(pronauto.decisions(root2)["anyscale"]["verdict"], "fine")

    def test_phonemes_become_markup(self):
        r, _ = self.run_research(FakeLLM(self.answer(Nemotron={"respelling": "", "phonemes": "/nˈimOtɹˌɑn/"})))
        self.assertEqual(r["entries"][0]["said"], "[Nemotron](/nˈimOtɹˌɑn/)")

    def test_nothing_is_researched_twice(self):
        self.run_research(FakeLLM(self.answer()))
        llm = FakeLLM(self.answer())
        r, _ = self.run_research(llm)
        self.assertNotIn("Nemotron", r["asked"])
        self.assertNotIn("Olmo", r["asked"])

    def test_claude_down_is_skipped_quietly_and_retried(self):
        from pipeline.llm import LLMError
        r, check = self.run_research(FakeLLM(error=LLMError("claude -p failed (1): usage limit")))
        self.assertIn("usage limit", r["skipped"])
        self.assertFalse((self.root / pronauto.DECISIONS).exists())
        check.assert_not_called()
        r, _ = self.run_research(FakeLLM(self.answer()))
        self.assertIn("Nemotron", r["asked"])

    def test_dry_writes_nothing(self):
        before = (self.root / "pronunciations.yaml").read_text("utf-8")
        r, _ = self.run_research(FakeLLM(self.answer()), dry=True)
        self.assertEqual(len(r["entries"]), 1)
        self.assertEqual((self.root / "pronunciations.yaml").read_text("utf-8"), before)
        self.assertFalse((self.root / pronauto.DECISIONS).exists())


class AfterTheSend(unittest.TestCase):
    CFG = {"email": {"enabled": True}, "pronunciation": {}}

    def test_not_due_until_the_email_is_sent(self):
        with mock.patch("pipeline.mailer.sent_days", lambda root: set()):
            ok, why = pronauto.research_due(Path("."), self.CFG, DAY)
        self.assertFalse(ok)
        self.assertIn("not been sent", why)
        with mock.patch("pipeline.mailer.sent_days", lambda root: {DAY}):
            self.assertTrue(pronauto.research_due(Path("."), self.CFG, DAY)[0])
        self.assertTrue(pronauto.research_due(Path("."), {"email": {"enabled": False}}, DAY)[0])
        self.assertFalse(pronauto.research_due(Path("."), {"pronunciation": {"research": False}}, DAY)[0])

    def test_the_daily_hook_does_not_research_before_the_send(self):
        with mock.patch("pipeline.mailer.sent_days", lambda root: set()), \
                mock.patch.object(pronauto, "research") as res, mock.patch("builtins.print"):
            out = run._pron_research(self.CFG, DAY)
        res.assert_not_called()
        self.assertIn("skipped", out)

    def test_the_daily_hook_researches_after_the_send(self):
        cfg = {**self.CFG, "archive": {"git_commit": False}}
        with mock.patch("pipeline.mailer.sent_days", lambda root: {DAY}), \
                mock.patch.object(pronauto, "research", return_value={"entries": [], "fine": [], "unsure": []}) as res, \
                mock.patch("builtins.print"):
            run._pron_research(cfg, DAY)
        res.assert_called_once()

    def test_the_hook_sits_after_the_email_in_the_daily_run(self):
        src = inspect.getsource(run.cmd_daily)
        self.assertGreater(src.index("_pron_research(cfg, today)"), src.index('cmd_email(cfg, ["send", today])'))
        self.assertGreater(src.index("_pron_research(cfg, today)"), src.index("_listen_check(cfg, today)"))


class Weekly(unittest.TestCase):
    def test_the_critic_lists_auto_researched_and_numbered_questions(self):
        root = make_root()
        pronauto.record(root, [
            {"word": "pretraining", "verdict": "entry", "entry": "pre-training", "source": "misaki",
             "date": "2026-12-13", "how": "auto-prefix", "reason": "prefix 'pre' read reduced when solid"},
            {"word": "Nemotron", "verdict": "entry", "entry": "Nee-mo-tron", "source": "https://ok.example/n",
             "date": "2026-12-14", "how": "research"},
            {"word": "Allen", "verdict": "fine", "source": "https://ok.example/a", "date": "2026-12-14", "how": "research"},
            {"word": "Quux", "verdict": "unsure", "evidence": "nothing found", "date": "2026-12-14", "how": "research"},
            {"word": "Qwen", "verdict": "unsure", "date": "2026-12-14", "how": "research"},       # in the table now
            {"word": "Old", "verdict": "unsure", "date": "2026-11-01", "how": "research"}])      # not this week
        wk = pronauto.week(root, "2026-12-14")
        self.assertEqual([r["word"] for r in wk["questions"]], ["Quux"])
        html, lines = critic.pronunciation_auto(root, "2026-12-14")
        text = "\n".join(lines)
        self.assertIn("pretraining → pre-training", text)
        self.assertIn("Nemotron → Nee-mo-tron (source: https://ok.example/n)", text)
        self.assertIn("  1. Quux: nothing found", text)
        self.assertIn("<ol", html)
        self.assertNotIn("Old", text)


class Command(unittest.TestCase):
    def test_np_pronounce_auto_passes_flags_through(self):
        with mock.patch("pipeline.pronauto.main", return_value=0) as m:
            self.assertEqual(run.cmd_pronounce({"archive": {"git_commit": False}}, ["auto", DAY, "--dry"]), 0)
        m.assert_called_once()
        self.assertEqual(m.call_args[0][2], [DAY, "--dry"])


if __name__ == "__main__":
    unittest.main()
