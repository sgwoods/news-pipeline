"""Network outages (0.2.64): the DNS precheck and wait, the mid-fetch outage retry, netguard's DNS error, and source
health leaving outage runs out. No network: fake resolvers, clocks and fetchers."""
import datetime as dt
import socket
import unittest
from unittest import mock

from pipeline import alerts, netcheck, netguard, sourcehealth

CFG = {"network": {"check_hosts": ["techcrunch.com", "bsky.app"], "retry_every_minutes": 10, "wait_until": "07:30",
                   "outage_share": 0.5, "outage_retry_minutes": 10}}


def no_dns(host, *a, **k):
    raise socket.gaierror(8, "nodename nor servname provided, or not known")


def public_dns(host, *a, **k):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]


def private_dns(host, *a, **k):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.20", 0))]


class Clock:
    """A fake clock that sleep() moves forward."""
    def __init__(self, start):
        self.t = start
        self.slept = []

    def now(self):
        return self.t

    def sleep(self, secs):
        self.slept.append(secs)
        self.t += dt.timedelta(seconds=secs)


class Precheck(unittest.TestCase):
    def test_up_is_one_lookup_and_no_note(self):
        c = Clock(dt.datetime(2026, 12, 2, 5, 0))
        r = netcheck.wait(CFG, True, log=lambda *_: None, resolver=public_dns, sleep=c.sleep, now=c.now)
        self.assertEqual(r, {"ok": True, "note": ""})
        self.assertEqual(c.slept, [])

    def test_any_host_answering_is_up(self):
        res = lambda h, *a: public_dns(h) if h == "bsky.app" else no_dns(h)  # noqa: E731
        self.assertTrue(netcheck.dns_ok(["techcrunch.com", "bsky.app"], res))
        self.assertFalse(netcheck.dns_ok(["techcrunch.com", "bsky.app"], no_dns))

    def test_daily_waits_every_ten_minutes_and_records_when_it_came_back(self):
        c = Clock(dt.datetime(2026, 12, 2, 5, 0))
        calls = []

        def res(h, *a):
            calls.append(h)
            if c.now() >= dt.datetime(2026, 12, 2, 5, 40):
                return public_dns(h)
            return no_dns(h)
        logs = []
        r = netcheck.wait(CFG, True, log=logs.append, resolver=res, sleep=c.sleep, now=c.now)
        self.assertEqual(r, {"ok": True, "note": "down at 05:00; back at 05:40"})
        self.assertEqual(c.slept, [600.0] * 4)
        self.assertEqual(sum("network down" in l for l in logs), 1)          # logged once, not every probe

    def test_daily_gives_up_at_the_deadline(self):
        c = Clock(dt.datetime(2026, 12, 2, 5, 0))
        r = netcheck.wait(CFG, True, log=lambda *_: None, resolver=no_dns, sleep=c.sleep, now=c.now)
        self.assertEqual(r, {"ok": False, "note": "down at 05:00"})
        self.assertEqual(c.now(), dt.datetime(2026, 12, 2, 7, 30))
        self.assertEqual(len(c.slept), 15)

    def test_past_the_deadline_or_other_runs_do_not_wait(self):
        for start, until in ((dt.datetime(2026, 12, 2, 7, 45), True), (dt.datetime(2026, 12, 2, 23, 30), False),
                             (dt.datetime(2026, 12, 2, 3, 30), False)):
            c = Clock(start)
            r = netcheck.wait(CFG, until, log=lambda *_: None, resolver=no_dns, sleep=c.sleep, now=c.now)
            self.assertFalse(r["ok"])
            self.assertEqual(c.slept, [])

    def test_defaults_without_a_network_section(self):
        self.assertEqual(netcheck.ncfg({})["wait_until"], "07:30")
        self.assertEqual(netcheck.ncfg({})["check_hosts"], ["techcrunch.com", "bsky.app"])

    def test_owner_alert_kind_says_nothing_reaches_subscribers(self):
        msg = alerts.build("network", "2026-12-02", "Network down at 05:00; still down at 07:30.")
        self.assertIn("Action needed", msg["subject"])
        self.assertIn("built from the archive", msg["text"])


def src(kind, status="ok", err=""):
    n = src.n = getattr(src, "n", 0) + 1
    return {"person": f"p{n}", "kind": kind, "url": f"https://s{n}.example/feed", "status": status,
            **({"error": err} if err else {})}


