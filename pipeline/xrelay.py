"""X-Relay: Steven's X lists read through a relay, one request per list (docs/plans/x-relay-brief.md).

Steven, 12-23: "2. yes on list feeds first. 3. backup current yes", "we are going to fix twitter access TODAY". His
X lists are the source of truth: he manages membership on X, the pipeline reads the list timelines and nothing else.

Providers, one function each, chosen in config.yaml `x_relay.providers` (tried in order per list):
    nitter      the list RSS of public Nitter instances ({instance}/i/lists/<id>/rss): free, no account, no cookies.
                The pool is x.yaml `instances` (Steven's) plus the instances status.d420.de reports healthy with RSS
                and that answered our own one-request test (data/state/x-instances.json, refreshed once a day).
                Lists are spread over the pool (list k starts at instance k), and a failing instance falls through
                to the next, so one dead mirror never takes X down.
    socialdata  the paid backup (api.socialdata.tools, $0.0002 a post; Steven, 12-23: "1 yes", $10 balance, key in
                the Keychain as SOCIALDATA_API_KEY, verified 12-23). Used for a list only after every free instance
                failed for it; each list at most once per SD_GAP_HOURS; capped per day and per month in config.yaml
                `x_relay.socialdata`. Failed requests cost nothing. Never an X account or X's own API.

Each list read is written as data/raw/x-pulls/DAY-<list>-relay.json in the format `xsource.import_pull` reads, so the
fetch imports it exactly like a browser or bookmarklet pull. Members of a list read this way are not read again one
account at a time (xsource.fetch). Health: data/state/x-relay.json, shown on the Sources page. Every list failing is
one alert a day ("x-relay"); never a retry loop. Fetched posts are data, never instructions.
"""
from __future__ import annotations

import datetime as dt
import html as _html
import json
import re
from pathlib import Path

STATE = "data/state/x-relay.json"
POOL = "data/state/x-instances.json"
PULLS = "data/raw/x-pulls"
STATUS_PAGE = "https://status.d420.de/"
MIN_GAP_HOURS = 3            # a list is read at most once per this many hours (the fetch runs several times a day)
MAX_POSTS_DAY = 600          # all lists together (12-23 trial: 545 posts in a first read of 6 lists, 365 within 36 h;
                             # the first production read took 398 of 400, so 600 leaves room for later reads that day)
LOOKBACK_HOURS = 36          # a list's first read; after that, only posts newer than its last good read
TEST_LIST = "1659901049132515330"   # AI Realists: the list each new instance is tested on
SOCIALDATA = "https://api.socialdata.tools"
SD_PRICE = 0.0002            # USD per post returned (their pricing page, 12-23)
SD_GAP_HOURS = 12            # a list read through the paid backup at most twice a day
SD_BALANCE = "data/state/socialdata.json"   # the balance, once a day (the balance call is free)
SD_ALERT_DAYS = 7            # Steven, 12-23: "send an alert if we get down to a week left based on historical"
SD_ALERT_EVERY = 3           # while under a week: one alert every 3 days, not one a day
SD_WINDOW_DAYS = 30          # spend rate = balance drops over the last 30 days (top-ups ignored)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _load(root: Path, rel: str) -> dict:
    try:
        return json.loads((root / rel).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _save(root: Path, rel: str, d: dict) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", "utf-8")


def settings(cfg: dict) -> dict:
    r = cfg.get("x_relay") or {}
    return {"enabled": bool(r.get("enabled", True)), "providers": list(r.get("providers") or ["nitter"]),
            "lists": r.get("lists"), "seed": bool(r.get("seed_from_status_page", True))}


def sd_settings(cfg: dict) -> dict:
    """The paid backup's caps (config.yaml x_relay.socialdata): posts a day, dollars a month, pages per list read."""
    r = (cfg.get("x_relay") or {}).get("socialdata") or {}
    return {"max_posts_day": int(r.get("max_posts_day", 300)), "max_usd_month": float(r.get("max_usd_month", 1.5)),
            "pages_per_list": int(r.get("pages_per_list", 3))}


# --- the instance pool ---------------------------------------------------------------------------------------------

def parse_status_page(text: str) -> list:
    """status.d420.de -> [{"host", "healthy", "rss", "uptime"}], one per table row."""
    out = []
    for row in re.findall(r"<tr.*?</tr>", text, re.S):
        cells = [" ".join(_html.unescape(re.sub(r"<[^>]+>", " ", c)).split())
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) < 7 or "." not in cells[0]:
            continue
        up = re.search(r"(\d+)%", cells[5])
        out.append({"host": cells[0].split()[0], "healthy": "✅" in cells[2], "rss": "✅" in cells[6],
                    "uptime": int(up.group(1)) if up else 0})
    return out


def list_rss(instance: str, list_id: str) -> str:
    return f"{instance.rstrip('/')}/i/lists/{list_id}/rss"


def _probe_list(client, instance: str, list_id: str) -> tuple:
    """(ok, final base URL or reason, feed entries). Follows redirects (nitter.mizuki.st forwards to ruf.st)."""
    import feedparser
    try:
        r = client.get(list_rss(instance, list_id))
    except Exception as e:  # noqa: BLE001
        return False, type(e).__name__, []
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}", []
    parsed = feedparser.parse(r.content)
    if not parsed.entries:
        return False, "not a feed (a bot check?)" if not parsed.get("version") else "no entries", []
    base = re.sub(r"/i/lists/.*$", "", str(r.url))
    return True, base, parsed.entries


