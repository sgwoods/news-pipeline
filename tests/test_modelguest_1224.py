"""Modelled guests, trials only (pipeline/modelguest.py, pipeline/guestspeakers.py; docs/plans/guest-sweep.md: Steven
12-23 "1 yes" to the form; 12-24 "1 yes 2 yes 3 yes 4 yes 5 yes and lets try to make an effort to identify the voices
based on the introduction which should make it obvious who is host and guest etc").

Fixtures are real, fetched 12-24: Sequoia Capital's "Andrej Karpathy: From Vibe Coding to Agentic Engineering w/
Stephanie Zhan" (96jN2OCOfLs, uploaded 2026-04-29, automatic captions: the opening of the captions, then " [...] " and a
later stretch, both verbatim; the start of its description) and Dwarkesh Patel's "Andrej Karpathy — “We’re summoning
ghosts, not building animals”" (lXUZvyajciY, uploaded 2025-10-17; the first four turns of its transcript page,
https://www.dwarkesh.com/p/andrej-karpathy, verbatim HTML)."""
import datetime as dt
import shutil
import tempfile
import unittest
from pathlib import Path

from pipeline import guests
from pipeline import guestspeakers as gs
from pipeline import modelguest as mg
from pipeline.perspective import load

REPO = Path(__file__).resolve().parent.parent
if not (REPO / "perspective.md").is_file():         # the public repo has no perspective.md (private): skip it all
    raise unittest.SkipTest("perspective.md is private (not in the public repo)")
PEOPLE = guests.voices(load(REPO / "perspective.md"))
SEQUOIA_OPENING = (
    "We're so excited for our very first special guest. He has helped build modern AI, then explain modern AI, and then "
    "occasionally rename modern AI. He actually helped co-found OpenAI right inside of this office, was the one who "
    "actually got autopilot working at Tesla back in the day. And he has a rare gift of making the most complex "
    "technical shifts feel both accessible and inevitable. You all know him for having coined the term vibe coding last "
    "year, but just in the last few months he said something even more startling, that he's never felt more behind as a "
    "programmer. That's where we're starting today. Thank you, Andre, for joining us. Yeah, hello. I'm excited to be "
    "here and to kick us off. Okay, so just a couple months ago you said that you've never felt more behind as a "
    "programmer. That's startling to hear from you of all people. Um can you help us unpack that? Was that feeling "
    "exhilarating or unsettling? Uh yeah, mixture of both for sure. Uh well, first of all, um I guess like as many of "
    "you I've been using agentic tools like Alpha code adjacent things uh for a while, maybe over the last year as it "
    "came out. And it was very good at, you know, chunks of code. And sometimes it would mess up and you have to edit "
    "them, and it was kind of helpful.")
SEQUOIA_LATER = (
    "Uh yeah, so I would say vibe coding is about raising the floor for everyone in terms of what they can do in "
    "software. So, the floor rises, everyone can vibe code anything, and that's amazing, incredible. But then I would "
    "say agentic engineering is about preserving the quality bar of what existed before in professional software. So, "
    "you're not allowed to introduce uh vulnerabilities due to vibe coding. Um you are um you're still responsible for "
    "your software just as before, but can you go faster? And spoiler is you can, but how do you how do you do that "
    "properly? And so, to me agentic engineering when I I call it that because I do think it's kind of like an "
    "engineering discipline. You have these agents which are these like spiky entities, they're a bit fallible, a "
    "little bit stochastic, but they are extremely powerful. >> [laughter] >> So software 3.0 is kind of about uh you "
    "know, your programming now turns to prompting and what's in the context window is your lever over the interpreter "
    "that is the LLM")
SEQUOIA_CAPTIONS = SEQUOIA_OPENING + " [...] " + SEQUOIA_LATER
DWARKESH_LINE = ("In my post, I said we're not building animals. We're building ghosts or spirits or whatever people "
                 "want to call it, because we're not doing training by evolution.")
DWARKESH_HTML = (
    '<p><strong>Dwarkesh Patel </strong><em>00:00:00</em></p><p><span>Today I’m speaking with </span><a href="https://'
    'karpathy.ai/">Andrej Karpathy</a><span>. Andrej, why do you say that this will be the decade of </span><a href="'
    'https://en.wikipedia.org/wiki/Agentic_AI">agents</a><span> and not the year of agents?</span></p><p><strong>Andrej '
    'Karpathy </strong><em>00:00:07</em></p><p>First of all, thank you for having me here. I’m excited to be here.</p>'
    '<p><span>The quote you’ve just mentioned, </span><a href="https://x.com/karpathy/status/1882544526033924438?lang=en">'
    '“It’s the decade of agents,”</a><span> is actually a reaction to a pre-existing quote. I’m not actually sure who '
    'said this but they were alluding to this being the year of agents with respect to </span><a href="https://en.'
    'wikipedia.org/wiki/Large_language_model">LLMs</a><span> and how they were going to evolve. I was triggered by that '
    'because there’s some over-prediction going on in the industry. In my mind, this is more accurately described as '
    'the decade of agents.</span></p><p><strong>Dwarkesh Patel </strong><em>00:00:58</em></p><p>What do you think will '
    'take a decade to accomplish? What are the bottlenecks?</p><p><strong>Andrej Karpathy </strong><em>00:01:02</em>'
    '</p><p>Actually making it work. When you’re talking about an agent, or what the labs have in mind and maybe what I '
    'have in mind as well, you should think of it almost like an employee or an intern that you would hire to work '
    'with you.</p>')
