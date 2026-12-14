"""The weekly numbers for the Saturday email (Steven, 12-14: "one weekly email saturday am including quality and
critic and metrics"): readers and usage, reader feedback, quality, sources, and links to the dashboard pages to
check. pipeline/critic.py puts them beside the critic's scores; in a week with no critic result the email goes
with these alone.

Everything is read from local files except two counts that need a call and never break the email when it fails:
active subscribers (the mail script's list, with its confirmed and updated dates) and reactions and replies on the bot's posts in the newsletter channel
(Slack conversations.history with the bot token). Site visits and plays come from GoatCounter (analytics.goatcounter in
config.yaml, read with GOATCOUNTER_TOKEN from the Keychain); without the token the email says so.
No addresses or names of readers are shown: feedback is counted, and summarised from its triage line.
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
import re
from pathlib import Path

DASHBOARD = "http://127.0.0.1:8775"
PAGES = [("/quality", "Quality", "scorecard, ratings, names the voice may garble"),
         ("/feedback", "Feedback", "reader replies and their triage"),
         ("/subscribers", "Subscribers", "who confirmed, who left"),
         ("/sources", "Sources", "failing feeds and suggestions"),
         ("/watchlist", "Watchlist", "mentions, and what you marked not relevant"),
         ("/deep-dives", "Deep dives", "the queue and your briefs")]
TAKE_RE = re.compile(r"^\s*[WDB]\s*:", re.I)


def window(end: str, days: int = 7) -> tuple:
    """The 7 days ending on END (inclusive) -> (first day, end), ISO dates."""
    e = dt.date.fromisoformat(end)
    return (e - dt.timedelta(days=days - 1)).isoformat(), e.isoformat()


def _jsonl(p: Path) -> list:
    try:
        return [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def _in(day: str, start: str, end: str) -> bool:
    return bool(day) and start <= day[:10] <= end


# ---------- readers and usage ----------

def email_stats(root: Path, start: str, end: str) -> dict:
    rows = [r for r in _jsonl(root / "data/email-log.jsonl") if not r.get("test") and _in(r.get("day", ""), start, end)]
    ok = [r for r in rows if r.get("ok")]
    return {"editions": len({r["day"] for r in ok}), "sent": sum(r.get("sent", 0) for r in ok),
            "failed": sum(r.get("failed", 0) for r in rows) + len([r for r in rows if not r.get("ok")]),
            "per_edition": max((r.get("sent", 0) for r in ok), default=0)}


def subscribers(root: Path, cfg: dict, start: str, end: str, lister=None) -> dict:
    """Active and pending subscribers now; confirmed and left this week (from the list's own dates)."""
    try:
        if lister is None:
            from .mailer import subscribers as lister
        subs = lister(cfg).get("subscribers") or []
    except Exception as e:  # noqa: BLE001 - a count, never a reason not to send
        return {"n": None, "error": str(e)[:120]}
    active = [s for s in subs if s.get("status") == "active"]
    return {"n": len(active), "pending": len([s for s in subs if s.get("status") == "pending"]),
            "joined": len([s for s in active if _in(str(s.get("confirmed") or ""), start, end)]),
            "left": len([s for s in subs if s.get("status") == "unsubscribed"
                         and _in(str(s.get("updated") or ""), start, end)])}


def reader_feedback(root: Path, start: str, end: str) -> dict:
    """Replies from readers this week, the editor's own takes left out, repeats of one message counted once."""
    try:
        items = json.loads((root / "data/feedback/feedback.json").read_text("utf-8")).get("items") or []
    except (OSError, ValueError):
        items = []
    seen, out = set(), []
    for it in items:
        if it.get("from_editor") or it.get("status") in ("duplicate", "take") or not _in(it.get("received", ""), start, end):
            continue
        key = (it.get("sender"), re.sub(r"\W+", " ", (it.get("text") or "").lower())[:300])
        if key in seen:
            continue
        seen.add(key)
        out.append({"day": it.get("day", ""), "summary": ((it.get("triage") or {}).get("summary") or "")[:200],
                    "severity": (it.get("triage") or {}).get("severity", ""), "status": it.get("status", "")})
    total = len({(i.get("sender"), re.sub(r"\W+", " ", (i.get("text") or "").lower())[:300])
                 for i in items if not i.get("from_editor")})
    return {"items": out, "total": total, "open": len([i for i in items if i.get("status") not in ("done", "closed")
                                                         and not i.get("from_editor")])}


def ratings(root: Path, start: str, end: str) -> dict:
    rows = [r for r in _jsonl(root / "data/ratings-stars.jsonl") if _in(r.get("at") or r.get("day", ""), start, end)]
    readers = [r for r in rows if r.get("who") != "steven"]
    alltime = [r for r in _jsonl(root / "data/ratings-stars.jsonl") if r.get("who") != "steven"]
    avg = (sum(r["score"] for r in readers) / len(readers)) if readers else None
    return {"n": len(readers), "avg": avg, "all_time": len(alltime)}


def slack(cfg: dict, start: str, client=None, call=None, end: str = "") -> dict:
    """The bot's posts in the newsletter channel from START (through END when given): posts, reactions, thread
    replies, members."""
    post = ((cfg.get("slack") or {}).get("post") or {})
    cid = post.get("channel_id")
    if not cid:
        return {"error": "no slack.post.channel_id"}
    try:
        from .slacksource import bot_call
        call = call or bot_call
        if client is None:
            import requests
            client = requests.Session()
        oldest = dt.datetime.fromisoformat(start).timestamp()
        span = {"oldest": str(oldest)}
        if end:
            span["latest"] = str((dt.datetime.fromisoformat(end) + dt.timedelta(days=1)).timestamp())
        msgs = call(client, "conversations.history", channel=cid, limit=200, **span).get("messages") or []
        info = call(client, "conversations.info", channel=cid, include_num_members="true").get("channel") or {}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:120]}
    bot = [m for m in msgs if m.get("bot_id") or m.get("subtype") == "bot_message"]
    return {"posts": len(bot), "reactions": sum(r.get("count", 0) for m in bot for r in m.get("reactions") or []),
            "replies": sum(m.get("reply_count", 0) for m in bot), "others": len(msgs) - len(bot),
            "members": info.get("num_members"), "channel": post.get("channel", "")}