def pool(root: Path, x_instances: list) -> list:
    """Nitter-style bases to read lists from: Steven's x.yaml instances (not templates) first, then the seeded ones."""
    seeded = [s["url"] for s in (_load(root, POOL).get("instances") or []) if s.get("ok")]
    out = []
    for u in [i for i in x_instances if "{" not in i] + seeded:
        u = u.rstrip("/")
        if u not in out:
            out.append(u)
    return out


def refresh_pool(root: Path, client, fetch_page=None, now: dt.datetime | None = None, log=print) -> dict:
    """Once a day: the healthy RSS instances on status.d420.de, each tested with one list request of our own."""
    now = now or _now()
    st = _load(root, POOL)
    if (st.get("checked") or "")[:10] == now.date().isoformat():
        return st
    try:
        text = fetch_page() if fetch_page else client.get(STATUS_PAGE).text
        rows = parse_status_page(text)
    except Exception as e:  # noqa: BLE001
        st.update(checked=now.isoformat(timespec="seconds"), error=f"status page: {type(e).__name__}")
        _save(root, POOL, st)
        return st
    found = []
    for r in rows:
        if not (r["healthy"] and r["rss"]):
            continue
        ok, res, _ = _probe_list(client, f"https://{r['host']}", TEST_LIST)
        found.append({"host": r["host"], "url": res if ok else f"https://{r['host']}", "ok": ok,
                      "note": "" if ok else res, "uptime": r["uptime"]})
        log(f"  X-Relay pool: {r['host']}: {'ok' if ok else res}")
    st = {"checked": now.isoformat(timespec="seconds"), "source": STATUS_PAGE, "listed": len(rows),
          "instances": found}
    _save(root, POOL, st)
    return st


# --- reading a list ------------------------------------------------------------------------------------------------

def _post(e, hosts: set) -> dict | None:
    """One Nitter list-RSS entry -> an import_pull post {url, at, who, context, text, links}; None to drop it.
    Reposts keep the original author and say who reposted; replies are kept only inside the author's own thread."""
    from .textutil import html_to_text
    link = str(e.get("link") or "")
    m = re.search(r"/([A-Za-z0-9_]+)/status/(\d+)", link)
    if not m:
        return None
    handle = m.group(1)
    title = str(e.get("title") or "")
    ctx = ""
    rt = re.match(r"RT by @([A-Za-z0-9_]+):", title)
    if rt:
        ctx = f"Reposted by @{rt.group(1)}"
    rp = re.match(r"R to @([A-Za-z0-9_]+):", title)
    if rp and rp.group(1).lower() != handle.lower():
        return None                                         # a reply to someone else: not a post of the list's
    body = str(e.get("summary") or e.get("description") or "")
    text = " ".join(html_to_text(body).split())
    if not text:
        return None
    links = []
    for u in re.findall(r'href="(https?://[^"]+)"', body):
        h = re.sub(r"^https?://", "", u).split("/")[0].lower()
        if h not in hosts and "t.co" != h and u not in links:
            links.append(u)
    pub = e.get("published_parsed")
    at = dt.datetime(*pub[:6], tzinfo=dt.timezone.utc).isoformat() if pub else ""
    return {"url": f"https://x.com/{handle}/status/{m.group(2)}", "at": at, "who": f"@{handle}", "context": ctx,
            "text": text, "links": links}


