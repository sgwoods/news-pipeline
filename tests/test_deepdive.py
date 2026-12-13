import json
import tempfile
import unittest
from pathlib import Path

from pipeline import deepdive, dive, record

STORY = {"key": "k1", "section": "must", "headline": "OpenAI says model proved an open problem", "names": ["OpenAI"],
         "ids": ["i1"], "what_happened": "OpenAI says its model proved a conjecture.", "critical_pass": "Overstated. Self-reported.",
         "editor_view": "We would wait for referees."}


class Fake:
    label = "fake"

    def __init__(self, out):
        self.out, self.prompts = out, []

    def complete_json(self, system, user, max_tokens=None, retries=1):
        self.prompts.append(user)
        return self.out


WRITE = {"title": "How AI proofs get checked", "summary": "What was proved and how we know.",
         "sections": [{"id": "why_today", "text": "Today OpenAI said its model proved a conjecture."},
                      {"id": "plainly", "text": "A proof is a chain of steps anyone can check. It cost $5B to build, they say."},
                      {"id": "evidence", "text": "The lab calls it \"a genuine first\" in its post. Referees have not reported."},
                      {"id": "readings", "text": "The AGI-forward reading is that this compounds."},
                      {"id": "so_what", "text": "We would ask whether a proof checker was used."},
                      {"id": "watch", "text": "Watch for a formal verification."}],
         "sources": [{"n": 1, "url": "https://openai.com/index/proof", "title": "OpenAI post", "what": "the claim"},
                     {"n": 2, "url": "https://www.nature.com/x", "title": "Nature news", "what": "reaction"},
                     {"n": 3, "url": "https://dead.example/x", "title": "dead"}]}