def visits(cfg: dict, start: str = "", end: str = "", get=None, token=None) -> dict:
    """Page views and plays from GoatCounter's API (read-only token GOATCOUNTER_TOKEN). Never raises."""
    gc = ((cfg.get("analytics") or {}).get("goatcounter") or {})
    code = gc.get("code")
    if not code:
        return {"note": "not measured yet: no analytics.goatcounter.code in config.yaml"}
    try:
        if token is None:
            from .vault import get as vget
            token = vget("GOATCOUNTER_TOKEN")
    except Exception:  # noqa: BLE001
        token = ""
    if not token:
        return {"note": f"counting on {code}.goatcounter.com; the numbers need its API token "
                        "(./np secrets set GOATCOUNTER_TOKEN)"}
    try:
        if get is None:
            import requests

            def get(url, **kw):
                return requests.get(url, timeout=20, **kw)
        base, h = f"https://{code}.goatcounter.com/api/v0", {"Authorization": f"Bearer {token}"}
        q = {"start": start, "end": end}
        hits = (get(f"{base}/stats/hits", params={**q, "limit": 100}, headers=h).json() or {}).get("hits") or []
    except Exception as e:  # noqa: BLE001
        return {"note": f"GoatCounter not read ({str(e)[:80]})"}
    try:                                         # where visits came from: ?utm_source=email|slack|podcast (site.via)
        refs = (get(f"{base}/stats/toprefs", params=q, headers=h).json() or {}).get("stats") or []
        by = {str(r.get("name") or "direct").lower(): r.get("count", 0) for r in refs}
    except Exception:  # noqa: BLE001
        by = {}
    pages = [x for x in hits if not x.get("event")]
    plays = [x for x in hits if x.get("event") and str(x.get("path", "")).startswith("play/")]
    views, n_plays = sum(x.get("count", 0) for x in pages), sum(x.get("count", 0) for x in plays)
    top = sorted(pages, key=lambda x: -x.get("count", 0))[:3]
    src = " · from " + ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda kv: -kv[1])[:5]) if by else ""
    return {"views": views, "plays": n_plays, "top": [(x.get("path"), x.get("count", 0)) for x in top], "by": by,
            "note": f"{views} page views, {n_plays} plays on the site{src}"
                    + (" · most read: " + ", ".join(f"{p} ({c})" for p, c in [(x.get('path'), x.get('count', 0))
                                                                              for x in top]) if top else "")
                    + " (podcast app downloads are counted by OP3, not here)"}


