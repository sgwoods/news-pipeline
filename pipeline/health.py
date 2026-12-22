"""The system status board (Steven, 2026-11-11: "an at a glance status showing what is live and is broken").

One tile per link in the chain, each green / amber / red with a timestamp and a one-line reason, from the records the
pipeline already keeps (runs.jsonl, the queue's status.json, shipped.json, the email and Slack logs, takes state,
the release approvals, the morning-check log). Nothing here calls the network: the board is what this Mac knows.
Shown at the top of the dashboard's home page, printed by `./np health`, and summed up in one line for the daily
report: "All well as of 09:40" or "2 problems: Runner, Podcast".
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

OK, WARN, BAD, OFF = "ok", "warn", "bad", "off"


def _jsonl(p: Path) -> list:
    try:
        return [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def _json(p: Path, default):
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _hm(ts: str) -> str:
    return (ts or "")[11:16]


def _age_min(ts: str, mac_now: dt.datetime) -> float | None:
    """Minutes since a record's timestamp. Records are stamped in the Mac's clock, so they are compared with the
    Mac's clock (mac_now), whatever zone the schedule runs in (11-23: Stockholm Mac, Toronto schedule)."""
    try:
        t = dt.datetime.fromisoformat(ts).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None
    return (mac_now.replace(tzinfo=None) - t).total_seconds() / 60


def tile(name: str, state: str, note: str = "", at: str = "", href: str = "", action: dict | None = None) -> dict:
    return {"name": name, "state": state, "note": note[:120], "at": at, "href": href, "action": action}


