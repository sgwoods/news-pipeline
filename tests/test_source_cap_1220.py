"""The per-source caps count sources, not records (production 12-20: four In brief lines from one Bluesky account,
three of them clusters of that account's own posts, slipped max_items_per_source). Headlines, ids and links are the
12-20 edition's (data/stories/2026-12-20.jsonl)."""
import unittest

from pipeline import editorial, selection

CFG = {"max_must_read": 6, "max_worth_knowing": 8, "max_in_brief": 8, "max_money": 5,
       "max_stories_per_source": 2, "max_items_per_source": 3}
PRISM = "https://bsky.app/profile/theaiprism.bsky.social/post/"


def st(headline, ids, names, url, imp=3, score=3.0, kind="bluesky"):
    lead = {"id": ids[0], "title": headline, "importance": imp, "person": names[0], "source_kind": kind, "url": url,
            "tag": "FULL READ", "claim": headline, "so_what": ""}
    recs = [lead] + [{"id": i, "url": url, "person": names[min(n + 1, len(names) - 1)]} for n, i in enumerate(ids[1:])]
    return {"key": ids[0][:12], "headline": headline, "ids": list(ids), "names": list(names), "score": score,
            "lead": lead, "records": recs, "rank": None, "wire_only": False,
            "evidence": {"primary": 0, "reports": 0, "tested": 0, "commentary": len(ids), "grounded": True,
                         "stances": {}}}


def day():
    return [
        st("Anthropic says next Opus will block pretraining research, drawing backlash",
           ("947910fc3df94a37", "a0810aa18a74df2c", "e9467d9825478e01"),
           ("Interconnects (Nathan Lambert)", "TechCrunch AI", "mr. TIM"),
           "https://www.interconnects.ai/p/anthropics-guardrails-against-open", imp=4, score=5.3, kind="rss"),
        st("The AI Prism argues benchmark wins increasingly fail to win customers",
           ("0b0abf232a6c66da", "486cb0f10004cd60", "92077ae8a8ad457f", "efbd2fa7b7445391"), ("The AI Prism",),
           PRISM + "3n526yaokhv2t", score=4.0),
        st("The AI Prism likens AI datacenter debt financing to Enron-era accounting",
           ("93bd6a55ad6b0a48", "7517d32a6b290c7b", "ca4ee547ece25f3d"), ("The AI Prism",),
           PRISM + "3n52y4wgcbq2n", score=4.0),
        st("The AI Prism says LLM calibration is critical but hard to hire for",
           ("b4df32bbce882b2a", "199fed2929afec16"), ("The AI Prism",), PRISM + "3n52a3zu66e2o", score=3.5),
        st("Gemini Robotics 2 achieves full-body humanoid control", ("6949b4d4f8373e4f",), ("The AI Prism",),
           PRISM + "3n536bmxb5z2o", score=3.5),
        st("Micron plans $100B megafab near Syracuse with 9,000 jobs", ("359464589a1ff218",), ("Techmeme",),
           "https://bsky.app/profile/techmeme.com/post/3n4zcsofsog2e", imp=2, score=2.0),
    ]


def prism(sel):
    return [s["headline"] for k in ("must", "worth", "money", "brief") for s in sel[k] if s["names"] == ["The AI Prism"]]


class _Log:
    def info(self, *a): pass
    def warning(self, *a): pass


class SourceCap1220(unittest.TestCase):
    def test_one_source_counts_names_not_posts(self):
        d = day()
        self.assertTrue(editorial.one_source(d[1]))          # four posts, one account
        self.assertTrue(editorial.one_source(d[4]))
        self.assertFalse(editorial.one_source(d[0]))         # three outlets
        self.assertIn("single-source", selection.flags_for(d[1], CFG))

    def test_mechanical_select_caps_the_account(self):
        sel = editorial.select(day(), CFG)
        self.assertEqual(len(prism(sel)), 3)
        self.assertNotIn("Gemini Robotics 2 achieves full-body humanoid control", prism(sel))
        self.assertGreaterEqual(sel["more"], 1)              # the surplus stays in the dashboard

    def test_claude_selection_caps_in_brief_too(self):
        d = day()
        picks = {"must": [{"n": 1, "why": "six sources"}], "worth": [], "money": [], "left_out": []}
        sel = selection.apply(picks, d, d, CFG, _Log())
        self.assertEqual([s["headline"] for s in sel["must"]], [d[0]["headline"]])
        self.assertEqual(len(prism(sel)), 3)
        self.assertEqual(sel["more"], 1)
        self.assertIn("Micron plans $100B megafab near Syracuse with 9,000 jobs",
                      [s["headline"] for s in sel["brief"] + sel["money"]])   # other sources still fill

    def test_model_picks_count_toward_the_cap(self):
        d = day()
        picks = {"must": [], "worth": [{"n": 2, "why": "x"}, {"n": 3, "why": "x"}, {"n": 4, "why": "x"}],
                 "money": [], "left_out": []}
        sel = selection.apply(picks, d, d, CFG, _Log())
        self.assertEqual(len([s for s in sel["worth"] if s["names"] == ["The AI Prism"]]), 2)   # per-source cap
        self.assertEqual(len(prism(sel)), 3)                                                  # per-edition cap


if __name__ == "__main__":
    unittest.main()
