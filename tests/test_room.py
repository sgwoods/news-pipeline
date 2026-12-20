"""The situation room (Steven, 12-20: "a dashboard ... like a 'situation room' ... top line all on one graphical
interface with the ability to dive deeper"; the daily launch is priority 1). Fixture rows mirror the 12-17 lost
deep dive ("Soft Nationalization: Who Could Still Work on Frontier AI?") and the 12-19/12-20 sends."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import room

TODAY = "2026-12-20"


def root_with_files() -> Path:
    r = Path(tempfile.mkdtemp())
    for d in ("data/quality", "data/audit", "data/critic", "data/state", "data/compute", "docs/public"):
        (r / d).mkdir(parents=True)
    (r / "data/email-log.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"day": "2026-12-17", "at": "2026-12-17T09:20:00", "ok": True, "sent": 11, "test": False},
        {"day": "2026-12-19", "at": "2026-12-19T06:37:35", "ok": True, "sent": 12, "test": False},
        {"day": "2026-12-20", "at": "2026-12-20T06:41:42", "ok": True, "sent": 13, "test": False}]) + "\n")
    (r / "data/deepdives.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"day": "2026-12-17", "status": "failed", "reason": "only 0 live source(s), 0 open",
         "pick": {"topic": "Soft Nationalization: Who Could Still Work on Frontier AI?", "kind": "controversy"}},
        {"day": "2026-12-20", "status": "written", "draft": True, "title": "Lean says it compiles. Is it the right theorem?",
         "pick": {"kind": "technical"}},
        {"day": "2026-12-20", "status": "published", "draft": True, "title": "Lean says it compiles. Is it the right theorem?",
         "pick": {"kind": "technical"}}]) + "\n")
    (r / "data/audit/2026-12-20-deepdive.json").write_text(json.dumps({"checked": 22, "supported": 8, "held": [{}] * 9}))
    (r / "data/quality/2026-12-20.json").write_text(json.dumps({"passed": 21, "total": 23, "checks": [
        {"label": "Episode length", "ok": False}, {"label": "Written words", "ok": True}]}))
    (r / "data/episodes.json").write_text(json.dumps({"versions": {"2026-12-19": {"published": 1}, "2026-12-20": {"published": 1}}}))
    (r / "data/critic/2026-12-19.json").write_text(json.dumps({"date": "2026-12-19", "shows": [{"overall": 59.5}, {"overall": 70.1}],
                                                             "ours": {"overall": 60.5, "written_overall": 59.5, "podcast_overall": 61.5,
                                                                      "scores": {"accuracy": 5.0}}}))
    (r / "data/compute/llm-calls.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"day": TODAY, "backend": "claude_code", "seconds": 60, "ok": True},
        {"day": TODAY, "backend": "local", "seconds": 30, "ok": False}]) + "\n")
    (r / "docs/public/quality-timeline.yaml").write_text(
        "goals:\n  - {metric: critic, target: 65, hold: 2, set: 2026-12-15, text: \"Weekly critic score 65+\"}\n"
        "  - {metric: launch, target: 7, of: 7, hold: 2, set: 2026-12-20, text: \"Out on time every day\"}\n"
        "roadmap:\n  - area: Accuracy\n    items:\n      - {text: \"A ledger\", status: planned, when: January}\n")
    (r / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n## v0.2.73-beta · 2026-12-20\n- **Three explainers always "
                                    "waiting in Up next** (Steven).\n\n## v0.2.72-beta · 2026-12-19\n- **A release window**\n")
    return r


class Product(unittest.TestCase):
    def test_launch_grid_marks_misses_and_late_sends(self):
        r = root_with_files()
        days = {d["day"]: d for d in room.launches(r, TODAY)["days"]}
        self.assertEqual(days["2026-12-20"]["send"]["state"], "ok")
        self.assertEqual(days["2026-12-17"]["send"]["state"], "warn")                 # 09:20: late
        self.assertEqual(days["2026-12-18"]["send"]["state"], "err")                  # not sent
        self.assertEqual(days["2026-12-17"]["dive"]["state"], "err")
        self.assertEqual(days["2026-12-20"]["dive"]["state"], "ok")                   # an advance draft, published
        self.assertEqual(days["2026-12-20"]["checks"]["failed"], ["Episode length"])
        self.assertTrue(any("deep dive" in m and "0 live source" in m for m in room.launches(r, TODAY)["misses"]))

    def test_dive_share_and_goals_launch_first(self):
        r = root_with_files()
        dv = room.dives(r, TODAY)
        self.assertEqual(dv["share"], 36)
        g = room.goals(r, room.critic(r), room.launches(r, TODAY), dv)
        self.assertEqual(g[0]["metric"], "launch")
        self.assertEqual([x["now"] for x in g], [1, 60.5])                  # 12-20: all three out

    def test_critic_compute_releases_roadmap(self):
        r = root_with_files()
        w = room.critic(r)["weeks"][-1]
        self.assertEqual((w["overall"], w["rank"], w["of"]), (60.5, 2, 3))
        c = room.compute(r, TODAY)["days"][-1]
        self.assertEqual((c["claude"], c["local"], c["failed"]), (1, 1, 1))
        self.assertEqual(room.releases(r)[0], {"version": "0.2.73-beta", "day": "2026-12-20",
                                               "what": ["Three explainers always waiting in Up next"]})
        self.assertEqual(room.roadmap(r)["planned"][0]["text"], "A ledger")


class Agents(unittest.TestCase):
    def test_start_stop_and_live(self):
        r = root_with_files()
        room.start(r, "docs thread", "Bring the docs up to date for v0.2.72-0.2.74", category="platform")
        self.assertEqual(room.load_agents(r)[0]["status"], "running")
        self.assertTrue(room.stop(r, "docs thread", "8 docs updated"))
        self.assertFalse(room.stop(r, "docs thread"))
        lv = room.live(r, {})
        self.assertEqual(lv["agents"][0]["result"], "8 docs updated")
        self.assertIn("processes", lv)

    def test_whole_page_data_never_fails(self):
        d = room.data(Path(tempfile.mkdtemp()), {}, TODAY)
        self.assertEqual(d["today"], TODAY)
        self.assertEqual(d["launch"]["days"][-1]["send"]["state"], "plan")


class Page(unittest.TestCase):
    @unittest.skipUnless((Path(__file__).resolve().parent.parent / "config.yaml").exists(),
                         "needs a checkout with config.yaml (the public export has none)")
    def test_routes(self):
        from dashboard.app import create_app
        c = create_app().test_client()
        self.assertEqual(c.get("/room").status_code, 200)
        self.assertIn("launch", c.get("/room/data.json").get_json())
        self.assertIn("agents", c.get("/room/live.json").get_json())


if __name__ == "__main__":
    unittest.main()