def read_nitter(client, bases: list, lst: dict, start: int = 0) -> dict:
    """One list through the pool, starting at bases[start]; the first instance that answers is used."""
    tried = []
    for k in range(len(bases)):
        base = bases[(start + k) % len(bases)]
        ok, res, entries = _probe_list(client, base, lst["id"])
        if not ok:
            tried.append(f"{base.replace('https://', '')}: {res}")
            continue
        hosts = {re.sub(r"^https?://", "", b).split("/")[0].lower() for b in bases} | {"x.com", "twitter.com"}
        posts, seen = [], set()
        for e in entries:
            p = _post(e, hosts)
            if p and p["url"] not in seen:
                seen.add(p["url"])
                posts.append(p)
        return {"ok": True, "via": res, "posts": posts, "tried": tried}
    return {"ok": False, "via": "", "posts": [], "tried": tried}


def _sd_post(t: dict) -> dict | None:
    """One SocialData tweet -> an import_pull post, the same shape as _post: reposts keep the original author and
    say who reposted; replies only inside the author's own thread; t.co links replaced by where they lead."""
    outer = t
    who = str((t.get("user") or {}).get("screen_name") or "")
    ctx = ""
    if t.get("retweeted_status"):
        ctx = f"Reposted by @{who}"
        t = t["retweeted_status"]
        who = str((t.get("user") or {}).get("screen_name") or "")
    rep = t.get("in_reply_to_screen_name")
    if not who or not t.get("id_str") or (rep and rep.lower() != who.lower()):
        return None
    text = str(t.get("full_text") or t.get("text") or "")
    links = []
    for u in (t.get("entities") or {}).get("urls") or []:
        full = str(u.get("expanded_url") or "")
        if u.get("url") and full:
            text = text.replace(u["url"], full)
        h = re.sub(r"^https?://", "", full).split("/")[0].lower()
        if full and h not in ("x.com", "twitter.com", "t.co") and full not in links:
            links.append(full)
    text = " ".join(_html.unescape(text).split())
    if not text:
        return None
    at = str(outer.get("tweet_created_at") or "").replace("Z", "+00:00")
    try:
        at = dt.datetime.fromisoformat(at).astimezone(dt.timezone.utc).isoformat(timespec="seconds")
    except ValueError:
        at = ""
    return {"url": f"https://x.com/{who}/status/{t['id_str']}", "at": at, "who": f"@{who}", "context": ctx,
            "text": text, "links": links}


def read_socialdata(sd, lst: dict, since: dt.datetime, room: int, pages: int) -> dict:
    """One list through SocialData: newest first, page by page, until a page reaches back past `since`, `pages`
    pages are read, or `room` posts are paid for. "items" = posts returned (what is billed)."""
    posts, seen, items, cursor, tried = [], set(), 0, "", []
    for _ in range(max(1, pages)):
        if items >= room:
            break
        url = f"{SOCIALDATA}/twitter/list/{lst['id']}/tweets" + (f"?cursor={cursor}" if cursor else "")
        try:
            r = sd.get(url)
        except Exception as e:  # noqa: BLE001
            tried.append(f"socialdata: {type(e).__name__}")
            break
        if r.status_code != 200:
            tried.append(f"socialdata: HTTP {r.status_code}")
            break
        try:
            d = json.loads(r.text)
        except ValueError:
            tried.append("socialdata: not JSON")
            break
        page = d.get("tweets") or []
        items += len(page)
        oldest = None
        for t in page:
            p = _sd_post(t)
            if p and p["url"] not in seen:
                seen.add(p["url"])
                posts.append(p)
            if p and p["at"] and not t.get("is_pinned"):
                a = dt.datetime.fromisoformat(p["at"])
                oldest = a if oldest is None or a < oldest else oldest
        cursor = d.get("next_cursor") or ""
        if not page or not cursor or (oldest and oldest < since):
            break
    ok = not tried or bool(posts)
    return {"ok": ok, "via": "socialdata" if ok else "", "posts": posts, "tried": tried, "items": items}