class DeepDive(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        for d in ("briefings", "data/stories", "data/raw/2026-10-14"):
            (self.root / d).mkdir(parents=True)
        (self.root / "perspective.md").write_text("# Perspective\n")
        (self.root / "briefings/2026-10-14.md").write_text("# AI Briefing\n\n**The day in brief.** Proofs.\n")
        (self.root / "data/stories/2026-10-14.jsonl").write_text(json.dumps({"stories": [STORY]}))
        (self.root / "data/raw/2026-10-14/items.jsonl").write_text(json.dumps(
            {"id": "i1", "person": "OpenAI (news)", "url": "https://openai.com/index/proof", "title": "Proof",
             "text": "Our model proved it. This is a genuine first."}))
        self.cfg = {"paths": {"briefings": "briefings", "perspective": "perspective.md"}, "deepdive": {"max_per_week": 2}}
        self._cl, self._pt = dive.check_links, record.page_text
        dive.check_links = lambda urls, cfg: {u: "dead" not in u for u in urls}
        record.page_text = lambda url, cfg, chars=8000: ""

    def tearDown(self):
        dive.check_links, record.page_text = self._cl, self._pt

    def test_no_go(self):
        r = deepdive.run(self.root, self.cfg, "2026-10-14", log=lambda *a: None,
                         llm_pick=Fake({"candidates": [{"topic": "Minor tweak", "strength": 2}], "best": -1}), llm_write=Fake({}), tts=False)
        self.assertEqual(r["status"], "skipped")
        self.assertEqual([x["status"] for x in deepdive.load_queue(self.root)], ["suggested"])   # kept for the UI

    def test_written_with_checks(self):
        pick = Fake({"candidates": [{"topic": "AI proofs", "kind": "breakthrough", "why_today": "OpenAI claim", "angle": "a",
                                     "story_numbers": [1], "strength": 5}], "best": 0})
        w = Fake(WRITE)
        r = deepdive.run(self.root, self.cfg, "2026-10-14", log=lambda *a: None, llm_pick=pick, llm_write=w, tts=False)
        self.assertEqual(r["status"], "written")
        self.assertIn("Our model proved it", w.prompts[0])               # archived source text is the material
        self.assertEqual(r["sources_dropped"], ["https://dead.example/x"])
        self.assertTrue(any("unsourced figure" in n for n in r["checks"]))  # the $5B sentence is cut
        script = (self.root / deepdive.DIR / "2026-10-14.script.md").read_text()
        self.assertNotIn("$5B", script)
        self.assertIn('"a genuine first"', script)                        # verbatim quote kept
        self.assertIn("This is the AI Briefing deep dive for Wednesday, October 14", script)
        self.assertEqual(deepdive.load_queue(self.root)[0]["status"], "done")
        notes = (self.root / deepdive.DIR / "2026-10-14.md").read_text()
        self.assertIn("https://www.nature.com/x", notes)
        self.assertNotIn("dead.example", notes)

    def test_paywalled_source_kept_and_labelled_but_one_open_needed(self):
        pick = Fake({"candidates": [{"topic": "AI proofs", "kind": "breakthrough", "why_today": "OpenAI claim", "angle": "a",
                                     "story_numbers": [1], "strength": 5}], "best": 0})
        dive.check_links = lambda urls, cfg: {u: ("paywalled" if "nature" in u else "dead" not in u) for u in urls}
        r = deepdive.run(self.root, self.cfg, "2026-10-14", log=lambda *a: None, llm_pick=pick, llm_write=Fake(WRITE), tts=False)
        self.assertEqual(r["status"], "written")
        self.assertEqual(r["sources_paywalled"], ["https://www.nature.com/x"])
        notes = (self.root / deepdive.DIR / "2026-10-14.md").read_text()
        self.assertIn("(https://www.nature.com/x) · ", notes)
        self.assertIn("(paywalled)", notes)
        # two live sources but both paywalled: no open source to read -> not published
        (self.root / "data/deepdive_queue.json").unlink(missing_ok=True)
        dive.check_links = lambda urls, cfg: {u: ("paywalled" if "dead" not in u else False) for u in urls}
        r = deepdive.run(self.root, self.cfg, "2026-10-14", log=lambda *a: None, llm_pick=pick, llm_write=Fake(WRITE), tts=False)
        self.assertEqual(r["status"], "failed")
        self.assertIn("0 open", r["reason"])

    def test_queue_first_and_ordering(self):
        a = deepdive.add_manual(self.root, "Third scaling law explained", day="2026-10-13")
        b = deepdive.add_manual(self.root, "Lab economics after the IPO filings", day="2026-10-13")
        deepdive.move(self.root, b["id"], -1)
        self.assertEqual([x["topic"] for x in deepdive.queued(self.root)][0], "Lab economics after the IPO filings")
        it = deepdive.plan_today(self.root, self.cfg, "2026-10-14",
                                 llm=Fake({"candidates": [{"topic": "Something else", "strength": 5, "story_numbers": [1]}], "best": 0}),
                                 log=lambda *a: None)
        self.assertEqual(it["topic"], "Lab economics after the IPO filings")      # Steven's queue wins
        self.assertEqual(deepdive.scheduled_for(self.root, "2026-10-14")["id"], b["id"])
        deepdive.set_status(self.root, a["id"], "dismissed")
        self.assertEqual(deepdive.queued(self.root), [])
        sugg = [x for x in deepdive.load_queue(self.root) if x["status"] == "suggested"]
        self.assertEqual([x["topic"] for x in sugg], ["Something else"])
        self.assertEqual(sugg[0]["story_ids"], ["i1"])

    def test_handoff_and_opener(self):
        from pipeline import audio
        acfg = {"_handoff": "How AI proofs get checked", "deepdive_host": "Bella", "host_name": "Michael"}
        self.assertIn("Bella takes you through today's deep dive, on How AI proofs get checked", audio.outro_for(acfg))
        self.assertEqual(audio.outro_for({}), audio.OUTRO)
        op = deepdive.opener("2026-10-14", "Proofs", acfg)
        self.assertTrue(op.startswith("Thanks, Michael. This is the AI Briefing deep dive for Wednesday, October 14: Proofs. I'm Bella."))
        self.assertIn("written and read by AI", op)

    def test_weekly_cap(self):
        (self.root / deepdive.LOG).write_text("\n".join(json.dumps({"day": d, "status": "published"}) for d in ("2026-10-12", "2026-10-13")))
        r = deepdive.run(self.root, self.cfg, "2026-10-14", log=lambda *a: None, llm_pick=Fake({}), llm_write=Fake({}), tts=False)
        self.assertEqual(r["status"], "skipped")
        self.assertIn("weekly cap", r["reason"])


if __name__ == "__main__":
    unittest.main()


class FeedTest(unittest.TestCase):
    def test_bonus_episode_in_feed(self):
        import datetime as dt
        from pipeline import site
        root = Path(tempfile.mkdtemp())
        day = dt.date.today().isoformat()
        (root / "briefings" / "deepdives").mkdir(parents=True)
        (root / "briefings" / f"{day}.md").write_text(f"# AI Briefing · {day}\n\n**The day in brief.** x\n")
        (root / "briefings" / f"{day}.mp3").write_bytes(b"ID3")
        (root / deepdive.DIR / f"{day}.md").write_text("# Deep dive: Proofs\n\n*meta*\n\nWhat was proved.\n\n## Sources\n\n- [a](https://a.com)\n")
        (root / deepdive.DIR / f"{day}.mp3").write_bytes(b"ID3")
        (root / "data").mkdir()
        (root / deepdive.LOG).write_text(json.dumps({"day": day, "status": "published", "title": "Proofs"}))
        res = site.build(root, {"podcast": {}, "site": {}}, out=root / "site", base_url="https://x.github.io/b")
        xml = (root / "site" / "podcast.xml").read_text()
        self.assertIn("Deep dive: Proofs", xml)
        self.assertIn("<itunes:episodeType>bonus</itunes:episodeType>", xml)
        self.assertIn(f"ai-briefing-deepdive-{day}", xml)
        self.assertTrue((root / "site" / day / "deep-dive" / "index.html").exists())
        self.assertIn(f"deepdive:{day}", res["episode_keys"])


class Reorder(unittest.TestCase):
    def test_move_to(self):
        root = Path(tempfile.mkdtemp())
        a = deepdive.add_manual(root, "Alpha topic one")
        b = deepdive.add_manual(root, "Beta topic two")
        c = deepdive.add_suggestions(root, "2026-10-15", [{"topic": "Gamma topic three", "strength": 4}], [])[0]
        deepdive.move_to(root, c["id"], 1)                       # a suggestion goes straight to "air next"
        self.assertEqual([x["topic"] for x in deepdive.queued(root)], ["Gamma topic three", "Alpha topic one", "Beta topic two"])
        deepdive.move_to(root, a["id"], 99)
        self.assertEqual(deepdive.queued(root)[-1]["id"], a["id"])
        deepdive.move_to(root, a["id"], 2)
        self.assertEqual([x["id"] for x in deepdive.queued(root)], [c["id"], a["id"], b["id"]])


class Stranded(unittest.TestCase):
    """12-01: nine topics sat as "scheduled" for 11-22 → 11-30 after Claude failed to write them; Up next ignored them."""

    def test_scheduled_for_a_day_that_had_no_dive_goes_back_to_the_top(self):
        root = Path(tempfile.mkdtemp())
        a = deepdive.add_manual(root, "Alpha topic one")
        b = deepdive.add_manual(root, "Beta topic two")
        c = deepdive.add_manual(root, "Gamma topic three")
        d = deepdive.add_manual(root, "Delta topic four")
        deepdive.set_status(root, b["id"], "scheduled", for_day="2026-11-24")
        deepdive.set_status(root, a["id"], "scheduled", for_day="2026-11-23")
        deepdive.set_status(root, c["id"], "scheduled", for_day="2026-11-21")   # this one was written: stays done-ish
        (root / deepdive.LOG).write_text(json.dumps({"day": "2026-11-21", "status": "published", "title": "Gamma"}) + "\n")
        back = deepdive.requeue_stranded(root, "2026-12-02", log=lambda *_: None)
        self.assertEqual(back, ["Alpha topic one", "Beta topic two"])             # oldest first, ahead of Delta
        self.assertEqual([x["topic"] for x in deepdive.queued(root)], ["Alpha topic one", "Beta topic two", "Delta topic four"])
        self.assertEqual(next(x for x in deepdive.load_queue(root) if x["id"] == c["id"])["status"], "scheduled")
        self.assertEqual(deepdive.requeue_stranded(root, "2026-12-02", log=lambda *_: None), [])   # idempotent


class Interjections(DeepDive):
    """12-10: the sceptic breaks into the daily dive's evidence section; everything else stays one voice."""

    def test_turns_replace_the_evidence_section_and_the_opener_says_so(self):
        out = dict(WRITE)
        out["sections"] = [x for x in WRITE["sections"] if x["id"] != "evidence"]
        out["turns"] = [{"section": "evidence", "speaker": "host", "text": "The lab calls it \"a genuine first\" in its post."},
                        {"section": "evidence", "speaker": "sceptic", "text": "Who has checked the proof, Bella?"},
                        {"section": "evidence", "speaker": "host", "text": "Nobody yet. Referees have not reported."}]
        pick = Fake({"candidates": [{"topic": "AI proofs", "kind": "breakthrough", "why_today": "OpenAI claim", "angle": "a",
                                     "story_numbers": [1], "strength": 5}], "best": 0})
        w = Fake(out)
        cfg = {**self.cfg, "audio": {"deepdive_host": "Bella", "host_name": "Michael"}}
        r = deepdive.run(self.root, cfg, "2026-10-14", log=lambda *a: None, llm_pick=pick, llm_write=w, tts=False)
        self.assertEqual(r["status"], "written", r)
        self.assertEqual(r.get("interjections"), 1)
        self.assertIn("Michael, the briefing's host, breaks in two or three times", w.prompts[0])
        parts = json.loads((self.root / deepdive.DIR / "2026-10-14.parts.json").read_text())["parts"]
        names = [n for n, _ in parts]
        self.assertIn("evidence~sceptic", names)
        self.assertIn("evidence~host", names)
        self.assertNotIn("evidence", names)
        self.assertIn("plainly", names)                                   # untouched sections keep one voice
        self.assertIn("Michael stays on to test the evidence.", parts[0][1])
        self.assertIn("**Michael:** Who has checked the proof", deepdive.written_md(self.root, "2026-10-14", cfg))

    def test_off_means_no_prompt_block_and_no_turns(self):
        cfg = {**self.cfg, "deepdive": {**self.cfg["deepdive"], "interjections": {"enabled": False}}}
        self.assertEqual(deepdive.interjection_text(cfg), "")
        out = dict(WRITE); out["turns"] = [{"section": "evidence", "speaker": "sceptic", "text": "x"}]
        pick = Fake({"candidates": [{"topic": "AI proofs", "kind": "breakthrough", "why_today": "c", "angle": "a",
                                     "story_numbers": [1], "strength": 5}], "best": 0})
        w = Fake(out)
        r = deepdive.run(self.root, cfg, "2026-10-14", log=lambda *a: None, llm_pick=pick, llm_write=w, tts=False)
        names = [n for n, _ in json.loads((self.root / deepdive.DIR / "2026-10-14.parts.json").read_text())["parts"]]
        self.assertIn("evidence", names); self.assertNotIn("evidence~sceptic", names)
        self.assertNotIn("breaks in", w.prompts[0])

    def test_with_turns_keeps_a_passage_when_the_turns_are_thin(self):
        secs = [("why_today", "a"), ("evidence", "b"), ("readings", "c")]
        turns = [{"section": "evidence", "speaker": "host", "text": "only the host"},
                 {"section": "readings", "speaker": "host", "text": "r1"}, {"section": "readings", "speaker": "sceptic", "text": "r2"},
                 {"section": "so_what", "speaker": "sceptic", "text": "not allowed"}]
        out = deepdive.with_turns(secs, turns, ["evidence", "readings"])
        self.assertEqual([n for n, _ in out], ["why_today", "evidence", "readings~host", "readings~sceptic"])