SEQUOIA = {"video": "96jN2OCOfLs", "url": "https://www.youtube.com/watch?v=96jN2OCOfLs", "channel": "Sequoia Capital",
           "title": "Andrej Karpathy: From Vibe Coding to Agentic Engineering w/ Stephanie Zhan",
           "description": "Andrej Karpathy (co-founder of OpenAI, former head of AI at Tesla, and now founder of Eureka "
                          "Labs) talks with Sequoia partner Stephanie Zhan at AI Ascent 2026",
           "published": "2026-04-29T00:00:00+00:00", "captions": SEQUOIA_CAPTIONS,
           "captions_kind": "automatic captions", "duration": 1789}
DWARKESH = {"video": "lXUZvyajciY", "url": "https://www.youtube.com/watch?v=lXUZvyajciY", "channel": "Dwarkesh Patel",
            "title": "Andrej Karpathy — “We’re summoning ghosts, not building animals”",
            "description": "The Andrej Karpathy episode. * Transcript: https://dwarkesh.substack.com/p/andrej-karpathy",
            "published": "2025-10-17T00:00:00+00:00", "captions": DWARKESH_LINE, "captions_kind": "captions",
            "duration": 8768}
IN_WINDOW = dt.date(2026, 5, 6)          # 7 days after the Sequoia upload
TODAY = dt.date(2026, 12, 24)
CFG = {"llm": {"backend": "local"}}

GOOD = {"headline": "Vibe coding raises the floor; agentic engineering keeps the bar",
        "turns": [
            {"speaker": "host", "text": "So what is the difference he draws?"},
            {"speaker": "fan", "text": "Oh, this is the good bit. In his words, vibe coding \"is about raising the "
             "floor for everyone\". Agentic engineering, he said, is about \"preserving the quality bar\".",
             "support": ["I would say vibe coding is about raising the floor for everyone in terms of what they can do "
                         "in software"]},
            {"speaker": "host", "text": "And the agents themselves?"},
            {"speaker": "fan", "text": "I love how he puts it: \"spiky entities\", fallible and stochastic but extremely "
             "powerful. The engineer stays responsible for the software.",
             "support": ["to me agentic engineering when I I call it that because I do think it's kind of like an "
                         "engineering discipline",
                         "they're a bit fallible, a little bit stochastic, but they are extremely powerful"]}]}


def guest_high(passages):
    """A model pass that agrees with the structure, with high confidence everywhere."""
    return {"passages": [{"id": p["id"], "speaker": p["speaker"], "confidence": "high", "why": "test"}
                         for p in passages]}


class NoClient:
    def get(self, url):
        raise AssertionError("no transcript link, no fetch")


def attributed(find=SEQUOIA):
    att = mg.prepare(find, "Andrej Karpathy", client=NoClient())
    att["passages"] = gs.merge(att["passages"], guest_high(att["passages"]))
    return att


class LLM:
    def __init__(self, out):
        self.out, self.calls = out, []

    def complete_json(self, system, user, max_tokens=None):
        self.calls.append(user[:40])
        if user.startswith("Label who is speaking"):
            return guest_high(gs.heuristic(SEQUOIA_CAPTIONS, "Andrej Karpathy"))
        return self.out


class NoLLM:
    def complete_json(self, *a, **k):
        raise AssertionError("a dry run calls no model")


class Resp:
    def __init__(self, code, text):
        self.status_code, self.text = code, text


class Client:
    def __init__(self, text):
        self.text, self.urls = text, []

    def get(self, url):
        self.urls.append(url)
        return Resp(200, self.text)


