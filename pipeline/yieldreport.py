"""Source yield report (ingestion plan part 3, Steven 12-15): what each source gave the published editions over the last
DAYS days, and a proposed monitor tier for it (docs/plans/ingestion-part3-yield.md).

Per source (a person or outlet on one channel: web feed, web page, X, Bluesky, email, Slack):
    fetched      items archived from it in the window (data/summaries/<day>.jsonl, one row per new item)
    kept         of those, items the filter kept (`keep: true`)
    considered   items handed to the editor for a published edition (data/briefings.jsonl `considered_ids`)
    placed       stories it supplied in each section of the published edition (data/stories/<day>.jsonl: must,
                 worth, brief), counted once per story, plus `other`: items cited outside the stories (Money,
                 Recommended reading: `item_ids` that are in no story)
    leads        stories whose lead item is its item
    dives        deep dives that cite one of its item URLs (data/deepdives.jsonl `sources`)
    cited        placed (all sections) + other + dives
    used days    distinct days with any of the above; `last used` is the newest of them
    fetch        attempts and failures on runs that were not network outages (netcheck.outage_run), per URL
The published edition of a day is the last data/briefings.jsonl row for that day (rebriefs replace earlier ones),
and its stories are the data/stories row with the same run_id. Items are joined to editions by item id.

Tiers (proposals only; Steven decides; nothing here edits a source file):
    broken   every URL it is fetched from failed its last BROKEN_STREAK healthy attempts
    core     used on at least core_days(DAYS) days (about once a week)
    watch    used at least once
    quiet    fetched or configured but never used in the window (with why: nothing new, nothing kept, kept but
             never placed); a source first seen in the last NEW_DAYS days is marked too new to judge
A list or channel fetcher (a Bluesky list, a Slack channel) whose items are credited to their authors is shown apart,
with its members' totals; a fetcher missing from the last RETIRED_RUNS healthy runs is listed as no longer fetched.
Each row also shows its decision in source_decisions.yaml (pipeline/sourcedecisions.py: daily, weekly, monthly,
occasional, paused); with one, the proposal is "as decided" unless the data disagrees (a core source read less than
daily, a source read daily that the data would slow, a review date reached). A source read less than daily on purpose
is never "no longer fetched", and a paused one is listed even with nothing in the window.
Read-only: it reads the archive under ROOT and writes only where --md points (network names left out there).
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from urllib.parse import urlsplit

from . import sourcedecisions as sd
from .sourcedecisions import handle_of

DAYS = 30
NEW_DAYS = 14
BROKEN_STREAK = 3
RETIRED_RUNS = 4                       # a fetcher missing from the last 4 healthy runs was renamed or removed
SECTIONS = ("must", "worth", "brief", "other")
SECTION_LABEL = {"must": "Must read", "worth": "Worth knowing", "brief": "In brief", "other": "Money / reading"}
TIER_ORDER = {"broken": 0, "core": 1, "watch": 2, "quiet": 3}
CHANNEL = {"feed": "Web feed", "site": "Web feed", "rss": "Web feed", "atom": "Web feed", "pages": "Web page",
           "page": "Web page", "sitemap": "Web page", "x": "X", "bluesky": "Bluesky", "email": "Email",
           "shared": "Slack", "slack": "Slack"}


def channel(kind: str) -> str:
    k = (kind or "").lower()
    return CHANNEL.get(k, k.replace("_", " ").capitalize() or "Other")


def core_days(days: int) -> int:
    """Used on this many days in the window makes a source core: about once a week, never fewer than 2."""
    return max(2, math.ceil(days * 4 / 30))


def window(end: str, days: int) -> tuple:
    e = dt.date.fromisoformat(end)
    return (e - dt.timedelta(days=days - 1)).isoformat(), e.isoformat()


def _jsonl(p: Path) -> list:
    out = []
    try:
        lines = p.read_text("utf-8").splitlines()
    except OSError:
        return out
    for ln in lines:
        try:
            if ln.strip():
                out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def _yaml(p: Path):
    try:
        import yaml
        return yaml.safe_load(p.read_text("utf-8")) or {}
    except (OSError, ImportError, ValueError):
        return {}
    except Exception:                                  # yaml.YAMLError
        return {}


def norm_url(u: str) -> str:
    s = urlsplit(str(u or "").strip())
    return (s.netloc.lower().removeprefix("www.") + s.path.rstrip("/")).lower()


def editions(root: Path, start: str, end: str) -> list:
    """The published edition of each day in [start, end]: [{day, run_id, considered, item_ids, stories}]."""
    last = {}
    for b in _jsonl(root / "data/briefings.jsonl"):
        if start <= str(b.get("day", "")) <= end:
            last[b["day"]] = b
    out = []
    for day in sorted(last):
        b = last[day]
        rows = _jsonl(root / (b.get("stories_file") or f"data/stories/{day}.jsonl"))
        match = [r for r in rows if r.get("run_id") == b.get("run_id")]
        st = (match or rows or [{}])[-1]
        out.append({"day": day, "run_id": b.get("run_id", ""), "considered": list(b.get("considered_ids") or []),
                    "item_ids": list(b.get("item_ids") or []), "stories": list(st.get("stories") or [])})
    return out


def _origins(root: Path) -> dict:
    """Which file a source comes from, so the proposal names who decides it."""
    nl = _yaml(root / "newsletters.yaml")
    managed = (_yaml(root / "sources_managed.yaml") or {}).get("people") or {}
    xs = (_yaml(root / "x.yaml") or {}).get("accounts") or []
    wl = (_yaml(root / "watchlist.yaml") or {}).get("companies") or []
    wl = [c for c in wl if isinstance(c, dict)]
    return {"newsletters": {str(n.get("name")): n for n in (nl if isinstance(nl, list) else []) if isinstance(n, dict)},
            "managed": set(managed) if isinstance(managed, dict) else set(),
            "x": {str(a.get("name") or a.get("handle")) for a in xs if isinstance(a, dict)},
            "watch_hosts": {str(c["site"]).lower().removeprefix("www.") for c in wl if c.get("site")},
            "watch_x": {str(p["x"]).lower() for c in wl for p in c.get("people") or [] if isinstance(p, dict) and p.get("x")}}


def tracked(r: dict, og: dict) -> bool:
    """A source on a watchlist company's own site, or the X account of one of its people: judged by the watchlist."""
    for u in set(r["urls"]) | set(r.get("feeds") or ()):
        s = urlsplit(u)
        host = s.netloc.lower().removeprefix("www.")
        if host in ("x.com", "twitter.com") and s.path.strip("/").lower() in og.get("watch_x", ()):
            return True
        if host and any(host == h or host.endswith("." + h) for h in og.get("watch_hosts", ())):
            return True
    return False