def outage_sources():
    """The shape of 20261202T080000: every web source down, X 'ok' from its mirrors."""
    return ([src("feed", "error", "BlockedURL: blocked non-public URL: 'a.example'") for _ in range(36)]
            + [src("bluesky", "error", "ConnectError: [Errno 8] nodename nor servname provided") for _ in range(12)]
            + [src("x", "error", "HTTP 502") for _ in range(4)] + [src("x") for _ in range(96)])


class OutageTest(unittest.TestCase):
    def test_outage_detected_from_web_sources(self):
        why = netcheck.outage(outage_sources())
        self.assertIn("48 of 48 web sources", why)
        self.assertIn("BlockedURL 36", why)

    def test_normal_run_is_not_an_outage(self):
        rows = ([src("feed") for _ in range(40)] + [src("feed", "error", "HTTP 404") for _ in range(3)]
                + [src("pages", "error", "ConnectError: reset") for _ in range(2)] + [src("x", "error", "HTTP 502")])
        self.assertEqual(netcheck.outage(rows), "")

    def test_half_is_not_more_than_half(self):
        rows = [src("feed") for _ in range(5)] + [src("feed", "error", "DNSError: x") for _ in range(5)]
        self.assertEqual(netcheck.outage(rows), "")
        self.assertTrue(netcheck.outage(rows + [src("feed", "error", "ConnectTimeout: x")]))

    def test_many_http_errors_are_not_a_network_outage(self):
        rows = [src("feed", "error", "HTTP 503") for _ in range(10)] + [src("feed")]
        self.assertEqual(netcheck.outage(rows), "")

    def test_outage_retries_the_failed_sources_once_after_the_wait(self):
        rows = [{"person": f"p{i}", "url": f"https://s{i}.example/feed", "kind": "feed"} for i in range(10)]
        first = {"items": [{"id": "a"}], "sources": [{**r, "status": "ok"} for r in rows[:2]]
                 + [{**r, "status": "error", "error": "DNSError: down"} for r in rows[2:]]}
        asked = []

        def refetch(again):
            asked.append([r["person"] for r in again])
            return {"items": [{"id": "a"}, {"id": "b"}], "sources": [{**r, "status": "ok"} for r in again]}
        c = Clock(dt.datetime(2026, 12, 2, 5, 3))
        res, out = netcheck.retry_on_outage(first, rows, refetch, CFG, log=lambda *_: None, sleep=c.sleep, now=c.now)
        self.assertEqual(asked, [[f"p{i}" for i in range(2, 10)]])
        self.assertEqual(c.slept, [600.0])
        self.assertEqual(out["at"], "05:03")
        self.assertEqual(out["retried_at"], "05:13")
        self.assertFalse(out["still_down"])
        self.assertEqual([i["id"] for i in res["items"]], ["a", "b"])
        self.assertEqual(len(res["sources"]), 10)
        self.assertTrue(all(s["status"] == "ok" for s in res["sources"]))

    def test_still_down_after_the_retry(self):
        rows = [{"person": f"p{i}", "url": f"u{i}", "kind": "feed"} for i in range(4)]
        first = {"items": [], "sources": [{**r, "status": "error", "error": "DNSError: down"} for r in rows]}
        c = Clock(dt.datetime(2026, 12, 2, 5, 3))
        res, out = netcheck.retry_on_outage(first, rows, lambda again: first, CFG, log=lambda *_: None,
                                            sleep=c.sleep, now=c.now)
        self.assertTrue(out["still_down"])

    def test_no_outage_no_wait(self):
        first = {"items": [], "sources": [{"person": "p", "url": "u", "kind": "feed", "status": "ok"}]}
        c = Clock(dt.datetime(2026, 12, 2, 5, 3))
        res, out = netcheck.retry_on_outage(first, [], lambda again: self.fail("no retry"), CFG,
                                            sleep=c.sleep, now=c.now)
        self.assertIsNone(out)
        self.assertEqual(c.slept, [])


