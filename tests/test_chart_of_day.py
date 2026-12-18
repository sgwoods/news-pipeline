"""Chart of the day (pipeline/chartday.py): candidates, the pick, the section, the email, the podcast and the checks.

All content is synthetic ("Example ..." text, example.com URLs); no network (a fake client that is never asked)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import audio, chartday, mailer, quality, site

DAY = "2026-12-15"
ISSUE = "https://example.com/p/example-issue"
CHART_URL = "https://cdn.example.com/images/example-chart.png"
MD = f"""# AI Briefing · Example edition

## Today in 30 seconds

- **Example lead.** Example sentence about the first story. [1]({ISSUE})

## Must read

### 1. Example lab reports quarterly compute spending
**Example Newsletter** · report · [source]({ISSUE}) · {DAY}

- **What happened:** Example lab says quarterly compute spending rose to 12 units.

### 2. Example agency publishes example guidance
**Example Outlet** · report · [source](https://example.org/news/example-guidance) · {DAY}

- **What happened:** Example guidance text.

## Worth knowing

- **3. Example worth item.** Example text. ([Example Outlet](https://example.org/news/example-worth))

---
*Example footer.*
"""
STORIES = [
    {"section": "must", "n": 1, "headline": "Example lab reports quarterly compute spending", "ids": ["nl1"],
     "lead_id": "nl1", "lead_url": ISSUE, "what_happened": "Example lab says quarterly compute spending rose to 12 units."},
    {"section": "must", "n": 2, "headline": "Example agency publishes example guidance", "ids": ["web2"],
     "lead_id": "web2", "lead_url": "https://example.org/news/example-guidance", "what_happened": "Example guidance text."},
    {"section": "worth", "n": 3, "headline": "Example worth item", "ids": ["web3"], "lead_id": "web3",
     "lead_url": "https://example.org/news/example-worth", "what_happened": "Example text."},
]
RAW = [
    {"id": "nl1", "url": ISSUE, "public_url": ISSUE, "title": "Example issue", "person": "Example Newsletter",
     "tier": "follow closely", "flags": [], "source_kind": "email", "forwarded": False, "unlisted": False,
     "published": f"{DAY}T09:00:00+00:00", "text": "Example lab says quarterly compute spending rose to 12 units."},
    {"id": "fw1", "url": "email:fw1", "public_url": "", "title": "Example forward", "person": "Forwarded by Steven",
     "tier": "follow closely", "flags": ["FORWARDED"], "source_kind": "email", "forwarded": True,
     "published": f"{DAY}T09:00:00+00:00", "text": "Example forwarded text."},
]


def asset(**kw):
    row = {"asset_id": "a" * 16, "item_id": "nl1", "day": DAY, "source": "Example Newsletter", "kind": "image",
           "inline": False, "origin": "linked", "src_url": CHART_URL, "width": 900, "height": 500,
           "alt": "Example chart of quarterly compute spending data", "context": "Example caption under the chart",
           "caption": "", "described": False, "sha256": "a" * 64}
    row.update(kw)
    return row


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        raw = self.root / "data" / "raw" / DAY / "items.jsonl"
        raw.parent.mkdir(parents=True)
        raw.write_text("".join(json.dumps(r) + "\n" for r in RAW), "utf-8")
        self.cfg = {"edition": {"chart_of_day": {"find_figures": False}}}

    def tearDown(self):
        self.tmp.cleanup()

    def assets(self, *rows):
        p = self.root / "data" / "assets" / "index.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")

    def apply(self, cfg=None):
        return chartday.apply(self.root, cfg or self.cfg, DAY, MD, STORIES, log=lambda *_: None)


class Pick(Base):
    def test_section_after_must_read(self):
        self.assets(asset())
        md, info = self.apply()
        self.assertTrue(info["picked"], info)
        self.assertGreaterEqual(info["score"], 6)
        self.assertLess(md.index("## Must read"), md.index("## Chart of the day"))
        self.assertLess(md.index("## Chart of the day"), md.index("## Worth knowing"))
        self.assertIn(f"![Example chart of quarterly compute spending data]({CHART_URL})", md)
        self.assertIn(f"Chart: Example Newsletter, [example.com/p/example-issue]({ISSUE})", md)
        self.assertIn("Relates to Must read 1: Example lab reports quarterly compute spending.", md)
        self.assertIn("*What it shows:* Example chart of quarterly compute spending data.", md)
        rec = chartday.load(self.root, DAY)
        self.assertTrue(rec["picked"])

    def test_nothing_above_threshold_no_section(self):
        self.assets(asset())
        md, info = self.apply({"edition": {"chart_of_day": {"find_figures": False, "min_score": 50}}})
        self.assertFalse(info["picked"])
        self.assertNotIn("Chart of the day", md)

    def test_disabled(self):
        self.assets(asset())
        md, info = self.apply({"edition": {"chart_of_day": {"enabled": False}}})
        self.assertEqual(md, MD)

    def test_photo_scores_below_chart(self):
        self.assets(asset(alt="Example founder photo on stage", context="Example keynote", width=500, height=700,
                          src_url="https://cdn.example.com/images/example-photo.jpg"),
                    asset(asset_id="b" * 16, sha256="b" * 64))
        md, info = self.apply()
        self.assertIn(CHART_URL, md)
        self.assertNotIn("example-photo.jpg", md)

    def test_unlinked_to_any_top_story_not_a_candidate(self):
        self.assets(asset(item_id="other", alt="Example chart about something unrelated entirely",
                          context="Example unrelated words"))
        md, info = self.apply()
        self.assertFalse(info["picked"])
        self.assertEqual(info["public"], 0)

    def test_older_chart_matched_by_words(self):
        f = self.root / "data" / "state" / "figures.jsonl"           # an article figure from two days ago
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"item_id": "web9", "page_url": "https://example.org/news/example-older",
                                 "day": "2026-12-13", "source": "Example Outlet", "kind": "figure",
                                 "src": "https://example.org/media/example-older-chart.png", "width": 800,
                                 "height": 450, "alt": "Example lab quarterly compute spending chart",
                                 "caption": ""}) + "\n", "utf-8")
        rows = chartday.ranked(self.root, self.cfg, DAY, MD, STORIES)
        self.assertEqual(rows[0]["link"], "words")
        self.assertEqual(rows[0]["target"]["n"], 1)

    def test_draft_email_line(self):
        self.assets(asset(day="2026-12-16"))
        (self.root / "briefings").mkdir()
        (self.root / "briefings" / f"{DAY}.md").write_text(MD, "utf-8")
        st = self.root / "data" / "stories" / f"{DAY}.jsonl"
        st.parent.mkdir(parents=True)
        st.write_text(json.dumps({"day": DAY, "stories": STORIES}) + "\n", "utf-8")
        line = chartday.preview_line(self.root, self.cfg, DAY)
        self.assertTrue(line.startswith("Chart of the day, top candidate so far: Example chart"), line)
        self.assertIn("Must read 1", line)


class Privacy(Base):
    def test_never_a_forward_attachment_or_inline_image(self):
        self.assets(asset(item_id="fw1", source="Forwarded by Steven", sha256="c" * 64,
                          src_url="https://cdn.example.com/images/fw-chart.png"),
                    asset(origin="", src_url="", inline=True, sha256="d" * 64),
                    asset(origin="", src_url="", inline=False, sha256="e" * 64))
        md, info = self.apply()
        self.assertFalse(info["picked"])
        self.assertEqual(info["public"], 0)

    def test_restricted_and_tracking_urls_refused(self):
        raw = {r["id"]: r for r in RAW}
        c = chartday.candidates  # noqa: F841 - the candidate shape below is the one candidates() makes
        base = {"type": "asset", "src": CHART_URL, "alt": "Example chart", "caption": "", "context": "",
                "item_id": "nl1", "source": "Example Newsletter", "day": DAY, "origin": "linked", "inline": False,
                "page_url": ""}
        self.assertEqual(chartday.private_reason(base, raw), "")
        self.assertIn("confidential", chartday.private_reason({**base, "context": "Confidential: not for distribution"}, raw))
        self.assertTrue(chartday.private_reason({**base, "src": CHART_URL + "?email=reader%40example.org"}, raw))
        self.assertTrue(chartday.private_reason({**base, "src": "http://cdn.example.com/c.png"}, raw))
        self.assertTrue(chartday.private_reason({**base, "src": "https://192.168.1.2/c.png"}, raw))

    def test_numbers_only_from_the_text(self):
        self.assertTrue(chartday.numbers_ok("Example spending rose to 12 units", "rose to 12 units"))
        self.assertFalse(chartday.numbers_ok("Example spending rose to 14 units", "rose to 12 units"))


class Outputs(Base):
    def md(self):
        self.assets(asset())
        return self.apply()[0]

    def test_email_shows_it_after_must_read(self):
        md = self.md()
        msg = mailer.render(DAY, md, {"publish": {"site_url": "https://example.com/briefing/"}})
        h = msg["html"]
        self.assertIn(f'<img src="{CHART_URL}"', h)
        self.assertIn("Chart of the day", h)
        self.assertLess(h.index("Must read"), h.index("Chart of the day"))
        self.assertIn("Chart: Example Newsletter", h)
        self.assertIn("CHART OF THE DAY", msg["text"])

    def test_site_page_and_show_notes(self):
        md = self.md()
        html = site._md_to_html(md)
        self.assertIn(f'src="{CHART_URL}"', html)
        self.assertIn('referrerpolicy="no-referrer"', html)
        notes = site._show_notes(md)
        self.assertIn(f'href="{CHART_URL}"', notes)
        self.assertIn(f'href="{ISSUE}"', notes)

    def test_site_drops_non_https_images(self):
        self.assertNotIn("<img", site._md_to_html("![x](http://cdn.example.com/c.png)"))

    def test_podcast_may_mention_it_never_reads_it(self):
        md = self.md()
        b = audio.parse_briefing(md)
        self.assertEqual(b["chart_story"], 1)
        plan = audio._plan_spec(b, {"audio": {"voice": "am_michael"}})
        roles = {name: role for name, _s, _l, role in plan}
        self.assertIn("There's a chart on this in today's notes", roles["Story 1"])
        self.assertIn("Never read a number", roles["Story 1"])
        self.assertNotIn("chart", roles["Story 2"])
        self.assertEqual(audio.parse_briefing(MD)["chart_story"], 0)

    def test_scorecard_check(self):
        md = self.md()
        self.assertEqual(quality._chart_of_day(md), "ok")
        self.assertIsNone(quality._chart_of_day(MD))
        broken = md.replace("Relates to Must read 1", "Relates to Must read 9")
        self.assertIn("Must read 9 is not in the edition", quality._chart_of_day(broken))
        label = [t for t in quality.TARGETS if t[0] == "chart_of_day"][0]
        self.assertEqual(label[1], "Chart of the day: sourced and linked")


if __name__ == "__main__":
    unittest.main()
