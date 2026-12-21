"""The morning X list read in the reading Chrome (Steven, 12-21: "shall we do B, and A plus C as you suggest"), its
guardrails (docs/research/x-reading-2026-12-21.md) and the import of its files. A fake browser stands in for
chrome-devtools-axi; list names and ids are Steven's lists (data/state/x-lists.json), posts are @simonw's URL shape."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import schedule, service, xbrowser

LISTS = {"lists": [{"name": "AI Realists", "id": "1659901049132515330", "url": "https://x.com/i/lists/1659901049132515330",
                    "members": [{"handle": "simonw", "name": "Simon Willison"}]},
                   {"name": "Venture", "id": "1857784044823388653", "url": "https://x.com/i/lists/1857784044823388653",
                    "members": []}]}
NOW = dt.datetime(2026, 12, 22, 4, 0)


def root() -> Path:
    r = Path(tempfile.mkdtemp())
    (r / "data/state").mkdir(parents=True)
    (r / "data/state/x-lists.json").write_text(json.dumps(LISTS))
    (r / "x.yaml").write_text("accounts: []\n")
    return r


def post(n, hours_ago=1):
    at = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"url": f"https://x.com/simonw/status/21330491264515{n:05d}", "at": at, "who": "Simon Willison @simonw",
            "context": "", "text": f"Post {n} about prompt injection", "links": [], "quote": ""}


class Browser:
    """chrome-devtools-axi stand-in: pages[list_url] -> list of screens (each an EXTRACT result)."""
    def __init__(self, pages):
        self.pages, self.cur, self.calls, self.k = pages, None, [], 0

    def __call__(self, *args, timeout=90):
        self.calls.append(args)
        if args[0] == "open":
            self.cur, self.k = args[1], 0
            return "page:\n"
        if args[0] == "scroll":
            self.k += 1
            return "page:\n"
        screens = self.pages[self.cur]
        return "result: " + json.dumps(json.dumps(screens[min(self.k, len(screens) - 1)]))


def screen(url, posts, trip="", href=None):
    return {"href": href or url, "title": "AI Realists / X", "trip": trip, "posts": posts}


A, V = LISTS["lists"][0]["url"], LISTS["lists"][1]["url"]


class Read(unittest.TestCase):
    def go(self, r, b):
        return xbrowser.run_today(r, now=NOW, sleep=lambda s: None, run=b, jitter=False, log=lambda *_: None,
                                  clock=lambda: NOW)

    def test_reads_each_list_into_a_pull_file(self):
        r = root()
        b = Browser({A: [screen(A, [post(1), post(2)]), screen(A, [post(2), post(3, hours_ago=40)])],
                     V: [screen(V, [post(9)])]})
        out = self.go(r, b)
        self.assertEqual(out["status"], "ok")
        self.assertEqual([x["posts"] for x in out["lists"]], [3, 1])
        self.assertEqual(out["loads"], 2)
        d = json.loads((r / xbrowser.PULLS / "2026-12-22-ai-realists.json").read_text())
        self.assertEqual(d["list"], "AI Realists")
        self.assertFalse([c for c in b.calls if c[0] not in ("open", "eval", "scroll")])   # nothing clicked or typed
        self.assertEqual(self.go(r, b)["status"], "off")                                   # once a day

    def test_a_warning_on_the_page_stops_and_two_stops_turn_it_off(self):
        r = root()
        b = Browser({A: [screen(A, [post(1)], trip="Something went wrong. Try reloading.")], V: [screen(V, [])]})
        out = self.go(r, b)
        self.assertEqual(out["status"], "stopped")
        self.assertIn("something went wrong", out["why"].lower())
        st = xbrowser.load_state(r)
        st["last_day"] = "2026-12-21"
        xbrowser.save_state(r, st)
        b2 = Browser({A: [screen(A, [], href="https://x.com/i/flow/login")], V: [screen(V, [])]})
        self.assertIn("left the list page", self.go(r, b2)["why"])
        self.assertEqual(xbrowser.load_state(r)["off_until"], "2026-12-29")

    def test_a_post_that_mentions_a_rate_limit_is_not_a_trip(self):
        p = post(1)
        p["text"] = "Anthropic raised the rate limit for Claude Code"
        xbrowser.check_page(screen(A, [p]), A)                            # trip text excludes the posts (EXTRACT)

    def test_two_empty_lists_stop(self):
        r = root()
        out = self.go(r, Browser({A: [screen(A, [])], V: [screen(V, [])]}))
        self.assertIn("two lists in a row", out["why"])

    def test_outside_the_window_nothing_runs(self):
        out = xbrowser.run_today(root(), now=dt.datetime(2026, 12, 22, 9, 0), run=None, jitter=False)
        self.assertEqual(out["status"], "outside window")


class Import(unittest.TestCase):
    def test_pending_pulls_and_downloads(self):
        r = root()
        dl = Path(tempfile.mkdtemp())
        (dl / "x-pull-2026-12-22-venture.json").write_text(json.dumps({"list": "Venture", "posts": [post(1)]}))
        (dl / "x-pull-bad.json").write_text("{")
        moved = xbrowser.collect_downloads(r, dl)
        self.assertEqual([p.name for p in moved], ["2026-12-22-venture.json"])
        with unittest.mock.patch.object(xbrowser, "DOWNLOADS", dl):
            p = xbrowser.pending_pulls(r, dt.date(2026, 12, 22))
            self.assertEqual([x.name for x in p], ["2026-12-22-venture.json"])
            xbrowser.mark_imported(r, [x.name for x in p])
            self.assertEqual(xbrowser.pending_pulls(r, dt.date(2026, 12, 22)), [])

    def test_eval_output_and_bookmarklet(self):
        self.assertEqual(xbrowser.eval_json('result: "\\"{\\\\\\"a\\\\\\":1}\\""'), {"a": 1})
        b = xbrowser.bookmarklet()
        self.assertTrue(b.startswith("javascript:(()=>{"))
        self.assertNotIn("//", b.replace("https?:\\/\\/", "").replace("://", ""))      # one line: no // comments


class Schedule(unittest.TestCase):
    def test_xread_only_when_enabled(self):
        self.assertEqual(schedule.times({}, "xread"), [])
        self.assertEqual(schedule.times({"x_browser": {"enabled": True}}, "xread"), ["04:00"])
        self.assertIn("xread", service.LABELS)
        self.assertEqual(service.build_plist("xread", Path("/r"), {})["ProgramArguments"][-1], "xread")


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
