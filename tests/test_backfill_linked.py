"""The attachments backfill also recovers linked newsletter images (Steven, 12-15: "agree on all"): a dry run counts
what would be fetched and fetches nothing; a real run fetches through the given client into the asset store."""
import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import linkedimages, mailassets, mailsource
from tests.test_mail_attachments import NL, NOW, FakeBox, make_png, message

HTML = ('<p>Example issue.</p><img src="https://cdn.example.com/images/example-chart.png" width="640" height="400" '
        'alt="Example chart of quarterly data"><img src="https://track.example.com/open/pixel.gif" width="1" height="1">')


class Resp:
    def __init__(self, data):
        self.status_code, self.headers, self.data = 200, {"content-type": "image/png"}, data

    def iter_bytes(self):
        yield self.data


class Client:
    def __init__(self, data):
        self.data, self.urls = data, []

    @contextlib.contextmanager
    def stream(self, method, url):
        self.urls.append(url)
        yield Resp(self.data)

    def close(self):
        pass


class BackfillLinked(unittest.TestCase):
    def test_dry_run_counts_and_real_run_fetches(self):
        raw = message(HTML)
        it = mailsource.parse_message(raw, NL, mailsource.mcfg({}), "r", NOW)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            (root / "data/index.jsonl").write_text(json.dumps({"id": it["id"]}) + "\n")
            cfg = {"paths": {"index": "data/index.jsonl"}}
            client = Client(make_png(640, 400, pad=6000))
            real = linkedimages.Fetcher.client
            with mock.patch.object(mailsource, "connect", side_effect=lambda *a, **k: FakeBox([raw])), \
                    mock.patch.object(mailsource, "load_newsletters", return_value=NL), \
                    mock.patch.object(linkedimages.Fetcher, "client", lambda self: client):
                dry = mailsource.backfill_attachments(root, cfg, days=7, dry_run=True, log=lambda *_: None)
                self.assertEqual(dry["linked_candidates"], 1)          # the chart, not the pixel
                self.assertEqual(client.urls, [])                      # a dry run fetches nothing
                res = mailsource.backfill_attachments(root, cfg, days=7, log=lambda *_: None)
            self.assertIsNotNone(real)
            self.assertEqual(client.urls, ["https://cdn.example.com/images/example-chart.png"])
            rows = mailassets.read_index(root)
            self.assertEqual([r.get("origin") for r in rows], ["linked"])
            self.assertEqual(res["linked_images"]["fetched"], 1)

    def test_no_linked_flag_skips_them(self):
        raw = message(HTML)
        it = mailsource.parse_message(raw, NL, mailsource.mcfg({}), "r", NOW)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            (root / "data/index.jsonl").write_text(json.dumps({"id": it["id"]}) + "\n")
            with mock.patch.object(mailsource, "connect", return_value=FakeBox([raw])), \
                    mock.patch.object(mailsource, "load_newsletters", return_value=NL):
                res = mailsource.backfill_attachments(root, {"paths": {"index": "data/index.jsonl"}}, days=7,
                                                      log=lambda *_: None, linked=False)
            self.assertNotIn("linked_images", res)
            self.assertFalse((root / mailassets.INDEX).exists())


if __name__ == "__main__":
    unittest.main()
