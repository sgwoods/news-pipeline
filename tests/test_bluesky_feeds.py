"""Bluesky custom feeds as sources (Steven, 12-15: "AI/ML Feed: Blend", "Paper Skygest"): public feeds read from the
public API, a personalised feed read signed in as the owner with an app password (read-only), never logging it."""
import datetime as dt
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import bluesky

NOW = dt.datetime.now(dt.timezone.utc)


def post(handle, text, link=""):
    p = {"post": {"uri": f"at://did:plc:x/app.bsky.feed.post/{abs(hash(text)) % 10**8}",
                  "author": {"handle": handle, "displayName": handle},
                  "record": {"text": text, "createdAt": NOW.isoformat()}, "indexedAt": NOW.isoformat()}}
    if link:
        p["post"]["embed"] = {"external": {"uri": link, "title": "", "description": ""}}
    return p


class Client:
    def __init__(self, fail_login=False):
        self.calls, self.fail_login = [], fail_login

    def get(self, url, params=None, headers=None):
        self.calls.append(("GET", url, dict(headers or {})))
        feed = [post("timkellogg.me", "OpenAI released 4 more math papers", "https://arxiv.org/abs/2512.00001")]
        return mock.Mock(status_code=200, json=lambda: {"feed": feed}, raise_for_status=lambda: None)

    def post(self, url, json=None):
        self.calls.append(("POST", url, {}))
        if self.fail_login:
            def boom():
                raise RuntimeError("401 AuthenticationRequired")
            return mock.Mock(raise_for_status=boom)
        return mock.Mock(json=lambda: {"accessJwt": "tok-secret"}, raise_for_status=lambda: None)

    def close(self):
        pass


def cfg(login=False):
    return {"bluesky": {"own": "stevenwoods.com", "feeds": [
        {"uri": "at://did:plc:lrzkd5exmxqrblbruvjieofj/app.bsky.feed.generator/MLBlend", "name": "AI/ML Feed: Blend",
         "max": 40, "login": login}]}}


class Feeds(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.log = logging.getLogger("t")

    def test_public_feed(self):
        c = Client()
        r = bluesky.fetch(cfg(), "r1", self.log, root=self.root, client=c)
        feed = [s for s in r["sources"] if s["person"] == "Bluesky feed: AI/ML Feed: Blend"][0]
        self.assertEqual((feed["status"], feed["new"]), ("ok", 1))
        self.assertTrue(any("public.api.bsky.app" in u and "getFeed" in u for _, u, _ in c.calls))
        self.assertFalse(any(m == "POST" for m, _, _ in c.calls))

    def test_personal_feed_signs_in_and_reads_through_the_pds(self):
        c = Client()
        with mock.patch("pipeline.vault.get", return_value="app-pass"):
            r = bluesky.fetch(cfg(login=True), "r1", self.log, root=self.root, client=c)
        self.assertEqual(r["sources"][0]["status"], "ok")
        got = [(u, h) for m, u, h in c.calls if "getFeed" in u]
        self.assertTrue(got[0][0].startswith(bluesky.PDS))
        self.assertEqual(got[0][1]["Authorization"], "Bearer tok-secret")

    def test_no_password_is_a_failure_for_that_feed_only(self):
        with mock.patch("pipeline.vault.get", return_value=""):
            r = bluesky.fetch(cfg(login=True), "r1", self.log, root=self.root, client=Client())
        feed = r["sources"][0]
        self.assertEqual(feed["status"], "error")
        self.assertIn("BLUESKY_APP_PASSWORD", feed["error"])

    def test_vault_knows_the_name(self):
        from pipeline import vault
        self.assertIn("BLUESKY_APP_PASSWORD", vault.NAMES)


if __name__ == "__main__":
    unittest.main()
