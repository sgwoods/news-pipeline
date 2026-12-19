import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = "https://script.google.com/macros/s/AKfycbExampleExampleExample/exec"
CFG = {"email": {"script_url": SCRIPT, "confirm_test_address": "tester@example.test"},
       "publish": {"site_url": "https://sgwoods.github.io/ai-briefing/"}}


def good(url):
    if url.endswith("confirm.html"):
        return 200, '<a id="go">x</a><script>window.npConfirmed=1</script>'
    if "cb=npConfirmed" in url:
        return 200, 'npConfirmed({"ok":false,"error":"not recognised"});'
    if "cb=" in url:
        return 200, '{"ok":false,"error":"bad callback"}'
    return 200, "<h1>Link not recognised</h1>"


class ConfirmCheck(unittest.TestCase):
    def go(self, http, cfg=CFG, **kw):
        from pipeline import confirmcheck
        root = Path(tempfile.mkdtemp())
        out = []
        rc = confirmcheck.run(root, cfg, http=http, log=out.append, **kw)
        return rc, out, root

    def test_all_pass_and_log_has_no_addresses(self):
        rc, out, root = self.go(good)
        self.assertEqual(rc, 0)
        self.assertTrue(all(x.startswith("PASS") for x in out))
        txt = (root / "data/state/email-confirm-check.jsonl").read_text()
        self.assertNotIn("@", txt)
        self.assertEqual(json.loads(txt)["failed"], [])

    def test_old_script_fails_jsonp(self):
        def old(url):
            return (200, "<h1>Link not recognised</h1>") if not url.endswith("confirm.html") else good(url)
        rc, out, _ = self.go(old)
        self.assertEqual(rc, 1)
        self.assertTrue(any(x.startswith("FAIL  script JSONP") for x in out))

    def test_unpublished_page_fails(self):
        rc, out, _ = self.go(lambda u: (404, "nope") if u.endswith("confirm.html") else good(u))
        self.assertEqual(rc, 1)

    def test_bad_callback_echoed_fails(self):
        rc, out, _ = self.go(lambda u: (200, "alert(1)//({})") if "alert" in u else good(u))
        self.assertEqual(rc, 1)

    def test_live_skips_without_test_address(self):
        cfg = {**CFG, "email": {"script_url": SCRIPT}}
        rc, out, _ = self.go(good, cfg=cfg, live=True)
        self.assertEqual(rc, 0)
        self.assertTrue(any(x.startswith("SKIP") for x in out))

    def test_live_adds_waits_removes(self):
        subs = iter([{"subscribers": [{"email": "tester@example.test", "status": "pending"}]},
                     {"subscribers": [{"email": "tester@example.test", "status": "active"}]}])
        with mock.patch("pipeline.mailer.add") as add, mock.patch("pipeline.mailer.remove") as rem, \
                mock.patch("pipeline.mailer.subscribers", lambda cfg: next(subs)):
            rc, out, _ = self.go(good, live=True, minutes=1, sleep=lambda s: None)
        self.assertEqual(rc, 0)
        add.assert_called_once()
        rem.assert_called_once()
        self.assertTrue(any("live end-to-end" in x and x.startswith("PASS") for x in out))
