"""The weekly people-sources sweep (Steven, 12-21: "be proactive weekly to try to see if we can find sources for these
people that we have on tracking but have not found - Substack, BlueSky, Twitter, Company materials"). Fixtures are
real: @jpineau1 (X 404 since 12-11), Bluesky's search answering "Joelle Pineau" with Joelle McTigue (a near match,
never a candidate), Gary Marcus's Substack "Marcus on AI" (garymarcus.substack.com)."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import peoplesources as ps

TODAY = dt.date(2026, 12, 21)
X = ("skip:\n  - {handle: jpineau1, note: \"X returns 404: account gone or renamed (12-11)\"}\n"
     "  - {handle: garymarcus, note: \"Gary Marcus: test entry\"}\n")
RSS = b"<?xml version='1.0'?><rss version='2.0'><channel><title>Marcus on AI</title><item><title>t</title></item></channel></rss>"


def root() -> Path:
    r = Path(tempfile.mkdtemp())
    (r / "x.yaml").write_text(X, "utf-8")
    (r / "data/state").mkdir(parents=True)
    (r / "data/state/x-lists.json").write_text(json.dumps({"lists": [{"name": "Great Canadian Tech", "members": [
        {"handle": "jpineau1", "name": "Joelle Pineau"}]}]}))
    return r


class R:
    def __init__(self, code=200, data=None, content=b""):
        self.status_code, self._d, self.content = code, data, content

    def json(self):
        if self._d is None:
            raise ValueError
        return self._d


class Client:
    def __init__(self):
        self.asked = []

    def get(self, url, params=None):
        self.asked.append((url, dict(params or {})))
        q = (params or {}).get("q") or (params or {}).get("query") or ""
        if url.endswith("searchActors"):
            if q == "Gary Marcus":
                return R(data={"actors": [{"handle": "garymarcus.bsky.social", "displayName": "Gary Marcus"}]})
            return R(data={"actors": [{"handle": "joellemctigue.bsky.social", "displayName": "Joelle McTigue 📷"}]})
        if url.endswith("getAuthorFeed"):
            return R(data={"feed": [{"post": {"indexedAt": "2026-12-20T15:00:00Z"}}]})
        if url == ps.SUBSTACK:
            if q == "Gary Marcus":
                return R(data={"results": [{"name": "Gary Marcus", "handle": "garymarcus", "bio": "Scientist, author",
                                            "primaryPublication": {"subdomain": "garymarcus", "name": "Marcus on AI"}}]})
            return R(data={"results": []})
        if url == "https://garymarcus.substack.com/feed":
            return R(content=RSS)
        return R(404)


class Sweep(unittest.TestCase):
    def test_skipped_people_are_searched_and_only_exact_names_kept(self):
        r = root()
        c = Client()
        rec = ps.sweep(r, client=c, today=TODAY, runs=[], log=lambda *_: None)
        by = {p["name"]: p for p in rec["people"]}
        self.assertEqual(by["Joelle Pineau"]["candidates"], [])                 # McTigue is not Pineau
        g = {x["channel"]: x for x in by["Gary Marcus"]["candidates"]}
        self.assertTrue(g["Bluesky"]["verified"])
        self.assertEqual((g["Substack"]["url"], g["Substack"]["verified"]), ("https://garymarcus.substack.com/feed", True))
        self.assertEqual(rec["found"], 1)
        self.assertEqual(json.loads((r / ps.OUT).read_text())["found"], 1)
        text = ps.render(rec)
        self.assertIn("no exact-name Bluesky or Substack account", text)
        self.assertIn("VERIFIED", text)

    def test_skip_name_comes_from_the_x_lists(self):
        s = ps.skipped(root())
        self.assertEqual([(p["name"], p["handle"]) for p in s], [("Joelle Pineau", "jpineau1"), ("Gary Marcus", "garymarcus")])

    def test_failing_on_every_channel_and_unread(self):
        runs = [{"run_id": "a", "stages": {"fetch": {"per_source": [
            {"person": "Joelle Pineau", "kind": "x", "url": "https://x.com/jpineau1", "status": "error", "error": "HTTP 404"},
            {"person": "Gary Marcus", "kind": "x", "url": "https://x.com/GaryMarcus", "status": "error", "error": "HTTP 502"},
            {"person": "Gary Marcus", "kind": "feed", "url": "https://garymarcus.substack.com/feed", "status": "ok"}]}}}]
        f = ps.failing(runs)
        self.assertEqual([(p["name"], p["handle"]) for p in f], [("Joelle Pineau", "jpineau1")])   # Marcus reads fine
        self.assertEqual([p["name"] for p in ps.unread(["Gary Marcus", "Ed Zitron"], runs)], ["Ed Zitron"])

    def test_a_failed_search_never_stops_the_sweep(self):
        class Down:
            def get(self, url, params=None):
                raise OSError("down")
        rec = ps.sweep(root(), client=Down(), today=TODAY, runs=[], log=lambda *_: None)
        self.assertEqual(rec["found"], 0)
        self.assertEqual(len(rec["people"]), 2)


if __name__ == "__main__":
    unittest.main()