# ---------- quality and sources ----------

def quality(root: Path, start: str, end: str) -> dict:
    days = []
    for p in sorted((root / "data/quality").glob("*.json")):
        if _in(p.stem, start, end):
            try:
                days.append(json.loads(p.read_text("utf-8")))
            except ValueError:
                pass
    misses: dict = {}
    for d in days:
        for c in d.get("checks") or []:
            if not c.get("ok"):
                misses.setdefault(c.get("label", c.get("key")), []).append(d["day"])
    privacy = [d["day"] for d in days if (d.get("values") or {}).get("privacy") not in (None, "pass")]
    return {"days": len(days), "all_pass": len([d for d in days if d.get("passed") == d.get("total")]),
            "checks": (days[-1].get("total") if days else 0),
            "avg_passed": (sum(d.get("passed", 0) for d in days) / len(days)) if days else None,
            "misses": sorted(misses.items(), key=lambda kv: -len(kv[1]))[:4], "privacy_fail": privacy}


def sources(root: Path, start: str, end: str) -> dict:
    """Sources that failed on every fetch this week (network-outage runs left out)."""
    from .netcheck import outage_run
    runs = [r for r in _jsonl(root / "data/runs.jsonl")
            if _in(r.get("started", ""), start, end) and ((r.get("stages") or {}).get("fetch") or {}).get("per_source")]
    good = [r for r in runs if not outage_run(r)]
    fails: dict = {}
    names = set()
    for r in good:
        for s in r["stages"]["fetch"]["per_source"]:
            names.add(s.get("person"))
            if s.get("status") != "ok":
                fails[s.get("person")] = fails.get(s.get("person"), 0) + 1
    dead = sorted(n for n, k in fails.items() if k == len(good) and len(good) >= 2)
    return {"runs": len(runs), "outage_runs": len(runs) - len(good), "sources": len(names), "dead": dead,
            "flaky": len([n for n, k in fails.items() if 0 < k < len(good)])}


# ---------- the section ----------

def collect(root: Path, cfg: dict, end: str, slack_call=None, lister=None, visits_fn=None) -> dict:
    """The 7 days ending on END. The three live counts can be injected (the dashboard caches them)."""
    start, end = window(end)
    return {"start": start, "end": end, "email": email_stats(root, start, end),
            "subscribers": (subscribers(root, cfg, start, end, lister) if lister or cfg.get("email")
                            else {"n": None, "error": "no email config"}), "feedback": reader_feedback(root, start, end),
            "ratings": ratings(root, start, end), "slack": slack(cfg, start, call=slack_call, end=end) if slack_call or
            cfg.get("slack") else {"error": "no slack config"}, "visits": (visits_fn or visits)(cfg, start, end),
            "quality": quality(root, start, end), "sources": sources(root, start, end)}


def previous(end: str) -> str:
    """The last day of the 7 days before the week ending on END."""
    return (dt.date.fromisoformat(end) - dt.timedelta(days=7)).isoformat()


