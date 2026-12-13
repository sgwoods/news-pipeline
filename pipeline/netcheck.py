"""Network outages (12-01 → 12-08: on five mornings the Mac had no DNS, 80+ sources failed at once, the run went ahead
with ~10 of them and source health then showed 80 sources as sick).

- `precheck` / `wait`: before the fetch, resolve a couple of known hosts (`network.check_hosts`). The 05:00 daily
  run waits for DNS (probing every `network.retry_every_minutes`) until `network.wait_until` (config timezone); past
  that it builds from what is already archived. Other runs check once and skip the fetch when DNS is down.
- `outage`: a fetch where more than `network.outage_share` of the web sources failed with a network error (DNS,
  connect, or the old BlockedURL misreading of a failed lookup) is an outage, not 80 broken sources. The run waits
  `network.outage_retry_minutes` and retries the failed sources once, and the run is flagged.
- `outage_run` / `healthy_runs`: runs flagged going forward, plus older runs found by the same test, are left out of
  source health (pipeline/sourcehealth.py, the dashboard's Sources page).

Everything here is process information for the owner (run record, log, Mac notification, action-needed email). None
of it goes into the edition, the email, the site or the podcast (Steven, 12-12).
"""
from __future__ import annotations

import datetime as dt
import socket
import time

DEFAULTS = {"check_hosts": ["techcrunch.com", "bsky.app"], "retry_every_minutes": 10, "wait_until": "07:30",
            "outage_share": 0.5, "outage_retry_minutes": 10}
# Error classes that mean "the network", not "this source": DNS, connection, and BlockedURL (before 0.2.64 a failed
# DNS lookup was reported as a blocked non-public URL).
NET_ERRORS = ("DNSError", "BlockedURL", "ConnectError", "ConnectTimeout", "gaierror", "NetworkDown")
# X accounts come from mirrors and cached state and report their own way; email and Slack are other protocols.
NOT_WEB = ("x", "email", "shared")


def ncfg(cfg: dict) -> dict:
    return {**DEFAULTS, **((cfg or {}).get("network") or {})}


def dns_ok(hosts, resolver=socket.getaddrinfo) -> bool:
    """True when any of the hosts resolves."""
    for h in hosts or []:
        try:
            if resolver(h, 443):
                return True
        except OSError:
            continue
    return False


def _deadline(cfg: dict, now: dt.datetime) -> dt.datetime:
    h, m = (int(x) for x in str(ncfg(cfg)["wait_until"]).split(":"))
    return now.replace(hour=h, minute=m, second=0, microsecond=0)


def wait(cfg: dict, until_deadline: bool, log=print, resolver=socket.getaddrinfo, sleep=time.sleep,
         now=None) -> dict:
    """Check DNS; when it fails and until_deadline, re-check every retry_every_minutes until network.wait_until
    (config timezone). -> {"ok": bool, "note": "down at HH:MM[; back at HH:MM]" or ""}."""
    from . import clock
    c = ncfg(cfg)
    now = now or (lambda: clock.now(cfg))
    hosts = c["check_hosts"]
    if dns_ok(hosts, resolver):
        return {"ok": True, "note": ""}
    down = now()
    note = f"down at {down:%H:%M}"
    log(f"network down: DNS does not resolve {', '.join(hosts)}")
    if until_deadline:
        end = _deadline(cfg, down)
        every = float(c["retry_every_minutes"]) * 60
        while now() < end:
            sleep(max(1.0, min(every, (end - now()).total_seconds())))
            if dns_ok(hosts, resolver):
                back = now()
                log(f"network back at {back:%H:%M}")
                return {"ok": True, "note": f"{note}; back at {back:%H:%M}"}
    return {"ok": False, "note": note}


def _err_class(err: str) -> str:
    return (err or "").split(":", 1)[0].strip()


def is_net_error(err: str) -> bool:
    e = err or ""
    return _err_class(e) in NET_ERRORS or "nodename nor servname" in e or "Name or service not known" in e


def outage(per_source: list, share: float = 0.5) -> str:
    """'' or a one-line description when more than `share` of the web sources failed with a network error."""
    web = [s for s in per_source or [] if (s.get("kind") or "") not in NOT_WEB]
    bad = [s for s in web if s.get("status") == "error" and is_net_error(s.get("error", ""))]
    if not web or len(bad) <= share * len(web):
        return ""
    by = {}
    for s in bad:
        k = _err_class(s.get("error", ""))
        by[k] = by.get(k, 0) + 1
    return f"{len(bad)} of {len(web)} web sources failed with network errors (" + \
        ", ".join(f"{k} {n}" for k, n in sorted(by.items(), key=lambda kv: -kv[1])) + ")"


def outage_run(run: dict, share: float = 0.5) -> bool:
    """A run whose fetch hit a network outage: flagged by the run (0.2.64 on) or found by the same test."""
    f = (run.get("stages") or {}).get("fetch") or {}
    if (f.get("outage") or {}).get("still_down"):
        return True
    return bool(outage(f.get("per_source") or [], share))


def healthy_runs(runs: list, share: float = 0.5) -> list:
    return [r for r in runs if not outage_run(r, share)]


def merge_retry(first: dict, second: dict) -> dict:
    """fetch.fetch_all results: the retry's per-source rows replace the first try's for the sources retried."""
    keys = {(s["person"], s["url"]) for s in second["sources"]}
    ids = {i["id"] for i in first["items"]}
    return {**first, "items": first["items"] + [i for i in second["items"] if i["id"] not in ids],
            "sources": [s for s in first["sources"] if (s["person"], s["url"]) not in keys] + second["sources"]}


def retry_on_outage(res: dict, rows: list, refetch, cfg: dict, log=print, sleep=time.sleep, now=None):
    """After fetch.fetch_all: on an outage, wait outage_retry_minutes and fetch the failed sources once more
    (refetch(rows) -> fetch_all result). -> (result, None) or (merged result, {at, detail, retried_at, still_down})."""
    from . import clock
    c = ncfg(cfg)
    now = now or (lambda: clock.now(cfg))
    why = outage(res.get("sources") or [], float(c["outage_share"]))
    if not why:
        return res, None
    at = now()
    mins = float(c["outage_retry_minutes"])
    log(f"network outage during fetch: {why}; waiting {mins:g} min, then retrying the failed sources once")
    sleep(mins * 60)
    failed = {(s["person"], s["url"]) for s in res["sources"] if s.get("status") == "error"}
    again = [r for r in rows if (r["person"], r["url"]) in failed]
    res = merge_retry(res, refetch(again)) if again else res
    still = outage(res["sources"], float(c["outage_share"]))
    log(f"fetch retry: {'still down: ' + still if still else 'the network is back'}")
    return res, {"at": f"{at:%H:%M}", "detail": why, "retried_at": f"{now():%H:%M}", "still_down": bool(still)}