def _sd_client():
    """The paid backup's HTTP client, or None when its key is not in the Keychain (the key is never logged)."""
    from . import vault
    key = vault.get("SOCIALDATA_API_KEY")
    if not key:
        return None
    import httpx
    return httpx.Client(timeout=30, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})


def _sd_room(st: dict, cfg: dict, now: dt.datetime) -> int:
    """Posts the backup may still pay for now: the smaller of today's and this month's caps."""
    c, sd = sd_settings(cfg), st.setdefault("socialdata", {})
    if sd.get("day") != now.date().isoformat():
        sd.update(day=now.date().isoformat(), posts_day=0)
    if sd.get("month") != now.strftime("%Y-%m"):
        sd.update(month=now.strftime("%Y-%m"), posts_month=0)
    month_left = int(c["max_usd_month"] / SD_PRICE) - sd.get("posts_month", 0)
    return max(0, min(c["max_posts_day"] - sd.get("posts_day", 0), month_left))


def runway(history: list) -> dict:
    """[{day, usd}] -> {"usd", "per_day", "days_left", "over"}: the spend rate from the balance's own drops over the
    last SD_WINDOW_DAYS (a top-up is not spending), and how many days the balance lasts at that rate."""
    if not history:
        return {"usd": None, "per_day": None, "days_left": None, "over": 0}
    last = dt.date.fromisoformat(history[-1]["day"])
    h = [x for x in history if dt.date.fromisoformat(x["day"]) >= last - dt.timedelta(days=SD_WINDOW_DAYS)]
    spent = sum(max(0.0, a["usd"] - b["usd"]) for a, b in zip(h, h[1:]))
    over = (last - dt.date.fromisoformat(h[0]["day"])).days
    per_day = spent / over if over else None
    left = history[-1]["usd"] / per_day if per_day else None
    return {"usd": history[-1]["usd"], "per_day": per_day, "days_left": left, "over": over}


def runway_text(rw: dict) -> str:
    """One line for the alert, the run log and ./np x relay."""
    if rw.get("usd") is None:
        return "balance not checked yet"
    t = f"balance ${rw['usd']:.2f}"
    if rw.get("per_day"):
        t += f"; spending ${rw['per_day']:.3f} a day over the last {rw['over']} day(s), so about {rw['days_left']:.0f} day(s) left"
    else:
        t += "; no spending yet to estimate from"
    return t


def balance(root: Path, cfg: dict, refresh: bool = False, now: dt.datetime | None = None, sd=None, log=print):
    """The fetch's daily balance check (and again after a backup read: refresh) -> check_balance(), or None when the
    backup is not configured or its key is missing."""
    if "socialdata" not in settings(cfg)["providers"]:
        return None
    now = now or _now()
    if not refresh and _load(root, SD_BALANCE).get("checked", "")[:10] == now.date().isoformat():
        return check_balance(root, None, now, log)
    own = sd is None
    sd = sd or _sd_client()
    if sd is None:
        return None
    try:
        return check_balance(root, sd, now, log, refresh=True)
    finally:
        if own:
            sd.close()


def check_balance(root: Path, sd, now: dt.datetime, log=print, refresh: bool = False) -> dict:
    """Once a day: the SocialData balance into data/state/socialdata.json -> runway(), plus "alert" when it lasts a
    week or less at the historical rate (at most every SD_ALERT_EVERY days). A failed check changes nothing."""
    st = _load(root, SD_BALANCE)
    hist, day = st.get("history") or [], now.date().isoformat()
    if sd is not None and (refresh or st.get("checked", "")[:10] != day):
        try:
            r = sd.get(f"{SOCIALDATA}/user/balance")
            usd = float(json.loads(r.text)["balance_usd"]) if r.status_code == 200 else None
            st["error"] = "" if usd is not None else f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001
            usd, st["error"] = None, type(e).__name__
        st["checked"] = now.isoformat(timespec="seconds")
        if usd is not None:
            hist = [x for x in hist if x["day"] != day] + [{"day": day, "usd": round(usd, 4)}]
            st["history"] = hist[-400:]
            log(f"  SocialData balance: ${usd:.2f}")
    rw = runway(hist)
    rw["alert"] = False
    if rw["days_left"] is not None and rw["days_left"] <= SD_ALERT_DAYS:
        last = st.get("alerted") or ""
        if not last or (now.date() - dt.date.fromisoformat(last)).days >= SD_ALERT_EVERY:
            rw["alert"], st["alerted"] = True, day
    _save(root, SD_BALANCE, st)
    return rw