class Eligibility(unittest.TestCase):
    def test_tracked_dated_recent_with_captions(self):
        self.assertEqual(mg.eligible(SEQUOIA, PEOPLE, IN_WINDOW), (True, "ok"))
        self.assertEqual(mg.person_for(SEQUOIA, PEOPLE)["name"], "Andrej Karpathy")

    def test_outside_the_window_is_no_segment_unless_a_trial_says_so(self):
        ok, why = mg.eligible(SEQUOIA, PEOPLE, TODAY)
        self.assertFalse(ok)
        self.assertIn("window 14", why)
        ok, why = mg.eligible(SEQUOIA, PEOPLE, TODAY, ignore_window=True)
        self.assertTrue(ok)
        self.assertTrue(why.startswith("TRIAL ONLY"))

    def test_the_window_flag_never_lets_through_the_other_rules(self):
        for f in ({**SEQUOIA, "captions": ""}, {**SEQUOIA, "published": ""}, {**SEQUOIA, "url": ""},
                  {**SEQUOIA, "person": "Stephanie Zhan"}):
            self.assertFalse(mg.eligible(f, PEOPLE, IN_WINDOW, ignore_window=True)[0], f)

    def test_at_most_one_per_episode_and_the_topic_decides(self):
        recent = {**DWARKESH, "published": "2026-05-04T00:00:00+00:00"}
        self.assertEqual(mg.pick([SEQUOIA, recent], PEOPLE, IN_WINDOW, "agentic engineering")["video"], "96jN2OCOfLs")
        self.assertEqual(mg.pick([SEQUOIA, recent], PEOPLE, IN_WINDOW, "building ghosts")["video"], "lXUZvyajciY")
        self.assertIsNone(mg.pick([SEQUOIA, DWARKESH], PEOPLE, TODAY))

    def test_the_deep_dive_is_the_default_slot(self):
        self.assertEqual(mg.DEFAULT_SLOT, "deepdive")
        self.assertEqual(mg.budget("deepdive"), (180, 220))


class Names(unittest.TestCase):
    def test_fan_names(self):
        self.assertEqual(mg.fan_name_problem(mg.FAN_NAME, "Andrej Karpathy", PEOPLE, ("Bella", "Michael")), "")
        self.assertIn("shares", mg.fan_name_problem("Andrej", "Andrej Karpathy", PEOPLE))
        backwards = "".join(reversed("karpathy")).title()          # an anagram, built here rather than named
        self.assertIn("anagram", mg.fan_name_problem(backwards, "Andrej Karpathy", PEOPLE))
        self.assertIn("tracked voice", mg.fan_name_problem("Dwarkesh", "Andrej Karpathy", PEOPLE))
        self.assertIn("host", mg.fan_name_problem("Bella", "Andrej Karpathy", PEOPLE, ("Bella",)))

    def test_one_fan_per_voice_from_config_with_the_placeholder_last(self):
        self.assertEqual(mg.fan_for({}, "Andrej Karpathy"), {"name": "Rowan", "voice": "am_fenrir", "placeholder": True})
        cfg = {"modelguest": {"fans": {"Andrej Karpathy": {"name": "Rowan", "voice": "bm_george"}}}}
        self.assertEqual(mg.fan_for(cfg, "Andrej Karpathy")["voice"], "bm_george")
        self.assertFalse(mg.fan_for({"modelguest": {"fans": {"Andrej Karpathy": "Rowan"}}}, "Andrej Karpathy")["placeholder"])

    def test_dates_on_air(self):
        pub = dt.date(2026, 4, 29)
        self.assertEqual(mg.when_phrase(pub, dt.date(2026, 4, 30)), "this week")
        self.assertEqual(mg.when_phrase(pub, IN_WINDOW), "last week")
        self.assertEqual(mg.when_phrase(pub, TODAY), "in April")
        self.assertEqual(mg.when_phrase(dt.date(2025, 10, 17), TODAY), "in October 2025")