def origin(name: str, chan: str, tiers: set, og: dict) -> str:
    if chan == "Email":
        return "newsletters.yaml" if name in og["newsletters"] else "newsletters (auto-added)"
    if chan == "X":
        return "x.yaml" if name in og["x"] else "X list"
    if chan == "Slack":
        return "Slack"
    if chan == "Bluesky" and tiers & {"list", "wire"} and not tiers - {"list", "wire"}:
        return "Bluesky list"
    if chan == "Bluesky" and "own" in tiers:
        return "own posts"
    return "sources_managed.yaml" if name in og["managed"] else "perspective.md"


def _blank(name: str, chan: str) -> dict:
    return {"name": name, "channel": chan, "origin": "", "fetched": 0, "kept": 0, "considered": 0,
            "placed": {s: 0 for s in SECTIONS}, "leads": 0, "dives": 0, "cited": 0, "used_days": set(),
            "last_used": "", "newest_item": "", "first_seen": "", "attempts": 0, "failures": 0, "urls": {},
            "tiers": set(), "feeds": set(), "backup": False, "handles": set()}


def collect(root: Path, days: int = DAYS, end: str | None = None) -> dict:
    """The yield table for the DAYS days ending on END (default today) from the archive under ROOT.
    -> {start, end, days, editions, dives, runs, outage_runs, core_days, rows, lists, retired}"""
    from .netcheck import outage_run
    root = Path(root)
    end = end or dt.date.today().isoformat()
    start, end = window(end, days)
    lookback = (dt.date.fromisoformat(start) - dt.timedelta(days=14)).isoformat()
    rows: dict = {}
    byurl: dict = {}                                    # the same counts per fetch URL (lists, Slack: the container)

    def row(name, chan):
        k = (name, chan)
        if k not in rows:
            rows[k] = _blank(name, chan)
        return rows[k]

    def urow(u):
        if u not in byurl:
            byurl[u] = _blank(u, "")
        return byurl[u]

    def seen(r, day):
        if day and (not r["first_seen"] or day < r["first_seen"]):
            r["first_seen"] = day

    # every item's source: the index (all time), the summaries for keep, tier and the URL it was fetched from
    src, surl, links = {}, {}, {}
    for r in _jsonl(root / "data/index.jsonl"):
        key = (r.get("person") or "", channel(r.get("source_kind", "")))
        src[r["id"]] = key
        links.setdefault(norm_url(r.get("url", "")), r["id"])
        seen(row(*key), str(r.get("first_seen", ""))[:10])
        if key[1] in ("X", "Bluesky") and handle_of(r.get("url", "")):
            row(*key)["handles"].add(handle_of(r.get("url", "")))
    sdir = root / "data/summaries"
    for p in sorted(sdir.glob("*.jsonl")) if sdir.exists() else []:
        day = p.stem
        if not (lookback <= day <= end):
            continue
        for it in _jsonl(p):
            key = (it.get("person") or "", channel(it.get("source_kind", "")))
            src[it["id"]] = key
            if it.get("source_url"):
                surl[it["id"]] = str(it["source_url"])
            links.setdefault(norm_url(it.get("url", "")), it["id"])
            if day < start:
                continue
            if key[1] in ("X", "Bluesky") and handle_of(it.get("url", "")):
                row(*key)["handles"].add(handle_of(it.get("url", "")))
            for r in [row(*key)] + ([urow(surl[it["id"]])] if it["id"] in surl else []):
                r["fetched"] += 1
                r["kept"] += it.get("keep") is True
                r["tiers"].add(str(it.get("tier") or ""))
                r["feeds"].add(str(it.get("source_url") or ""))
                r["newest_item"] = max(r["newest_item"], min(str(it.get("published") or day)[:10], end))
                seen(r, day)

    def targets(ids):
        return [row(*k) for k in {src[i] for i in ids if i in src}] + [urow(u) for u in {surl[i] for i in ids if i in surl}]

    def credit(ids, day, field, sec=""):
        for r in targets(ids):
            r["used_days"].add(day)
            r["last_used"] = max(r["last_used"], day)
            if field == "placed":
                r["placed"][sec] += 1
            else:
                r[field] += 1

    eds = editions(root, start, end)
    for e in eds:
        for i in set(e["considered"]):
            for r in targets([i]):
                r["considered"] += 1
        in_story = set()
        for s in e["stories"]:
            ids = list(s.get("ids") or [])
            in_story |= set(ids)
            credit(ids, e["day"], "placed", s.get("section") if s.get("section") in SECTIONS else "brief")
            if s.get("lead_id"):
                credit([s["lead_id"]], e["day"], "leads")
        for i in e["item_ids"]:
            if i not in in_story:
                credit([i], e["day"], "placed", "other")

    dives = list({(d.get("day"), d.get("title")): d for d in _jsonl(root / "data/deepdives.jsonl")   # a republish
                  if start <= str(d.get("day", "")) <= end and d.get("status", "published") == "published"}.values())
    for d in dives:
        cited = d.get("sources") or []
        cited = [cited] if isinstance(cited, str) else cited
        credit([links[n] for n in {norm_url(u) for u in cited} if n in links], str(d["day"]), "dives")

    # fetch health: per URL, runs that were not network outages
    runs = sorted((r for r in _jsonl(root / "data/runs.jsonl")
                   if ((r.get("stages") or {}).get("fetch") or {}).get("per_source")),
                  key=lambda r: str(r.get("started", "")))
    healthy = outage = 0
    for run in runs:
        when = str(run.get("started", ""))[:10]
        per = run["stages"]["fetch"]["per_source"]
        if when > end:
            continue
        if when < start:
            for s in per:                               # first seen, for "too new to judge"
                seen(row(s.get("person") or "", channel(s.get("kind", ""))), when)
            continue
        if outage_run(run):
            outage += 1
            continue
        healthy += 1
        for s in per:
            r = row(s.get("person") or "", channel(s.get("kind", "")))
            seen(r, when)
            r["last_run"] = healthy
            ok = s.get("status") == "ok"
            r["attempts"] += 1
            r["failures"] += not ok
            u = r["urls"].setdefault(s.get("url", ""), {"attempts": 0, "failures": 0, "streak": 0, "error": ""})
            u["attempts"] += 1
            u["failures"] += not ok
            u["streak"] = 0 if ok else u["streak"] + 1
            if not ok:
                u["error"] = str(s.get("error") or s.get("status") or "")[:120]

    og = _origins(root)
    decisions = sd.load(root)                           # source_decisions.yaml: how often each source is read

    def decision(r):
        return sd.find(decisions, r["name"], r["channel"], list(r["urls"]), list(r["handles"]))

    for name, nl in og["newsletters"].items():          # configured newsletters that sent nothing still show
        row(name, "Email")["backup"] = bool(nl.get("backup"))

    def stale(r):                                       # a fetcher renamed or removed during the window
        if (decision(r) or {}).get("cadence", "daily") != "daily":
            return False                                # not fetched every day on purpose (source_decisions.yaml)
        return r["attempts"] and not r["fetched"] and r.get("last_run", 0) <= healthy - RETIRED_RUNS

    fetchers: dict = {}                                 # fetch URL -> how many current sources are read from it
    for r in rows.values():
        for u in r["urls"] if not stale(r) else ():
            fetchers[u] = fetchers.get(u, 0) + 1
    out, lists, retired = [], [], []
    for r in rows.values():
        live = r["fetched"] or r["attempts"] or r["used_days"] or (r["channel"] == "Email" and r["name"] in og["newsletters"])
        live = live or (r["name"] and decision(r))
        if not live:
            continue                                    # archived once, long ago, not fetched in the window
        if stale(r):
            retired.append(r["name"])
            continue
        held = [byurl[u] for u in r["urls"] if u in byurl and byurl[u]["fetched"]
                and (fetchers.get(u, 0) == 1 or r["channel"] == "Slack")]   # not the shared Gmail label
        if not r["fetched"] and held:                   # a list or channel: its items are credited to their authors
            r["container"] = True
            for h in held:
                for f in ("fetched", "kept", "considered", "leads", "dives"):
                    r[f] += h[f]
                for sec in SECTIONS:
                    r["placed"][sec] += h["placed"][sec]
                r["used_days"] |= h["used_days"]
                r["last_used"] = max(r["last_used"], h["last_used"])
                r["tiers"] |= h["tiers"]
        r["cited"] = sum(r["placed"].values()) + r["dives"]
        r["origin"] = "list or channel" if r.get("container") else origin(r["name"], r["channel"], r["tiers"], og)
        r["tracked"] = tracked(r, og)
        r["tier"], r["why"], r["proposal"] = judge(r, days, end)
        e = None if r.get("container") else decision(r)
        r["decision"] = {k: e[k] for k in ("cadence", "why", "by", "decided", "review")} if e else None
        if e and e.get("importance") == "high":           # Steven's important sources: kept as decided, judged by hand
            r["proposal"] = f"as decided: {e['cadence']} (important: review on importance, ratings and accuracy)"
        elif e:                                           # propose a change only when the data disagrees with it
            change = sd.reconcile(r, e, end, sd.recommend(r)[0])
            r["proposal"] = change or f"as decided: {e['cadence']}"
        r["handles"] = sorted(r["handles"])
        r["used_days"] = len(r["used_days"])
        r["tiers"] = sorted(r["tiers"] - {""})
        r["feeds"] = sorted(r["feeds"] - {""})
        (lists if r.get("container") else out).append(r)
    order = lambda r: (TIER_ORDER[r["tier"]], -r["cited"], -r["kept"], -r["fetched"], r["name"].lower())  # noqa: E731
    out.sort(key=order)
    lists.sort(key=order)
    return {"start": start, "end": end, "days": days, "editions": len(eds), "dives": len(dives),
            "runs": healthy + outage, "outage_runs": outage, "core_days": core_days(days), "rows": out,
            "lists": lists, "retired": sorted(retired)}