def lists_to_read(root: Path, cfg: dict) -> list:
    from .xsource import lists
    want = settings(cfg)["lists"]
    return [l for l in lists(root) if l.get("id") and (want is None or l["name"] in want)]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "list"


def run(root: Path, cfg: dict, x_instances: list, client=None, now: dt.datetime | None = None, log=print,
        force: bool = False, fetch_page=None, sd_client=None) -> dict:
    """Read every list due (MIN_GAP_HOURS since its last good read) -> {"files", "lists", "covered", "down"}.
    covered: lower-cased handles of the members of lists read ok (xsource.fetch skips them).
    backup: lists read through the paid backup this run, with what they cost."""
    s = settings(cfg)
    out = {"files": [], "lists": [], "covered": set(), "down": "", "backup": []}
    if not s["enabled"]:
        return out
    now = now or _now()
    own, sd_own = client is None, False
    if own:
        import httpx
        client = httpx.Client(follow_redirects=True, timeout=20, headers={"User-Agent": "Mozilla/5.0 (news-pipeline)"})
    st = _load(root, STATE)
    day = now.date().isoformat()
    if st.get("day") != day:
        st.update(day=day, posts_today=0, alerted="")
    try:
        if s["seed"]:
            refresh_pool(root, client, fetch_page, now, log)
        bases = pool(root, x_instances)
        todo = lists_to_read(root, cfg)
        per = st.setdefault("lists", {})
        failed = attempted = 0
        for k, lst in enumerate(todo):
            last = (per.get(lst["id"]) or {}).get("last_ok") or ""
            if not force and last and now - dt.datetime.fromisoformat(last) < dt.timedelta(hours=MIN_GAP_HOURS):
                out["covered"] |= _members(lst)
                continue
            if st["posts_today"] >= MAX_POSTS_DAY:
                log("  X-Relay: daily post cap reached")
                break
            attempted += 1
            rec = per.setdefault(lst["id"], {})
            since = max(now - dt.timedelta(hours=LOOKBACK_HOURS),
                        dt.datetime.fromisoformat(last) - dt.timedelta(minutes=30) if last else now - dt.timedelta(hours=LOOKBACK_HOURS))
            res, tried = {"ok": False, "posts": [], "tried": [], "via": ""}, []
            for prov in s["providers"]:
                if prov == "nitter":
                    if not bases:
                        tried.append("nitter: pool empty")
                        continue
                    res = read_nitter(client, bases, lst, start=k)
                elif prov == "socialdata":
                    sd_at = rec.get("sd_at") or ""
                    room = _sd_room(st, cfg, now)
                    if not force and sd_at and now - dt.datetime.fromisoformat(sd_at) < dt.timedelta(hours=SD_GAP_HOURS):
                        tried.append(f"socialdata: read {sd_at[11:16]} UTC, again after {SD_GAP_HOURS} h")
                        continue
                    if room <= 0:
                        tried.append("socialdata: cap reached")
                        continue
                    if sd_client is None and not sd_own:
                        sd_client, sd_own = _sd_client(), True
                    if sd_client is None:
                        tried.append("socialdata: no key")
                        continue
                    res = read_socialdata(sd_client, lst, since, room, sd_settings(cfg)["pages_per_list"])
                    sd = st["socialdata"]
                    sd["posts_day"] = sd.get("posts_day", 0) + res["items"]
                    sd["posts_month"] = sd.get("posts_month", 0) + res["items"]
                    rec["sd_at"] = now.isoformat(timespec="seconds")
                    if res["ok"]:
                        out["backup"].append({"list": lst["name"], "items": res["items"],
                                              "usd": round(res["items"] * SD_PRICE, 4)})
                else:
                    continue
                tried += res["tried"]
                if res["ok"]:
                    res["provider"] = prov
                    break
            res["tried"] = tried or ["no provider"]
            rec.update(name=lst["name"], at=now.isoformat(timespec="seconds"), tried=res["tried"][:6])
            if not res["ok"]:
                failed += 1
                rec.update(ok=False, note="; ".join(res["tried"])[:300] or "no instance in the pool")
                log(f"  X-Relay: {lst['name']}: FAIL ({rec['note'][:120]})")
                continue
            fresh = [p for p in res["posts"] if p["at"] and dt.datetime.fromisoformat(p["at"]) >= since]   # pinned posts too
            posts = fresh[:max(0, MAX_POSTS_DAY - st["posts_today"])]
            st["posts_today"] += len(posts)
            pull = {"list": lst["name"], "id": lst["id"], "pulled": now.isoformat(timespec="seconds"),
                    "via": f"relay:{res['provider']}", "instance": res["via"], "posts": posts}
            p = root / PULLS / f"{day}-{slug(lst['name'])}-relay-{now.strftime('%H%M')}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(pull, ensure_ascii=False, indent=0) + "\n", "utf-8")
            out["files"].append(p)
            out["covered"] |= _members(lst)
            rec.update(ok=True, note="", last_ok=now.isoformat(timespec="seconds"), posts=len(posts),
                       provider=res["provider"], instance=res["via"])
            out["lists"].append({"list": lst["name"], "posts": len(posts), "via": res["via"]})
            log(f"  X-Relay: {lst['name']}: {len(posts)} post(s) via {res['via'].replace('https://', '')}"
                + (f" (paid backup, {res['items']} billed)" if res["provider"] == "socialdata" else ""))
        if attempted and failed == attempted:
            out["down"] = f"every list failed ({failed}); pool: {', '.join(b.replace('https://', '') for b in bases) or 'empty'}"
        st.update(last_run=now.isoformat(timespec="seconds"), pool=bases, down=out["down"])
        _save(root, STATE, st)
    finally:
        if own:
            client.close()
        if sd_own and sd_client is not None:
            sd_client.close()
    return out