class Speakers(unittest.TestCase):
    def test_host_and_guest_from_the_introduction(self):
        s = gs.names(SEQUOIA, "Andrej Karpathy")
        self.assertEqual(s["host"], "Stephanie Zhan")
        self.assertTrue(any("description agrees" in e for e in s["evidence"]))
        self.assertTrue(any("Thank you, Andre, for joining us" in e for e in s["evidence"]))
        self.assertEqual(gs.names(DWARKESH, "Andrej Karpathy")["host"], "Dwarkesh Patel")

    def test_question_and_answer_structure(self):
        ps = gs.heuristic(SEQUOIA_CAPTIONS, "Andrej Karpathy")
        self.assertEqual((ps[0]["speaker"], ps[0]["confidence"]), ("host", "high"))
        self.assertTrue(ps[0]["text"].endswith("Thank you, Andre, for joining us."))
        q = next(p for p in ps if "can you help us unpack that?" in p["text"])
        self.assertEqual(q["speaker"], "host")
        self.assertTrue(q["text"].startswith("Okay, so just a couple months ago you said"))
        a = ps[ps.index(q) + 1]
        self.assertEqual(a["speaker"], "guest")
        self.assertTrue(a["text"].startswith("Uh yeah, mixture of both for sure."))
        self.assertTrue(all(p["confidence"] != "high" for p in ps if p["speaker"] == "guest"))   # never on its own

    def test_a_named_transcript_attributes_every_turn(self):
        rows = gs.parse_transcript(DWARKESH_HTML)
        self.assertEqual([r[0] for r in rows], ["Dwarkesh Patel", "Andrej Karpathy", "Dwarkesh Patel", "Andrej Karpathy"])
        self.assertEqual(rows[1][1], "00:00:07")
        self.assertTrue(rows[1][2].startswith("First of all, thank you for having me here."))
        self.assertIn("“It’s the decade of agents,”", rows[1][2])
        c = Client(DWARKESH_HTML)
        att = mg.prepare(DWARKESH, "Andrej Karpathy", client=c)
        self.assertEqual(c.urls, ["https://dwarkesh.substack.com/p/andrej-karpathy"])
        self.assertEqual((att["method"], att["host"], att["model_pass"]), ("transcript", "Dwarkesh Patel", False))
        self.assertEqual([gs.quotable(p) for p in att["passages"]], [False, True, False, True])

    def test_a_transcript_that_does_not_open_falls_back_to_the_captions(self):
        class Down:
            def get(self, url):
                return Resp(404, "")
        att = mg.prepare(DWARKESH, "Andrej Karpathy", client=Down())
        self.assertEqual((att["method"], att["model_pass"]), ("captions", True))
        self.assertIn("HTTP 404", att["notes"][0])

    def test_the_model_pass_and_what_may_be_quoted(self):
        ps = gs.heuristic(SEQUOIA_CAPTIONS, "Andrej Karpathy")
        merged = gs.merge(ps, {"passages": [{"id": p["id"], "speaker": "guest", "confidence": "high"} for p in ps]})
        for before, after in zip(ps, merged):
            if before["speaker"] == "host":                 # the model alone can't make a host passage quotable
                self.assertEqual(after["confidence"], "medium")
                self.assertFalse(gs.quotable(after))
        self.assertTrue(any(gs.quotable(p) for p in merged))
        self.assertFalse(any(gs.quotable(p, auto_quotes=False) for p in merged))
        prompt = gs.prompt(SEQUOIA, gs.names(SEQUOIA, "Andrej Karpathy"), ps)
        self.assertIn("Host (from the introduction): Stephanie Zhan", prompt)
        self.assertIn("P1 (our guess: host", prompt)

    def test_automatic_caption_quotes_can_be_turned_off(self):
        self.assertTrue(mg.auto_quotes({}, SEQUOIA))
        self.assertFalse(mg.auto_quotes({"modelguest": {"auto_caption_quotes": "never"}}, SEQUOIA))
        self.assertTrue(mg.auto_quotes({"modelguest": {"auto_caption_quotes": "never"}}, DWARKESH))