def judge(r: dict, days: int, end: str) -> tuple:
    """-> (tier, why, proposal) for one source row (used_days still a set)."""
    used = len(r["used_days"])
    bad = [u for u, s in r["urls"].items() if s["streak"] >= min(BROKEN_STREAK, s["attempts"]) and s["attempts"] >= 2]
    if r["urls"] and len(bad) == len(r["urls"]):
        err = r["urls"][bad[0]]["error"]
        cited = sum(r["placed"].values()) + r["dives"]
        return "broken", f"failed its last {r['urls'][bad[0]]['streak']} fetches ({err})", (
            f"fix the fetch (cited {cited} time{'s' if cited != 1 else ''} before it broke)" if cited else "fix the fetch, or drop it")
    note = f"; {len(bad)} of {len(r['urls'])} URLs failing" if bad else ""
    if used >= core_days(days):
        return "core", f"used on {used} days{note}", "keep" + ("; fix the failing URL" if bad else "")
    if used:
        return "watch", f"used on {used} day{'s' if used > 1 else ''}{note}", "keep" + ("; fix the failing URL" if bad else "")
    if r["fetched"] == 0:
        why = "nothing new in the window"
    elif r["kept"] == 0:
        why = f"{r['fetched']} fetched, none kept by the filter"
    else:
        why = f"{r['kept']} kept by the filter, none placed"
    why += note
    if r.get("container"):
        return "quiet", why, "check the list or channel"
    if r.get("tracked"):
        return "quiet", why, "keep (a watchlist company's own channel: judged on the Watchlist page)"
    if r.get("origin") == "own posts":
        return "quiet", why, "keep (an interest signal, never a source)"
    fs = r.get("first_seen") or ""
    if fs and (dt.date.fromisoformat(end) - dt.date.fromisoformat(fs[:10])).days < NEW_DAYS:
        return "quiet", why + f"; new since {fs[:10]}", "too new to judge"
    if r.get("backup") and r["fetched"] == 0:
        return "quiet", why + "; backup email (the web feed is read)", "keep (backup)"
    if r["fetched"] == 0:
        return "quiet", why, "check it still publishes; or move to weekly"
    if r["kept"] == 0:
        return "quiet", why, "candidate to drop"
    return "quiet", why, "candidate to drop or move to weekly"


