"""The watchlist gate tells the model what each company does, from the company's own site (12-15 trial: with only
"a startup in technology / AI" the local model kept a crypto token and a Zcash upgrade as company news)."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import watchgate

VESSEL = {"name": "Vessel", "site": "vessel.co", "qualifiers": ["Montreal"]}
PAGE = ('<html><head><title>Vessel</title>'
        '<meta name="description" content="AI-native fund administration for VC and PE funds"></head></html>')


class About(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_site_description_reaches_the_question(self):
        got = []

        def get(url):
            got.append(url)
            return mock.Mock(status_code=200, text=PAGE)
        what = watchgate.about(self.root, [VESSEL], get=get)
        self.assertEqual(what["Vessel"], "AI-native fund administration for VC and PE funds")
        self.assertEqual(got, ["https://vessel.co"])
        q = watchgate.prompt({**VESSEL, "about": what["Vessel"]}, {"title": "Vessel Launches AI-Native Fund "
                             "Administration for US and Canadian VC and PE Firms"}, [], [])
        self.assertIn('its site says: "AI-native fund administration for VC and PE funds"', q)

    def test_cached_for_a_month_and_a_failed_fetch_keeps_the_old_text(self):
        t0 = dt.datetime(2026, 12, 15, 9, 0)
        watchgate.about(self.root, [VESSEL], get=lambda u: mock.Mock(status_code=200, text=PAGE), now=t0)

        def boom(u):
            raise AssertionError("fetched again within the month")
        watchgate.about(self.root, [VESSEL], get=boom, now=t0 + dt.timedelta(days=10))
        down = watchgate.about(self.root, [VESSEL], get=lambda u: mock.Mock(status_code=403, text=""),
                               now=t0 + dt.timedelta(days=31))
        self.assertEqual(down["Vessel"], "AI-native fund administration for VC and PE funds")

    def test_title_fallback_and_a_bare_name_says_nothing(self):
        page = "<html><head><title>Vessel</title></head></html>"
        what = watchgate.about(self.root, [VESSEL], get=lambda u: mock.Mock(status_code=200, text=page))
        self.assertEqual(what["Vessel"], "")
        self.assertEqual(watchgate._site_text("<title>Motion | Creative reporting for paid social</title>"),
                         "Motion | Creative reporting for paid social")

    def test_ungated_companies_are_not_fetched(self):
        def boom(u):
            raise AssertionError("fetched an ungated company")
        self.assertEqual(watchgate.about(self.root, [{"name": "Novisto", "site": "novisto.com", "query": "Novisto"}],
                                         get=boom), {})

    def test_the_watchlist_line_wins_and_is_not_fetched(self):
        def boom(u):
            raise AssertionError("fetched although watchlist.yaml has an about line")
        line = "Montreal cybersecurity company whose platform monitors the clear and dark web for leaked credentials"
        self.assertEqual(watchgate.about(self.root, [{**VESSEL, "about": line}], get=boom), {})
        self.assertIn(line, watchgate.describe({**VESSEL, "about": line}))

    def test_never_fetches_in_tests_without_an_injected_get(self):
        self.assertEqual(watchgate.about(self.root, [VESSEL]), {})
        self.assertFalse((self.root / watchgate.ABOUT).exists())


if __name__ == "__main__":
    unittest.main()