class Checks(unittest.TestCase):
    def test_verbatim_match_ignores_fillers_and_caption_markers(self):
        hay = gs.hay(SEQUOIA_CAPTIONS)
        self.assertTrue(mg.found("I would say vibe coding is about raising the floor for everyone", hay))
        self.assertTrue(mg.found("but they are extremely powerful. So software 3.0 is kind of about you know", hay))
        self.assertFalse(mg.found("We're building ghosts or spirits", hay))

    def test_sentences_keep_a_quoted_sentence_with_its_frame(self):
        s = mg.sentences('He said "the floor rises. Everyone can vibe code." Then he moved on.')
        self.assertEqual(len(s), 2)

    def test_good_turns_pass(self):
        turns, notes, ok = mg.check_turns(GOOD["turns"], attributed(), "Andrej Karpathy", "Rowan")
        self.assertTrue(ok, notes)
        self.assertEqual(len(turns), 4)
        self.assertEqual(notes, [])
        self.assertTrue(all(q["confidence"] == "high" for t in turns for q in t.get("quotes", [])))

    def test_a_quote_from_a_passage_not_attributed_with_high_confidence_cuts_its_sentence(self):
        att = mg.prepare(SEQUOIA, "Andrej Karpathy", client=NoClient())       # no model pass: nothing quotable
        turns, notes, _ = mg.check_turns(GOOD["turns"], att, "Andrej Karpathy", "Rowan")
        self.assertEqual(turns[1]["text"], "Oh, this is the good bit.")
        self.assertTrue(any("not quotable" in n for n in notes))

    def test_the_host_s_words_are_never_quoted_as_the_guest_s(self):
        t = [{"speaker": "fan", "text": "He said \"you've never felt more behind as a programmer\". Wild.",
              "support": ["agentic engineering is about preserving the quality bar of what existed before"]}]
        turns, notes, _ = mg.check_turns(t, attributed(), "Andrej Karpathy", "Rowan")
        self.assertEqual(turns[0]["text"], "Wild.")

    def test_a_quote_not_in_the_source_cuts_its_sentence(self):
        t = [{"speaker": "fan", "text": f"He said \"{DWARKESH_LINE.split('. ')[1]}\". Agentic engineering is a "
              "discipline.", "support": ["to me agentic engineering when I I call it that because I do think it's kind "
                                         "of like an engineering discipline"]}]
        turns, notes, _ = mg.check_turns(t, attributed(), "Andrej Karpathy", "Rowan")
        self.assertEqual(turns[0]["text"], "Agentic engineering is a discipline.")
        self.assertTrue(any("not in the source" in n for n in notes))

    def test_the_fan_never_speaks_as_the_person(self):
        t = [{"speaker": "fan", "text": "I would say agentic engineering is about preserving the quality bar. "
              "I think he nails it: agentic engineering is about preserving the quality bar of what existed before. "
              "I love how he calls the agents \"spiky entities\".",
              "support": ["agentic engineering is about preserving the quality bar of what existed before"]}]
        turns, notes, _ = mg.check_turns(t, attributed(), "Andrej Karpathy", "Rowan")
        self.assertEqual(turns[0]["text"], "I love how he calls the agents \"spiky entities\".")
        self.assertEqual(sum("speaking as Karpathy" in n for n in notes), 2)

    def test_the_full_name_only_in_the_opener(self):
        t = [{"speaker": "fan", "text": "Andrej Karpathy says agentic engineering is a discipline.",
              "support": ["to me agentic engineering when I I call it that because I do think it's kind of like an "
                          "engineering discipline"]}]
        turns, _, _ = mg.check_turns(t, attributed(), "Andrej Karpathy", "Rowan")
        self.assertEqual(turns[0]["text"], "Karpathy says agentic engineering is a discipline.")

    def test_untraced_turns_and_other_speakers_go(self):
        t = [{"speaker": "fan", "text": "He thinks agents are powerful.", "support": []},
             {"speaker": "fan", "text": "He thinks agents are powerful.", "support": [DWARKESH_LINE]},
             {"speaker": "fan", "text": "He felt behind.",
              "support": ["Okay, so just a couple months ago you said that you've never felt more behind"]},
             {"speaker": "Andrej Karpathy", "text": "Vibe coding raises the floor.",
              "support": [SEQUOIA_LATER[:120]]}]
        turns, notes, ok = mg.check_turns(t, attributed(), "Andrej Karpathy", "Rowan")
        self.assertEqual(turns, [])
        self.assertFalse(ok)
        self.assertTrue(any("only the host and the fan" in n for n in notes))

    def test_a_figure_the_source_lacks_is_cut(self):
        t = [{"speaker": "fan", "text": "Software 3.0 is prompting. It costs $48 to build.",
              "support": ["your programming now turns to prompting and what's in the context window is your lever"]}]
        turns, _, _ = mg.check_turns(t, attributed(), "Andrej Karpathy", "Rowan")
        self.assertEqual(turns[0]["text"], "Software 3.0 is prompting.")