# ---------- output ----------

def counts(rep: dict) -> dict:
    c = {t: 0 for t in TIER_ORDER}
    for r in rep["rows"]:
        c[r["tier"]] += 1
    return c


def _redact(redact) -> dict:
    """Names to hide -> what to print instead (a set or list prints the generic label)."""
    return dict(redact) if isinstance(redact, dict) else {n: "(private-network source)" for n in redact or ()}


def _name(r: dict, redact: dict) -> str:
    return redact.get(r["name"], r["name"])


def _placed(r: dict) -> str:
    p = r["placed"]
    return " / ".join(str(p[s]) for s in SECTIONS)


def render_text(rep: dict, redact=()) -> str:
    redact = _redact(redact)
    c = counts(rep)
    L = [f"Source yield {rep['start']} to {rep['end']} ({rep['days']} days): {rep['editions']} editions, "
         f"{rep['dives']} deep dives, {rep['runs']} fetch runs ({rep['outage_runs']} outage runs left out)",
         "Tiers: " + ", ".join(f"{t} {n}" for t, n in c.items()) + f"  (core = used on {rep['core_days']}+ days)",
         "", f"{'tier':7} {'source':42} {'channel':9} {'fetch':>5} {'kept':>5} {'cons':>5} "
         f"{'must/worth/brief/other':>22} {'lead':>4} {'dive':>4} {'cited':>5} {'days':>4} {'last used':10} fails  "
         f"{'decided':10} proposal"]
    for r in rep["rows"] + [None] + rep["lists"]:
        if r is None:
            L += ["", "Lists and channels (their items are counted above under each author; Slack channels share one "
                  "count):"] if rep["lists"] else []
            continue
        fails = f"{r['failures']}/{r['attempts']}" if r["attempts"] else "-"
        L.append(f"{r['tier']:7} {_name(r, redact)[:42]:42} {r['channel']:9} {r['fetched']:5} {r['kept']:5} "
                 f"{r['considered']:5} {_placed(r):>22} {r['leads']:4} {r['dives']:4} {r['cited']:5} "
                 f"{r['used_days']:4} {r['last_used'] or '-':10} {fails:6} {_decided(r):10} {r['proposal']}")
    if rep["retired"]:
        L += ["", "No longer fetched (renamed or removed during the window): "
              + ", ".join(redact.get(n, n) for n in rep["retired"])]
    return "\n".join(L)