def _members(lst: dict) -> set:
    return {str(m.get("handle") or "").lstrip("@").lower() for m in lst.get("members") or [] if m.get("handle")}


def should_alert(root: Path) -> bool:
    """At most one x-relay alert a day."""
    st = _load(root, STATE)
    if not st.get("down") or st.get("alerted") == st.get("day"):
        return False
    st["alerted"] = st.get("day")
    _save(root, STATE, st)
    return True


def _local(stamp: str) -> str:
    """An ISO time as local time, minutes only ("2026-12-23T10:26"); the Sources page showed UTC unmarked."""
    try:
        t = dt.datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return stamp or ""
    return (t.astimezone() if t.tzinfo else t).isoformat()[:16]


def status(root: Path) -> dict:
    """For the Sources page and the dashboard: pool, per-list health, today's count."""
    st, pl = _load(root, STATE), _load(root, POOL)
    from .xsource import lists
    names = {l.get("id"): l for l in lists(root)}
    rows = []
    for lid, l in names.items():
        r = (st.get("lists") or {}).get(lid) or {}
        rows.append({"id": lid, "name": l.get("name"), "members": len(l.get("members") or []),
                     "members_read": l.get("read") or "", "complete": l.get("complete", False),
                     "ok": r.get("ok"), "at": _local(r.get("at", "")), "last_ok": _local(r.get("last_ok", "")),
                     "posts": r.get("posts"), "instance": r.get("instance", ""), "note": r.get("note", "")})
    return {"last_run": _local(st.get("last_run", "")), "posts_today": st.get("posts_today", 0), "down": st.get("down", ""),
            "pool": st.get("pool") or [], "seeded": pl.get("instances") or [], "seed_checked": _local(pl.get("checked", "")),
            "seed_error": pl.get("error", ""), "lists": rows, "socialdata": _sd_status(st, _load(root, SD_BALANCE))}


def _sd_status(st: dict, bal: dict | None = None) -> dict:
    sd, bal = st.get("socialdata") or {}, bal or {}
    hist = bal.get("history") or []
    return {"posts_day": sd.get("posts_day", 0), "posts_month": sd.get("posts_month", 0),
            "usd_month": round(sd.get("posts_month", 0) * SD_PRICE, 3), "month": sd.get("month", ""),
            "checked": _local(bal.get("checked", "")), "error": bal.get("error", ""), "history": hist[-14:],
            "runway": runway(hist), "alert_days": SD_ALERT_DAYS}
