"""<site>/status/: a public, read-only status page (Steven, 12-22: "1 yes 2 yes 3 yes": all five sections, on time =
by 07:00 ET, misses and late days shown openly). Built at every publish from records the pipeline already keeps:

    today        the latest edition, its podcast episode and deep dive (site build: data/state/shipped.json, audio)
    reliability  last 30 days: editions delivered, on-time rate, deep dives, a strip of the days
    accuracy     the pre-send fact check (data/audit/<day>-presend.json), the post-send spot check (data/audit/<day>.json)
                 and corrections after publishing (pipeline/shipped.py)
    software     the running release and releases in the last 30 days (CHANGELOG.md)

"Delivered" is when the day's email went out (shipped.json "at", written by the mailer); the edition being published
by this build counts at the build time until its email is recorded. The 07:00 target applies from ON_TIME_SINCE, when
the 06:30 send began (12-18); before that the send was mid-morning by design, and those days show their time without a
verdict. Never on this page: subscriber, open or listener counts, source lists, the queue, alerts, settings, takes,
names, Slack. Public output rules apply (CLAUDE.md).
"""
from __future__ import annotations

import datetime as dt
import html
import re
from pathlib import Path

ON_TIME = dt.time(7, 0)
ON_TIME_SINCE = "2026-12-18"
DAYS = 30


def _hm(at: str) -> str:
    try:
        return dt.datetime.fromisoformat(at).strftime("%H:%M")
    except (TypeError, ValueError):
        return ""


def day_state(day: str, rec: dict | None, on_site: bool = False) -> tuple:
    """(state, label) for one day: ontime | late | web (on the site, no email recorded) | missed | earlier (before
    the 07:00 target existed)."""
    if not rec or not rec.get("at"):
        return ("web", "on the site; no email recorded that day") if on_site else ("missed", "no edition")
    at = dt.datetime.fromisoformat(rec["at"])
    when = at.strftime("%H:%M") if at.date().isoformat() == day else at.strftime("%b %-d %H:%M")
    if day < ON_TIME_SINCE:
        return "earlier", f"delivered {when} (earlier schedule)"
    if at.date().isoformat() == day and at.time() <= ON_TIME:
        return "ontime", f"delivered {when}"
    return "late", f"delivered {when}"


