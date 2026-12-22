"""X's new page layout (seen 12-22 in the reading Chrome, after Steven logged in): plain <article> posts, no <time>,
the time only as "16h" on the post's /status/ link. The reader dates a post from its id (a snowflake id carries its
time) and asks chrome-devtools-axi for the full result (`--full`: it cuts long results otherwise, which broke the
JSON). Fixture: @Ldataengineer's post 2135113332705374325, shown as "16h" at 08:18 ET on 12-22 (20:41 UTC 12-21)."""
import datetime as dt
import json
import shutil
import subprocess
import unittest

from pipeline import xbrowser


def snowflake_time(i: int) -> dt.datetime:
    return dt.datetime.fromtimestamp(((i >> 22) + 1288834974657) / 1000, dt.timezone.utc)


class NewLayout(unittest.TestCase):
    def test_eval_asks_for_the_full_result(self):
        calls = []

        def run(*args, timeout=90):
            calls.append(args)
            if args[0] == "eval":
                return "result: " + json.dumps(json.dumps({"href": "https://x.com/i/lists/1", "title": "", "trip": "",
                                                           "posts": []}))
            return ""
        xbrowser.read_list({"name": "AI Realists", "url": "https://x.com/i/lists/1"},
                           dt.datetime.now(dt.timezone.utc), {"loads": 1, "posts": 10}, sleep=lambda s: None, run=run)
        evals = [c for c in calls if c[0] == "eval"]
        self.assertTrue(evals and all(c[1] == "--full" for c in evals))

    def test_extract_reads_both_layouts_and_dates_by_id(self):
        for s in ('[data-testid="tweet"]', 'a[id$="-time"]', '[id$="-author"]', '[id$="-text"]',
                  'embedded-tweet-frame', "1288834974657n"):
            self.assertIn(s, xbrowser.EXTRACT)
        self.assertEqual(snowflake_time(2135113332705374325).strftime("%Y-%m-%dT%H:%M"), "2026-12-21T20:41")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_extract_date_expression_runs(self):
        js = ("const when = (id) => new Date(Number((BigInt(id) >> 22n) + 1288834974657n)).toISOString();"
              "console.log(when('2135113332705374325'))")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30).stdout.strip()
        self.assertEqual(out, "2026-12-21T20:41:01.661Z")


if __name__ == "__main__":
    unittest.main()