def compare(m: dict, p: dict) -> list:
    """This week (M) beside the previous one (P), both from collect(): [{key, label, now, prev, delta, href}].
    A number that could not be read is None. Active subscribers last week are worked out from this week's list
    (active now, less those who joined, plus those who left); sign-ups not yet confirmed are only known now."""
    def num(d, k):
        v = d.get(k)
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    s, ps = m["subscribers"], p["subscribers"]
    n = num(s, "n")
    prev_n = n - s["joined"] + s["left"] if n is not None else None
    rows = [("sent", "Emails sent", m["email"]["sent"], p["email"]["sent"], "/subscribers"),
            ("editions", "Editions emailed", m["email"]["editions"], p["email"]["editions"], "/subscribers"),
            ("active", "Active subscribers", n, prev_n, "/subscribers"),
            ("joined", "Joined", num(s, "joined"), num(ps, "joined"), "/subscribers"),
            ("left", "Left", num(s, "left"), num(ps, "left"), "/subscribers"),
            ("pending", "Signed up, not confirmed (now)", num(s, "pending"), None, "/subscribers"),
            ("replies", "Reader replies", len(m["feedback"]["items"]), len(p["feedback"]["items"]), "/feedback"),
            ("ratings", "Star ratings", m["ratings"]["n"], p["ratings"]["n"], "/quality"),
            ("reactions", "Slack reactions", num(m["slack"], "reactions"), num(p["slack"], "reactions"), ""),
            ("threads", "Slack thread replies", num(m["slack"], "replies"), num(p["slack"], "replies"), ""),
            ("views", "Site page views", num(m["visits"], "views"), num(p["visits"], "views"), ""),
            ("plays", "Site plays", num(m["visits"], "plays"), num(p["visits"], "plays"), ""),
            ("all_pass", "Editions passing every check", m["quality"]["all_pass"] if m["quality"]["days"] else None,
             p["quality"]["all_pass"] if p["quality"]["days"] else None, "/quality")]
    out = []
    for key, label, now, prev, href in rows:
        delta = now - prev if now is not None and prev is not None else None
        out.append({"key": key, "label": label, "now": now, "prev": prev, "delta": delta, "href": href})
    return out


def headline(m: dict) -> str:
    e, s = m["email"], m["subscribers"]
    bits = [f"{s['n']} subscribers" if s.get("n") is not None else f"{e['per_edition']} recipients",
            f"{len(m['feedback']['items'])} reader repl{'y' if len(m['feedback']['items']) == 1 else 'ies'}"]
    q = m["quality"]
    if q["days"]:
        bits.append(f"{q['all_pass']}/{q['days']} editions passed every check")
    return " · ".join(bits)


def _e(s) -> str:
    return htmllib.escape(str(s if s is not None else ""))


def lines(m: dict) -> dict:
    """The section's rows as (label, value) pairs per block: shared by the HTML and the text version."""
    e, s, fb, r, sl, q, so = (m["email"], m["subscribers"], m["feedback"], m["ratings"], m["slack"], m["quality"],
                              m["sources"])
    if s.get("n") is None:
        subs = f"not counted ({s.get('error', 'no answer')})"
    else:
        subs = (f"{s['n']} · {s['joined']} joined, {s['left']} left this week"
                + (f" · {s['pending']} signed up, not yet confirmed" if s["pending"] else ""))
    readers = [("Editions emailed", f"{e['editions']} of 7 · {e['sent']} emails sent"
                + (f" · {e['failed']} failed" if e["failed"] else "")),
               ("Active subscribers", subs),
               ("Reader replies", f"{len(fb['items'])} this week · {fb['total']} since launch"),
               ("Star ratings", (f"{r['n']} this week, average {r['avg']:.1f}" if r["n"] else "none this week")
                + f" · {r['all_time']} since launch"),
               ("Slack", (f"#{sl['channel']}: {sl['posts']} posts, {sl['reactions']} reactions, {sl['replies']} thread "
                          f"replies, {sl['members']} members" if "error" not in sl else f"not read ({sl['error']})")),
               ("Site and podcast visits", m["visits"]["note"])]
    qual = []
    if q["days"]:
        qual.append(("Scorecard", f"{q['all_pass']} of {q['days']} editions passed all {q['checks']} checks · "
                                  f"average {q['avg_passed']:.1f}"))
        for label, days in q["misses"]:
            qual.append(("Missed most", f"{label}: {len(days)} of {q['days']} days"))
        qual.append(("Privacy gate", "passed every day" if not q["privacy_fail"] else
                     "failed on " + ", ".join(q["privacy_fail"])))
    else:
        qual.append(("Scorecard", "no scored editions this week"))
    src = [("Fetches", f"{so['runs']} runs over {so['sources']} sources"
            + (f" · {so['outage_runs']} hit a network outage (left out)" if so["outage_runs"] else "")),
           ("Failed all week", ", ".join(so["dead"]) if so["dead"] else "none"),
           ("Failed some fetches", str(so["flaky"]))]
    return {"readers": readers, "quality": qual, "sources": src}