class Segment(unittest.TestCase):
    def test_the_opener_is_short_and_says_what_it_must(self):
        line = mg.intro_line("Rowan", "Andrej Karpathy", SEQUOIA)
        self.assertLessEqual(len(line.split()), 25)                # ~10 s at 150 wpm
        for s in ("fictional fan of Andrej Karpathy", "published appearance", "Sequoia Capital", "29 April 2026"):
            self.assertIn(s, line)

    def test_code_writes_the_opener_and_the_close(self):
        rec = mg.assemble(SEQUOIA, "Andrej Karpathy", "Rowan", "Bella", "deepdive", GOOD, [], 180, IN_WINDOW, "ok",
                          attributed())
        self.assertTrue(rec["ok"], rec["notes"])
        self.assertIn("fictional", rec["parts"][0][1])
        self.assertTrue(rec["parts"][-1][1].startswith("Thanks, Rowan."))
        self.assertEqual({n for n, _ in rec["parts"]}, {"modelguest~host", "modelguest~fan"})
        self.assertLessEqual(rec["words"], rec["max_words"])
        md = mg.script_md(rec)
        for s in ("PRIVATE TRIAL", "## Speaker attribution", "host: Stephanie Zhan", "quotation, P",
                  "https://www.youtube.com/watch?v=96jN2OCOfLs"):
            self.assertIn(s, md)
        self.assertIn("placeholder", " ".join(rec["notes"]))

    def test_the_length_budget_counts_the_opener(self):
        long = {"turns": [GOOD["turns"][0], {**GOOD["turns"][1], "text": GOOD["turns"][1]["text"] + " " +
                                              " ".join(["Agentic engineering is a discipline."] * 30)}] + GOOD["turns"][2:]}
        rec = mg.assemble(SEQUOIA, "Andrej Karpathy", "Rowan", "Bella", "deepdive", long, [], 180, IN_WINDOW, "ok",
                          attributed())
        self.assertLessEqual(rec["words"], 220)
        self.assertTrue(any(n.startswith("length: cut") for n in rec["notes"]))

    def test_fit_keeps_two_fan_turns_and_never_ends_on_a_question(self):
        turns = [{"speaker": "host", "text": "Why?"}, {"speaker": "fan", "text": "One. Two."},
                 {"speaker": "host", "text": "And then?"}, {"speaker": "fan", "text": "Three. Four."},
                 {"speaker": "host", "text": "Last one?"}, {"speaker": "fan", "text": "Five. Six."},
                 {"speaker": "host", "text": "Anything else?"}]
        out, notes = mg.fit(turns, 8)
        self.assertEqual(sum(t["speaker"] == "fan" for t in out), 2)
        self.assertEqual(out[-1]["speaker"], "fan")

    def test_no_segment_is_no_parts(self):
        rec = mg.assemble(SEQUOIA, "Andrej Karpathy", "Rowan", "Bella", "deepdive", {"turns": []}, [], 180,
                          IN_WINDOW, "ok", attributed())
        self.assertFalse(rec["ok"])
        self.assertEqual(rec["parts"], [])

    def test_excerpt_keeps_whole_passages_of_a_long_appearance(self):
        lines = "\n".join(f"[P{i} · Andrej Karpathy · high · QUOTABLE] {DWARKESH_LINE}" for i in range(1, 2001))
        text, note = mg.excerpt(lines, 20000, "ghosts")
        self.assertLessEqual(len(text), 20200)
        self.assertIn("passages", note)
        self.assertTrue(all(ln.startswith("[P") or ln == "[...]" for ln in text.splitlines()))
        self.assertEqual(mg.excerpt(SEQUOIA_CAPTIONS, 60000), (SEQUOIA_CAPTIONS, ""))

    def test_prompt_names_the_appearance_and_no_private_context(self):
        system, user, ex = mg.build_prompt(SEQUOIA, "Andrej Karpathy", "deepdive", "Rowan", "Bella", TODAY,
                                           att=attributed())
        for s in ("FICTIONAL", "Sequoia Capital", "29 April 2026", "Stephanie Zhan", "QUOTABLE", "<source>",
                  "https://www.youtube.com/watch?v=96jN2OCOfLs", "a fan, not a reporter"):
            self.assertIn(s, user)
        self.assertNotIn("Steven", system + user)
        self.assertNotIn("{{", user)


class Trial(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.out, ignore_errors=True)

    def test_dry_run_writes_prompts_excerpt_and_attribution_and_calls_no_model(self):
        r = mg.trial(REPO, CFG, SEQUOIA, "deepdive", self.out, TODAY, dry_run=True, ignore_window=True,
                     llm=NoLLM(), client=NoClient(), log=lambda *_: None)
        self.assertTrue(r["ok"])
        stem = "2026-12-24-deepdive-96jN2OCOfLs"
        self.assertEqual(sorted(p.name for p in r["files"]),
                         sorted(f"{stem}.{x}" for x in ("source.json", "attribution-prompt.txt", "attribution.md",
                                                       "prompt.txt", "excerpt.txt")))
        self.assertTrue((self.out / f"{stem}.prompt.txt").read_text("utf-8").startswith("TRIAL ONLY"))

    def test_outside_the_window_without_the_flag_writes_nothing(self):
        r = mg.trial(REPO, CFG, SEQUOIA, "deepdive", self.out, TODAY, llm=NoLLM(), log=lambda *_: None)
        self.assertFalse(r["ok"])
        self.assertEqual(list(self.out.iterdir()), [])

    def test_a_trial_labels_the_speakers_then_writes_the_script(self):
        llm = LLM(GOOD)
        r = mg.trial(REPO, CFG, SEQUOIA, "deepdive", self.out, IN_WINDOW, llm=llm, client=NoClient(),
                     log=lambda *_: None)
        self.assertTrue(r["ok"], r.get("record", {}).get("notes"))
        self.assertEqual(len(llm.calls), 2)
        self.assertTrue(llm.calls[0].startswith("Label who is speaking"))
        stem = self.out / "2026-05-06-deepdive-96jN2OCOfLs"
        self.assertIn("## Speaker attribution", Path(f"{stem}.script.md").read_text("utf-8"))
        self.assertIn("[modelguest~host]", Path(f"{stem}.spoken.txt").read_text("utf-8"))

    def test_a_refused_fan_name_stops_the_trial(self):
        r = mg.trial(REPO, CFG, SEQUOIA, "deepdive", self.out, IN_WINDOW, fan="Andrej", llm=NoLLM(),
                     log=lambda *_: None)
        self.assertFalse(r["ok"])
        self.assertIn("fan name", r["reason"])