def _decided(r: dict, why: bool = False) -> str:
    """The source's current decision (source_decisions.yaml): its cadence, with the reason in Markdown."""
    d = r.get("decision")
    if not d:
        return "-"
    return f"{d['cadence']}: {d['why']}" if why and d.get("why") else d["cadence"]


def _md_table(rows: list, redact: set) -> list:
    L = ["| Source | Channel | From | Fetched | Kept | Considered | Must / Worth / Brief / Other | Leads | Dives | "
         "Cited | Days used | Last used | Fetch fails | Why | Decision | Proposal |",
         "|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---|---|---|---|---|"]
    for r in rows:
        fails = f"{r['failures']}/{r['attempts']}" if r["attempts"] else "-"
        L.append(f"| {_name(r, redact)} | {r['channel']} | {r['origin']} | {r['fetched']} | {r['kept']} | "
                 f"{r['considered']} | {_placed(r)} | {r['leads']} | {r['dives']} | {r['cited']} | {r['used_days']} | "
                 f"{r['last_used'] or '-'} | {fails} | {r['why']} | {_decided(r, True)} | {r['proposal']} |")
    return L


def render_md(rep: dict, redact=()) -> str:
    redact = _redact(redact)
    c = counts(rep)
    L = [f"# Source yield: {rep['start']} to {rep['end']}", "",
         f"*{rep['days']} days: {rep['editions']} published editions, {rep['dives']} deep dives, {rep['runs']} fetch runs "
         f"({rep['outage_runs']} network-outage runs left out of the fetch counts). Made by `pipeline/yieldreport.py`; "
         "the tiers are proposals, Steven decides any change to a source.*", "",
         "| Tier | Sources | Rule |", "|---|---:|---|",
         f"| core | {c['core']} | used on {rep['core_days']} or more days |",
         f"| watch | {c['watch']} | used on 1 to {rep['core_days'] - 1} days |",
         f"| quiet | {c['quiet']} | fetched or configured, never used |",
         f"| broken | {c['broken']} | every URL failed its last {BROKEN_STREAK} healthy fetches |", "",
         "Columns: *Fetched* new items archived; *Kept* by the filter; *Considered* by the editor for a published "
         "edition; *Must / Worth / Brief / Other* stories it supplied in each section (Other: Money and Recommended "
         "reading); *Leads* stories it led; *Dives* deep dives citing it; *Cited* all of those; *Fetch fails* "
         "failed / attempted fetches on healthy runs; *Decision* how often it is read (source_decisions.yaml; "
         "none: daily), and the proposal changes it only when the data disagrees.", ""]
    for t, title in (("broken", "Broken"), ("core", "Core"), ("watch", "Watch"), ("quiet", "Quiet")):
        rows = [r for r in rep["rows"] if r["tier"] == t]
        if not rows:
            continue
        L += [f"## {title} ({len(rows)})", ""] + _md_table(rows, redact) + [""]
    if rep["lists"]:
        L += ["## Lists and channels", "",
              "*The fetchers behind the rows above: each list's items are counted under their authors too, so these "
              "rows are not added to the totals. The Slack channels share one count.*", ""] + \
            _md_table(rep["lists"], redact) + [""]
    if rep["retired"]:
        L += ["## No longer fetched", "", "Fetched earlier in the window, missing from the last "
              f"{RETIRED_RUNS} healthy runs (renamed or removed): " + ", ".join(redact.get(n, n) for n in rep["retired"])
              + ".", ""]
    return "\n".join(L)


def main(argv: list, root: Path) -> int:
    """./np sources yield [DAYS] [--end YYYY-MM-DD] [--root PATH] [--md FILE]"""
    days, end, md = DAYS, None, None
    args = list(argv)
    while args:
        a = args.pop(0)
        if a == "--end" and args:
            end = args.pop(0)
        elif a == "--root" and args:
            root = Path(args.pop(0)).expanduser()
        elif a == "--md" and args:
            md = Path(args.pop(0)).expanduser()
        elif a.isdigit():
            days = int(a)
        else:
            print(main.__doc__)
            return 2
    rep = collect(root, days, end)
    print(render_text(rep))
    if md:
        try:                                            # a Markdown copy may travel: network names never go in it
            from .stages import private_names
            hide = private_names()
        except Exception:
            hide = []
        md.write_text(render_md(rep, hide) + "\n", "utf-8")
        print(f"\nwritten: {md}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:], Path(__file__).resolve().parent.parent))
