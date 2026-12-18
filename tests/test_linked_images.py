"""Linked newsletter images (pipeline/linkedimages.py) and article figures (pipeline/reader.figures).

Everything here is synthetic: example.com hosts, "Example chart" text and PNG bytes generated in the test. The
network is a fake client: nothing is fetched."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import linkedimages, mailassets, publish, reader
from pipeline.netguard import BlockedURL
from tests.test_mail_attachments import NL, NOW, make_png, message
from pipeline import mailsource

CFG = mailsource.mcfg({})


class FakeResp:
    def __init__(self, status=200, data=b"", ctype="image/png", length=True):
        self.status_code, self._data = status, data
        self.headers = {"content-type": ctype}
        if length:
            self.headers["content-length"] = str(len(data))

    def iter_bytes(self):
        for i in range(0, len(self._data), 4096):
            yield self._data[i:i + 4096]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeClient:
    """Answers by URL; records every URL asked for."""

    def __init__(self, routes):
        self.routes, self.asked = routes, []

    def stream(self, method, url):
        self.asked.append(url)
        r = self.routes.get(url)
        if isinstance(r, Exception):
            raise r
        return r or FakeResp(404)

    def close(self):
        pass


CHART = make_png(900, 500, pad=8000)
HTML = ('<h2>Example chart heading</h2>'
        '<figure><img src="https://cdn.example.com/images/example-chart.png?utm_source=newsletter" alt="Example chart of '
        'quarterly data" width="600" height="333"><figcaption>Example caption under the chart</figcaption></figure>'
        '<img src="https://cdn.example.com/open/abc123.gif" width="1" height="1" alt="">'
        '<img src="https://example.list-manage.com/track/open.php?u=1" alt="">'
        '<img src="https://cdn.example.com/brand/logo.png" alt="Example Newsletter" width="400" height="160">'
        '<img src="https://cdn.example.com/icons/twitter.png" alt="Twitter">'
        '<img src="https://cdn.example.com/img/a.png?email=reader%40example.org" alt="Example">'
        '<img src="cid:inline1" alt="An inline image">')


def item(**kw):
    return {"id": "exampleitem1", "title": "Example issue", "published": "2026-12-15T09:00:00+00:00",
            "person": "Example Newsletter", "tier": "follow closely", "flags": [], "unlisted": False,
            "forwarded": False, "text": "Example text.", "public_url": "https://example.com/p/example-issue", **kw}


class Collect(unittest.TestCase):
    def test_images_with_alt_size_and_caption(self):
        imgs = linkedimages.images(HTML)
        self.assertEqual(imgs[0]["src"], "https://cdn.example.com/images/example-chart.png?utm_source=newsletter")
        self.assertEqual((imgs[0]["width"], imgs[0]["height"]), (600, 333))
        self.assertEqual(imgs[0]["alt"], "Example chart of quarterly data")
        self.assertEqual(imgs[0]["context"], "Example caption under the chart")
        self.assertFalse(any(i["src"].startswith("cid:") for i in imgs))    # inline parts are mailassets' job

    def test_pixels_trackers_logos_and_icons_dropped(self):
        why = {i["src"]: linkedimages.skip_reason(i) for i in linkedimages.images(HTML)}
        self.assertEqual(why["https://cdn.example.com/images/example-chart.png?utm_source=newsletter"], "")
        self.assertEqual(why["https://cdn.example.com/open/abc123.gif"], "tracker")
        self.assertEqual(why["https://example.list-manage.com/track/open.php?u=1"], "tracker")
        self.assertEqual(why["https://cdn.example.com/brand/logo.png"], "logo or icon")
        self.assertEqual(why["https://cdn.example.com/icons/twitter.png"], "social icon")
        self.assertEqual(why["https://cdn.example.com/img/a.png?email=reader%40example.org"], "recipient id")
        self.assertEqual(linkedimages.skip_reason({"src": "https://cdn.example.com/x.png", "width": 1, "height": 1}),
                         "pixel or icon")                                   # 1x1 by its declared size: never fetched
        self.assertEqual(linkedimages.skip_reason({"src": "https://cdn.example.com/c.png", "width": 30}), "pixel or icon")
        self.assertEqual(linkedimages.skip_reason(
            {"src": "https://substackcdn.example.com/image/fetch/w_80,h_80,c_fill/avatar.png"}), "logo or icon")

    def test_chart_words_in_long_alt_are_not_a_logo(self):
        self.assertEqual(linkedimages.skip_reason({"src": "https://cdn.example.com/images/example-market-share.png",
                                                   "alt": "Example share of social media spend by quarter"}), "")
        self.assertEqual(linkedimages.skip_reason({"src": "https://cdn.example.com/images/a1.png", "alt": "Example logo"}),
                         "logo or icon")

    def test_recipient_ids_never_fetched(self):
        self.assertTrue(linkedimages.recipient_id("https://cdn.example.com/i.png?r=reader@example.org"))
        self.assertTrue(linkedimages.recipient_id("https://cdn.example.com/i.png?subscriber_id=42"))
        self.assertTrue(linkedimages.recipient_id("https://cdn.example.com/i.png?token=abc"))
        self.assertFalse(linkedimages.recipient_id("https://cdn.example.com/i.png?w=1200"))

    def test_tracking_params_stripped(self):
        self.assertEqual(linkedimages.clean("https://cdn.example.com/c.png?utm_source=n&utm_medium=email&w=1200"),
                         "https://cdn.example.com/c.png?w=1200")

    def test_sniff_only_raster(self):
        self.assertEqual(linkedimages.sniff(CHART), "image/png")
        self.assertEqual(linkedimages.sniff(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"), "")
        self.assertEqual(linkedimages.sniff(b"<html></html>"), "")


class Fetch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = mailassets.Store(self.root, CFG, "run1")

    def tearDown(self):
        self.tmp.cleanup()

    def fetcher(self, routes, cfg=None):
        self.client = FakeClient(routes)
        return linkedimages.Fetcher(self.store, cfg or CFG, client=self.client)

    def test_chart_fetched_and_stored_as_linked(self):
        clean = "https://cdn.example.com/images/example-chart.png"
        f = self.fetcher({clean: FakeResp(200, CHART)})
        f.add(item(), HTML)
        self.assertEqual(self.client.asked, [clean])                         # only the chart; params stripped
        rows = mailassets.read_index(self.root)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["origin"], r["src_url"], r["inline"], r["kind"]), ("linked", clean, False, "image"))
        self.assertEqual((r["width"], r["height"]), (900, 500))
        self.assertEqual(r["alt"], "Example chart of quarterly data")
        self.assertEqual(r["context"], "Example caption under the chart")
        self.assertTrue((self.root / r["path"]).is_file())
        self.assertIn(r["sha256"], mailassets.private_hashes(self.root))      # the site scan still refuses the file

    def test_known_url_and_same_bytes_not_stored_twice(self):
        clean = "https://cdn.example.com/images/example-chart.png"
        self.fetcher({clean: FakeResp(200, CHART)}).add(item(), HTML)
        store2 = mailassets.Store(self.root, CFG, "run2")
        c2 = FakeClient({clean: FakeResp(200, CHART)})
        linkedimages.Fetcher(store2, CFG, client=c2).add(item(id="exampleitem2"), HTML)
        self.assertEqual(c2.asked, [])                                        # known URL: not fetched again
        other = '<img src="https://cdn.example.com/images/copy.png" alt="Example chart copy" width="600" height="333">'
        c3 = FakeClient({"https://cdn.example.com/images/copy.png": FakeResp(200, CHART)})
        st3 = mailassets.Store(self.root, CFG, "run3")
        linkedimages.Fetcher(st3, CFG, client=c3).add(item(id="exampleitem3"), other)
        self.assertEqual(st3.stats["saved"], 0)                               # same sha256: one file
        self.assertEqual(st3.stats["linked"], 1)

    def test_forwards_shared_and_unlisted_never_fetched(self):
        for it in (item(forwarded=True, person="Forwarded by Steven", flags=["FORWARDED"]),
                   item(person="Example Org (forwarded)"), item(flags=["SHARED"], person="Shared by the editor"),
                   item(unlisted=True, person="Unlisted: example")):
            f = self.fetcher({})
            f.add(it, HTML)
            self.assertEqual(self.client.asked, [], it["person"])
        self.assertEqual(mailassets.read_index(self.root), [])

    def test_restricted_issue_not_fetched(self):
        f = self.fetcher({})
        f.add(item(text="Example text. Not for redistribution."), HTML)
        self.assertEqual(self.client.asked, [])

    def test_svg_html_oversize_tiny_and_blocked_rejected(self):
        page = "".join(f'<img src="https://cdn.example.com/c/{n}.png" alt="Example chart {n}" width="600" height="300">'
                       for n in range(5))
        routes = {"https://cdn.example.com/c/0.png": FakeResp(200, b"<svg></svg>" * 900, "image/svg+xml"),
                  "https://cdn.example.com/c/1.png": FakeResp(200, b"<html>" + b"x" * 9000, "image/png"),
                  "https://cdn.example.com/c/2.png": FakeResp(200, CHART + b"\0" * 2048, "image/png", length=False),
                  "https://cdn.example.com/c/3.png": FakeResp(200, make_png(60, 60, pad=8000)),
                  "https://cdn.example.com/c/4.png": BlockedURL("blocked non-public URL")}
        cfg = {**CFG, "linked_images": {"max_mb_per_image": 0.01}}            # ~10 KB cap: c/2 is over it
        f = self.fetcher(routes, cfg)
        f.add(item(), page)
        self.assertEqual(mailassets.read_index(self.root), [])
        sk = f.stats["skipped"]
        self.assertEqual(sk.get("not an image"), 1)                          # svg by its content-type
        self.assertEqual(sk.get("not a raster image"), 1)                    # html bytes behind an image type
        self.assertEqual(sk.get("over the byte cap"), 1)
        self.assertEqual(sk.get("tiny image"), 1)
        self.assertEqual(sk.get("blocked"), 1)

    def test_per_email_cap(self):
        page = "".join(f'<img src="https://cdn.example.com/c/{n}.png" alt="Example chart {n}" width="600" height="300">'
                       for n in range(4))
        cfg = {**CFG, "linked_images": {"max_per_email": 2}}
        f = self.fetcher({}, cfg)
        f.add(item(), page)
        self.assertEqual(len(self.client.asked), 2)
        self.assertEqual(f.stats["skipped"].get("email cap"), 2)

    def test_disabled(self):
        f = self.fetcher({}, {**CFG, "linked_images": {"enabled": False}})
        f.add(item(), HTML)
        self.assertEqual(self.client.asked, [])

    def test_from_raw_reads_the_issue_html(self):
        raw = message(HTML)
        it = mailsource.parse_message(raw, NL, CFG, "r", NOW)
        clean = "https://cdn.example.com/images/example-chart.png"
        f = self.fetcher({clean: FakeResp(200, CHART)})
        linkedimages.from_raw(f, it, raw)
        self.assertEqual(self.client.asked, [clean])
        self.assertEqual(mailassets.read_index(self.root)[0]["source"], "Example Newsletter")


class Figures(unittest.TestCase):
    PAGE = ('<html><head><meta property="og:image" content="https://example.com/media/example-hero.jpg">'
            '<meta property="og:image:alt" content="Example hero image"></head><body><article>'
            '<figure><img src="/media/example-chart.png" alt="Example chart of growth" width="800" height="450">'
            '<figcaption>Example figure caption</figcaption></figure>'
            '<figure><img src="https://example.com/media/logo.png" alt="Example logo"></figure>'
            '<figure><img src="data:image/gif;base64,R0lGOD" data-src="https://example.com/media/lazy-chart.png" '
            'alt="Example lazy chart"></figure>'
            '</article></body></html>')

    def test_figures_and_og_image(self):
        figs = reader.figures(self.PAGE, "https://example.com/news/example-story")
        srcs = [f["src"] for f in figs]
        self.assertEqual(srcs, ["https://example.com/media/example-chart.png", "https://example.com/media/lazy-chart.png",
                                "https://example.com/media/example-hero.jpg"])
        self.assertEqual(figs[0]["caption"], "Example figure caption")
        self.assertEqual(figs[0]["kind"], "figure")
        self.assertEqual(figs[-1]["kind"], "og")
        self.assertEqual(figs[-1]["alt"], "Example hero image")

    def test_record_figures_once(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            it = {"id": "exampleitem9", "person": "Example Outlet", "published": "2026-12-15T08:00:00+00:00"}
            self.assertEqual(reader.record_figures(root, it, "https://example.com/news/example-story", self.PAGE), 3)
            self.assertEqual(reader.record_figures(root, it, "https://example.com/news/example-story", self.PAGE), 0)
            rows = reader.load_figures(root)
            self.assertEqual({r["item_id"] for r in rows}, {"exampleitem9"})
            self.assertEqual(rows[0]["day"], "2026-12-15")


class SiteScan(unittest.TestCase):
    def test_hotlinked_public_image_passes_private_one_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root, site = Path(d), Path(d) / "site"
            (site / "2026-12-15").mkdir(parents=True)
            idx = root / mailassets.INDEX
            idx.parent.mkdir(parents=True)
            idx.write_text(json.dumps({"sha256": "0" * 64, "source": "Forwarded by Steven", "kind": "image",
                                       "src_url": "https://cdn.example.com/private-chart.png"}) + "\n", "utf-8")
            page = site / "2026-12-15" / "index.html"
            page.write_text('<p><img src="https://cdn.example.com/public-chart.png" alt="Example chart"></p>', "utf-8")
            self.assertEqual(publish.scan_site(root, site), [])
            page.write_text('<p><img src="https://cdn.example.com/private-chart.png" alt="Example chart"></p>', "utf-8")
            self.assertTrue(any("forwarded or shared" in p for p in publish.scan_site(root, site)))

    def test_stored_file_still_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root, site = Path(d), Path(d) / "site"
            site.mkdir()
            store = mailassets.Store(root, CFG, "r")
            f = linkedimages.Fetcher(store, CFG, client=FakeClient(
                {"https://cdn.example.com/images/example-chart.png": FakeResp(200, CHART)}))
            f.add(item(), HTML)
            (site / "copy.png").write_bytes(CHART)
            self.assertTrue(any("must never be published" in p for p in publish.scan_site(root, site)))


if __name__ == "__main__":
    unittest.main()