def board(root: Path, cfg: dict, now: dt.datetime | None = None) -> dict:
    mac_now = now or dt.datetime.now()           # records and file times are in the Mac's clock
    if now is None:                              # the schedule is read in its own zone (schedule.timezone) (11-23)
        from .clock import now as _now
        now = _now(cfg)
    today = now.date().isoformat()
    tiles = []
    runs = [r for r in _jsonl(root / "data" / "runs.jsonl") if not r.get("experiment")]
    today_runs = [r for r in runs if r.get("day") == today]
    editions = [r for r in today_runs if r.get("kind") != "overnight"]
    sched = [str(t) for t in (cfg.get("schedule") or {}).get("times", ["05:00"])]
    first = dt.datetime.combine(now.date(), dt.time(*(int(x) for x in sched[0].split(":"))))

    # --- Ingestion: the newest fetch (any run), its failures, and whether items keep arriving
    fetched = [r for r in runs if (r.get("stages") or {}).get("fetch", {}).get("per_source")]
    if fetched:
        f = fetched[-1]
        st = f["stages"]["fetch"]
        per = st.get("per_source") or []
        failed = [s.get("person") for s in per if s.get("status") != "ok"]
        age = _age_min(f.get("ended") or f.get("started", ""), mac_now)
        from .netcheck import outage_run
        if outage_run(f):                         # 0.2.64: the network, not the sources (Sources page leaves it out)
            tiles.append(tile("Ingestion", BAD, f"network outage on the last fetch: {len(failed)} of {len(per)} "
                              "sources unreachable", _hm(f.get("started", "")), "/sources"))
        elif per and len(failed) >= max(3, len(per) // 2):
            tiles.append(tile("Ingestion", BAD, f"{len(failed)} of {len(per)} sources failed on the last fetch"
                              + (" (network?)" if len(failed) == len(per) else ""), _hm(f.get("started", "")), "/sources"))
        elif age is not None and age > 20 * 60:
            tiles.append(tile("Ingestion", WARN, f"last fetch {age / 60:.0f} h ago", _hm(f.get("started", "")), "/sources"))
        else:
            tiles.append(tile("Ingestion", OK, f"{st.get('items_new', 0)} new item(s), {len(failed)} source(s) failing",
                              _hm(f.get("started", "")), "/sources"))
    else:
        tiles.append(tile("Ingestion", WARN, "no fetch on record", "", "/sources"))

    # --- Today's run
    if editions:
        r = editions[-1]
        s = r.get("status")
        state = OK if s == "ok" else WARN if s == "partial" else BAD
        tiles.append(tile("Today's run", state, f"{s}: {r.get('run_id', '')}", _hm(r.get("started", "")), "/runs"))
    elif now < first:
        tiles.append(tile("Today's run", OFF, f"scheduled {sched[0]}", "", "/schedule"))
    elif now < first + dt.timedelta(hours=1, minutes=30):
        tiles.append(tile("Today's run", WARN, "not finished yet", "", "/runs"))
    else:
        tiles.append(tile("Today's run", BAD, f"no run today; it was due at {sched[0]}", "", "/runs",
                          {"recipe": "send-held", "label": "Run it now"}))

    # --- Edition: built → held → site → email
    md = root / "briefings" / f"{today}.md"
    try:
        from . import takes, shipped
        waiting = takes.waiting(root, today)
        tstate = takes.state(root, today)
        live = shipped.is_shipped(root, today)
    except Exception:  # noqa: BLE001
        waiting, tstate, live = False, {}, False
    sends = [x for x in _jsonl(root / "data" / "email-log.jsonl") if x.get("day") == today and x.get("ok") and not x.get("test")]
    if not md.exists():
        tiles.append(tile("Edition", OFF if now < first else WARN, "not built yet", "", "/briefings"))
    elif waiting:
        try:
            end = takes._cutoff(cfg, today, root).strftime("%H:%M")
        except Exception:  # noqa: BLE001
            end = (cfg.get("takes") or {}).get("cutoff", "")
        tiles.append(tile("Edition", OK, f"built; held for your takes until {end}", _hm(tstate.get("pending_since", "")),
                          "/briefings", {"recipe": "takes-done", "label": "Release now"}))
    elif live and sends:
        tiles.append(tile("Edition", OK, f"live and emailed to {sends[-1].get('sent', '?')}", _hm(sends[-1].get("at", "")),
                          f"/briefings/{today}"))
    elif live:
        tiles.append(tile("Edition", WARN, "page is live, email not sent", "", "/briefings",
                          {"recipe": "send-held", "label": "Send it"}))
    else:
        rel = tstate.get("released_at", "")
        age = _age_min(rel, mac_now) if rel else None
        tiles.append(tile("Edition", BAD if age is not None and age > 20 else WARN, "built but not published",
                          _hm(rel), "/briefings", {"recipe": "send-held", "label": "Send it"}))

    # --- Podcast: today's episode exists and the public feed knows the day
    mp3 = root / "briefings" / f"{today}.mp3"
    aud = (editions[-1].get("stages") or {}).get("audio", {}) if editions else {}
    floor = "episode floor" in str(aud.get("error", ""))
    if floor:                                    # 12-01: no episode is better than a 40-second shell; say why
        tiles.append(tile("Podcast", BAD, "held: the script had no stories (Claude down?) · remaster the day once it answers",
                          _hm(aud.get("started", "")), "/queue", {"recipe": "remaster", "label": "Remaster today"}))
    elif mp3.exists():
        mins = aud.get("minutes")
        short = mins is not None and float(mins) < 2 and md.exists()
        tiles.append(tile("Podcast", BAD if short else (OK if live else WARN),
                          (f"{float(mins):.0f} min · " if mins is not None else "") + f"{mp3.stat().st_size // 1_000_000} MB"
                          + (" · too short for a day with stories" if short else "") + ("" if live else ", not on the feed yet"),
                          dt.datetime.fromtimestamp(mp3.stat().st_mtime).strftime("%H:%M"), f"/briefings/{today}"))
    else:
        tiles.append(tile("Podcast", OFF if not md.exists() else WARN, "no episode yet", "", "/briefings"))

    # --- Deep dive: one every day (deepdive.max_per_week 7); nine days without one passed unnoticed (11-22 → 11-30)
    try:
        from . import deepdive
        dd = deepdive.latest(root, today) or {}
    except Exception:  # noqa: BLE001
        dd = {}
    if dd.get("status") == "published":
        tiles.append(tile("Deep dive", OK, f"{dd.get('minutes', '?')} min · {str(dd.get('title', ''))[:50]}", _hm(dd.get("at", "")), "/deep-dives"))
    elif dd.get("status") == "written":
        tiles.append(tile("Deep dive", OK if not live else WARN, f"written, {'voiced at release' if not live else 'not voiced'}: {str(dd.get('title', ''))[:40]}", "", "/deep-dives"))
    elif dd.get("status") == "failed":
        tiles.append(tile("Deep dive", WARN, f"not published: {str(dd.get('reason', ''))[:70]}", "", "/deep-dives"))
    elif md.exists() and (cfg.get("deepdive") or {}).get("enabled", True):
        tiles.append(tile("Deep dive", BAD if live else WARN, "none today" + (": " + str(editions[-1].get("deepdive_missing", ""))[:60] if editions and editions[-1].get("deepdive_missing") else ""), "", "/deep-dives"))
    else:
        tiles.append(tile("Deep dive", OFF, "not yet", "", "/deep-dives"))

    # --- Slack
    posts = [x for x in _jsonl(root / "data" / "state" / "slack-posts.jsonl") if x.get("day") == today and x.get("kind") == "main"]
    if posts:
        tiles.append(tile("Slack", OK, "morning post up", _hm(posts[-1].get("at", "")), "/control"))
    else:
        tiles.append(tile("Slack", OK if not sends else WARN, "not posted" + (" (edition not out)" if not sends else ""), "", "/control"))

    # --- Runner: the queue's heartbeat
    q = _json(root / "data" / "queue" / "status.json", {})
    age = _age_min(q.get("at", ""), mac_now)
    # idle, the runner's tick writes status.json only every ~20 min (np: the Drive takes check); a job lands within a
    # minute. So the heartbeat is "under 30 min", not "under 5" (11-15/16: two false alarms from the first version).
    dd = root / "data" / "state" / "drive-docs.json"
    if dd.exists():
        hb = (mac_now - dt.datetime.fromtimestamp(dd.stat().st_mtime)).total_seconds() / 60
        age = min(age, hb) if age is not None else hb
    last_jobs = q.get("last") or []                # newest first; 12-10: a 12-08 failure showed as "last job failed"
    failed_jobs = [j for j in last_jobs[:1] if j.get("status") not in ("ok", None)]   # two clean rehearsals later
    if age is None:
        tiles.append(tile("Runner", BAD, "no heartbeat on record", "", "/control", {"href": "/control", "label": "Reinstall services (Control)"}))
    elif age > 30:
        tiles.append(tile("Runner", BAD, f"last tick {age:.0f} min ago (a stuck tick, or the Mac slept)", _hm(q.get("at", "")), "/control",
                          {"href": "/control", "label": "Reinstall services (Control)"}))   # a queued job can't restart a stuck runner
    elif failed_jobs:
        tiles.append(tile("Runner", WARN, f"last job failed: {failed_jobs[0].get('recipe')} ({failed_jobs[0].get('detail', '')})",
                          _hm(q.get("at", "")), "/queue"))
    else:
        tiles.append(tile("Runner", OK, f"{len(q.get('pending') or [])} waiting; idle ticks every 20 min", _hm(q.get("at", "")), "/queue"))

    # --- Release gate: approval current, protected live-content files awaiting approval
    try:
        from . import release
        ok, why = release.check_approval(root) if release.approvals(root) else (True, "no approvals on record")
    except Exception as e:  # noqa: BLE001
        ok, why = True, str(e)
    watch = _json(root / "data" / "state" / "protected-watch.json", {})
    pending_files = watch.get("files") or []
    rel = _jsonl(root / "data" / "state" / "releases.jsonl")
    ver = (rel[-1].get("version") if rel else "") or ""
    if not ok:                                   # the watch file only says which files; check_approval is the truth
        tiles.append(tile("Release gate", BAD, "protected files changed since the last approval: "
                          + (", ".join(pending_files)[:70] or "see release-check"), _hm(watch.get("at", "")), "/",
                          {"recipe": "approve", "label": "Approve"}))
    else:
        tiles.append(tile("Release gate", OK, f"v{ver} in production" if ver else "approval current",
                          _hm(rel[-1].get("at", "")) if rel else "", "/runs"))

    # --- Takes
    if tstate.get("pending") or tstate.get("released_at"):
        n = len(tstate.get("published") or [])
        tiles.append(tile("Takes", OK, f"{n} published" + ("; waiting for more" if waiting else ""), _hm(tstate.get("emailed_at", "")), "/briefings"))
    else:
        tiles.append(tile("Takes", OFF, "no takes email yet today", "", "/briefings"))

    # --- Morning check (v0.2.61)
    mc = [x for x in _jsonl(root / "data" / "state" / "morning.jsonl") if x.get("day") == today]
    if mc:
        m = mc[-1]
        if m.get("rebuilt") is False:
            tiles.append(tile("Morning check", BAD, "rebuild failed; the 05:00 edition stands", _hm(m.get("at", "")), "/selection"))
        elif m.get("rebuild"):
            tiles.append(tile("Morning check", OK, f"rebuilt for: {m.get('headline', '')}", _hm(m.get("at", "")), "/selection"))
        elif m.get("skipped"):
            tiles.append(tile("Morning check", OK, f"skipped: {m['skipped']}", _hm(m.get("at", "")), "/selection"))
        else:
            tiles.append(tile("Morning check", OK, f"{m.get('new_strong', 0)} strong new item(s); edition stands", _hm(m.get("at", "")), "/selection"))
    else:
        tiles.append(tile("Morning check", OFF, "not run today", "", "/selection"))

    # --- Specials
    try:
        from . import special
        sp = special.status(root)
    except Exception:  # noqa: BLE001
        sp = []
    sp_today = [x for x in sp if x["day"] == today]
    if sp_today:
        x = sp_today[0]
        tiles.append(tile("Special", OK if x["status"] in ("released", "recorded") or x["emailed"] else WARN,
                          f"{x['status']}: {x['title'][:60]}" + (" · emailed" if x["emailed"] else ""), "", "/deep-dives"))

    # --- Claude CLI: the Claude stages (critique, cluster, selection, editorial, deep dive) run through `claude -p`;
    # when it fails the edition still ships, degraded (mechanical selection, no editorial, no deep dive), and
    # nothing said so for six days (11-23 → 11-29). Any "claude -p failed" in the last run's stage errors is red.
    recent = [r for r in runs if r.get("kind") != "overnight"][-1:] or runs[-1:]
    claude_errs = [e for r in recent for st in (r.get("stages") or {}).values() for e in (st.get("errors") or [])
                   if "claude -p failed" in str(e)]
    if claude_errs:
        def _bad(r):
            return any("claude -p failed" in str(e) for st in (r.get("stages") or {}).values() for e in (st.get("errors") or []))
        first = {}
        for r in reversed([x for x in runs if x.get("kind") != "overnight"]):   # the current streak of failing editions
            if _bad(r):
                first = r
            else:
                break
        why = re.sub(r"^.*claude -p failed \(\d+\): ", "", str(claude_errs[0]))[:90]
        tiles.append(tile("Claude CLI", BAD, f"claude -p failing since {str(first.get('day', ''))[5:]}: {why}", "", "/runs",
                          {"href": "/runs", "label": "Open Claude Code on the Mac and log in; check the usage limit"}))
    else:
        from . import claudeauth                 # the sign-in's end date, ahead of time (12-22)
        ends = claudeauth.note(claudeauth.load(root), dt.date.today())
        if ends:
            tiles.append(tile("Claude CLI", BAD if ends.startswith("Claude sign-in may have ended") else WARN,
                              f"answering; {ends[0].lower()}{ends[1:]}", "", "/runs",
                              {"href": "/runs", "label": "Run `claude auth login` on the Mac"}))
        else:
            e = claudeauth.load(root).get("earliest")
            tiles.append(tile("Claude CLI", OK, f"answering; sign-in ends {e[5:]} at the earliest" if e else "answering",
                              "", "/runs"))

    # --- Clock: the Mac's zone vs schedule.timezone (Steven travelling, 11-11)
    try:
        from . import clock
        note = clock.mismatch(cfg)
        if note:
            tiles.append(tile("Clock", WARN, note, "", "/schedule"))
    except Exception:  # noqa: BLE001
        pass

    problems = [t for t in tiles if t["state"] == BAD]
    warns = [t for t in tiles if t["state"] == WARN]
    if problems:
        headline = f"{len(problems)} problem{'s' if len(problems) > 1 else ''}: " + ", ".join(t["name"] for t in problems)
        if warns:
            headline += f" · {len(warns)} to watch"
    elif warns:
        headline = f"All running; {len(warns)} to watch: " + ", ".join(t["name"] for t in warns)
    else:
        headline = f"All well as of {mac_now:%H:%M}"
    return {"tiles": tiles, "problems": len(problems), "warnings": len(warns), "headline": headline,
            "at": now.isoformat(timespec="seconds")}


def text(b: dict) -> str:
    mark = {OK: "ok  ", WARN: "WARN", BAD: "BAD ", OFF: "--  "}
    lines = [b["headline"]] + [f"  {mark[t['state']]} {t['name']:<14} {t['note']}" + (f"  ({t['at']})" if t["at"] else "")
                              for t in b["tiles"]]
    return "\n".join(lines)