def section(m: dict, C: dict) -> tuple:
    """-> (html blocks list, text lines) in critic.py's card style (C: its colours)."""
    cell = f'style="padding:20px 22px;background:{C["panel"]};border:1px solid {C["border"]};border-radius:14px"'
    H2 = f'style="margin:0 0 10px;font-size:17px;color:{C["text"]}"'
    sp = '<tr><td style="height:14px"></td></tr>'
    L = lines(m)

    def table(rows):
        return ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0">' + "".join(
            f'<tr><td style="padding:4px 10px 4px 0;font-size:13px;color:{C["muted"]};vertical-align:top;'
            f'white-space:nowrap">{_e(a)}</td><td style="padding:4px 0;font-size:13px;color:{C["text"]}">{_e(b)}</td></tr>'
            for a, b in rows) + "</table>")

    fb = m["feedback"]["items"]
    fb_html = ("" if not fb else '<ul style="margin:10px 0 0;padding-left:20px">' + "".join(
        f'<li style="font-size:13px;margin:0 0 4px">{_e(i["day"])}: {_e(i["summary"] or "(not triaged yet)")}</li>'
        for i in fb) + "</ul>")
    links = "".join(f'<li style="font-size:13px;margin:0 0 4px"><a href="{DASHBOARD}{p}" style="color:{C["us"]}">'
                    f'{_e(t)}</a>: {_e(why)}</li>' for p, t, why in PAGES)
    period = f'{m["start"]} to {m["end"]}'
    html = [sp + f'<tr><td {cell}><h2 {H2}>Readers and usage</h2>'
            f'<p style="margin:0 0 8px;font-size:12px;color:{C["muted"]}">{_e(period)}</p>{table(L["readers"])}{fb_html}</td></tr>',
            sp + f'<tr><td {cell}><h2 {H2}>Quality this week</h2>{table(L["quality"])}</td></tr>',
            sp + f'<tr><td {cell}><h2 {H2}>Sources</h2>{table(L["sources"])}</td></tr>',
            sp + f'<tr><td {cell}><h2 {H2}>Check the dashboard</h2><ul style="margin:0;padding-left:20px">{links}</ul>'
            f'<p style="margin:8px 0 0;font-size:12px;color:{C["muted"]}">The dashboard runs on the Mac: these links open '
            f'there.</p></td></tr>']
    T = ["", f"READERS AND USAGE ({period})"] + [f"  {a}: {b}" for a, b in L["readers"]]
    T += [f"    - {i['day']}: {i['summary'] or '(not triaged yet)'}" for i in fb]
    T += ["", "QUALITY THIS WEEK"] + [f"  {a}: {b}" for a, b in L["quality"]]
    T += ["", "SOURCES"] + [f"  {a}: {b}" for a, b in L["sources"]]
    T += ["", "CHECK THE DASHBOARD"] + [f"  {t}: {DASHBOARD}{p} ({why})" for p, t, why in PAGES]
    return html, T