def reliability(shipped: dict, today: dt.date, live_day: str = "", live_at: str = "", on_site=frozenset(),
                dd_days=frozenset()) -> dict:
    """The last DAYS days (oldest first) with their states, and the counts."""
    recs = dict(shipped)
    if live_day and not (recs.get(live_day) or {}).get("at") and live_at:
        recs[live_day] = {"at": live_at, "pages": [f"{live_day}/index.html"]}
    days = [(today - dt.timedelta(days=i)).isoformat() for i in range(DAYS - 1, -1, -1)]
    if not (recs.get(today.isoformat()) or {}).get("at"):
        days = [(today - dt.timedelta(days=DAYS)).isoformat()] + days[:-1]   # today not out yet: not a miss
    rows = []
    for d in days:
        state, label = day_state(d, recs.get(d), d in on_site)
        dd = d in dd_days or any("deep-dive" in p for p in (recs.get(d) or {}).get("pages") or [])
        rows.append({"day": d, "state": state, "label": label, "deep_dive": dd})
    judged = [r for r in rows if r["day"] >= ON_TIME_SINCE]
    times = sorted(_hm(recs[r["day"]]["at"]) for r in judged if r["state"] in ("ontime", "late")
                   and dt.datetime.fromisoformat(recs[r["day"]]["at"]).date().isoformat() == r["day"])
    return {"rows": rows, "delivered": sum(r["state"] != "missed" for r in rows), "days": len(rows),
            "web": sum(r["state"] == "web" for r in rows),
            "deep_dives": sum(r["deep_dive"] for r in rows), "judged": len(judged),
            "on_time": sum(r["state"] == "ontime" for r in judged), "median": times[len(times) // 2] if times else ""}


def accuracy(root: Path, days: list) -> dict:
    from . import audit
    from .shipped import corrections
    pre_checked = pre_fixed = post_checked = post_ok = 0
    for d in days:
        p = audit.load_presend(root, d)
        pre_checked += int(p.get("checked") or 0)
        pre_fixed += len(p.get("fixes") or [])
    for a in audit.load_all(root):
        if a.get("day") in days:
            post_checked += int(a.get("checked") or 0)
            post_ok += int(a.get("supported") or 0)
    fixes = [c for c in corrections(root) if c.get("day") in days]
    return {"pre_checked": pre_checked, "pre_fixed": pre_fixed, "post_checked": post_checked, "post_ok": post_ok,
            "corrections": fixes}


def releases(today: dt.date) -> dict:
    from .version import full, releases as rel
    since = (today - dt.timedelta(days=DAYS)).isoformat()
    dates = [m.group(1) for h, _ in rel() for m in [re.search(r"(\d{4}-\d\d-\d\d)", h)] if m]
    latest = rel()[0][0] if rel() else ""
    return {"version": full(), "latest": latest, "recent": sum(d >= since for d in dates)}


def page(root: Path, cfg: dict, latest: dict | None, minutes: dict, page_fn, now: dt.datetime | None = None) -> str:
    """The page body through site._page. latest: the site build's latest edition {day, title}; minutes:
    {"episode": "7.7", "deep_dive": "8.1"} (blank when unknown)."""
    from .shipped import load
    e = html.escape
    now = now or dt.datetime.now()
    today = now.date()
    shipped = load(root)
    day = (latest or {}).get("day", "")
    on_site = {p.stem for p in (root / "briefings").glob("????-??-??.md")}
    rel = reliability(shipped, today, day, now.isoformat(timespec="seconds") if day == today.isoformat() else "", on_site,
                      {p.stem for p in (root / "briefings" / "deepdives").glob("????-??-??.md")})
    acc = accuracy(root, [r["day"] for r in rel["rows"]])
    sw = releases(today)
    H = ['<h1>Status</h1><p class="muted">How the AI Briefing is running: when each edition went out, how it was '
         'checked, and what software produced it. Built automatically each time the site is published.</p>']
    # 1 today
    if day:
        rec = next((r for r in rel["rows"] if r["day"] == day), None)
        state = rec["state"] if rec else "missed"
        verdict = {"ontime": "✓ On time", "late": "Late", "earlier": "Delivered", "web": "On the site",
                   "missed": "Not yet"}[state]
        dd = (latest or {}).get("dd_title") or ""
        has_dd = bool(dd) or bool(rec and rec["deep_dive"])
        H.append('<section class="panel"><h2>Latest edition</h2><ul>'
                 f'<li><b>{e(verdict)}</b> · <a href="../{e(day)}/index.html">{e(latest.get("title") or day)}</a>'
                 f'{" · " + e(rec["label"]) if rec else ""}</li>'
                 + (f'<li>Podcast episode (briefing + deep dive): live{", " + e(minutes["episode"]) + " min" if minutes.get("episode") else ""}</li>'
                    if minutes.get("episode") is not None else "")
                 + (f'<li>Deep dive: <a href="../{e(day)}/deep-dive/index.html">{e(dd or "read or listen")}</a>'
                    f'{", " + e(minutes["deep_dive"]) + " min" if minutes.get("deep_dive") else ""}</li>'
                    if has_dd else "")
                 + '</ul></section>')
    # 2 reliability
    cells = "".join(f'<span class="sd {r["state"]}" title="{e(r["day"])}: {e(r["label"])}'
                    f'{"; deep dive" if r["deep_dive"] else ""}">'
                    f'{ {"ontime": "✓", "late": "!", "missed": "✕", "earlier": "·", "web": "w"}[r["state"]] }</span>' for r in rel["rows"])
    H.append('<section class="panel"><h2>Reliability, last 30 days</h2><ul>'
             f'<li>Editions published: <b>{rel["delivered"]} of {rel["days"]}</b> days'
             f'{" (" + str(rel["web"]) + " on the site only, without the email)" if rel["web"] else ""}</li>'
             + (f'<li>On time (delivered by 07:00 ET): <b>{rel["on_time"]} of {rel["judged"]}</b> days since '
                f'{dt.date.fromisoformat(ON_TIME_SINCE).strftime("%B %-d")}, when the 06:30 morning send began'
                f'{"; median " + rel["median"] if rel["median"] else ""}</li>' if rel["judged"] else "")
             + f'<li>Deep dives: <b>{rel["deep_dives"]} of {rel["days"]}</b> days</li></ul>'
             f'<div class="strip" role="img" aria-label="last 30 days">{cells}</div>'
             '<p class="small muted">✓ on time · ! late · w on the site, no email · ✕ no edition · · before the 07:00 target (the email went out '
             'mid-morning by design). Hover a day for its time.</p></section>')
    # 3 accuracy
    pct = f' ({round(100 * acc["post_ok"] / acc["post_checked"])}%)' if acc["post_checked"] else ""
    fx = "".join(f'<li><a href="../{e(c["day"])}/index.html">{e(c["day"])}</a>: {e(c.get("note", ""))}</li>'
                 for c in acc["corrections"])
    H.append('<section class="panel"><h2>Accuracy, last 30 days</h2><ul>'
             f'<li>Factual claims checked against their sources before sending: <b>{acc["pre_checked"]}</b>; '
             f'lines rewritten to match them: <b>{acc["pre_fixed"]}</b></li>'
             + (f'<li>Spot check after sending: <b>{acc["post_ok"]} of {acc["post_checked"]}</b> claims fully '
                f'supported{pct}</li>' if acc["post_checked"] else "")
             + f'<li>Corrections after publishing: <b>{len(acc["corrections"])}</b></li></ul>'
             + (f'<ul class="small">{fx}</ul>' if fx else "")
             + '<p class="small"><a href="../accuracy/index.html">How we check</a></p></section>')
    # 4 software
    code = cfg.get("code_repo") or ""
    H.append('<section class="panel"><h2>Software</h2><ul>'
             f'<li>Running <a href="../releases/index.html">v{e(sw["version"])}</a>'
             f'{" (" + e(sw["latest"].split("·", 1)[-1].strip()) + ")" if "·" in sw["latest"] else ""}</li>'
             f'<li>Releases in the last 30 days: <b>{sw["recent"]}</b></li>'
             + (f'<li><a href="https://github.com/{e(code)}">Public code</a></li>' if code else "")
             + '</ul></section>')
    H.append(f'<p class="small muted">Generated {e(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))}. '
             'The AI Briefing is written and read by AI from public sources.</p>')
    return page_fn("AI Briefing · Status", "".join(H), "../", cfg)


CSS = (".strip{display:flex;flex-wrap:wrap;gap:3px;margin:10px 0 4px}.strip .sd{width:18px;height:18px;border-radius:4px;"
       "display:inline-flex;align-items:center;justify-content:center;font-size:11px;font-weight:700;"
       "border:1px solid var(--soft-line);background:var(--soft)}.strip .ontime{background:var(--teal);color:#fff;"
       "border-color:var(--teal)}.strip .late{background:var(--gold);color:#14272b;border-color:var(--gold)}"
       ".strip .missed{background:transparent;color:var(--muted);border-style:dashed}.strip .earlier{color:var(--muted)}.strip .web{color:var(--ink)}")