if __name__ == "__main__":
    unittest.main()


# ---------- inside the deep dive, staging only (Steven, 12-24: "go ahead", staging only, not public) ----------
import json as _json
import os as _os
from unittest import mock as _mock

from pipeline import deepdive, dive, record

# The dive's own text: sentences of the Sequoia video's published description, verbatim (real, fetched 12-24).
DESC_1 = ("He explains why he's never felt more behind as a programmer, why agentic engineering is the more serious "
          "discipline taking shape on top of vibe coding, and why we should think of LLMs not as animals but as ghosts: "
          "jagged, statistical, summoned entities that require a new kind of taste and judgment to direct.")
DESC_2 = ("He also touches on Software 3.0, the limits of verifiability, and why you can outsource your thinking but "
          "never your understanding.")
DIVE_WRITE = {"title": "From Vibe Coding to Agentic Engineering", "summary": DESC_2,
              "sections": [{"id": "why_today", "text": DESC_1}, {"id": "plainly", "text": DESC_2},
                           {"id": "evidence", "text": DESC_1}, {"id": "readings", "text": DESC_2},
                           {"id": "so_what", "text": DESC_2}, {"id": "watch", "text": DESC_1}],
              "sources": [{"n": 1, "url": "https://www.youtube.com/watch?v=96jN2OCOfLs", "title": SEQUOIA["title"]},
                          {"n": 2, "url": "https://dwarkesh.substack.com/p/andrej-karpathy", "title": DWARKESH["title"]}]}
DIVE_STORY = {"key": "k1", "section": "must", "headline": SEQUOIA["title"], "names": ["Andrej Karpathy"], "ids": ["i1"],
              "what_happened": DESC_1}
DIVE_PICK = {"candidates": [{"topic": "Agentic engineering", "kind": "concept", "why_today": DESC_2, "angle": "",
                             "story_numbers": [1], "strength": 5}], "best": 0}


class Fixed:
    label = "fixed"

    def __init__(self, out):
        self.out, self.calls = out, 0

    def complete_json(self, system, user, max_tokens=None, retries=1):
        self.calls += 1
        return self.out