class NetGuardDNS(unittest.TestCase):
    def setUp(self):
        netguard._CACHE.clear()

    def tearDown(self):
        netguard._CACHE.clear()

    def test_failed_lookup_is_a_dns_error_not_blocked(self):
        with mock.patch("socket.getaddrinfo", no_dns):
            with self.assertRaises(netguard.DNSError) as e:
                netguard.check("https://techcrunch.com/feed/")
            self.assertNotIsInstance(e.exception, netguard.BlockedURL)
            self.assertIn("DNSError", f"{type(e.exception).__name__}: {e.exception}")
            self.assertTrue(netcheck.is_net_error(f"{type(e.exception).__name__}: {e.exception}"))
            self.assertFalse(netguard.is_public_url("https://techcrunch.com/feed/"))   # still refused

    def test_failed_lookup_is_not_cached(self):
        with mock.patch("socket.getaddrinfo", no_dns):
            self.assertFalse(netguard.is_public_url("https://techcrunch.com/"))
        with mock.patch("socket.getaddrinfo", public_dns):                        # the network is back
            self.assertTrue(netguard.is_public_url("https://techcrunch.com/"))
            netguard.check("https://techcrunch.com/")

    def test_name_resolving_to_a_private_address_is_still_blocked(self):
        with mock.patch("socket.getaddrinfo", private_dns):
            with self.assertRaises(netguard.BlockedURL):
                netguard.check("https://rebind.example.com/")

    def test_private_and_loopback_literals_still_blocked_while_dns_is_down(self):
        with mock.patch("socket.getaddrinfo", no_dns):
            for u in ("http://127.0.0.1:8775/api/x", "http://localhost/", "http://192.168.1.1/admin",
                      "http://10.0.0.5", "http://169.254.169.254/latest/meta-data", "http://[::1]/",
                      "http://printer.local/", "http://0.0.0.0/", "http://router.lan/"):
                with self.assertRaises(netguard.BlockedURL, msg=u):
                    netguard.check(u)
            with self.assertRaises(netguard.BlockedURL):
                netguard.check("file:///etc/passwd")

    def test_hook_raises_dns_error_through_httpx(self):
        import httpx
        with mock.patch("socket.getaddrinfo", no_dns):
            with netguard.client(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as c:
                with self.assertRaises(netguard.DNSError):
                    c.get("https://techcrunch.com/feed/")
        with mock.patch("socket.getaddrinfo", private_dns):
            with netguard.client(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as c:
                with self.assertRaises(netguard.BlockedURL):
                    c.get("https://intranet.example.com/")


def run(run_id, per, **kw):
    return {"run_id": run_id, "stages": {"fetch": {"per_source": per, **kw}}}


class HealthSkipsOutages(unittest.TestCase):
    def test_outage_run_left_out_of_last_status(self):
        good = [{"person": f"p{i}", "kind": "feed", "url": f"u{i}", "status": "ok"} for i in range(10)]
        bad = [{**s, "status": "error", "error": "BlockedURL: blocked non-public URL: 'x'"} for s in good]
        last = sourcehealth.last_status([run("r1", good), run("r2", bad)])
        self.assertTrue(all(v["status"] == "ok" and v["run_id"] == "r1" for v in last.values()))
        one_broken = [dict(s) for s in good]
        one_broken[3] = {**one_broken[3], "status": "error", "error": "HTTP 404"}
        last = sourcehealth.last_status([run("r1", good), run("r2", bad), run("r3", one_broken)])
        self.assertEqual([k for k, v in last.items() if v["status"] == "error"], [("p3", "u3")])

    def test_flagged_run_left_out_even_below_the_threshold(self):
        per = [{"person": "p", "kind": "feed", "url": "u", "status": "error", "error": "HTTP 500"}]
        self.assertTrue(netcheck.outage_run(run("r", per, outage={"still_down": True})))
        self.assertFalse(netcheck.outage_run(run("r", per, outage={"still_down": False})))
        self.assertFalse(netcheck.outage_run(run("r", per)))

    def test_table_no_longer_failing(self):
        good = [{"person": f"p{i}", "kind": "feed", "url": f"u{i}", "status": "ok"} for i in range(4)]
        bad = [{**s, "status": "error", "error": "ConnectError: [Errno 8] nodename nor servname"} for s in good]
        last = sourcehealth.last_status([run("r1", good), run("r2", bad)])
        rows = [{**s, "tier": "", "last": last[(s["person"], s["url"])], "archived": 3,
                 "newest": dt.date.today().isoformat()} for s in good]
        t = sourcehealth.table(rows, last, [], {}, {}, [])
        self.assertEqual({r["status"] for r in t}, {"ingesting"})

    def test_dns_error_reason(self):
        self.assertEqual(sourcehealth.reason("DNSError: DNS lookup failed for 'a.com' (network down?)"), "offline / DNS")


if __name__ == "__main__":
    unittest.main()
