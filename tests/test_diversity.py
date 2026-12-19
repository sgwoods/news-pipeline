"""Selection diversity (pipeline/diversity.py): the per-entity lead and Must read caps, the primary-source
preference, citing the original behind an aggregator, and the 7-day scorecard metrics. Synthetic stories with
placeholder names; no model, no network (a mock transport stands in for the web)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import diversity as D
from pipeline import editorial

CFG = {"selection": {"entities": {"Company A": ["Company A"], "Company B": ["Company B"], "Company C": ["Company C"]}}}


def story(headline, score=3.0, url="https://www.reuters.com/x", person="Outlet", records=None, **kw):
    lead = {"id": headline[:8], "url": url, "person": person, "title": headline, "importance": int(score)}
    return {"headline": headline, "score": score, "lead": lead, "records": records or [lead], "ids": [lead["id"]],
            "names": [person], **kw}


class Log:
    def __init__(self):
        self.lines = []

    def info(self, fmt, *a):
        self.lines.append(fmt % a)

    warning = info


class EntityTest(unittest.TestCase):
    def test_first_named_entity_leads(self):
        self.assertEqual(D.entities_in("Company B buys a unit from Company A", CFG), ["Company B", "Company A"])
        self.assertEqual(D.entity_of({"headline": "A policy story", "lead": {"title": "Company C files"}}, CFG),
                         "Company C")
        self.assertEqual(D.entity_of({"headline": "No one named", "lead": {}}, CFG), "")

    def test_case_and_word_boundaries(self):
        self.assertEqual(D.entities_in("a meta-analysis of apple orchards"), [])
        self.assertEqual(D.entities_in("Meta and Apple"), ["Meta", "Apple"])
        self.assertEqual(D.entities_in("GPT-6 ships"), ["OpenAI"])


class SourceClassTest(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(D.source_class("https://www.techmeme.com/260101/p1"), "aggregator")
        self.assertEqual(D.source_class("https://techcrunch.com/2026/01/01/x/"), "report")      # its own story
        self.assertEqual(D.source_class("https://arxiv.org/abs/0000.00000"), "primary")
        self.assertEqual(D.source_class("https://blog.example.com/post"), "primary")
        self.assertEqual(D.source_class("https://www.reuters.com/x"), "report")
        self.assertEqual(D.source_class(""), "social")


class RuleTest(unittest.TestCase):
    def hist(self, *leads):
        return [(f"2026-01-0{i + 1}", e, [e]) for i, e in enumerate(leads)]

    def test_capped_lead_moves_down_but_stays_a_must_read(self):
        a, b = story("Company A ships a model", 3.5), story("Company B raises a round", 3.0)
        sel = {"must": [a, b], "worth": []}
        log = Log()
        moves = D.apply_rule(sel, self.hist("Company A", "Company A"), CFG, log)
        self.assertEqual(sel["must"], [b, a])
        self.assertEqual(moves[0]["move"], "lead moved down")
        self.assertIn("already led 2", a["diversity"])
        self.assertTrue(any("diversity" in x for x in log.lines))

    def test_clearly_bigger_story_keeps_the_lead(self):
        a, b = story("Company A ships a model", 4.5), story("Company B raises a round", 3.0)
        sel = {"must": [a, b], "worth": []}
        moves = D.apply_rule(sel, self.hist("Company A", "Company A"), CFG)
        self.assertEqual(sel["must"][0], a)
        self.assertEqual(moves[0]["move"], "kept lead")

    def test_under_the_cap_nothing_moves(self):
        a, b = story("Company A ships a model", 3.0), story("Company B raises a round", 3.0)
        sel = {"must": [a, b], "worth": []}
        self.assertEqual(D.apply_rule(sel, self.hist("Company A"), CFG), [])
        self.assertEqual(sel["must"], [a, b])

    def test_no_alternative_keeps_the_lead(self):
        a, a2 = story("Company A ships a model", 3.0), story("Company A cuts prices", 3.0)
        sel = {"must": [a, a2], "worth": []}
        moves = D.apply_rule(sel, self.hist("Company A", "Company A"), {**CFG, "selection": {
            **CFG["selection"], "max_must_per_entity_week": 99}})
        self.assertEqual(sel["must"], [a, a2])
        self.assertEqual(moves[0]["move"], "kept lead")

    def test_must_read_cap_moves_to_worth_knowing(self):
        lead = story("Company B raises a round", 3.0)
        a = story("Company A cuts prices", 3.0)
        w = story("Company C files a patent", 3.0)
        sel = {"must": [lead, a], "worth": [w]}
        hist = [("2026-01-01", "Company C", ["Company A"] * 4)]
        moves = D.apply_rule(sel, hist, CFG)
        self.assertEqual(sel["must"], [lead])
        self.assertEqual(sel["worth"][0], a)
        self.assertEqual([m["move"] for m in moves], ["to Worth knowing"])

    def test_worth_knowing_stays_within_its_cap(self):
        lead = story("Company B raises a round", 3.0)
        a = story("Company A cuts prices", 3.0)
        worth = [story(f"Story {i}", 3.0) for i in range(5)]
        sel = {"must": [lead, a], "worth": list(worth), "brief": []}
        D.apply_rule(sel, [("2026-01-01", "", ["Company A"] * 4)], CFG)
        self.assertEqual(len(sel["worth"]), 5)
        self.assertEqual(sel["brief"][0], worth[-1])

    def test_primary_source_preferred_when_scores_are_close(self):
        agg = story("Company A ships a model", 3.0, url="https://www.techmeme.com/260101/p1")
        prim = story("Company B posts results", 3.0, url="https://arxiv.org/abs/0000.00000")
        sel = {"must": [agg, prim], "worth": []}
        D.apply_rule(sel, [], CFG)
        self.assertEqual(sel["must"][0], prim)
        agg2 = story("Company A ships a model", 4.0, url="https://www.techmeme.com/260101/p1")
        sel = {"must": [agg2, prim], "worth": []}
        D.apply_rule(sel, [], CFG)
        self.assertEqual(sel["must"][0], agg2)          # not close: the bigger story keeps the lead

    def test_fatigued_story_is_not_the_alternative(self):
        a = story("Company A ships a model", 3.0)
        b = story("Company B raises a round", 3.0, fatigue="2026-01-01")
        sel = {"must": [a, b], "worth": []}
        D.apply_rule(sel, self.hist("Company A", "Company A"), CFG)
        self.assertEqual(sel["must"][0], a)

    def test_outlet_cap(self):
        a = story("Company A ships a model", 3.0, person="Outlet X")
        b = story("Company B raises a round", 3.0, person="Outlet Y")
        sel = {"must": [a, b], "worth": []}
        hist = [("2026-01-01", "", [], "Outlet X"), ("2026-01-02", "", [], "Outlet X")]
        moves = D.apply_rule(sel, hist, CFG)
        self.assertEqual(sel["must"], [b, a])
        self.assertIn("Outlet X already supplied the lead 2", moves[0]["why"])
        big = story("Company A ships a model", 4.5, person="Outlet X")
        sel = {"must": [big, b], "worth": []}
        D.apply_rule(sel, hist, CFG)
        self.assertEqual(sel["must"][0], big)          # clearly bigger: keeps the lead

    def test_switched_off(self):
        a, b = story("Company A ships a model", 3.0), story("Company B raises a round", 3.0)
        sel = {"must": [a, b], "worth": []}
        cfg = {"selection": {**CFG["selection"], "diversity": False}}
        self.assertEqual(D.apply_rule(sel, self.hist("Company A", "Company A"), cfg), [])
        self.assertEqual(sel["must"], [a, b])


PAGE = ("<html><head><title>Company A model</title></head><body><nav><a href='https://arxiv.org/abs/9'>x</a></nav>"
        "<article><p>Company A released a model today.</p>"
        "<a href='https://blog.example.com/other-news'>older post</a>"
        "<a href='https://arxiv.org/abs/0000.00001'>the paper</a></article></body></html>")
PAPER = ("<html><head><title>A model for protein folding</title></head><body><article>"
         + "".join(f"<p>Part {i}: we describe a model for protein folding with measured results on standard "
                   f"benchmarks.</p>" for i in range(12))
         + "</article></body></html>")


def mock_client(pages):
    import httpx

    def handler(request):
        u = str(request.url)
        if u in pages:
            return httpx.Response(200, headers={"content-type": "text/html"}, text=pages[u])
        return httpx.Response(404, text="")
    return httpx.Client(transport=httpx.MockTransport(handler))


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_primary_in_the_story_is_cited_and_the_aggregator_kept_as_via(self):
        agg = {"id": "1", "url": "https://www.techmeme.com/260101/p1", "person": "Outlet", "title": "Company A"}
        prim = {"id": "2", "url": "https://arxiv.org/abs/0000.00002", "person": "Paper", "title": "Company A"}
        s = {"headline": "Company A model", "lead": agg, "records": [agg, prim]}
        st = D.resolve_citations([s], self.root, CFG, network=False)
        self.assertEqual(st["in_cluster"], 1)
        self.assertEqual(editorial._cite_url(agg), prim["url"])
        self.assertIn("[via Outlet](https://www.techmeme.com/260101/p1)", editorial.via_link(agg))
        self.assertEqual(D.story_class(s, CFG), "primary")

    def test_outbound_original_is_checked_live(self):
        via = "https://www.techmeme.com/260101/p1"
        lead = {"id": "1", "url": via, "person": "Outlet", "title": "Company A model for protein folding",
                "claim": "Company A describes a model for protein folding with benchmark results"}
        s = {"headline": "Company A model for protein folding", "lead": lead, "records": [lead]}
        c = mock_client({via: PAGE, "https://arxiv.org/abs/0000.00001": PAPER})
        st = D.resolve_citations([s], self.root, CFG, client=c)
        self.assertEqual(st["outbound"], 1)
        self.assertEqual(lead["primary_url"], "https://arxiv.org/abs/0000.00001")
        self.assertEqual(lead["primary_via"], via)
        cache = json.loads((self.root / "data/state/read-cache.json").read_text())
        self.assertTrue(cache["https://arxiv.org/abs/0000.00001"]["ok"])

    def test_no_original_when_the_link_does_not_answer(self):
        via = "https://www.techmeme.com/260101/p1"
        lead = {"id": "1", "url": via, "person": "Outlet", "title": "Company A model for protein folding"}
        s = {"headline": "Company A model for protein folding", "lead": lead, "records": [lead]}
        st = D.resolve_citations([s], self.root, CFG, client=mock_client({via: PAGE}))
        self.assertEqual(st["unresolved"], 1)
        self.assertNotIn("primary_url", lead)
        self.assertEqual(editorial._cite_url(lead), via)

    def test_another_companys_site_does_not_fit(self):
        self.assertFalse(D.primary_fits("https://blog.example.com/other-news", "Company A model"))
        self.assertTrue(D.primary_fits("https://blog.example.com/x", "Example releases a model"))
        self.assertTrue(D.primary_fits("https://www.sec.gov/x", "Company A files"))

    def test_page_must_carry_the_story(self):
        self.assertFalse(D.about_story("Company A seeks dismissal of lawsuits", "Safety post",
                                       "how we train for safety", CFG))
        self.assertTrue(D.about_story("Company A seeks dismissal of lawsuits", "",
                                      "we filed for dismissal of the lawsuits today", CFG))

    def test_outbound_links_read_the_article_not_the_nav(self):
        links = D.outbound_links(PAGE, "https://www.techmeme.com/a")
        self.assertNotIn("https://arxiv.org/abs/9", links)
        self.assertIn("https://arxiv.org/abs/0000.00001", links)


# Verbatim from TechCrunch articles in the production archive (reader cache), with their edition headlines.
TC = "https://techcrunch.com/2026/12/01/amazon-releases-its-first-open-weight-model-ergo-to-protect-enterprise-exhaust/"
ERGO_HEAD = "Amazon releases Ergo, its first open-weight model, 1.1T-parameter MoE"
ERGO = ("Amazon on Tuesday announced Ergo, its first internally developed open-weight AI model. Ergo is a 1.1 "
        "trillion-parameter model specifically designed for long-horizon tasks, making it particularly suited for use "
        "with AI agents.")
NVDA_HEAD = "Nvidia adds GPU tracking as Congress probes alleged China chip diversion"
NVDA = ("Nvidia is introducing a new set of controls on its chips in the wake of Jensen Huang’s surprise reinstatement "
        "as CEO.\n\nOn Monday, Nvidia announced the creation of new C-suite-level positions focused on security and "
        "governance, including those of chief compliance officer and chief security officer.")
DECART_HEAD = "Amazon acquires Decart's AI optimization tech for $7.5B"
DECART = ("Amazon has agreed to acquire a good chunk of Israeli startup Decart.\n\nThe e-commerce and cloud giant is "
          "paying $7.5 billion for the startup, according to Bloomberg.")
SAFETY_HEAD = "Ex-OpenAI and Anthropic safety staff push for AI regulation"
SAFETY = ("This past week, two former safety employees — one from Anthropic and one from OpenAI — announced plans "
          "to take their fight for AI safety outside the labs and into the legislative arena.")


class DualOutletTest(unittest.TestCase):
    def test_summary_of_the_subjects_announcement(self):
        self.assertTrue(D.summarises(ERGO_HEAD, ERGO))
        self.assertTrue(D.summarises(NVDA_HEAD, NVDA))
        self.assertEqual(D.source_class(TC, "TechCrunch AI", None, ERGO_HEAD, ERGO), "aggregator")

    def test_its_own_story(self):
        self.assertFalse(D.summarises(DECART_HEAD, DECART))        # "according to Bloomberg": not the subject's
        self.assertFalse(D.summarises(SAFETY_HEAD, SAFETY))        # others announced, not the subject
        self.assertEqual(D.source_class(TC, "TechCrunch AI", None, DECART_HEAD, DECART), "report")

    def test_own_story_is_left_alone(self):
        lead = {"id": "1", "url": TC, "person": "TechCrunch AI", "title": DECART_HEAD, "text": DECART}
        open_rep = {"id": "2", "url": "https://www.cnbc.com/x", "person": "CNBC", "title": DECART_HEAD}
        s = {"headline": DECART_HEAD, "lead": lead, "records": [lead, open_rep]}
        st = D.resolve_citations([s], Path(tempfile.mkdtemp()), None, network=False)
        self.assertEqual(st["own_story"], 1)
        self.assertNotIn("primary_url", lead)
        self.assertEqual(D.story_class(s), "report")

    def test_summary_is_cited_by_an_open_report_not_a_paywalled_one(self):
        lead = {"id": "1", "url": TC, "person": "TechCrunch AI", "title": ERGO_HEAD, "text": ERGO}
        paid = {"id": "2", "url": "https://www.wsj.com/x", "person": "WSJ", "title": ERGO_HEAD}
        open_rep = {"id": "3", "url": "https://www.cnbc.com/x", "person": "CNBC", "title": ERGO_HEAD}
        s = {"headline": ERGO_HEAD, "lead": lead, "records": [lead, paid, open_rep]}
        st = D.resolve_citations([s], Path(tempfile.mkdtemp()), None, network=False)
        self.assertEqual(st["open_report"], 1)
        self.assertEqual(lead["primary_url"], "https://www.cnbc.com/x")
        lead2 = {"id": "1", "url": TC, "person": "TechCrunch AI", "title": ERGO_HEAD, "text": ERGO}
        s2 = {"headline": ERGO_HEAD, "lead": lead2, "records": [lead2, paid]}
        st2 = D.resolve_citations([s2], Path(tempfile.mkdtemp()), None, network=False)
        self.assertEqual(st2["unresolved"], 1)                     # the paywalled report stays a secondary link
        self.assertNotIn("primary_url", lead2)

    def test_primary_preferred_over_an_open_report(self):
        lead = {"id": "1", "url": TC, "person": "TechCrunch AI", "title": ERGO_HEAD, "text": ERGO}
        open_rep = {"id": "3", "url": "https://www.cnbc.com/x", "person": "CNBC", "title": ERGO_HEAD}
        paper = {"id": "4", "url": "https://arxiv.org/abs/0000.00003", "person": "Paper", "title": ERGO_HEAD}
        s = {"headline": ERGO_HEAD, "lead": lead, "records": [lead, open_rep, paper]}
        D.resolve_citations([s], Path(tempfile.mkdtemp()), None, network=False)
        self.assertEqual(lead["primary_url"], paper["url"])

    def test_a_link_to_the_subjects_page_makes_it_a_summary(self):
        page = ("<html><body><article><p>" + DECART + "</p><a href='https://arxiv.org/abs/0000.00001'>paper</a>"
                "</article></body></html>")
        lead = {"id": "1", "url": TC, "person": "TechCrunch AI", "title": "Company A model for protein folding"}
        s = {"headline": "Company A model for protein folding", "lead": lead, "records": [lead]}
        c = mock_client({TC: page, "https://arxiv.org/abs/0000.00001": PAPER})
        st = D.resolve_citations([s], Path(tempfile.mkdtemp()), CFG, client=c)
        self.assertEqual(st["outbound"], 1)
        self.assertTrue(lead["summarises"])
        self.assertEqual(lead["primary_url"], "https://arxiv.org/abs/0000.00001")


class MetricsTest(unittest.TestCase):
    def test_week_metrics_from_an_archive(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "data/stories").mkdir(parents=True)
            leads = ["Company A", "Company A", "Company A", "Company B", "Company C", "Company A", "Company B"]
            for i, e in enumerate(leads, 1):
                day = f"2026-01-{i:02d}"
                url = "https://arxiv.org/abs/1" if i % 2 else "https://www.techmeme.com/260101/p1"
                rec = {"run_id": f"r{i}", "day": day, "stories": [
                    {"key": "k", "section": "must", "n": 1, "headline": f"{e} ships", "ids": [f"i{i}"],
                     "lead_id": f"i{i}", "lead_url": url, "names": ["Outlet"], "score": 3},
                    {"key": "k2", "section": "must", "n": 2, "headline": "Company C files", "ids": [f"j{i}"],
                     "lead_id": f"j{i}", "lead_url": "https://www.reuters.com/x", "names": ["Outlet"], "score": 3}]}
                (root / f"data/stories/{day}.jsonl").write_text(json.dumps(rec) + "\n")
            w = D.week_metrics(root, "2026-01-07", CFG)
            self.assertEqual((w["lead_top_entity"], w["lead_top_count"]), ("Company A", 4))
            self.assertEqual(w["editions"], 7)
            self.assertEqual(w["lead_original_share"], round(4 / 7, 2))
            self.assertEqual(w["must_entities"]["Company C"], 8)
            hist = D.history(root, "2026-01-08", CFG)
            self.assertEqual(len(hist), 6)
            self.assertEqual(hist[-1][1], "Company B")
            rows = D.replay(root, "2026-01-07", 3, CFG)
            self.assertEqual([r["day"] for r in rows], ["2026-01-05", "2026-01-06", "2026-01-07"])


if __name__ == "__main__":
    unittest.main()
