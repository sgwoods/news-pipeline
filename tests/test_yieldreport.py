"""Source yield report (pipeline/yieldreport.py): item -> edition joins, outage runs, tiers, output."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import yieldreport as y

TC = ("TechCrunch AI", "feed", "https://techcrunch.com/category/artificial-intelligence/feed/")
SIFTED = ("Sifted", "feed", "https://sifted.eu/feed")
ROBOT = ("The Robot Report", "feed", "https://www.therobotreport.com/feed/")
WILLISON = ("Simon Willison", "site", "https://simonwillison.net/atom/everything/")


def _w(p: Path, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")


def item(i, src, day, keep=True, url=None, tier="added"):
    return {"id": i, "person": src[0], "source_kind": src[1], "source_url": src[2], "tier": tier, "day": day,
            "url": url or f"https://example.org/{i}", "published": f"{day}T05:00:00+00:00", "keep": keep}


def run(day, rows, outage=False):
    f = {"per_source": [{"person": s[0], "kind": s[1], "url": s[2], "status": st,
                         **({"error": "RuntimeError: HTTP 403"} if st != "ok" else {})} for s, st in rows]}
    if outage:
        f["outage"] = {"still_down": True}
    return {"run_id": day.replace("-", "") + "T050010", "started": f"{day}T05:00:10-05:00", "stages": {"fetch": f}}


class Yield(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        r = self.root
        (r / "newsletters.yaml").write_text(
            "- name: BetaKit\n  from: [betakit.com]\n  tier: wire\n"
            "- name: Import AI\n  backup: true\n  from: [importai@substack.com]\n", "utf-8")
        (r / "sources_managed.yaml").write_text("people:\n  Sifted:\n    tier: added\n", "utf-8")
        # 12-01: TechCrunch AI x2, Sifted x1 (dropped), Willison x1; 12-02: TechCrunch AI x1, The Robot Report x1
        s1 = [item("tc1", TC, "2026-12-01"), item("tc2", TC, "2026-12-01"), item("sf1", SIFTED, "2026-12-01", keep=False),
              item("sw1", WILLISON, "2026-12-01", url="https://simonwillison.net/2026/Dec/1/post/")]
        s2 = [item("tc3", TC, "2026-12-02"), item("rr1", ROBOT, "2026-12-02")]
        _w(r / "data/summaries/2026-12-01.jsonl", s1)
        _w(r / "data/summaries/2026-12-02.jsonl", s2)
        _w(r / "data/index.jsonl", [{"id": x["id"], "person": x["person"], "source_kind": x["source_kind"],
                                     "url": x["url"], "first_seen": "2026-11-01"} for x in s1 + s2])
        # 12-01 was rebriefed: only the second row (run B) counts
        _w(r / "data/briefings.jsonl", [
            {"day": "2026-12-01", "run_id": "A", "considered_ids": ["sw1"], "item_ids": ["sw1"],
             "stories_file": "data/stories/2026-12-01.jsonl"},
            {"day": "2026-12-01", "run_id": "B", "considered_ids": ["tc1", "tc2", "sw1"], "item_ids": ["tc1", "tc2", "sw1"],
             "stories_file": "data/stories/2026-12-01.jsonl"},
            {"day": "2026-12-02", "run_id": "C", "considered_ids": ["tc3", "rr1"], "item_ids": ["tc3", "rr1"],
             "stories_file": "data/stories/2026-12-02.jsonl"}])
        _w(r / "data/stories/2026-12-01.jsonl", [
            {"run_id": "A", "stories": [{"section": "must", "ids": ["sw1"], "lead_id": "sw1"}]},
            {"run_id": "B", "stories": [{"section": "must", "ids": ["tc1", "tc2"], "lead_id": "tc1"}]}])
        _w(r / "data/stories/2026-12-02.jsonl", [
            {"run_id": "C", "stories": [{"section": "worth", "ids": ["tc3"], "lead_id": "tc3"},
                                        {"section": "brief", "ids": ["rr1"], "lead_id": "rr1"}]}])
        dive = {"day": "2026-12-02", "status": "published", "title": "Who grades the robots?",
                "sources": ["https://www.simonwillison.net/2026/Dec/1/post"]}
        _w(r / "data/deepdives.jsonl", [dive, {**dive, "status": "written"}, dive])     # republished: one dive
        _w(r / "data/runs.jsonl", [
            run("2026-12-01", [(TC, "ok"), (ROBOT, "error"), (WILLISON, "ok")]),
            run("2026-12-02", [(TC, "error"), (ROBOT, "error"), (WILLISON, "ok")], outage=True),
            run("2026-12-02", [(TC, "ok"), (ROBOT, "error"), (WILLISON, "ok")]),
            run("2026-12-03", [(TC, "ok"), (ROBOT, "error"), (WILLISON, "ok")])])
        self.rep = y.collect(r, 7, "2026-12-03")
        self.by = {(x["name"], x["channel"]): x for x in self.rep["rows"]}

    def test_published_edition_only_and_story_counted_once(self):
        tc = self.by[("TechCrunch AI", "Web feed")]
        self.assertEqual(tc["placed"]["must"], 1)          # two items, one story
        self.assertEqual(tc["placed"]["worth"], 1)
        self.assertEqual(tc["leads"], 2)
        self.assertEqual((tc["fetched"], tc["kept"], tc["considered"]), (3, 3, 3))
        self.assertEqual(tc["used_days"], 2)
        self.assertEqual(tc["last_used"], "2026-12-02")
        sw = self.by[("Simon Willison", "Web feed")]
        self.assertEqual(sw["placed"]["must"], 0)          # run A was replaced by the rebrief
        self.assertEqual(sw["placed"]["other"], 1)         # cited outside the stories (Money / reading)

    def test_deep_dive_citation_matched_by_url(self):
        sw = self.by[("Simon Willison", "Web feed")]
        self.assertEqual(sw["dives"], 1)
        self.assertEqual(sw["cited"], 2)
        self.assertEqual(self.rep["dives"], 1)

    def test_outage_runs_left_out_of_fetch_counts(self):
        self.assertEqual(self.rep["outage_runs"], 1)
        tc = self.by[("TechCrunch AI", "Web feed")]
        self.assertEqual((tc["failures"], tc["attempts"]), (0, 3))

    def test_tiers(self):
        self.assertEqual(self.by[("TechCrunch AI", "Web feed")]["tier"], "core")    # 2 days >= core_days(7)
        self.assertEqual(self.by[("Simon Willison", "Web feed")]["tier"], "core")
        rr = self.by[("The Robot Report", "Web feed")]
        self.assertEqual(rr["tier"], "broken")
        self.assertIn("cited 1 time before", rr["proposal"])
        sf = self.by[("Sifted", "Web feed")]
        self.assertEqual(sf["tier"], "quiet")
        self.assertIn("none kept", sf["why"])
        self.assertEqual(sf["origin"], "sources_managed.yaml")

    def test_configured_newsletters_that_sent_nothing(self):
        bk = self.by[("BetaKit", "Email")]
        self.assertEqual((bk["tier"], bk["origin"]), ("quiet", "newsletters.yaml"))
        self.assertIn("nothing new", bk["why"])
        self.assertEqual(self.by[("Import AI", "Email")]["proposal"], "keep (backup)")

    def test_new_source_is_too_new_to_judge(self):
        _w(self.root / "data/index.jsonl", [])
        rep = y.collect(self.root, 7, "2026-12-03")
        sf = {(x["name"], x["channel"]): x for x in rep["rows"]}[("Sifted", "Web feed")]
        self.assertEqual(sf["proposal"], "too new to judge")

    def test_a_list_is_shown_apart_with_its_members_totals(self):
        tor = "https://bsky.app/profile/stevenwoods.com/lists/3latd6bmync2b"
        techmeme = ("Techmeme", "bluesky", tor)
        _w(self.root / "data/summaries/2026-12-03.jsonl", [item("tm1", techmeme, "2026-12-03", tier="wire")])
        _w(self.root / "data/briefings.jsonl", [{"day": "2026-12-03", "run_id": "D", "considered_ids": ["tm1"],
                                                 "item_ids": ["tm1"], "stories_file": "data/stories/2026-12-03.jsonl"}])
        _w(self.root / "data/stories/2026-12-03.jsonl", [{"run_id": "D", "stories": [
            {"section": "must", "ids": ["tm1"], "lead_id": "tm1"}]}])
        lst = ("Bluesky list: Tech of Reality", "bluesky", tor)
        runs = [run(f"2026-12-0{d}", [(TC, "ok"), (lst, "ok")] + ([(ROBOT, "ok")] if d == 1 else []))
                for d in range(1, 7)]
        _w(self.root / "data/runs.jsonl", runs)
        rep = y.collect(self.root, 7, "2026-12-06")
        by = {(x["name"], x["channel"]): x for x in rep["rows"]}
        self.assertEqual(by[("Techmeme", "Bluesky")]["origin"], "Bluesky list")
        self.assertEqual(by[("Techmeme", "Bluesky")]["placed"]["must"], 1)
        self.assertEqual([x["name"] for x in rep["lists"]], ["Bluesky list: Tech of Reality"])
        self.assertEqual((rep["lists"][0]["fetched"], rep["lists"][0]["cited"]), (1, 1))
        self.assertNotIn(("Bluesky list: Tech of Reality", "Bluesky"), by)
        self.assertEqual(rep["retired"], [])                 # The Robot Report had items: still a source
        _w(self.root / "data/summaries/2026-12-02.jsonl", [item("tc3", TC, "2026-12-02")])
        rep = y.collect(self.root, 7, "2026-12-06")
        self.assertEqual(rep["retired"], ["The Robot Report"])
        self.assertIn("No longer fetched", y.render_md(rep))

    def test_a_watchlist_company_channel_is_never_a_drop_candidate(self):
        (self.root / "watchlist.yaml").write_text("companies:\n- name: Sifted\n  site: sifted.eu\n", "utf-8")
        rep = y.collect(self.root, 7, "2026-12-03")
        sf = {(x["name"], x["channel"]): x for x in rep["rows"]}[("Sifted", "Web feed")]
        self.assertEqual(sf["tier"], "quiet")
        self.assertIn("Watchlist", sf["proposal"])

    def test_core_days_scales_with_the_window(self):
        self.assertEqual(y.core_days(30), 4)
        self.assertEqual(y.core_days(7), 2)

    def test_markdown_redacts_names_and_text_lists_every_row(self):
        md = y.render_md(self.rep, redact={"Simon Willison"})
        self.assertNotIn("Simon Willison", md)
        self.assertIn("(private-network source)", md)
        self.assertIn("## Broken (1)", md)
        txt = y.render_text(self.rep)
        for x in self.rep["rows"]:
            self.assertIn(x["name"][:42], txt)

    def test_cli_writes_markdown(self):
        out = self.root / "out.md"
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(y.main(["7", "--end", "2026-12-03", "--md", str(out)], self.root), 0)
            self.assertEqual(y.main(["--bogus"], self.root), 2)
        self.assertIn("# Source yield: 2026-11-27 to 2026-12-03", out.read_text("utf-8"))
        self.assertIn("Tiers: broken 1, core 2", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