class InTheDive(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        for d in ("briefings", "data/stories", "data/raw/2026-05-06", "data/raw/2026-12-24", "data/guests"):
            (self.root / d).mkdir(parents=True)
        shutil.copy(REPO / "perspective.md", self.root / "perspective.md")
        for day in ("2026-05-06", "2026-12-24"):
            (self.root / f"briefings/{day}.md").write_text("# AI Briefing\n")
            (self.root / f"data/stories/{day}.jsonl").write_text(_json.dumps({"stories": [DIVE_STORY]}))
            (self.root / f"data/raw/{day}/items.jsonl").write_text(_json.dumps(
                {"id": "i1", "person": "Sequoia Capital", "url": SEQUOIA["url"], "title": SEQUOIA["title"],
                 "text": DESC_1 + " " + DESC_2}))
        (self.root / mg.STAGING_FINDS).write_text(_json.dumps([{**SEQUOIA, "id": "yt-96jN2OCOfLs"}]))
        self.cfg = {"paths": {"briefings": "briefings", "perspective": "perspective.md"},
                    "deepdive": {"max_per_week": 7, "interjections": {"enabled": False}},
                    "modelguest": {"enabled": True, "public": False, "staging_ignore_window": False,
                                   "fans": {"Andrej Karpathy": {"name": "Rowan", "voice": "am_fenrir"}}}}
        self._cl, self._pt = dive.check_links, record.page_text
        dive.check_links = lambda urls, cfg: {u: True for u in urls}
        record.page_text = lambda url, cfg, chars=8000: ""

    def tearDown(self):
        dive.check_links, record.page_text = self._cl, self._pt
        shutil.rmtree(self.root, ignore_errors=True)

    def dive(self, day, env, cfg=None, guest=None):
        guest = guest or LLM(GOOD)
        with _mock.patch.dict(_os.environ, {"NP_ENV": env}):
            r = deepdive.run(self.root, cfg or self.cfg, day, log=lambda *a: None, llm_pick=Fixed(DIVE_PICK),
                             llm_write=Fixed(DIVE_WRITE), tts=False, llm_guest=guest, guest_client=NoClient())
        return r, guest

    def parts(self, day):
        return _json.loads((self.root / f"briefings/deepdives/{day}.parts.json").read_text("utf-8"))

    def test_production_never_makes_a_segment_whatever_the_config_says(self):
        cfg = {**self.cfg, "modelguest": {**self.cfg["modelguest"], "public": True, "staging_ignore_window": True}}
        (self.root / ".staging").write_text("")              # even with the marker: NP_ENV=production wins
        r, guest = self.dive("2026-05-06", "production", cfg)
        self.assertEqual(r["status"], "written")
        self.assertEqual(guest.calls, [])
        self.assertNotIn("modelguest", r)
        self.assertFalse(any(n.startswith("modelguest") for n, _ in self.parts("2026-05-06")["parts"]))
        self.assertFalse((self.root / "briefings/deepdives/2026-05-06.modelguest.md").exists())
        self.assertEqual(mg.gate(self.root, cfg)[0], False)

    def test_staging_places_one_segment_before_our_read(self):
        r, guest = self.dive("2026-05-06", "staging")
        self.assertEqual(r["status"], "written")
        self.assertEqual(len(guest.calls), 2)                   # attribution, then the turns
        names = [n for n, _ in self.parts("2026-05-06")["parts"]]
        seg = [i for i, n in enumerate(names) if n.startswith("modelguest")]
        self.assertTrue(seg)
        self.assertEqual(seg, list(range(seg[0], seg[-1] + 1)))  # one block, once
        self.assertTrue(names[seg[-1] + 1].startswith("so_what"))
        self.assertIn("modelguest~fan", names)
        self.assertEqual(self.parts("2026-05-06")["fan_voice"], "am_fenrir")
        self.assertEqual((r["modelguest"]["fan"], r["modelguest"]["trial"]), ("Rowan", False))
        self.assertLessEqual(r["modelguest"]["words"], 220)
        notes = (self.root / "briefings/deepdives/2026-05-06.md").read_text("utf-8")
        self.assertIn("## Modelled guest", notes)
        self.assertIn("a fictional fan of Andrej Karpathy", notes)
        self.assertIn("## Speaker attribution", (self.root / "briefings/deepdives/2026-05-06.modelguest.md").read_text())

    def test_off_in_staging_when_not_enabled_and_outside_the_window_unless_allowed(self):
        cfg = {**self.cfg, "modelguest": {**self.cfg["modelguest"], "enabled": False}}
        r, guest = self.dive("2026-05-06", "staging", cfg)
        self.assertEqual(guest.calls, [])
        r, guest = self.dive("2026-12-24", "staging")
        self.assertNotIn("modelguest", r)                        # 239 days old, window kept
        cfg = {**self.cfg, "modelguest": {**self.cfg["modelguest"], "staging_ignore_window": True}}
        (self.root / deepdive.QUEUE).unlink()                    # a fresh pick for the same day
        r, guest = self.dive("2026-12-24", "staging", cfg)
        self.assertEqual(r["status"], "written", r)
        self.assertTrue(r["modelguest"]["trial"])
        script = (self.root / "briefings/deepdives/2026-12-24.script.md").read_text("utf-8")
        self.assertIn("[TRIAL: modelled guest, TRIAL ONLY: 239 days old", script)

    def test_a_topic_the_appearance_does_not_fit_gets_no_segment(self):
        self.assertEqual(mg.topic_match(SEQUOIA, "Agentic engineering"), 3)
        self.assertEqual(mg.topic_match(SEQUOIA, "Chip export controls"), 0)
        self.assertEqual(mg.topic_match(DWARKESH, "What Karpathy means by ghosts", ""), 3)   # both words in the title
        self.assertEqual(mg.topic_match({**DWARKESH, "person": "Andrej Karpathy"}, "What Andrej Karpathy means"), 10)

    def test_stage_find_is_staging_only(self):
        src = self.root / "s.source.json"
        src.write_text(_json.dumps(DWARKESH))
        with _mock.patch.dict(_os.environ, {"NP_ENV": "production"}):
            with self.assertRaises(SystemExit):
                mg.stage_find(self.root, str(src))
        with _mock.patch.dict(_os.environ, {"NP_ENV": "staging"}):
            mg.stage_find(self.root, str(src), "Andrej Karpathy")
        ids = [r["id"] for r in _json.loads((self.root / mg.STAGING_FINDS).read_text())]
        self.assertEqual(ids, ["yt-96jN2OCOfLs", "yt-lXUZvyajciY"])

    def test_the_fan_gets_its_own_voice(self):
        class E:
            def __init__(self, v):
                self.voice, self.name, self.said = v, "kokoro", []

            def check(self):
                pass

            def synth(self, text, path):
                self.said.append(text)
        h, s, f = E("bf_emma"), E("am_michael"), E("am_fenrir")
        two = deepdive._TwoVoices(h, s, ["Opener", "modelguest~host", "modelguest~fan", "Outro"], f)
        for t in ("a", "b", "c", "d"):
            two.synth(t, None)
        self.assertEqual((h.said, f.said, s.said), (["a", "b", "d"], ["c"], []))
