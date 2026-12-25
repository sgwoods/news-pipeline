#!/usr/bin/env python3
"""Daily AI news pipeline. One command: python run.py"""
from __future__ import annotations

import argparse
import re
import datetime as dt
import os
import shutil
import sys
from pathlib import Path

import yaml

from pipeline import fetch, llm, perspective, sources, stages
from pipeline.archive import Archive
from pipeline.runlog import Run

ROOT = Path(__file__).resolve().parent


def load_config(profile: str | None = None) -> dict:
    """config.yaml with the active tuning profile (or `profile`) overlaid: see pipeline/tuning.py."""
    from pipeline import tuning
    raw = yaml.safe_load((ROOT / "config.yaml").read_text("utf-8")) or {}
    return tuning.apply(raw, ROOT, profile)


def experiment_dir(cfg: dict, day: str) -> Path:
    return ROOT / cfg["paths"]["briefings"] / "experiments" / day


def cmd_verify_sources(cfg: dict, force: bool = False) -> int:
    paths = cfg["paths"]
    persp = perspective.load(ROOT / paths["perspective"])
    hints_file = ROOT / paths["source_hints"]
    hints = yaml.safe_load(hints_file.read_text("utf-8")) if hints_file.exists() else {}
    from pipeline import suggest
    managed = suggest.load_managed(ROOT)
    m_people, m_hints = suggest.managed_people(managed)
    names = {p.name for p in persp.people}
    people = persp.people + [p for p in m_people if p.name not in names]
    hints = {**(hints or {}), **{k: v for k, v in m_hints.items() if k not in (hints or {})}}
    print(f"Verifying feeds for {len(persp.people)} tracked people + {len(people) - len(persp.people)} added "
          f"on the Sources page...")
    summary = sources.verify_all(people, hints, cfg)
    removed = suggest.removed_urls(managed)
    if removed:
        def url_of(r):
            return sources.split_page_candidate(r.winner.url)[1] if r.group.kind == "pages" else r.winner.url
        skipped = [r for r in summary["results"] if r.winner and url_of(r) in removed]
        summary["results"] = [r for r in summary["results"] if r not in skipped]
        for r in skipped:
            print(f"  skip {r.group.person} [{r.group.label}]: removed on the Sources page")
    target = ROOT / paths["sources"]
    prev = 0
    if target.exists():
        prev = len((yaml.safe_load(target.read_text("utf-8")) or {}).get("sources") or [])
    n_ok = len({r.winner.url for r in summary["results"] if r.winner})
    if prev and n_ok < prev / 2 and not force:
        # Probably offline or a bad run: don't clobber a good sources.yaml.
        target = target.with_name("sources.new.yaml")
        print(f"\nWARNING: only {n_ok} feeds verified vs {prev} before. Kept {paths['sources']} "
              f"unchanged and wrote {target.name} instead. Use --force to overwrite.")
    n = sources.write_sources_yaml(summary, target)
    logs = ROOT / paths["logs"]
    logs.mkdir(exist_ok=True)
    report = logs / f"source-verification-{dt.date.today()}.md"
    sources.write_report(summary, report)
    failed = sum(1 for r in summary["results"] if not r.winner)
    print(f"\n{n} verified feeds -> {target.name}; {failed} failed; "
          f"{len(summary['no_candidates'])} with no candidates.\nReport: {report.relative_to(ROOT)}")
    return 0


def _sources_commit(cfg: dict, msg: str) -> None:
    if cfg.get("archive", {}).get("git_commit", True):
        r = Archive(ROOT, cfg["paths"]).git_commit(msg, paths=("data/sources", "sources_managed.yaml", cfg["paths"]["sources"]))
        print(f"git: {r}")


def cmd_sources(cfg: dict, argv: list) -> int:
    """./np sources list | suggest [N] | find NAME [NOTE] | add NAME URL [URL] [NOTE] | accept ID | deny ID [REASON] |
    reconsider ID | recheck ID | remove URL [REASON] | restore URL | yield [DAYS] [--md FILE] |
    decide [list | --propose [DAYS] | --apply-proposed [--by Steven]]
    people   tracked people we don't read: Bluesky / Substack candidates, verified live (data/state/people-sources.json)"""
    sub, rest = (argv[0] if argv else "list"), argv[1:]
    if sub == "yield":                           # read-only: what each source gave the editions (ingestion part 3)
        from pipeline import yieldreport
        return yieldreport.main(rest, ROOT)
    if sub == "guests":                          # 12-23: the guest sweep (pipeline/guests.py, docs/plans/guest-sweep.md)
        from pipeline import guests
        what = rest[0] if rest else "status"
        if what == "daily":                      # run the day's sweep now (also: the first overnight slot after midnight)
            r = guests.daily(ROOT, cfg, weekly=True if "--weekly" in rest else None)
            print(guests.render(ROOT))
            return 1 if r["failed"] else 0
        if what == "transcript" and len(rest) > 1:   # one Pod Engine transcript a week, for a Full read / deep dive
            print(guests.transcript(ROOT, cfg, rest[1]))
            return 0
        if what in ("accept", "deny") and len(rest) > 1:
            r = guests.decide(ROOT, rest[1], "accepted" if what == "accept" else "denied", " ".join(rest[2:]))
            print(f"{r['status']}: {r['title']}")
            return 0
        print(guests.render(ROOT))
        return 0
    if sub == "people":                          # 12-21: tracked people we don't read, and where else they write
        from pipeline import peoplesources
        print(peoplesources.render(peoplesources.sweep(ROOT)))
        return 0
    if sub == "decide":                          # the source decisions register (source_decisions.yaml, 12-15)
        from pipeline import sourcedecisions
        rc = sourcedecisions.main(rest, ROOT)
        if rc == 0 and "--apply-proposed" in rest and "--root" not in rest and cfg.get("archive", {}).get("git_commit", True):
            r = Archive(ROOT, cfg["paths"]).git_commit("sources: decisions applied", paths=(sourcedecisions.FILE,))
            print(f"git: {r}")
        return rc
    from pipeline import suggest
    store = suggest.load_store(ROOT)
    if sub == "list":
        groups = suggest.summary(store)
        for st in suggest.STATUSES:
            print(f"\n{st.upper()} ({len(groups[st])})")
            for x in groups[st]:
                src = ", ".join(v["url"] + (" (STALE)" if suggest.is_stale(v, suggest.stale_days(cfg)) else "")
                                for v in x.get("verified") or []) or "no live web source"
                print(f"  {x['id']}  {x['name']} — {x.get('why', '')[:110]}\n            {src}")
        return 0
    if sub == "suggest":
        n = int(rest[0]) if rest else int((cfg.get("suggest") or {}).get("count", 10))
        print(f"Asking for {n} suggestions (Claude may search the web; ~2-6 min)...")
        cands = suggest.ask_suggestions(ROOT, cfg, n + 3, store)        # a few spare in case of dupes
        print(f"Model returned {len(cands)}: {', '.join(c['name'] for c in cands)}")
        added = suggest.enqueue(ROOT, cfg, cands, "auto", store, limit=n)
        suggest.save_store(ROOT, store)
        ok = sum(1 for a in added if a["reachable"])
        print(f"\nQueued {len(added)} suggestion(s): {ok} with a live web source, {len(added) - ok} without "
              "(kept for later, e.g. X-only).")
        _sources_commit(cfg, f"sources: {len(added)} new suggestion(s)")
        return 0
    if sub == "find":
        if not rest:
            print("usage: ./np sources find \"Full Name\" [note]")
            return 2
        name, note = rest[0].strip()[:80], " ".join(rest[1:])[:300]
        print(f"Searching for sources for {name} (~1-3 min)...")
        c = suggest.ask_find(ROOT, cfg, name, note)
        if not c:
            print("The model returned nothing usable.")
            return 1
        c["why"] = ("Added by Steven" + (f" ({note})" if note else "") + ". " + c.get("why", "")).strip()
        row = suggest.enqueue(ROOT, cfg, [c], "manual", store)[0]
        suggest.save_store(ROOT, store)
        print(f"\nQueued {row['id']} {name}: {len(row['verified'])} live source(s), {len(row['failed'])} failed"
              + ("" if row["reachable"] else "; no live web source, kept for later"))
        _sources_commit(cfg, f"sources: queued {name} (manual)")
        return 0
    if sub == "add":                             # a named source with known feed URLs: verify live, then wire in
        urls = [a for a in rest[1:] if a.startswith("https://")]
        note = " ".join(a for a in rest[1:] if not a.startswith("https://"))[:300]
        if not rest or not urls:
            print("usage: ./np sources add \"Name\" https://feed-url [https://alt-url] [note]")
            return 2
        name = rest[0].strip()[:80]
        c = {"name": name, "why": ("Added by Steven" + (f" ({note})" if note else "")).strip(), "sites": [],
             "bluesky": [], "feeds": urls}
        row = suggest.enqueue(ROOT, cfg, [c], "manual", store)[0]
        suggest.save_store(ROOT, store)
        already = [u for u in urls if u in suggest._wired_urls(ROOT, cfg)]
        if not row["reachable"] and already:
            suggest.deny(ROOT, row["id"], "already a source")
            print(f"{name}: already a source ({', '.join(already)}); nothing to add")
            _sources_commit(cfg, f"sources: {name} already tracked")
            return 0
        if not row["reachable"]:
            print(f"{name}: no feed answered ({'; '.join(str(f) for f in row['failed'])[:300]}); queued as {row['id']}, "
                  f"not wired in")
            _sources_commit(cfg, f"sources: queued {name} (no live feed)")
            return 1
        s = suggest.accept(ROOT, cfg, row["id"])
        print(f"{name}: {len(row['verified'])} live feed(s) verified and wired in ({s['status']})")
        _sources_commit(cfg, f"sources: added {name}")
        return 0
    if sub in ("accept", "deny", "reconsider", "recheck") and not rest:
        print(f"usage: ./np sources {sub} ID")
        return 2
    if sub == "accept":
        s = suggest.accept(ROOT, cfg, rest[0], urls=rest[1:] or None)     # optional: only these channel URLs
        _sources_commit(cfg, f"sources: accepted {s['name']} ({s['status']})")
        return 0
    if sub == "deny":
        s = suggest.deny(ROOT, rest[0], " ".join(rest[1:]))
        print(f"Denied {s['name']}")
        _sources_commit(cfg, f"sources: denied {s['name']}")
        return 0
    if sub == "reconsider":
        s = suggest.reconsider(ROOT, rest[0])
        print(f"{s['name']} is back in the queue")
        _sources_commit(cfg, f"sources: reconsider {s['name']}")
        return 0
    if sub == "recheck":
        s = suggest.find(store, rest[0])
        if s["status"] not in ("pending", "watch"):
            print(f"{s['name']} is {s['status']}; only pending or watch-list entries can be rechecked")
            return 2
        row = suggest.enqueue(ROOT, cfg, [dict(s)], "recheck", store)[0]
        suggest.save_store(ROOT, store)
        print(f"{row['name']}: {len(row['verified'])} live source(s)")
        _sources_commit(cfg, f"sources: rechecked {row['name']}")
        return 0
    if sub in ("remove", "restore"):
        if not rest:
            print(f"usage: ./np sources {sub} URL")
            return 2
        if sub == "remove":
            r = suggest.remove_source(ROOT, cfg, rest[0], " ".join(rest[1:]))
            print(f"Removed {r.get('person')} [{r.get('kind')}] {rest[0]}")
        else:
            suggest.restore_source(ROOT, rest[0])
            print(f"Restored {rest[0]}: run ./np verify to wire it back in")
        _sources_commit(cfg, f"sources: {sub} {rest[0]}")
        return 0
    print(cmd_sources.__doc__)
    return 2


def cmd_x_browser(cfg: dict, sub: str, rest: list) -> int:
    """login: open the reading Chrome on x.com/login for Steven (once; he logs in himself). browser-read: the morning
    read (--test: now, one list, no wait; it counts as today's read). pulls: import today's pull files now."""
    from pipeline import xbrowser
    if sub == "login":
        print(xbrowser.axi("open", "https://x.com/login", timeout=120)[:300])
        print("Log in to X in the Chrome window that opened (this profile is only for the morning list read).")
        return 0
    if sub == "bookmarklet":
        print(xbrowser.bookmarklet())
        return 0
    if sub == "pulls":
        n = _import_x_pulls(cfg, dt.date.today(), print)
        print(f"imported {n} new X post(s) from pull files")
        return 0
    if not (cfg.get("x_browser") or {}).get("enabled") and "--test" not in rest:
        print("x_browser.enabled is false in config.yaml")
        return 0
    if "--test" in rest:
        lists = xbrowser.lists_to_read(ROOT)[:1]
        orig = xbrowser.lists_to_read
        xbrowser.lists_to_read = lambda root: lists
        now = dt.datetime.combine(dt.date.today(), dt.time.fromisoformat(xbrowser.WINDOW[0]))
        try:
            r = xbrowser.run_today(ROOT, now=now, jitter=False,
                                   clock=lambda: dt.datetime.combine(dt.date.today(), dt.time(4, 0)))
        finally:
            xbrowser.lists_to_read = orig
    else:
        r = xbrowser.run_today(ROOT)
    import json as _json
    print(_json.dumps(r, indent=1))
    if r.get("status") == "stopped":
        _alert(cfg, "x-browser", day=dt.date.today().isoformat(), detail=r.get("why", ""))
    return 0 if r.get("status") in ("ok", "off", "outside window") else 1


def _import_x_pulls(cfg: dict, day: dt.date, log=print) -> int:
    """Today's X list pulls (the morning browser read, or Steven's manual capture) into the archive."""
    from pipeline import xbrowser, xsource
    files = xbrowser.pending_pulls(ROOT, day)
    if not files:
        return 0
    archive = Archive(ROOT, cfg["paths"])
    added = 0
    for f in files:
        res = xsource.import_pull(ROOT, cfg, f, run_id="x-pull")
        added += archive.add_items(res["items"], day.isoformat())
        log(f"  X lists: {f.name}: {res['read']} read, {len(res['items'])} usable")
    xbrowser.mark_imported(ROOT, [f.name for f in files])
    return added


def cmd_x(cfg: dict, argv: list) -> int:
    """./np x [status | fetch [HOURS] | digest [DAYS] [@handle ...] | import FILE]: mirrors, Claude's weekly digest, or a browser pull"""
    import logging
    from pipeline import xdigest, xsource
    sub = argv[0] if argv else "status"
    if sub == "relay":                       # 12-23 X-Relay: ./np x relay [--force]: read Steven's lists now
        from pipeline import xrelay
        r = xrelay.run(ROOT, cfg, xsource.load_x(ROOT)["instances"], force="--force" in argv)
        print(f"X-Relay: {len(r['lists'])} list(s) read, {sum(l['posts'] for l in r['lists'])} post(s), "
              f"{len(r['covered'])} member account(s) covered" + (f"; DOWN: {r['down']}" if r["down"] else "")
              + (f"; paid backup: {len(r['backup'])} list(s), ${sum(b['usd'] for b in r['backup']):.4f}" if r["backup"] else ""))
        for f in r["files"]:
            print(f"  {f.relative_to(ROOT)}")
        bal = xrelay.balance(ROOT, cfg, refresh=True)
        if bal:
            print("SocialData: " + xrelay.runway_text(bal))
        return 1 if r["down"] else 0
    if sub in ("browser-read", "login", "pulls", "bookmarklet"):  # 12-21: Steven's X lists in the reading Chrome (pipeline/xbrowser.py)
        return cmd_x_browser(cfg, sub, argv[1:])
    if sub == "digest":
        rest = argv[1:]
        days = int(rest[0]) if rest and rest[0].isdigit() else None
        handles = [h for h in rest if not h.isdigit()]
        res = xdigest.digest(ROOT, cfg, "digest", print, days, handles)
        archive = Archive(ROOT, cfg["paths"])
        added = archive.add_items(res["items"], dt.date.today().isoformat())
        failed = [p["handle"] for p in res["per"] if p.get("error")]
        print(f"digest: {len(res['per'])} account(s), {len(res['items'])} post(s), {added} new archived"
              + (f"; failed: {', '.join(failed)}" if failed else ""))
        if added and cfg.get("archive", {}).get("git_commit", True):
            print("git:", archive.git_commit(f"archive: {added} X post(s) from the weekly digest"))
        return 1 if failed and not res["items"] else 0
    if sub == "import":
        if len(argv) < 2:
            print("usage: ./np x import data/raw/x-pulls/FILE.json")
            return 2
        res = xsource.import_pull(ROOT, cfg, ROOT / argv[1])
        archive = Archive(ROOT, cfg["paths"])
        added = archive.add_items(res["items"], dt.date.today().isoformat())
        print(f"import: list {res['list']!r}, {res['read']} post(s) read, {len(res['items'])} usable, {added} new archived")
        if added and cfg.get("archive", {}).get("git_commit", True):
            print("git:", archive.git_commit(f"archive: {added} X post(s) from a browser pull of {res['list']}"))
        return 0
    if sub == "probe":                       # ./np x probe [N]: the first N accounts through the configured instances, nothing archived
        import httpx
        x = xsource.load_x(ROOT)
        n = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 3
        print(f"X: {len(x['accounts'])} accounts ({sum(1 for a in x['accounts'] if a['tier'] == 'list')} from lists), "
              f"instances: {', '.join(x['instances'])}")
        ok_any = False
        with httpx.Client(follow_redirects=True, timeout=20, headers={"User-Agent": (cfg.get("fetch") or {}).get("user_agent", "news-pipeline/0.1")}) as c:
            for inst in x["instances"]:
                for a in x["accounts"][:n]:
                    ok, res = xsource.probe(c, inst, a["handle"])
                    ok_any |= ok
                    print(f"  {'OK  ' if ok else 'FAIL'} {inst[:45]:45} @{a['handle']:16} "
                          + (f"{len(res)} posts, latest: {(res[0].get('title') or '')[:70]!r}" if ok else str(res)))
                if ok_any:
                    break
        return 0 if ok_any else 1
    if sub == "status":
        st = xsource.status(ROOT)
        print(f"X mirrors: last good {st['last_good'] or 'none yet'}" + (f" · last total failure {st['last_fail'][:16]}" if st["last_fail"] else ""))
        d = xdigest._stamp(ROOT)
        print(f"Weekly Claude digest: last {d.get('at', 'never')[:16]}" + (f" · {sum(p.get('posts', 0) for p in d.get('per', []))} post(s)" if d else "")
              + (" · due now" if xdigest.due(ROOT) else ""))
        for i in st["instances"]:
            print(f"  {'OK  ' if i.get('ok') else 'FAIL' if 'ok' in i else '    '} {i['url']} {i.get('note', '')} {(i.get('at') or '')[:16]}")
        rc = xdigest.reach(ROOT)
        print("Accounts (X itself is unreachable; 'digest' items come from the weekly web search). Where else they publish:")
        for a in st["accounts"]:
            places = (rc.get(a["handle"]) or {}).get("places", [])
            print(f"  {a['tier']:14} @{a['handle']:16} {a['name']:22} {a['count']:3} archived · latest {a['latest'] or 'never'}")
            for p in places:
                print(f"      {p['kind']:10} {p['url']}  {p.get('note', '')}")
            if not places:
                print("      (nowhere else known yet)")
        for l in st.get("lists", []):
            part = "" if l.get("complete", True) else f" of {l.get('members_total', '?')} (partial)"
            print(f"  List \"{l['name']}\": {len(l['members'])} member(s){part} · {l['url']}")
        return 0
    if sub == "fetch":
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        hours = int(argv[1]) if len(argv) > 1 else None
        res = xsource.fetch(ROOT, cfg, "manual", logging.getLogger("x"), hours)
        archive = Archive(ROOT, cfg["paths"])
        added = archive.add_items(res["items"], dt.date.today().isoformat())
        print(f"mirror: {res['instance'] or 'none answered'} · {len(res['items'])} post(s) in window, {added} new archived.")
        if added and cfg.get("archive", {}).get("git_commit", True):
            print("git:", archive.git_commit(f"archive: {added} X item(s) via mirror"))
        return 0 if res["instance"] else 1
    print(cmd_x.__doc__)
    return 2


def cmd_todo(cfg: dict, argv: list) -> int:
    """./np todo [list | seed | done ID [note] | reopen ID | add "title" [group]]"""
    from pipeline import todos
    sub, rest = (argv[0] if argv else "list"), argv[1:]
    if sub == "seed":
        n = todos.seed(ROOT, todos.STARTER)
        print(f"{n} new to-do(s) added")
    elif sub == "done" and rest:
        r = todos.set_status(ROOT, rest[0], "done", " ".join(rest[1:]))
        print(f"done: {r['title']}")
    elif sub == "reopen" and rest:
        r = todos.set_status(ROOT, rest[0], "open")
        print(f"reopened: {r['title']}")
    elif sub == "add" and rest:
        r = todos.add(ROOT, rest[0], rest[1] if len(rest) > 1 else "setup")
        print(f"added {r['id']}: {r['title']}")
    elif sub != "list":
        print(cmd_todo.__doc__)
        return 2
    print(todos.markdown(ROOT))
    if sub != "list" and cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"todo: {sub}", paths=("data/todos.json",)))
    return 0


def cmd_bluesky(cfg: dict, argv: list) -> int:
    """./np bluesky [status | fetch [HOURS] | find NAME...]: Steven's Bluesky list(s) + own posts as sources; find = look people up"""
    import httpx
    import logging
    from pipeline import bluesky
    b = bluesky.bcfg(cfg)
    sub = argv[0] if argv else "status"
    if sub == "find":
        names = argv[1:] or [a["name"] for a in __import__("pipeline.xsource", fromlist=["load_x"]).load_x(ROOT)["accounts"]]
        with httpx.Client(timeout=20) as c:
            for n in names:
                print(f"\n{n}:")
                for a in bluesky.find(c, n):
                    print(f"   @{a['handle']:34} {a['name'][:28]:28} {a['followers']:>7}  {a['bio']}")
        return 0
    if sub == "status":
        print(f"Bluesky: {len(b['lists'])} list(s), own posts: {b['own'] or 'off'}, lookback {b['lookback_hours']} h")
        with httpx.Client(timeout=20) as c:
            for url in b["lists"]:
                try:
                    info = bluesky.list_info(c, url)
                    print(f"  list \"{info['name']}\": {len(info['members'])} members · {url}")
                    for m in info["members"]:
                        print(f"     {m['name']:32} @{m['handle']}")
                except Exception as e:  # noqa: BLE001
                    print(f"  FAIL {url}: {type(e).__name__}: {e}")
            if b["handles"]:
                print("  individual handles (latest post, so a dead mirror shows up):")
                for h in b["handles"]:
                    if not isinstance(h, dict) or not h.get("handle"):
                        continue
                    try:
                        latest = bluesky.latest_post(c, h["handle"])
                        print(f"     @{h['handle']:36} latest {latest or 'none'}{'  (mirror)' if h.get('mirror') else ''}"
                              f"{'  max ' + str(h['max']) + '/fetch' if h.get('max') else ''}")
                    except Exception as e:  # noqa: BLE001
                        print(f"     @{h['handle']:36} FAIL {type(e).__name__}: {e}")
        return 0
    if sub == "fetch":
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        logging.getLogger("httpx").setLevel(logging.WARNING)
        hours = int(argv[1]) if len(argv) > 1 else None
        res = bluesky.fetch(cfg, "manual", logging.getLogger("bluesky"), hours)
        archive = Archive(ROOT, cfg["paths"])
        added = archive.add_items(res["items"], dt.date.today().isoformat())
        print(f"{len(res['items'])} post(s) in window, {added} new archived. Analyze with ./np analyze.")
        if cfg.get("archive", {}).get("git_commit", True):
            print("git:", archive.git_commit(f"archive: {added} Bluesky list item(s)"))
        return 0
    print(cmd_bluesky.__doc__)
    return 2


def cmd_newsletters(cfg: dict, argv: list) -> int:
    """./np newsletters [status | test | fetch [DAYS] | label [DAY] | merges]"""
    from pipeline import mailsource
    sub = argv[0] if argv else "status"
    if sub == "merges":
        rows = mailsource.proposed_merges(ROOT)
        if not rows:
            print("newsletters-auto.yaml: no auto-added entry duplicates a listed newsletter")
            return 0
        print("Auto-added entries that are a second sender of a listed newsletter (dry run; nothing changed):")
        for name, sender, target in rows:
            print(f"  {name:36} {sender:44} -> {target}")
        print("To apply: move the sender into the newsletter's `from:` list in newsletters.yaml (dev, release gate) or ask Claude.")
        return 0
    if sub == "label":
        day = argv[1] if len(argv) > 1 else dt.date.today().isoformat()
        try:
            mailsource.label_day(ROOT, cfg, day)
            return 0
        except Exception as e:  # noqa: BLE001
            print(f"Gmail labels: {e}")
            return 1
    st = mailsource.status(ROOT, cfg)
    if sub == "status":
        m = st["config"]
        print(f"Gmail newsletters: {'on' if m['enabled'] else 'off'} (config email_sources.enabled) · account {m['account']} · "
              f"label {m['label']} · app password {'set' if st['password_set'] else 'NOT set in .env'}")
        for n in st["newsletters"]:
            if n["count"] or not n.get("received"):
                print(f"  {n['tier']:14} {n['name']:36} {n['count']:3} archived · latest {n['latest'] or 'never'}")
            else:                           # arrived, but every issue was a copy of a web-feed item already archived
                print(f"  {n['tier']:14} {n['name']:36} {n['count']:3} archived · {n['received']} received "
                      f"(copies of web-feed items) · last {n['received_latest']}")
        if st.get("confirms"):
            print("Subscription confirmations waiting under the label (click them in Gmail):")
            for a, u in st["confirms"].items():
                print(f"  {a}  {u.get('date', '')}  {u.get('subject', '')[:60]}")
        if st["unlisted"]:
            print("Senders under the label that are not in newsletters.yaml (add them or unsubscribe):")
            for a, u in st["unlisted"].items():
                print(f"  {a}  ({u.get('name', '')}) · {u.get('date', '')} · {u.get('subject', '')[:60]}")
        return 0
    if sub == "test":
        try:
            box = mailsource.connect(cfg)
            typ, data = box.select(st["config"]["label"], readonly=True)
            n = data[0].decode() if typ == "OK" and data and data[0] else "?"
            box.logout()
            print(f"Login OK; label {st['config']['label']} has {n} message(s)" if typ == "OK"
                  else f"Login OK but the label {st['config']['label']!r} does not exist yet")
            return 0 if typ == "OK" else 1
        except mailsource.MailError as e:
            print(f"Newsletters: {e}")
            return 1
    if sub == "fetch":
        import logging
        days = int(argv[1]) if len(argv) > 1 else None
        archive = Archive(ROOT, cfg["paths"])
        log = logging.getLogger("newsletters")
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        try:
            res = mailsource.fetch(ROOT, cfg, "manual", log, lookback_days=days)
        except mailsource.MailError as e:
            print(f"Newsletters: {e}")
            return 1
        added = archive.add_items(res["items"], dt.date.today().isoformat())
        print(f"{len(res['items'])} email(s) read, {added} new item(s) archived, {len(res['unlisted'])} unlisted sender(s). "
              "They are analyzed in the next run (or now: ./np analyze).")
        if cfg.get("archive", {}).get("git_commit", True):
            print("git:", archive.git_commit(f"archive: {added} newsletter item(s) from Gmail"))
        return 0
    print(cmd_newsletters.__doc__)
    return 2


def cmd_email_attachments(cfg: dict, argv: list) -> int:
    """./np email attachments list [DAY] | backfill [--days N] [--dry-run] [--no-linked]: the private store of newsletter
    attachments and images (pipeline/mailassets.py, data/assets)."""
    from pipeline import mailassets, mailsource
    sub, rest = (argv[0] if argv else "list"), argv[1:]
    if sub == "backfill":
        days = 30                                  # ./np passes --days / --dry-run as words (argparse would eat them)
        flags = [x.lstrip("-") for x in rest]
        if "days" in flags and flags.index("days") + 1 < len(flags):
            days = int(flags[flags.index("days") + 1])
        try:
            mailsource.backfill_attachments(ROOT, cfg, days=days, dry_run="dry-run" in flags,
                                            linked="no-linked" not in flags)
            return 0
        except (mailsource.MailError, RuntimeError) as e:
            print(f"Attachments backfill: {e}")
            return 1
    if sub == "list":
        rows = mailassets.read_index(ROOT)
        day = rest[0] if rest else max((r.get("day", "") for r in rows), default="")
        rows = [r for r in rows if r.get("day") == day]
        if not rows:
            print(f"No attachments stored{' for ' + day if day else ''} (data/assets/index.jsonl)")
            return 0
        print(f"Attachments and images stored for {day} ({len(rows)}):")
        for r in rows:
            dims = f"{r['width']}x{r['height']}" if r.get("width") else ""
            more = f"{r['pages']} p, {r['text_chars']} chars" if r.get("pages") else dims
            print(f"  {r['kind']:6} {r['bytes'] / 1024:8.0f} KB  {(r.get('source') or '')[:28]:28}  "
                  f"{(r.get('filename') or '')[:44]:44} {more}")
            print(f"         {r['path']}")
        return 0
    print(cmd_email_attachments.__doc__)
    return 2


def cmd_email(cfg: dict, argv: list) -> int:
    """./np email status | confirm-check [live [MINUTES]] | readers | key [new] | url URL | list | add EMAIL [--confirmed] | remove EMAIL | test [EMAIL] [DAY] | send [DAY] [--force] | catchup [DAY]"""
    from pipeline import mailer
    sub, rest = (argv[0] if argv else "status"), argv[1:]
    if sub == "attachments":
        return cmd_email_attachments(cfg, rest)
    if sub == "confirm-check":                   # proves the confirmation flow after a ship + deploy-mailer (12-16)
        from pipeline import confirmcheck
        nums = [x for x in rest if x.replace(".", "", 1).isdigit()]
        return confirmcheck.run(ROOT, cfg, live=any(x.lstrip("-") == "live" for x in rest),
                                minutes=float(nums[0]) if nums else 10)
    latest = max((f.stem for f in (ROOT / cfg["paths"]["briefings"]).glob("????-??-??.md")), default="")
    try:
        if sub == "status":
            miss = mailer.ready(cfg)
            print("Email: " + ("ready" if not miss else f"not set up: {miss}") +
                  f" · daily send {'on' if mailer.ecfg(cfg)['enabled'] else 'off'} (config email.enabled)")
            if not miss:
                d = mailer.subscribers(cfg)
                act = [x for x in d["subscribers"] if x["status"] == "active"]
                print(f"{len(act)} active, {len(d['subscribers']) - len(act)} pending/unsubscribed · quota left today {d.get('quota')}")
            return 0
        if sub == "key":                      # create (once) the shared secret in .env and copy it to the clipboard
            import secrets
            import shutil
            import subprocess
            envf = ROOT / ".env"
            text = envf.read_text("utf-8") if envf.exists() else ""
            m = re.search(r"(?m)^EMAIL_SCRIPT_KEY=(\S+)", text)
            rotate = "new" in rest or "--new" in rest   # word form: argparse eats "--new" as an abbreviation of --newsletters
            if m and rotate:                       # rotate: replace the old key
                text = re.sub(r"(?m)^EMAIL_SCRIPT_KEY=\S+\n?", "", text)
                m = None
            k = m.group(1) if m else secrets.token_urlsafe(32)
            if not m:
                envf.write_text(text + ("" if not text or text.endswith("\n") else "\n") + f"EMAIL_SCRIPT_KEY={k}\n", "utf-8")
                envf.chmod(0o600)
                from pipeline import vault
                if vault.where("EMAIL_SCRIPT_KEY") == "Keychain" or rotate:   # keep the Keychain copy in step
                    vault.set_keychain("EMAIL_SCRIPT_KEY", k)
            if shutil.which("pbcopy"):
                subprocess.run(["pbcopy"], input=k, text=True)
                print(("Existing" if m else "New") + " key saved in .env and copied to the clipboard "
                      "(paste it as the SECRET script property). It is not printed here on purpose.")
            else:
                print("Key saved in .env as EMAIL_SCRIPT_KEY (copy it from there).")
            return 0
        if sub == "url" and rest:
            from pipeline import settings
            u = rest[0].strip()
            if not re.match(r"^https://script\.google\.com/macros/s/[A-Za-z0-9_-]+/exec$", u):
                print("That isn't an Apps Script Web app URL (https://script.google.com/macros/s/.../exec)")
                return 2
            settings.set_value(ROOT / "config.yaml", "email", "script_url", u)
            print("Saved email.script_url in config.yaml")
            if cfg.get("archive", {}).get("git_commit", True):
                Archive(ROOT, cfg["paths"]).git_commit("email: script_url set", paths=("config.yaml",))
            return 0
        if sub == "list":
            subs = mailer.subscribers(cfg)["subscribers"]
            for x in subs:
                print(f"  {x['status']:13} {x['email']:40} {str(x.get('source', '')):10} {str(x.get('created', ''))[:10]}")
            c = mailer.counts(cfg, subs)
            print("Readers (not counting your own test copy): " + " · ".join(f"{v} {k}" for k, v in sorted(c.items())))
            try:
                mailer.snapshot_pending(ROOT, cfg, subs)
            except Exception as e:  # noqa: BLE001
                print(f"pending snapshot skipped: {e}"[:160])
            return 0
        if sub == "readers":                         # per-reader sends and opens (addresses on screen only)
            d = mailer.engagement(cfg)
            if not d.get("ok"):
                print(f"engagement not available: {d.get('error', 'is the new Code.gs deployed?')}")
                return 1
            print(f"{'reader':40} {'sent':>5} {'opened':>6} {'rate':>5}  last sent / last opened")
            for r in sorted(d.get("readers") or [], key=lambda x: (-x["opened"], x["email"])):
                print(f"{r['email']:40} {r['sent']:5} {r['opened']:6} {r['open_rate'] * 100:4.0f}%  "
                      f"{str(r.get('last_sent', ''))[:10]} / {str(r.get('last_opened', ''))[:10] or '-'}")
            print("\nPer day: " + " · ".join(f"{x['day'][5:]} {x['unique_opens']}/{x['sent']}" for x in (d.get("days") or [])[-14:]))
            s = mailer.snapshot_engagement(ROOT, cfg, d)
            print(f"{s['readers_opened_last_7d']} of {s['readers']} readers opened in the last 7 days")
            return 0
        if sub == "remind":                          # one reminder to pending sign-ups (all, or the given ones)
            emails = [x for a in rest for x in a.split(",") if "@" in x]
            r = mailer.remind(cfg, emails)
            print(f"Reminded {len(r.get('reminded') or [])}: {', '.join(r.get('reminded') or []) or 'nobody due'}")
            return 0 if r.get("ok") else 1
        if sub == "expire":
            r = mailer.expire(cfg)
            print(f"Expired {len(r.get('expired') or [])} pending sign-up(s)")
            return 0 if r.get("ok") else 1
        if sub == "add" and rest:
            note = "added from the terminal; consent confirmed by Steven" if "--confirmed" in rest else ""
            print(mailer.add(cfg, rest[0], note, source="terminal"))
            return 0
        if sub == "remove" and rest:
            print(mailer.remove(cfg, rest[0]))
            return 0
        if sub == "test":
            to = next((x for x in rest if "@" in x), "") or (cfg.get("email") or {}).get("test_to") or _owner()["account"]
            day = next((x for x in rest if "@" not in x), "") or latest
            print(mailer.send_day(ROOT, cfg, day, to=to))
            return 0
        if sub == "catchup":                         # only people who confirmed after DAY went out
            day = next((x for x in rest if not x.startswith("-")), "") or latest
            print(mailer.send_new(ROOT, cfg, day))
            if cfg.get("archive", {}).get("git_commit", True):
                Archive(ROOT, cfg["paths"]).git_commit(f"email: {day} catch-up", paths=("data/email-log.jsonl",))
            return 0
        if sub == "send":
            day = next((x for x in rest if not x.startswith("--")), "") or latest
            print(mailer.send_day(ROOT, cfg, day, force="--force" in rest))
            if cfg.get("archive", {}).get("git_commit", True):
                Archive(ROOT, cfg["paths"]).git_commit(f"email: {day} sent", paths=("data/email-log.jsonl",))
            return 0
    except mailer.MailError as e:
        print(f"Email: {e}")
        return 1
    print(cmd_email.__doc__)
    return 2


def cmd_rebuild_history(cfg: dict, start: str = "", end: str = "") -> int:
    """Rebuild every day's briefing + audio with the current profile, oldest first (threads chain forward).
    Every earlier version stays in briefings/versions/."""
    bdir = ROOT / cfg["paths"]["briefings"]
    days = sorted(f.stem for f in bdir.glob("????-??-??.md"))
    days = [d for d in days if (not start or d >= start) and (not end or d <= end)]
    prof = (cfg.get("tuning_profile") or {}).get("name", "")
    print(f"Rebuilding {len(days)} day(s) with profile {prof}: {', '.join(days)}")
    results = []
    for d in days:
        print(f"\n===== {d} =====")
        results.append((d, cmd_run(cfg, rebrief_day=d)))
    print("\n" + "\n".join(f"  {d}: {'ok' if c == 0 else 'FAILED'}" for d, c in results))
    if cfg.get("publish", {}).get("auto") and any(c == 0 for _, c in results):
        cmd_publish(cfg)
    return 0 if all(c == 0 for _, c in results) else 1


def cmd_record(cfg: dict, argv: list) -> int:
    """./np record list | search | words | apply-words | accept ID | deny ID [NOTE] | export"""
    from pipeline import record
    sub, rest = (argv[0] if argv else "list"), argv[1:]
    msg = ""
    if sub == "list":
        q = record.load_queue(ROOT)
        for st in record.STATUSES:
            rows = [c for c in q if c["status"] == st]
            print(f"\n{st.upper()} ({len(rows)})")
            for c in rows:
                print(f"  {c['id']}  {c.get('date', ''):10} {c['type']:13} {c['title'][:70]}\n             {c['url']}")
        print(f"\nMentions logged: {len(record.recent_mentions(ROOT, 100000))}")
        return 0
    if sub == "search":
        print("Searching the web for new appearances and mentions (Claude, ~3-8 min)...")
        rows = record.search(ROOT, cfg)
        msg = f"record: web search, {len(rows)} new candidate(s)"
    elif sub == "words":
        print("Reading the archive's sources and extracting your stated views (~3-8 min)...")
        rec = record.own_words(ROOT, cfg)
        msg = f"record: own words, {rec['views']} views from {rec['with_text']}/{rec['sources']} sources"
    elif sub == "apply-words":
        if not record.apply_own_words(ROOT):
            print("Nothing to apply: run ./np record words first")
            return 1
        msg = "lens: 'In my own words' added to author.md"
    elif sub in ("accept", "deny") and rest:
        c = record.decide(ROOT, rest[0], "accepted" if sub == "accept" else "denied", " ".join(rest[1:]))
        print(f"{c['status']}: {c['title']}")
        msg = f"record: {c['status']} {c['title'][:60]}"
    elif sub == "export":
        print(f"Wrote {record.export(ROOT).relative_to(ROOT)}")
        msg = "record: export manifest candidates"
    else:
        print(cmd_record.__doc__)
        return 2
    if cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(msg, paths=("data/public-record", "author.md")))
    return 0


def cmd_dive(cfg: dict, day: str, key: str) -> int:
    """./np dive DAY STORY: deep dive on one story (STORY = key from data/stories, or its number in the briefing)."""
    from pipeline import dive, editorial
    if key.isdigit():
        rows = stages.read_jsonl(ROOT / "data" / "stories" / f"{day}.jsonl")
        match = [s for s in (rows[-1]["stories"] if rows else []) if s.get("n") == int(key)]
        if not match:
            print(f"No story number {key} in the {day} briefing")
            return 2
        key = match[0]["key"]
    try:
        rec = dive.run(ROOT, cfg, day, key)
    except (KeyError, llm.LLMError) as e:
        print(f"Dive failed: {e}")
        return 1
    if cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"dive: {day} {rec['headline'][:60]}",
                                                         paths=("briefings/dives", "data/dives.jsonl")))
    from pipeline import localport
    print(f"Read it: {localport.url(f'/dives/{day}/{key}')}")
    return 0


def save_briefing(run, cfg, day, md, order, entries, models, prompt_versions, briefings_log, extra=None) -> dict:
    paths = cfg["paths"]
    ids = [e.get("id") for e in entries if e.get("id")]
    from pipeline import factcheck, fidelity          # quotes against the articles read too, not just teasers (12-15)
    md, qr = fidelity.verify_quotes(md, factcheck.corpus(ROOT, ids) + [str(e.get("title", "")) for e in entries])
    unq = qr["cut"] + qr["unquoted"]
    if unq:
        run.log.warning("briefing: %d quotation(s) not found word for word in the sources (sentence cut or marks "
                        "removed): %s", len(unq), "; ".join(q[:60] for q in unq[:5]))
    from pipeline.editorial import money_style
    md = money_style(md)
    names = stages.private_names()
    allow = stages.allowed_names(names, [e.get("person", "") for e in entries] + [e.get("author", "") for e in entries])
    md, hits = stages.scrub_private(md, names, allow)
    if hits:
        run.log.warning("briefing: removed %d private name(s) from the text: %s", len(hits), ", ".join(sorted(set(hits))))
    from pipeline.links import scrub_output
    md, gone = scrub_output(md, cfg)
    if gone:
        run.log.warning("briefing: removed %d personal link(s)/address(es) (trackers, account pages)", len(gone))
    from pipeline import linkhygiene                  # the safety net: no junk link reaches readers (critic 12-19)
    md, junk = linkhygiene.scrub_md(md)
    hyg = {**{"replaced": [], "dropped": [], "stale": []}, **((extra or {}).pop("link_hygiene", None) or {}), "unlinked": junk}
    linkhygiene.save(ROOT, day, hyg)
    for x_ in hyg["replaced"] + hyg["dropped"] + hyg["stale"] + junk:
        run.log.info("link hygiene: %s: %s%s", x_["why"], x_["url"][:90], f" -> {x_['now'][:90]}" if x_.get("now") else "")
    bdir = ROOT / paths["briefings"]
    (bdir / "versions").mkdir(parents=True, exist_ok=True)
    version_file = bdir / "versions" / f"{day}-{run.run_id}.md"
    version_file.write_text(md, "utf-8")
    (bdir / f"{day}.md").write_text(md, "utf-8")
    stages.append_jsonl(briefings_log, [{
        "day": day, "run_id": run.run_id, "file": f"{paths['briefings']}/{day}.md",
        "version_file": str(version_file.relative_to(ROOT)), "item_ids": order,
        "considered_ids": [r["id"] for r in entries], "models": models,
        "prompt_versions": prompt_versions, "quotes_removed": len(unq), "private_removed": len(hits),
        "personal_links_removed": len(gone), "link_hygiene": {k: len(v) for k, v in hyg.items()}, **(extra or {})}])
    return {"items": len(order), "file": f"{paths['briefings']}/{day}.md",
            "version_file": str(version_file.relative_to(ROOT)), "words": len(md.split())}


def write_v2(run, cfg, backends, system, entries, day, dropped, meta, briefings_log, experiment=None) -> None:
    """cluster → select → merge (local) → editorial (Claude) → threads → render.
    experiment=<profile>: write to briefings/experiments/<day>/<profile>.md instead of the real briefing."""
    from pipeline import editorial
    acfg = cfg.get("analysis", {})
    stories_dir = ROOT / "data" / "stories"
    threads_on = acfg.get("threads", True)
    earlier = editorial.earlier_stories(stories_dir, day, int(acfg.get("thread_days", 7))) if threads_on else []
    raw = stages.raw_items(ROOT, [r["id"] for r in entries])
    for r in entries:                       # what the citation needs from the fetched item (the article behind a post)
        it = raw.get(r["id"]) or {}
        for k in ("linked_url", "source_kind", "public_url"):
            if it.get(k) and not r.get(k):
                r[k] = it[k]
    try:
        from pipeline import links
        n_fixed = links.enrich(ROOT, entries, cfg, run.log)
        if n_fixed:
            run.log.info("  links: %d citation(s) now point at the article", n_fixed)
    except Exception as e:  # noqa: BLE001 - a link lookup never stops the briefing
        run.log.warning("links: %s", e)
    by_id = {r["id"]: r for r in entries}
    with run.stage("cluster") as st:
        raw, cv, errs = editorial.run_cluster(backends["cluster"], entries, system, acfg, run.log)
        stories = editorial.build_stories(raw, by_id)
        selection_rec = {}
        if acfg.get("claude_selects", True) and "select" in backends:    # Claude picks (selection review 11-13)
            from pipeline import houseviews as _hv, selection
            _views = _hv.load(ROOT) if (cfg.get("editorial") or {}).get("house_views", True) else []
            sel, selection_rec, serrs = selection.run_select(backends["select"], stories, system, cfg, run.log,
                                                             earlier=earlier, views=_views, profile=acfg)
            errs += serrs
            run.log.info("selection: %d must, %d worth, %d money%s", len(sel["must"]), len(sel["worth"]),
                         len(sel["money"]), " (mechanical fallback)" if selection_rec.get("fallback") else "")
        else:
            sel = editorial.select(stories, acfg)
        try:                                     # structure (review 12-25 #4/#5): Must read floor + integrity, freshness
            from pipeline import selection as _sx
            _did = _sx.enforce(sel, stories, acfg, run.log, stories_dir, day)
            if selection_rec:
                selection_rec["structure"] = _did
        except Exception as e:  # noqa: BLE001 - never stops the edition
            run.log.warning("structure rules skipped: %s", e)
        try:                                     # story fatigue: the same lead two days running needs something new
            why = editorial.stale_lead(sel, stories_dir, day)
            if why:
                run.log.info("editorial: %s", why)
        except Exception as e:  # noqa: BLE001
            run.log.warning("stale-lead check skipped: %s", e)
        try:                                     # selection diversity (quality bundle 1): cite the original behind an
            from pipeline import diversity       # aggregator, then the per-entity lead and Must read caps
            dres = diversity.resolve_citations(sel["must"], ROOT, cfg, run.log)
            dmoves = diversity.apply_rule(sel, diversity.history(ROOT, day, cfg), cfg, run.log, root=ROOT)
            sel["diversity_stats"] = {**dres, "moves": len(dmoves)}
        except Exception as e:  # noqa: BLE001 - the rule never stops the edition
            run.log.warning("diversity rule skipped: %s", e)
        mv, merrs = editorial.run_merge(backends["merge"], sel["must"] + sel["worth"], system, run.log)
        errs += merrs
        st.update({"records": len(entries), "stories": len(stories),
                   "multi_source": sum(1 for s in stories if len(s["ids"]) > 1),
                   "must": len(sel["must"]), "worth": len(sel["worth"]), "brief": len(sel["brief"]),
                   "more": sel["more"], "model": f'{backends["cluster"].label} + merge {backends["merge"].label}',
                   "errors": errs[:10]})
        if errs:
            st["status"] = "partial"
    with run.stage("verify") as st:              # every Must read gets an evidence check (fact review 2026-10-18)
        need = [s["lead"] for s in sel["must"] if not (s["lead"].get("critique_detail") or {}).get("verdict")]
        st.update({"needed": len(need), "checked": 0})
        if need:
            from pipeline import reader
            raw_need = stages.raw_items(ROOT, [r["id"] for r in need])
            targets = [dict(raw_need[r["id"]]) for r in need if r["id"] in raw_need]
            try:
                st["reader"] = reader.read_thin(ROOT, targets, cfg, run.log)
            except Exception as e:  # noqa: BLE001
                run.log.warning("verify: reader skipped: %s", e)
            summ = {r["id"]: {k: r.get(k, "") for k in ("claim", "so_what", "agenda_flag")} for r in need}
            crit, _v, verrs = stages.run_critique(backends["critique"], targets, summ, system, acfg, run.log)
            for r in need:
                if r["id"] in crit:
                    r["critique_detail"] = crit[r["id"]]
                    r["critique"] = stages.critique_text(crit[r["id"]])
            st.update({"checked": len(crit), "errors": verrs[:5],
                       "verdicts": {x: sum(1 for c in crit.values() if c["verdict"] == x) for x in stages.VERDICTS}})
            if verrs:
                st["status"] = "partial"
    try:                                         # junk citations replaced or dropped, stale-dated leads flagged (12-19)
        from pipeline import linkhygiene
        sel["link_hygiene"] = linkhygiene.clean_selection(sel, day, cfg)
    except Exception as e:  # noqa: BLE001 - never stops the edition
        run.log.warning("link hygiene skipped: %s", e)
    with run.stage("editorial") as st:
        from pipeline import houseviews
        views = houseviews.load(ROOT) if (cfg.get("editorial") or {}).get("house_views", True) else []
        ed, ev, eerrs = editorial.run_editorial(backends["editorial"], sel, system, run.log, {**cfg, "_day": day},
                                                earlier, views)          # _day: the ledger block never sees later days
        if threads_on:
            editorial.mark_threads(sel, stories_dir, day)
        st.update({"top_of_mind": len(ed.get("top_of_mind", [])), "open_questions": len(ed.get("open_questions", [])),
                   "developing": sum(1 for s in sel["must"] + sel["worth"] if s.get("thread_day", 1) > 1),
                   "editor_views":
                   sum(1 for s in sel["must"] + sel["worth"] if s.get("editor_view")),
                   "day_in_brief": bool(ed.get("day_in_brief")), "model": backends["editorial"].label,
                   "house_views": len(views), "positions": sum(1 for s in sel["must"] if s.get("house_view")),
                   "lead_case": bool(sel["must"] and sel["must"][0].get("lead_case")),
                   "errors": eerrs})
        if eerrs:
            st["status"] = "partial"
    with run.stage("write") as st:
        models = sorted({b.label for b in backends.values()})
        n_sources = len({stages.display_name(r) for r in entries})
        md, order, trimmed = editorial.fit(day, sel, ed, {
            "models": ", ".join(models), "n_items": len(entries), "n_sources": n_sources, "dropped": dropped,
            "generated": dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")},
            int(acfg.get("max_words", 1500)))
        if trimmed:
            run.log.info("  write: %d lower item(s) left out to stay within %s words", trimmed, acfg.get("max_words", 1500))
        srec = editorial.story_records(sel, run.run_id, day)
        srec["editorial"] = ed
        if selection_rec:
            srec["selection"] = selection_rec
        if sel.get("diversity") or sel.get("diversity_stats"):
            srec["diversity"] = {"moves": sel.get("diversity") or [], **(sel.get("diversity_stats") or {})}
        if views:
            st["positions"] = houseviews.log_positions(ROOT, day, sel, views)
        from pipeline import profiles
        evs = [s.get("evidence") or profiles.evidence(s["records"]) for s in sel["must"] + sel["worth"]]
        musts = [s.get("evidence") or profiles.evidence(s["records"]) for s in sel["must"]]
        stance_mix = {}
        for e in evs:
            for k, v in e["stances"].items():
                stance_mix[k] = stance_mix.get(k, 0) + len(v)
        balance = {"must_grounded": sum(1 for e in musts if e["grounded"]), "must": len(musts),
                   "reports": sum(e["reports"] for e in evs), "primary": sum(e["primary"] for e in evs),
                   "commentary": sum(e["commentary"] for e in evs), "stances": stance_mix}
        st["balance"] = balance
        if (cfg.get("analysis") or {}).get("chart", True) and sel["must"]:
            try:                                 # one chart a day, every value checked against its story's sources
                from pipeline import chart
                raw_c = stages.raw_items(ROOT, [i for s_ in sel["must"] for i in s_["ids"]])
                texts = {n: " ".join((raw_c.get(i) or {}).get("title", "") + " " + (raw_c.get(i) or {}).get("text", "")[:6000]
                                     for i in s_["ids"]) for n, s_ in enumerate(sel["must"], 1)}
                must_c = [{"n": n, "headline": s_.get("headline", ""), "what": s_.get("what_happened", "")}
                          for n, s_ in enumerate(sel["must"], 1)]
                c = chart.make(ROOT, day, must_c, texts, backends["critique"], run.log.info)
                st["chart"] = bool(c)
            except Exception as e:  # noqa: BLE001 - a chart never stops the edition
                run.log.warning("chart skipped: %s", e)
        if (cfg.get("analysis") or {}).get("who_they_are", True):
            try:                                 # a line on what a never-covered company does (Steven, 2026-11-04)
                from pipeline import intros
                md, st["who_they_are"] = intros.apply(ROOT, day, md, sel, backends["critique"], run.log.info,
                                                      int((cfg.get("analysis") or {}).get("who_they_are_days", 14)))
            except Exception as e:  # noqa: BLE001 - never stops the edition
                run.log.warning("who they are skipped: %s", e)
        try:                                     # sentences over 35 words split at a safe clause boundary, by code
            from pipeline import written         # first; what's left goes to tighten's model pass (12-15, item 12)
            md, st["split"] = written.split_long(md)
            if st["split"]["split"]:
                run.log.info("  write: %d long sentence(s) split", st["split"]["split"])
        except Exception as e:  # noqa: BLE001 - never stops the edition
            run.log.warning("sentence split skipped: %s", e)
        if (cfg.get("analysis") or {}).get("tighten", True):
            try:                                 # long sentences split, over-used phrases varied; facts checked by code
                from pipeline import tighten
                md, st["tighten"] = tighten.apply(md, backends["critique"], run.log.info)
            except Exception as e:  # noqa: BLE001 - tightening never stops the edition
                run.log.warning("tighten skipped: %s", e)
        if (cfg.get("analysis") or {}).get("claim_check", False):
            try:                                 # each sentence against its own sources at write time (experiment
                from pipeline import claimcheck  # 12-17, docs/experiments/claimscheck-2026-12-17.md; off by default)
                md, cc = claimcheck.apply(md, srec.get("stories", []), claimcheck.corpus_fn(ROOT),
                                          backends["critique"], system, run.log.info)
                st["claim_check"] = {k: (len(v) if isinstance(v, list) else v) for k, v in cc.items()}
                claimcheck.save(ROOT, day, cc)   # Steven reviews each changed line in the takes email (F items)
            except Exception as e:  # noqa: BLE001 - never stops the edition
                run.log.warning("claim check skipped: %s", e)
        pv = {**meta["prompt_versions"], "cluster": cv, "merge": mv, "editorial": ev}
        tp = cfg.get("tuning_profile") or {}
        try:                                     # every figure traced to the sources it cites (fact review 2026-10-18)
            from pipeline import factcheck
            ids = [i for s_ in srec.get("stories", []) for i in s_.get("ids", [])]
            finder = factcheck_finder(cfg, ids, run.log)
            md, fc = factcheck.check(md, factcheck.corpus(ROOT, ids), find=finder)
            st["factcheck"] = {"checked": fc["checked"], "cut": fc["cut"][:20], "flagged": fc["flagged"][:20],
                               "sourced": fc["sourced"][:20], "searches": getattr(finder, "requests", 0)}
            for c in fc["sourced"]:
                run.log.info("fact check: found %s via %s (%s)", c["figure"], c["how"], c["url"])
            for c in fc["cut"]:
                run.log.warning("fact check: cut %s", c)
            for c in fc["flagged"]:
                run.log.info("fact check: flagged %s", c)
        except Exception as e:  # noqa: BLE001
            run.log.warning("fact check skipped: %s", e)
        try:                                     # a stated difference that doesn't add up is corrected before saving
            from pipeline import numbers
            md, st["number_fixes"] = numbers.fix(md)
            for f_ in st["number_fixes"]:
                run.log.info("number check: corrected %s", f_)
        except Exception as e:  # noqa: BLE001
            run.log.warning("number fix skipped: %s", e)
        try:                                     # the lines readers see first agree with the checked body (v0.1.14)
            from pipeline import consistency, factcheck
            ids = [i for s_ in srec.get("stories", []) for i in s_.get("ids", [])]
            md, hn = consistency.check_briefing(md, " ".join(factcheck.corpus(ROOT, ids)))
            earlier = {}
            for k in range(1, 15):
                f_ = ROOT / cfg["paths"]["briefings"] / f"{(dt.date.fromisoformat(day) - dt.timedelta(days=k)).isoformat()}.md"
                if f_.exists():
                    earlier[f_.stem] = f_.read_text("utf-8")
            xd = consistency.cross_day(md, earlier)
            se = consistency.same_edition(md)          # critic 12-19: lines that deny their own item; flag only
            st["consistency"] = {"dropped": hn[:20], "cross_day": xd[:10], "same_edition": se[:10]}
            for x_ in se:
                run.log.info("consistency: review: inside the edition (%s, item %s): %s: %s", x_["kind"], x_["item"],
                             x_["why"][:120], x_["line_b"][:120])
            for n_ in hn:
                run.log.warning("consistency: %s", n_)
            for x_ in xd:
                run.log.info("consistency: review: says %s wasn't disclosed, but %s gave it: %s", x_["term"],
                             x_["earlier_day"], x_["earlier"][:120])
        except Exception as e:  # noqa: BLE001
            run.log.warning("consistency check skipped: %s", e)
        try:                                     # links linted, then the word cap held on the text that is saved
            from pipeline import written         # (12-15, items 11-12: over 1,500 words on 13 of 14 days)
            md, st["cap"] = written.finish(md, int(acfg.get("max_words", 1500)), run.log.info,
                                           int(acfg.get("must_words", written.MUST_WORDS)))
            order = written.prune(order, srec, sel, st["cap"]["trimmed"])
        except Exception as e:  # noqa: BLE001 - never stops the edition
            run.log.warning("word cap skipped: %s", e)
        try:                                     # a Must read missing What happened or Sources is repaired or demoted
            from pipeline import selection as _sx
            md, st["must_integrity"] = _sx.repair_must(md, sel)
            for k_ in ("repaired", "demoted"):
                for x_ in st["must_integrity"][k_]:
                    run.log.info("must integrity: %s: %s", k_, x_)
        except Exception as e:  # noqa: BLE001 - never stops the edition
            run.log.warning("must integrity skipped: %s", e)
        try:                                     # chart of the day: a published chart on a top story (12-15)
            from pipeline import chartday
            md, st["chart_of_day"] = chartday.apply(ROOT, cfg, day, md, srec.get("stories", []), run.log.info)
        except Exception as e:  # noqa: BLE001 - a chart never stops the edition
            run.log.warning("chart of the day skipped: %s", e)
        if experiment:
            out = experiment_dir(cfg, day)
            out.mkdir(parents=True, exist_ok=True)
            f = out / f"{experiment}.md"
            f.write_text(stages.scrub_private(md)[0], "utf-8")
            stages.append_jsonl(ROOT / "data" / "experiments.jsonl", [{
                "day": day, "profile": experiment, "fingerprint": tp.get("fingerprint", ""), "run_id": run.run_id,
                "file": str(f.relative_to(ROOT)), "created": dt.datetime.now().isoformat(timespec="seconds"),
                "models": models, "prompt_versions": pv, "words": len(md.split()), "stories": srec}])
            st.update({"items": len(order), "file": str(f.relative_to(ROOT)), "words": len(md.split()),
                       "experiment": experiment})
        else:
            stages.append_jsonl(stories_dir / f"{day}.jsonl", [srec])
            st.update(save_briefing(run, cfg, day, md, order, entries, models, pv, briefings_log,
                                    {"format": "v2", "stories_file": f"data/stories/{day}.jsonl", "balance": balance,
                                     "link_hygiene": sel.get("link_hygiene"),
                                     "profile": tp.get("name", ""), "profile_fingerprint": tp.get("fingerprint", "")}))
        st["topline_bullets"] = len(ed.get("top_of_mind", []))
        st["model"] = "code"
        try:                                     # stated arithmetic and figures given two ways (pipeline/numbers.py)
            from pipeline import numbers
            st["number_issues"] = numbers.check(md)
            for i in st["number_issues"]:
                run.log.warning("number check: %s", i)
        except Exception as e:  # noqa: BLE001
            run.log.warning("number check skipped: %s", e)


def _align_with_deepdive(run, cfg: dict, day: str) -> None:
    """The briefing agrees with the day's deep dive and doesn't tell its story twice (consistency.align_deepdive),
    before the briefing audio is made. Never fails the edition."""
    import json as _json
    try:
        from pipeline import consistency, deepdive
        rec = deepdive.latest(ROOT, day) or {}
        if rec.get("status") not in ("written", "published"):
            return
        pf = ROOT / deepdive.DIR / f"{day}.parts.json"
        if not pf.exists():
            return
        parts = _json.loads(pf.read_text("utf-8")).get("parts", [])
        body = " ".join(str(t_) for n_, t_ in parts if n_ not in ("Opener", "Outro"))
        head = " ".join(str(x) for x in ((rec.get("pick") or {}).get("why_today", ""), rec.get("title", "")))
        bfile = ROOT / cfg["paths"]["briefings"] / f"{day}.md"
        md = bfile.read_text("utf-8")
        md2, notes, flags = consistency.align_deepdive(md, rec.get("title") or "", body, head)
        for n_ in notes:
            run.log.warning("deep-dive alignment: %s", n_)
        for f_ in flags:
            run.log.info("deep-dive alignment: review: %s", f_)
        if md2 != md:
            bfile.write_text(md2, "utf-8")
            (ROOT / cfg["paths"]["briefings"] / "versions" / f"{day}-{run.run_id}-aligned.md").write_text(md2, "utf-8")
        run.record["stages"].setdefault("write", {})["deepdive_alignment"] = {"changes": notes[:10], "review": flags[:10]}
    except Exception as e:  # noqa: BLE001
        run.log.warning("deep-dive alignment skipped: %s", e)


def make_audio(run, cfg: dict, day: str, experiment=None) -> None:
    """Stage 'audio': spoken script (LLM) + TTS + delivery. Never fails the briefing.
    experiment=<profile>: read and write briefings/experiments/<day>/<profile>.*, no delivery."""
    from pipeline import audio
    acfg = cfg.get("audio", {})
    if not acfg.get("enabled", True):
        run.skip("audio", "audio.enabled is false")
        return
    bdir = experiment_dir(cfg, day) if experiment else ROOT / cfg["paths"]["briefings"]
    stem = experiment or day
    md_file = bdir / f"{stem}.md"
    if not md_file.exists():
        run.skip("audio", "no briefing")
        return
    try:
        with run.stage("audio") as st:
            eng = audio.engine_from(cfg)
            eng.check()
            backend = llm.for_stage(cfg, "script")
            backend.check()
            persp = perspective.load(ROOT / cfg["paths"]["perspective"])
            system, _ = stages.system_prompt(persp.raw)
            md = md_file.read_text("utf-8")
            if not experiment:
                try:
                    from pipeline import deepdive
                    dd = deepdive.latest(ROOT, day)          # hand off only to a deep dive that is ready
                    if dd and dd.get("status") in ("written", "published"):
                        cfg = {**cfg, "audio": {**acfg, "_handoff": dd.get("title") or (dd.get("pick") or {}).get("topic", "")}}
                except Exception:  # noqa: BLE001
                    pass
            parts, sv, errs = audio.build_script(backend, md, system, cfg, run.log)
            if not parts:
                raise RuntimeError("no script sections produced")
            floor = audio.episode_floor(md, parts, errs)
            if floor and not experiment:              # 11-22 → 11-30: seven 40-second shells went to the feed
                _notify("News pipeline: no podcast today", floor[:200] + " Queue `remaster " + day + "` once Claude answers.")
                _alert(cfg, "episode", day=day, detail=floor)
                raise RuntimeError(floor)
            scrubbed = []
            pnames = stages.private_names()
            pallow = [n for n in pnames if n in md]            # names the briefing kept are published sources
            for i, (name, text) in enumerate(parts):
                text2, hits = stages.scrub_private(text, pnames, pallow)
                if hits:
                    scrubbed += hits
                    parts[i] = (name, text2)
            if scrubbed:
                run.log.warning("script: removed private name(s): %s", ", ".join(sorted(set(scrubbed))))
            if acfg.get("cold_open", True) and not experiment:
                cold = audio.cold_open(md)
                rep = audio.cold_open_repeats(cold, parts) if cold else []
                if rep:                                  # critic 12-19 #7: the intro opens on the same figures
                    run.log.info("script: cold open dropped, the intro repeats %s", ", ".join(rep))
                    cold = ""
                if cold:                                 # the show is named in the first seconds (Steven, 10-27)
                    parts.insert(0, ("Cold open", f"On today's AI Briefing. {cold}"))
            from pipeline import holiday
            parts = holiday.prefix_parts(parts, cfg, day)    # the spoken greeting, on a configured holiday
            title = audio.parse_briefing(md)["title"]
            voice = f"{eng.name}:{getattr(eng, 'voice', '')}"
            script = audio.script_markdown(title, parts, {"script_model": backend.label, "voice": voice})
            (bdir / f"{stem}.script.md").write_text(script, "utf-8")
            from pipeline import pronauto, speech
            if experiment:
                table = speech.load_table(ROOT)
                said, auto = [(name, speech.spoken(text, table))
                              for name, text in pronauto.rounded(cfg, parts, log=run.log.info)], []
            else:                                # words the voice would say wrong, fixed and verified before voicing
                said, auto = pronauto.finalize(ROOT, cfg, parts, day, log=run.log.info)
            table = speech.load_table(ROOT)
            odd = speech.lint(" ".join(t_ for _, t_ in said), table)
            if odd:
                run.log.info("pronunciation: check these in pronunciations.yaml: %s", ", ".join(odd))
            (bdir / f"{stem}.spoken.txt").write_text("\n\n".join(f"[{n}]\n{t}" for n, t in said) + "\n", "utf-8")
            mp3 = bdir / f"{stem}.mp3"
            from pipeline import sonic
            minutes = audio.render_mp3(eng, said, mp3, title, acfg.get("bitrate", "64k"), brand=sonic.for_audio(ROOT, cfg, day))
            if not experiment:
                from pipeline import episodes as eps
                v = eps.rebuilt(ROOT, day)
                if v > 1:
                    run.log.info("  audio: %s was already published; this is episode version %d (new GUID)", day, v)
            delivered = "experiment: not delivered" if experiment else audio.deliver(cfg, mp3, run.log)
            st.update({"minutes": round(minutes, 1), "words": sum(len(t.split()) for _, t in parts),
                       "voice": voice, "model": backend.label, "script_prompt": sv,
                       "mp3": str(mp3.relative_to(ROOT)), "delivered": delivered, "errors": errs[:10]})
            try:                             # 6.4-10 minutes: report and alert outside it, never block the send
                from pipeline import quality as _q
                st["length"] = _q.alert_length(cfg, day, round(minutes, 1), log=run.log.warning) or "ok"
            except Exception as e:  # noqa: BLE001
                run.log.warning("length check skipped: %s", e)
            if auto:
                st["pronunciation"] = [{"word": e["word"], "said": e["said"], "how": e["how"]} for e in auto]
            if errs or delivered.startswith("folder missing"):
                st["status"] = "partial"
    except Exception as e:  # noqa: BLE001 - the text briefing still stands
        run.log.warning("audio failed: %s", e)


def cmd_audio(cfg: dict, day: str = None) -> int:
    """(Re)build only the audio for a day: ./np audio [DAY]."""
    archive = Archive(ROOT, cfg["paths"])
    run = Run(archive, ROOT / cfg["paths"]["logs"], cfg)
    day = day or max((f.stem for f in (ROOT / cfg["paths"]["briefings"]).glob("????-??-??.md")), default=None)
    for s in ("fetch", "filter", "rank", "critique", "cluster", "editorial", "write"):
        run.skip(s, "audio only")
    make_audio(run, cfg, day)
    st = run.record["stages"].get("audio", {})
    status = "ok" if st.get("status") == "ok" else ("partial" if st.get("status") == "partial" else "error")
    run.finish(status)
    if cfg.get("archive", {}).get("git_commit", True):
        archive.git_commit(f"audio: {day} ({status})")
    print(f"Audio {day}: {st.get('status')} {st.get('minutes', '')} min, {st.get('delivered', st.get('error', ''))}")
    return 0 if status != "error" else 1




def cmd_hub(cfg: dict, argv: list) -> int:
    """./np hub status | push: AI Briefing's status on the public project hub (pipeline/hub.py)."""
    from pipeline import hub
    sub = (argv or ["status"])[0]
    try:
        if sub == "push":
            print(hub.push(ROOT, cfg))
            return 0
        b = hub.build(ROOT, cfg)
        print(b["files"][hub.ALLOW[0]], end="")
        print(f"(page {hub.ALLOW[1]}: {len(b['files'][hub.ALLOW[1]])} bytes; nothing pushed. To push: ./np hub push)")
        return 0
    except hub.HubExportError as e:
        print(f"Hub export refused: {e}")
        return 1


def cmd_dev(cfg: dict, argv: list) -> int:
    """./np dev setup: create the development checkout (pipeline/devenv.py). Run from production."""
    from pipeline import devenv
    try:
        if (argv or ["setup"])[0] == "setup":
            print(devenv.setup(ROOT, cfg))
            return 0
        print(cmd_dev.__doc__)
        return 2
    except devenv.DevError as e:
        print(f"Dev: {e}")
        return 1


def cmd_staging(cfg: dict, argv: list) -> int:
    """./np staging sync | run [DAY] [--email] [--force] | compare [DAY] | publish [setup] | reset | status (dev checkout)."""
    from pipeline import devenv, env
    sub, rest = (argv or ["status"])[0], (argv or [])[1:]
    try:
        if sub == "status":
            print(f"{'STAGING (dev checkout)' if env.staging(ROOT) else 'PRODUCTION'} · {ROOT}")
            return 0
        if sub == "sync":
            print(devenv.sync(ROOT, cfg))
            return 0
        if sub == "reset":
            print(devenv.reset(ROOT))
            return 0
        if sub == "publish":                     # the development preview: sgwoods.github.io/ai-briefing-staging/
            devenv._need_staging(ROOT)
            from pipeline import publish, site
            srepo = (cfg.get("publish") or {}).get("staging_repo") or "sgwoods/ai-briefing-staging"
            if "setup" in rest:
                print(publish.setup(ROOT, srepo))
                print("Then turn on Pages: GitHub repo Settings -> Pages -> Deploy from branch main, / (root)")
            # the preview carries the newest day's audio only: a full set of MP3s makes GitHub time out (HTTP 408)
            res = site.build(ROOT, site.staging_cfg(cfg), base_url=site.staging_site_url(cfg), audio_days=1)
            print(f"Built the preview: {res['days']} briefings, {res['audio']} MP3")
            print(publish.push(ROOT, ROOT / "site", srepo, f"Preview {dt.datetime.now():%Y-%m-%d %H:%M}", cfg,
                               staging_site=True))
            print(f"Development preview: {site.staging_site_url(cfg)}")
            return 0
        if sub == "compare":
            from pipeline import compare
            day = next((a for a in rest if not a.startswith("--")), "") or devenv.latest_day(ROOT)
            r = compare.write(ROOT, devenv.production_root(ROOT), day, cfg=cfg)
            print(r["summary"])
            print(f"Full report: {r['file']}")
            return 0 if not r["review"] else 3
        if sub == "run":
            devenv._need_staging(ROOT)
            devenv.check_window("--force" in rest)
            day = next((a for a in rest if not a.startswith("--")), "") or devenv.latest_day(ROOT)
            print(f"Staging run: rebuilding {day} with the dev code (outbound off)")
            code = cmd_run(cfg, rebrief_day=day, commit=False)
            if "--deepdive" in rest:                 # the soak covers the deep dive too (2026-10-31): same topic as production
                from pipeline import deepdive
                prod_dd = next((r for r in reversed(deepdive.records(devenv.production_root(ROOT)))
                                if r.get("day") == day and r.get("status") in ("published", "written")), None)
                if prod_dd and (prod_dd.get("pick") or {}).get("topic"):
                    print(f"Staging deep dive: {prod_dd['pick']['topic']}")
                    try:
                        dd = deepdive.run(ROOT, cfg, day, print, topic=prod_dd["pick"]["topic"], force=True, tts=False)
                        print(f"Staging deep dive: {dd.get('status')} {dd.get('reason', '')}".strip())
                    except Exception as e:  # noqa: BLE001
                        print(f"Staging deep dive failed: {type(e).__name__}: {e}"[:300])
                else:
                    print("Staging deep dive: production has none for this day")
            from pipeline import site
            res = site.build(ROOT, site.staging_cfg(cfg), base_url=site.staging_site_url(cfg), audio_days=1)
            print(f"Built the development preview in site/: {res['days']} briefings. Publish it: ./np staging publish")
            if "--email" in rest:
                from pipeline import mailer
                print(mailer.send_day(ROOT, cfg, day, to=(cfg.get("email") or {}).get("test_to") or _owner()["account"],
                                      force=True))
            return code
    except devenv.DevError as e:
        print(f"Staging: {e}")
        return 1
    print(cmd_staging.__doc__)
    return 2


def cmd_release(cfg: dict, argv: list, rollback: bool = False) -> int:
    """./np release VERSION "reviewed: ..." [--force] | ./np rollback "reviewed: ...": promote dev to production,
    or return to the previous release (pipeline/releaser.py). Then the public code, backup and hub status."""
    from pipeline import releaser
    force = "--force" in argv
    argv = [a for a in argv if a != "--force"]
    try:
        if rollback:
            r = releaser.rollback(ROOT, cfg, " ".join(argv).strip())
            print(f"Rolled back: v{r['previous']} -> v{r['version']} (commit {r['commit']})")
        else:
            if not argv:
                print(cmd_release.__doc__)
                return 2
            r = releaser.promote(ROOT, cfg, argv[0], " ".join(argv[1:]).strip(), force=force)
            print(f"Released v{r['version']} (was v{r['previous']}, commit {r['commit']})")
            try:                                          # what the weekly docs refresh picks up
                from pipeline import docs
                rep = docs.impact(ROOT, f"v{r['previous']}", "HEAD") if r.get("previous") else None
                if rep:
                    docs.save_impact(ROOT, rep, r["version"])
                    print(docs.impact_line(rep))
            except Exception as e:  # noqa: BLE001
                print(f"docs impact skipped: {e}"[:200])
    except releaser.ReleaseError as e:
        print(f"Release: {e}")
        return 1
    from pipeline import publish
    try:
        print("backup:", publish.backup_push(ROOT, cfg))
    except Exception as e:  # noqa: BLE001
        print(f"backup push failed: {e}"[:300])
    try:
        from pipeline import hub
        print(hub.push(ROOT, cfg))
    except Exception as e:  # noqa: BLE001
        print(f"hub export skipped: {e}"[:400])
    print("Tomorrow's run is the canary. If it fails: ./np rollback \"reviewed: <why>\"")
    return 0


def cmd_correct(cfg: dict, argv: list) -> int:
    """./np correct DAY "what changed": record a hand edit to a shipped edition (briefing or deep dive) as a
    correction. The note is shown on the day page and the deep-dive page; the next publish carries it."""
    from pipeline import env, shipped
    if len(argv) < 2 or not " ".join(argv[1:]).strip():
        print(cmd_correct.__doc__)
        return 2
    day, note = argv[0], " ".join(argv[1:]).strip()
    if env.staging(ROOT):
        print("corrections are made in production")
        return 1
    if not shipped.is_shipped(ROOT, day):
        print(f"{day} hasn't shipped: edit it freely, no correction needed")
        return 1
    print("correction recorded:", shipped.correct(ROOT, day, note)["note"])
    if cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"correction {day}: {note[:60]}",
                                                            paths=("briefings", shipped.FILE, shipped.CORRECTIONS)))
    print("Publish it: ./np publish")
    return 0


def cmd_remaster(cfg: dict, day: str) -> int:
    """./np remaster DAY: rebuild DAY's podcast in the current style (deep dive re-recorded with the current opener and
    sign-off, briefing audio rebuilt with the hand-off, one combined episode), then publish. No email is re-sent."""
    from pipeline import deepdive
    dd = deepdive.latest(ROOT, day)
    if dd and dd.get("status") == "published":
        deepdive.revoice(ROOT, cfg, day)
    code = cmd_audio(cfg, day)                   # make_audio hands off to a published deep dive
    if code:
        return code
    try:                                         # Steven's published takes go back into the rebuilt briefing audio
        from pipeline import takes                # (2026-11-01: remasters of 10-30, 10-31, 11-01 had dropped them)
        print(takes.revoice(ROOT, cfg, day, takes.state(ROOT, day), log=print))
    except Exception as e:  # noqa: BLE001
        print(f"takes not re-voiced: {e}")
        return 1
    if (deepdive.latest(ROOT, day) or {}).get("status") == "published":
        deepdive.make_podcast(ROOT, cfg, day)
    if cfg.get("archive", {}).get("git_commit", True):
        Archive(ROOT, cfg["paths"]).git_commit(f"remaster {day}", paths=(deepdive.DIR, deepdive.LOG, "data/episodes.json"))
    return cmd_publish(cfg)


def cmd_script_preview(cfg: dict, argv: list) -> int:
    """./np script-preview DAY [tts]: write DAY's audio script with the current settings to
    briefings/experiments/DAY/script-preview.{script.md,spoken.txt} (+ .mp3 with tts). Nothing real is touched:
    no delivery, no publish, no commit."""
    import logging
    from pipeline import audio, speech
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    log = logging.getLogger("script")
    day = argv[0] if argv else max((f.stem for f in (ROOT / cfg["paths"]["briefings"]).glob("????-??-??.md")), default="")
    md = (ROOT / cfg["paths"]["briefings"] / f"{day}.md").read_text("utf-8")
    backend = llm.for_stage(cfg, "script")
    backend.check()
    system, _ = stages.system_prompt(perspective.load(ROOT / cfg["paths"]["perspective"]).raw)
    parts, version, errs = audio.build_script(backend, md, system, cfg, log)
    pnames = stages.private_names()
    parts = [(n, stages.scrub_private(t, pnames, [x for x in pnames if x in md])[0]) for n, t in parts]
    out = experiment_dir(cfg, day)
    out.mkdir(parents=True, exist_ok=True)
    title = audio.parse_briefing(md)["title"]
    (out / "script-preview.script.md").write_text(
        audio.script_markdown(title, parts, {"script_model": backend.label, "voice": "preview"}), "utf-8")
    table = speech.load_table(ROOT)
    from pipeline import pronauto
    said = [(n, speech.spoken(t, table)) for n, t in pronauto.rounded(cfg, parts)]
    (out / "script-preview.spoken.txt").write_text("\n\n".join(f"[{n}]\n{t}" for n, t in said) + "\n", "utf-8")
    words = sum(len(t.split()) for _, t in parts)
    print(f"script: {len(parts)} sections, {words} words (~{words / audio.WPM:.1f} min), prompt {version}")
    for e in errs:
        print("  " + e)
    if "tts" in argv[1:]:
        eng = audio.engine_from(cfg)
        eng.check()
        mins = audio.render_mp3(eng, said, out / "script-preview.mp3", title, cfg.get("audio", {}).get("bitrate", "64k"))
        print(f"audio: {mins:.1f} min -> {(out / 'script-preview.mp3').relative_to(ROOT)}")
    print(f"written to {out.relative_to(ROOT)}/script-preview.*")
    return 0 if not errs else 1


def cmd_release_check(cfg: dict, argv: list) -> int:
    """./np release-check [live] | approve "what you reviewed" | install-hooks"""
    from pipeline import release
    argv = [a.lstrip("-") if a in ("--live", "--approve", "--install-hooks") else a for a in argv]
    if "install-hooks" in argv:
        print("git hooks installed: " + ", ".join(release.install_hooks(ROOT)))
        return 0
    if "require" in argv:                        # the pre-push hook: fast when this code already passed
        try:
            release.require(ROOT, cfg, "git push")
            return 0
        except release.ReleaseBlocked as e:
            print(e)
            return 1
    if "approve" in argv:
        i = argv.index("approve")
        note = " ".join(argv[i + 1:]).strip()
        try:
            rec = release.approve(ROOT, cfg, note)
        except release.ReleaseBlocked as e:
            print(e)
            return 1
        if cfg.get("archive", {}).get("git_commit", True):
            print("git:", Archive(ROOT, cfg["paths"]).git_commit("security: release approval", paths=(release.APPROVALS,)))
        if rec["passed"]:                        # a morning held back by the gate goes out as soon as it's approved
            from pipeline.archive import read_jsonl
            today = dt.date.today().isoformat()
            built = any(r.get("day") == today and not r.get("experiment")
                        and (r.get("stages", {}).get("write") or {}).get("status") == "ok"
                        for r in read_jsonl(ROOT / cfg["paths"]["runs"]))
            if built and _daily_pids():          # 12-24: a second publish and email beside the daily run
                print("Today's daily run is still going (it publishes and emails when it finishes): "
                      "the approval is recorded; nothing is sent from here.")
            elif built:
                print("Today's edition is built; sending anything the gate held back...")
                _retry_outbound(cfg, today)
        return 0 if rec["passed"] else 1
    rec = release.run(ROOT, cfg, live="live" in argv)
    return 0 if rec["passed"] else 1


def _runner_verify(cfg: dict) -> int:
    """After a run-queue job: what's running, tagged and guarded now (read only)."""
    import json as _json
    import subprocess as _sp
    from pipeline import release, releaser
    from pipeline.version import full
    env = releaser._clean_env()
    tag = _sp.run(["git", "describe", "--tags", "--abbrev=0"], cwd=ROOT, capture_output=True, text=True, env=env).stdout.strip()
    print(f"VERSION v{full(ROOT)} · latest tag {tag or '-'}" + ("" if tag == f"v{full(ROOT)}" else "  (VERSION and tag differ)"))
    hook = ROOT / ".git" / "hooks" / "pre-push"
    hook_ok = hook.exists() and "release-check require" in hook.read_text("utf-8", errors="replace")
    print(f"pre-push hook: {'fast gate (release-check require)' if hook_ok else 'OLD or missing: ./np release-check install-hooks'}")
    fp, sfp = release.fingerprint(release.CODE, ROOT), release.fingerprint(release.SENSITIVE, ROOT)
    ok, detail = release.check_approval(ROOT)
    print(f"gate: code {fp} {'passed before' if release.passed_before(ROOT, fp, sfp) else 'not yet passed'} · {detail}")
    dirty = _sp.run(["git", "status", "--porcelain", "--", *releaser.CODE_PATHS], cwd=ROOT, capture_output=True,
                    text=True, env=env).stdout.strip()
    print("production code: " + ("clean (matches the release)" if not dirty else "CHANGED outside a release:\n" + dirty[:400]))
    try:
        from pipeline import shipped
        led = _json.loads((ROOT / shipped.FILE).read_text("utf-8"))
        days = sorted(led.get("days", led) if isinstance(led, dict) else [])
        if days:
            print(f"shipped editions: {len(days)} (latest {days[-1]})")
    except (OSError, ValueError, TypeError):
        pass
    return 0 if hook_ok and ok and not dirty else 1


def _release_slot(cfg: dict):
    """config release.slot ("13:00", the daily batched ship; Steven 2026-10-30). "off" turns the lane rules off."""
    v = str(((cfg.get("release") or {}).get("slot")) or "13:00")
    if v.lower() == "off":
        return None
    import datetime as _dt
    return _dt.time.fromisoformat(v)


def _runner_summary(cfg: dict, job: dict) -> str:
    """What the approval dialog shows: the commits and files a release brings, or the note."""
    import subprocess as _sp
    from pipeline import releaser
    env = releaser._clean_env()
    lines = []
    if job["recipe"] in ("ship", "release"):
        g = lambda *a: _sp.run(["git", *a], cwd=ROOT, capture_output=True, text=True, env=env).stdout.strip()  # noqa: E731
        n = len([x for x in g("log", "--oneline", "HEAD..dev").splitlines() if x])
        lines.append(f"{n} commit(s) from dev · {g('diff', '--shortstat', 'HEAD', 'dev') or 'no file changes'}")
        try:
            from pipeline import docs
            lines.append(docs.impact_line(docs.impact(ROOT, "HEAD", "dev")))
        except Exception:  # noqa: BLE001
            pass
        ch = g("show", "dev:CHANGELOG.md")
        v = job["args"].get("version", "")
        if f"## v{v}" in ch:
            sec = ch.split(f"## v{v}", 1)[1].split("\n## ", 1)[0].strip().splitlines()[1:6]
            lines += [x[:160] for x in sec]
    if job["recipe"] == "ship":
        lines.insert(0, "FIX lane: something is broken" if job["args"].get("lane") == "fix" else "Daily release slot")
        try:                                         # the soak: today's edition with the dev code vs production
            dev = ROOT.parent / "news-pipeline-dev"
            rep = sorted((dev / "logs").glob("compare-*.md"))[-1].read_text("utf-8")
            verdict = next((x.strip("* ") for x in rep.splitlines() if x.startswith("**")), "")
            lines.insert(1, f"Soak on today's edition: {verdict}")
        except Exception:  # noqa: BLE001
            pass
        if job["args"].get("accept"):
            lines.append("Compare flags accepted: " + job["args"]["accept"])
    if job["args"].get("note"):
        lines.append("Note: " + job["args"]["note"])
    if job.get("chat_approval"):
        lines.append("In chat: " + job["chat_approval"][:200])
    return "\n".join(lines)


def _follow_through(cfg: dict, argv: list) -> int:
    """After a release, under the same Approve (v0.2.13): the public code export, and the mail script when the live
    copy differs from the release. Each part reports; a failure here doesn't undo the release."""
    code = 0
    try:
        from pipeline import clasp
        st = clasp.status(ROOT, cfg)
        if st.get("matches") is False:
            print("Mail script differs from the release: deploying...")
            code |= cmd_mailer(cfg, ["deploy"])
        else:
            print(f"Mail script: {'matches the release' if st.get('matches') else 'not checked (' + str(st.get('error') or 'clasp not set up') + ')'}")
    except Exception as e:  # noqa: BLE001
        print(f"mail script check skipped: {e}"[:200])
        code |= 1
    try:                                         # the dashboard runs the released code (11-01: it kept a 3-day-old
        from pipeline import service             # process and every page with the new header failed)
        print("Dashboard: " + (service.kick("dashboard", kill=True) if service.loaded("dashboard") else "not loaded"))
    except Exception as e:  # noqa: BLE001
        print(f"dashboard restart skipped: {e}"[:200])
    return code


def _drive_tick(cfg: dict) -> None:
    """Every 20 minutes: if Steven edited today's Docs (his takes), or replied with a take after the send (until
    takes.late_until), queue a takes-sync job (auto tier) that applies them and re-publishes. Only after today's edition is out, and never twice for the same edit."""
    try:
        from pipeline import drivedocs, runner
        from pipeline.mailer import sent_days
        if not (cfg.get("drive") or {}).get("sync_takes", True) or not drivedocs.sync_due(ROOT):
            return
        day = dt.date.today().isoformat()
        if day not in sent_days(ROOT):
            drivedocs.mark_sync(ROOT, False)
            return
        changed = drivedocs.pending_edits(ROOT, cfg, day, log=lambda *a: None)
        drivedocs.mark_sync(ROOT, changed)
        if not changed:                          # a late email or site take (the 06:30 send, 12-15) syncs the same way
            from pipeline import takes as _takes
            changed = _takes.late_new(ROOT, cfg, day)
        if changed and not any(f"takes-sync" in p.name for p in
                               list(runner.qdir(ROOT, "pending").glob("*.json")) + list(runner.qdir(ROOT, "waiting").glob("*.json"))):
            jid = f"{dt.datetime.now():%Y%m%d-%H%M}-takes-sync"
            runner._write(runner.qdir(ROOT, "pending") / f"{jid}.json",
                          {"id": jid, "recipe": "takes-sync", "args": {"day": day}, "queued_by": "Drive sync",
                           "queued_at": dt.datetime.now().isoformat(timespec="seconds")})
            print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} Drive: your edited takes for {day} queued ({jid})")
    except Exception as e:  # noqa: BLE001 - the tick never fails on this
        print(f"drive sync skipped: {e}"[:160])


def cmd_agents(argv: list) -> int:
    """./np agents list | start NAME "goal" [category] [kind] | stop NAME ["result"]: who is working on what and why,
    for the situation room (Steven, 12-20: "if a run is ongoing with parallel agents or swarm or whatever")."""
    from pipeline import room
    sub = argv[0] if argv else "list"
    if sub == "start" and len(argv) >= 3:
        a = room.start(ROOT, argv[1], argv[2], kind=argv[4] if len(argv) > 4 else "agent",
                       category=argv[3] if len(argv) > 3 else "", where=os.getcwd())
        print(f"agent {a['name']}: {a['goal']}")
        return 0
    if sub == "stop" and len(argv) >= 2:
        print("stopped" if room.stop(ROOT, argv[1], argv[2] if len(argv) > 2 else "") else f"no running agent {argv[1]}")
        return 0
    for a in room.load_agents(ROOT):
        print(f"{a.get('status'):8} {a.get('started', '')[5:16]}  {a.get('name')}: {a.get('goal')}"
              + (f" -> {a['result']}" if a.get("result") else ""))
    return 0


def cmd_runner(cfg: dict, argv: list) -> int:
    """./np runner status | tick | approve ID | reject ID | install | remove: the run queue (pipeline/runner.py).
    Claude queues jobs (data/queue/pending/); this Mac runs them; mac-tier jobs wait for Approve in a dialog."""
    import json as _json
    from pipeline import devenv, runner, service
    from pipeline.releaser import run_in_progress
    sub, rest = (argv or ["status"])[0], (argv or [])[1:]
    def _rehearsal_record(a):
        print("rehearsal passed:", runner.record_rehearsal(ROOT, devenv.dev_path(ROOT, cfg)))
        try:                                     # then unshipped work off the Mac (12-15); never fails the rehearsal
            from pipeline import publish
            print("backup dev:", publish.backup_dev(ROOT, cfg))
        except Exception as e:  # noqa: BLE001
            print(f"backup dev skipped: {e}"[:300])
        return 0
    local = {"rehearsal-record": _rehearsal_record,
             "wake-schedule": lambda a: _wake_schedule(cfg),
             "verify": lambda a: _runner_verify(cfg),
             "release": lambda a: cmd_release(cfg, a),
             "rollback": lambda a: cmd_release(cfg, a, rollback=True),
             "approve": lambda a: cmd_release_check(cfg, ["approve", *a]),
             "install-hooks": lambda a: cmd_release_check(cfg, ["install-hooks"]),
             "deploy-mailer": lambda a: cmd_mailer(cfg, ["deploy"])}
    local["follow-through"] = lambda a: _follow_through(cfg, a)
    local["phone-setup"] = lambda a: (print("phone approvals:", runner.set_phone_secret()) or 0)
    local["ntfy-setup"] = lambda a: (print("phone notifications:", ntfy.setup()) or 0)
    local["slack-setup"] = lambda a: (print("slack posts:", __import__("pipeline.slackpost", fromlist=["x"]).set_token()) or 0)
    local["jev-setup"] = lambda a: (print("jev:", __import__("pipeline.jev", fromlist=["x"]).set_key()) or 0)
    from pipeline import ntfy
    from pipeline.mailer import sent_days
    phone = None
    if sys.platform == "darwin" and ntfy.enabled() and (cfg.get("approvals") or {}).get("ntfy", True):
        phone = runner.Phone(send=ntfy.send_approval, poll=ntfy.poll, kind="ntfy")
    elif sys.platform == "darwin" and (cfg.get("approvals") or {}).get("phone", True) and runner.phone_secret():
        from pipeline import mailer as _ml
        phone = runner.Phone(
            send=lambda jid, n, title, summ: bool(_ml.call(cfg, "approvalmail", j=jid, n=n, title=title,
                                                           summary=summ).get("ok")),
            poll=lambda ids: _ml.call(cfg, "getapprovals", ids=",".join(ids)).get("approvals") or {},
            secret=runner.phone_secret)
    def notify(title, text, sound=False):
        runner.notify_mac(title, text, sound)
        if not title.startswith("approval waiting"):              # the approval itself is the ntfy message
            ntfy.notify(cfg, f"AI Briefing · {title}", text)
    from pipeline import clock as _clock          # the queue's windows follow the schedule's zone too (11-23)
    r = runner.Runner(ROOT, devenv.dev_path(ROOT, cfg), local, busy=lambda: run_in_progress(ROOT), slot=_release_slot(cfg),
                      now=lambda: _clock.now(cfg),
                      summary=lambda job: _runner_summary(cfg, job), notify=notify,
                      sent_today=lambda: dt.date.today().isoformat() in sent_days(ROOT),
                      key=runner.approval_key if sys.platform == "darwin" else None, phone=phone)
    if sub == "tick":
        import signal                                    # 11-20: a tick that hung on the network froze the queue for
        tick_cap = int((cfg.get("runner") or {}).get("tick_max_minutes", 20))   # 10+ min: launchd starts no second
        # instance while one is alive. A tick that does no job work exits in seconds; one running a job may take
        # long (a ship ~25 min), so the cap applies only until a job starts (the Runner clears it).

        def _too_long(signum, frame):
            print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} tick: no job started after {tick_cap} min; giving up this tick")
            sys.stdout.flush()
            os._exit(124)
        if hasattr(signal, "SIGALRM"):
            signal.signal(signal.SIGALRM, _too_long)
            signal.alarm(tick_cap * 60)
            r.on_job_start = lambda: signal.alarm(0)
        for line in r.tick():
            print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {line}")
        _drive_tick(cfg)
        return 0
    if sub == "install":
        print(service.install("runner", ROOT, cfg))
        return 0
    if sub == "remove":
        print(service.remove("runner"))
        return 0
    if sub == "window":                                  # ./np release-window open "why" | close | status (12-19)
        w = r.window(any_state=True)
        act = rest[0] if rest else "status"
        if act == "open":
            why = " ".join(rest[1:]).strip()
            if not why:
                print('./np release-window open "why": say what the window is for')
                return 1
            if r.window():
                print(f"a release window is already open until {runner.WINDOW_END:%H:%M}")
                return 0
            p = runner.enqueue(ROOT, "release-window", {"reason": why}, queued_by="terminal")
            print(f"queued {p.stem}: tap Approve on your phone or in the Mac dialog to open it "
                  f"(until {runner.WINDOW_END:%H:%M}, up to {runner.WINDOW_SHIPS} ships)")
            return 0
        if act == "close":
            print("release window closed" if r.close_window() else "no open release window")
            return 0
        if not w:
            print('no release window today: ./np release-window open "why" (you approve it with a tap)')
            return 0
        ships = r.window_ships(w)
        state = "open" if r.window() else "closed"
        print(f"release window {state}: opened {w['opened'][11:16]}, until {w['until']}, {len(ships)} of "
              f"{w['ships']} ships used; why: {w['reason']}")
        for j in ships:
            print(f"  {str(j.get('ended') or '')[11:16]} {j.get('args', {}).get('version', '')}")
        if r.window():
            print("next ship:", runner.Runner._window_defer(r, {"id": "", "recipe": "ship", "args": {}}, w) or "can go")
        return 0
    if sub in ("approve", "reject") and rest:
        from pipeline.presence import confirmed
        p = runner.qdir(ROOT, "waiting") / f"{rest[0]}.json"
        if not p.exists():
            print(f"no waiting job {rest[0]}: ./np runner status")
            return 1
        if sub == "reject":
            job = _json.loads(p.read_text("utf-8"))
            runner._finish(ROOT, p, job, "rejected", "rejected in Terminal")
            print(f"{rest[0]}: rejected")
            return 0
        import sys as _sys
        if not (_sys.stdin is not None and _sys.stdin.isatty() and confirmed()):
            print("approve needs you at a terminal (or click Approve in the dialog)")
            return 1
        print(f"{rest[0]}: {r.run_job(p, terminal=True)}")
        return 0
    s = runner.qdir(ROOT, "pending").parent / "status.json"
    runner._status(ROOT)
    st = _json.loads(s.read_text("utf-8"))
    print(f"service: {'loaded' if service.loaded('runner') else 'not installed: ./np runner install'}")
    print(f"pending: {', '.join(st['pending']) or '-'}")
    print(f"waiting for Approve: {', '.join(st['waiting']) or '-'}")
    for j in st["last"]:
        print(f"  {j['ended']}  {j['id']}  {j['status']}  {j.get('detail') or ''}")
    return 0


def cmd_consistency(cfg: dict, argv: list) -> int:
    """./np consistency [DAY|all]: dry run of the first-lines checks (day in brief, Top of mind, Agenda roles,
    deep-dive summaries), the cross-day check and the same-edition check over published editions. Nothing is edited."""
    from pipeline import consistency
    days = None if not argv or argv[0] == "all" else [a for a in argv if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)]
    r = consistency.audit(ROOT, days)
    n = 0
    for d in r["days"]:
        for h in d["header"]:
            print(f"{d['day']}  CHANGE  {h}")
            n += 1
        for h in d["roles"]:
            print(f"{d['day']}  ROLE    unsourced role in an Agenda line: {h}")
            n += 1
        for x in d["cross_day"]:
            print(f"{d['day']}  REVIEW  says {x['term']} wasn't disclosed; {x['earlier_day']} gave it: {x['earlier'][:120]}")
            n += 1
        for x in d.get("same_edition", []):
            print(f"{d['day']}  REVIEW  inside the edition, item {x['item']} ({x['where']}): {x['why'][:100]}: "
                  f"{x['line_b'][:120]}")
            n += 1
    for d in r["deepdives"]:
        for h in d["header"]:
            print(f"{d['day']}  DEEP DIVE  {h}")
            n += 1
    print(f"Checked {len(r['days'])} editions and {len(r['deepdives'])} deep dives: {n} finding(s). Nothing edited; "
          f"to fix a shipped edition, edit it and ./np correct DAY \"what changed\".")
    return 0


def cmd_takes(cfg: dict, argv: list) -> int:
    """./np takes status | email | preview | done | test | check | apply [DAY]: Steven's takes (pipeline/takes.py).
    test sends the takes email marked [TEST]; check shows what would publish now; apply saves them (then publish).
    preview prints the takes email and what replies so far would publish; done releases a held edition now."""
    from pipeline import takes
    sub = (argv or ["status"])[0]
    day = next((a for a in argv[1:] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), dt.date.today().isoformat())
    if sub == "done":
        print(takes.release_now(ROOT, day))
        return 0
    if sub == "test":
        print(takes.send_test(ROOT, cfg, day))
        return 0
    if sub == "check":
        r = takes.check(ROOT, cfg, day, print)
        print(f"{day}: {r['rows']} submission(s){' · done' if r['done'] else ''}")
        for x in r["takes"]:
            print(f"  {x['slot']} ({x['from']}): {'HELD (' + '; '.join(x['held']) + ') ' if x['held'] else ''}{x['text'][:200]}")
        if not r["takes"]:
            print("  no takes yet")
        return 0
    if sub == "apply":
        st = takes.apply_day(ROOT, cfg, day, print)
        print(f"{day}: {len(st.get('published', []))} take(s) saved, {len(st.get('held', []))} held")
        for x in st.get("published", []):
            print(f"  {x['slot']} ({x['from']}): {x['text'][:160]}")
        if cfg.get("archive", {}).get("git_commit", True):
            print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"takes {day}: applied", paths=(takes.DIR, "data/commentary")))
        return 0
    if sub == "email":
        m = takes.build_email(ROOT, cfg, day)
        print(m["subject"] + "\n\n" + m["text"])
        return 0
    if sub == "preview":
        replies = takes.fetch_replies(ROOT, cfg, day, print)
        merged = {}
        for r in replies:
            merged.update(r["takes"])
        merged = {**takes.slack_takes(ROOT, day, takes.slots(ROOT, day)), **merged}
        for k, v in sorted(merged.items()):
            why = takes.problems(v, cfg)
            print(f"{k}: {'HELD (' + '; '.join(why) + ')' if why else 'ok'}: {v[:160]}")
        print(f"{len(replies)} reply(ies); nothing saved (dry run)")
        return 0
    st = takes.state(ROOT, day)
    c = takes.tcfg(cfg)
    print(f"takes: {'on' if c['enabled'] else 'off'} · cutoff {c['cutoff']} · {day}: "
          f"{'WAITING' if takes.waiting(ROOT, day) else ('released ' + st['released_at'][11:16] if st.get('released_at') else 'not started')}"
          f" · email {'sent ' + st['emailed_at'][11:16] if st.get('emailed_at') else 'not sent'}")
    for x in st.get("published", []):
        print(f"  published {x['slot']} ({x['from']}): {x['text'][:120]}")
    for x in st.get("held", []):
        print(f"  HELD {x['slot']}: {'; '.join(x['why'])}")
    return 0


def cmd_minicritic(cfg: dict, argv: list) -> int:
    """./np minicritic [DAY] [--calibrate [--per-week N]] [--noise [N]]: the daily mini-critic (pipeline/minicritic.py).
    Local model only (no claude -p); DAY defaults to the latest edition. --calibrate scores editions of the weekly
    critic's weeks and fits the per-characteristic correction; --noise scores DAY again N times (default 3)."""
    from pipeline import minicritic
    day = next((a for a in argv if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), "")
    if not day:
        days = sorted(f.stem for f in (ROOT / cfg["paths"]["briefings"]).glob("????-??-??.md"))
        day = days[-1] if days else ""
    try:
        if "--calibrate" in argv:
            per = int(argv[argv.index("--per-week") + 1]) if "--per-week" in argv else 2
            cal = minicritic.calibrate(ROOT, cfg, ROOT, per_week=per, log=print)
            print(minicritic.table(cal))
            return 0
        if "--noise" in argv:
            n = next((int(a) for a in argv[argv.index("--noise") + 1:] if a.isdigit()), 3)
            rec = minicritic.noise(ROOT, cfg, day, runs=n, log=print)
            print(f"Noise on {day}: overalls {rec['overalls']}, sd {rec['overall_sd']}, range {rec['overall_range']}")
            return 0
        r = minicritic.score(ROOT, cfg, day, log=print)
        if r.get("status") != "ok":
            print(f"Mini-critic {day}: {r.get('status')} {r.get('error', '')}")
            return 1
        print(f"Mini-critic {day}: overall {r['overall']} (written {r['written']['overall']}, podcast "
              f"{r['podcast']['overall']}) in {r['seconds']}s, noise about {r['noise']}")
        for k, lab, w in [(k, l, w) for k, l, w in minicritic.DIMS]:
            print(f"  {lab:<26} {r['scores'].get(k, '-'):>5}  {r['written']['reasons'].get(k, '')[:110]}")
        return 0
    except Exception as e:  # noqa: BLE001
        print(f"Mini-critic: {type(e).__name__}: {e}")
        return 1


def _minicritic_after_send(cfg: dict, day: str) -> None:
    """Morning: score the production edition just sent, in a detached process (the local model takes a few minutes
    and must not hold up the rest of the morning). Never in staging or tests; never fails the run."""
    try:
        from pipeline import env
        if os.environ.get("NP_TESTING") or env.staging(ROOT) or (cfg.get("minicritic") or {}).get("enabled") is False:
            return
        import subprocess
        subprocess.Popen([str(ROOT / "np"), "minicritic", day], cwd=ROOT, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        print(f"Mini-critic: scoring {day} in the background (local model)")
    except Exception as e:  # noqa: BLE001
        print(f"mini-critic skipped: {e}")


def cmd_critic(cfg: dict, argv: list) -> int:
    """./np critic preview [DATE] | email [DATE] | list: the weekly critic email (pipeline/critic.py)."""
    from pipeline import critic
    sub = (argv or ["preview"])[0]
    date = next((a for a in argv[1:] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), None)
    try:
        if sub == "list":
            for w in critic.history(ROOT):
                print(f"{w['date']}  us {w['ours']['overall']:.1f}  ({len(w.get('shows', []))} shows rated)")
            return 0
        if sub == "email":
            print(critic.send(ROOT, cfg, date))
            return 0
        print(critic.render(ROOT, date)["text"])
        return 0
    except Exception as e:  # noqa: BLE001
        print(f"Critic: {e}")
        return 1


def cmd_listen(cfg: dict, argv: list) -> int:
    """./np audio-check [DAY]: transcribe DAY's episode from the public podcast feed and compare it with its script.
    (./np listen is older: it plays the day's MP3 on this Mac.)"""
    day = next((a for a in argv if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), dt.date.today().isoformat())
    return 0 if _listen_check(cfg, day, alert=False).get("ok") else 1


def _listen_check(cfg: dict, day: str, alert: bool = True) -> dict:
    """The as-published check (pipeline/listen.py). Never fails the run; one alert when a section is missing."""
    try:
        from pipeline import listen
        res = listen.check(ROOT, cfg, day, log=print)
    except ImportError:
        print("listen check skipped: mlx-whisper isn't installed (run-queue job setup installs it)")
        return {}
    except Exception as e:  # noqa: BLE001
        print(f"listen check skipped: {type(e).__name__}: {e}"[:200])
        return {}
    if res.get("missing") and alert:
        _alert(cfg, "audio", day=day, detail="Not heard on two passes (share of the section's words found, and where "
               "in the episode to listen): " + "; ".join(
                   f"{r['section']} {int(r['coverage'] * 100)}%" + (f" at {r['window']}" if r.get("window") else "")
                   for r in res["sections"] if r["flag"]))
    if cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"listen check {day}", paths=("data/transcripts",)))
    return res


def _llm_for(cfg: dict, stage: str):
    from pipeline import llm, perspective
    system, _ = stages.system_prompt(perspective.load(ROOT / cfg["paths"]["perspective"]).raw)
    return llm.for_stage(cfg, stage), system


def _presend_check(run, cfg: dict, day: str) -> dict:
    """The pre-send fact check (pipeline/audit.presend; Steven 2026-10-30): every factual claim of the draft against
    its sources, wrong lines rewritten before the audio, the takes email and the send. Never fails the run."""
    try:
        from pipeline import audit
        backend, system = _llm_for(cfg, "critique")
        from pipeline import llm as _llm
        judge = _llm.for_stage(cfg, "judge2")            # a second model re-checks what the first rewrote
        try:
            from pipeline import factcheck
            ids = [i for s_ in audit._stories(ROOT, day) for i in s_.get("ids", [])]
            finder = factcheck_finder(cfg, ids, run.log)
        except Exception:  # noqa: BLE001
            finder = None
        res = audit.presend(ROOT, day, backend, system, log=run.log.info, finder=finder, judge=judge)
    except Exception as e:  # noqa: BLE001
        run.log.warning("pre-send fact check skipped: %s", e)
        return {}
    run.record["stages"].setdefault("write", {})["presend_check"] = {
        k: res.get(k) for k in ("at", "checked", "supported", "flagged")} | {"fixed": len(res["fixes"]),
                                                                          "held": len(res["held"])}
    for f in res["fixes"]:
        run.log.info("pre-send fact check: rewrote %s -> %s", f["before"][:120], f["after"][:120])
    for h in res["held"]:
        run.log.warning("pre-send fact check: for Steven: %s (%s)", h["claim"][:140], h.get("why", ""))
    return res


def _fidelity(run, cfg: dict, day: str) -> None:
    """Quotes and figures that can't be traced are cut, then headlines and summaries are matched to their own evidence
    check (pipeline/fidelity.py, pipeline/headcheck.py; quality push 12-15), then Must reads short of an opening get
    one more For early-stage line (pipeline/opportunity.py). Before the audio; never fails the run."""
    from pipeline import audit, fidelity, headcheck
    a, w = cfg.get("analysis") or {}, run.record["stages"].setdefault("write", {})
    if a.get("fidelity_gate", True):
        try:
            ids = [i for s_ in audit._stories(ROOT, day) for i in s_.get("ids", [])]
            r = fidelity.gate(ROOT, day, factcheck_finder(cfg, ids, run.log), log=run.log.info)
            w["fidelity_gate"] = {"quotes_cut": len(r["quotes"]["cut"]), "unquoted": len(r["quotes"]["unquoted"]),
                                  "figures_cut": len(r["figures"]["cut"]), "flagged": len(r["figures"]["flagged"])}
        except Exception as e:  # noqa: BLE001
            run.log.warning("fidelity gate skipped: %s", e)
    if a.get("headline_check", True):
        try:
            r = headcheck.run(ROOT, cfg, day, log=run.log.info)
            w["headline_check"] = {"checked": r["checked"], "fixed": len(r["fixed"]), "held": len(r["held"]),
                                   "unchecked": r["unchecked"]}
        except Exception as e:  # noqa: BLE001
            run.log.warning("headline check skipped: %s", e)
    if a.get("opportunity_check", True):                # Must reads naming an opening (pipeline/opportunity.py)
        try:
            from pipeline import opportunity
            r = opportunity.run(ROOT, cfg, day, log=run.log.info)
            w["opportunity_check"] = {"before": r["before"], "after": r["after"], "fixed": len(r["fixed"]),
                                      "held": len(r["held"]), "unchecked": r["unchecked"]}
        except Exception as e:  # noqa: BLE001
            run.log.warning("opportunity check skipped: %s", e)


def _ledger(run, cfg: dict, day: str) -> None:
    """The cross-day ledger (pipeline/ledger.py; quality push item 6): restatements, contradictions and developing-story
    counters against earlier editions, after the fidelity gate and the headline check. Never fails the run."""
    if not ((cfg.get("ledger") or {}).get("enabled", True)):
        return
    try:
        from pipeline import ledger
        r = ledger.run(ROOT, cfg, day, log=lambda m: (run.log.warning if "for Steven" in m else run.log.info)(m))
        run.record["stages"].setdefault("write", {})["ledger"] = {
            "contradictions": len(r["contradictions"]), "restated": len(r["restated"]),
            "labelled": len(r["labelled"]), "nothing_new": len(r["nothing_new"]),
            "counters_fixed": len(r["counters_fixed"]), "flags": r["flags"]}
    except Exception as e:  # noqa: BLE001
        run.log.warning("ledger skipped: %s", e)


def _accuracy_audit(cfg: dict, day: str, alert: bool = True) -> dict:
    """The daily accuracy audit (pipeline/audit.py). Never fails the run; one alert when a claim needs a look."""
    try:
        from pipeline import audit, llm as _llm
        _b, system = _llm_for(cfg, "critique")
        backend = _llm.for_stage(cfg, "judge2")         # after the send, the second model (not the one that wrote it)
        res = audit.run(ROOT, day, backend, system, log=print)
    except Exception as e:  # noqa: BLE001
        print(f"accuracy audit skipped: {type(e).__name__}: {e}"[:200])
        return {}
    print("Accuracy audit: " + audit.summary(res))
    if alert and res["issues"]:
        _alert(cfg, "accuracy", day=day, detail="; ".join(
            f"{r['verdict']}: \"{r['claim'][:160]}\" ({r['why']})" for r in res["issues"]))
    if cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"accuracy audit {day}", paths=("data/audit",)))
    return res


def _score_positions(cfg: dict, day: str) -> list:
    """Score the house-view calls whose check date has come (pipeline/houseviews.py). Never fails the run."""
    try:
        from pipeline import houseviews
        backend, system = _llm_for(cfg, "editorial")
        done = houseviews.score_due(ROOT, backend, system, day, log=print)
    except Exception as e:  # noqa: BLE001
        print(f"position scoring skipped: {type(e).__name__}: {e}"[:200])
        return []
    print(f"Scored {len(done)} call(s): " + ", ".join(f"{r['day']} {r.get('verdict') or 'more time'}" for r in done))
    if done and cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"positions scored {day}", paths=("data/positions",)))
    return done


def _audit_deepdive_dry(cfg: dict, day: str) -> int:
    """./np audit deepdive DAY: the deep-dive sentence check on a recorded dive, as a dry run (nothing is changed;
    the result is data/audit/DAY-deepdive-dry.json). A fix it proposes goes in only as a correction."""
    import json
    from pipeline import audit, deepdive, llm as _llm
    from pipeline.audio import banned, spelled_figures
    from pipeline.record import page_text
    rec = deepdive.latest(ROOT, day) or {}
    p = ROOT / deepdive.DIR / f"{day}.parts.json"
    if not p.exists():
        print(f"no deep dive for {day}")
        return 1
    parts = [tuple(x) for x in json.loads(p.read_text("utf-8"))["parts"]]
    sections = [(s, t) for s, t in parts if s not in ("Opener", "Outro", "steven_take")]
    corpus = [t for t in (page_text(u, cfg, 20000) for u in rec.get("sources") or []) if t]
    from pipeline import perspective
    system, _ = stages.web_system_prompt(perspective.load(ROOT / cfg["paths"]["perspective"]).raw)
    finder = None
    try:
        from pipeline import factsearch, netguard
        finder = factsearch.Finder(netguard.client(follow_redirects=True, timeout=12), [], None)
    except Exception:  # noqa: BLE001
        pass
    _new, res, pages = audit.check_sections(ROOT, day, sections, corpus, _llm.for_stage(cfg, "critique"), system,
                                            judge=_llm.for_stage(cfg, "judge2"), finder=finder, name="deepdive-dry",
                                            ok_sentence=lambda t: not (banned(t) or spelled_figures(t)))
    print(f"{len(corpus)} live sources read")
    for f in res["fixes"]:
        print(f"  FIX [{f['section']}] {f['before']}\n      -> {f['after']}\n      ({f['why']}; recheck {f.get('recheck')})")
    for h in res["held"]:
        print(f"  CHECK [{h.get('section')}] {h['claim']} ({h.get('verdict')}: {h.get('why')})")
    for pg in pages:
        print(f"  NEW SOURCE {pg['outlet']}: {pg['url']}")
    return 0


def cmd_audit(cfg: dict, argv: list) -> int:
    """./np audit [DAY] | deepdive DAY: check about five of DAY's claims against their sources (no alert); or the
    deep-dive sentence check on a recorded dive, as a dry run."""
    day = next((a for a in argv if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), dt.date.today().isoformat())
    if argv and argv[0] == "deepdive":
        return _audit_deepdive_dry(cfg, day)
    res = _accuracy_audit(cfg, day, alert=False)
    for r in res.get("claims", []):
        print(f"  {r['verdict']:12} {r['claim'][:110]}" + (f"\n               {r['why']}" if r.get("why") else ""))
    for c in res.get("contradictions", []):
        print(f"  flag         {c[:140]}")
    return 0 if res else 1


def cmd_positions(cfg: dict, argv: list) -> int:
    """./np positions [list|score [DAY]]: the house-view calls ledger; score scores the ones due by DAY (default today)."""
    from pipeline import houseviews
    sub = (argv or ["list"])[0]
    if sub == "score":
        day = next((a for a in argv[1:] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), dt.date.today().isoformat())
        _score_positions(cfg, day)
        return 0
    for r in houseviews.load_ledger(ROOT):
        print(f"  {r['day']}  {r.get('status', ''):6} check {r.get('check', '')}  {r.get('view_name', '')[:28]:28}  "
              f"{r.get('headline', '')[:60]}")
    return 0


def cmd_brand(cfg: dict, argv: list) -> int:
    """./np brand show | build [--covers]: the brand template (brand/brand.yaml, docs/BRAND.md). `build` remakes the
    author image sizes and the Slack channel banner; --covers also the two podcast covers (podcast apps then refetch)."""
    from pipeline import brand
    sub = (argv or ["show"])[0]
    if sub == "build":
        brand.build(ROOT, covers="--covers" in argv)
        return 0
    b = brand.load(ROOT)
    print(f"{b.get('name')} · author {b['author'].get('name')} ({b['author'].get('image')})")
    for k, v in b["colors"].items():
        print(f"  {k:8} {v}   dark {b['dark'][k]}")
    for k, v in (b.get("taglines") or {}).items():
        print(f"  {k:12} {v}")
    return 0


def cmd_slack_post(cfg: dict, argv: list) -> int:
    """./np slack-post preview DAY | send DAY | deepdive DAY: the morning post in the team channel, and the deep dive
    as a reply in its thread (pipeline/slackpost.py)."""
    from pipeline import slackpost
    sub = (argv or ["preview"])[0]
    day = next((a for a in argv[1:] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), dt.date.today().isoformat())
    if sub == "preview":
        out = slackpost.build(ROOT, cfg, day)
        print(out["text"])
        print("card:", out.get("card") or out.get("card_error") or "none")
        dd = slackpost.build_dd(ROOT, cfg, day)
        if dd:
            print("\n--- deep dive (thread reply) ---\n" + dd["text"])
            print("card:", dd.get("card") or dd.get("card_error") or "none")
        return 0
    if sub == "promo":                       # promo [--preview] [--now]: the monthly post in the team channel
        if "--preview" in argv:
            print(slackpost.build_promo(cfg))
            return 0
        r = slackpost.post_promo(ROOT, cfg, day, log=print, force="--now" in argv)
        print(r if not r.get("ok") else "posted")
        return 0 if r.get("ok") else 1
    if sub == "archive":                     # archive FROM TO: one "Earlier editions" message in the post channel
        ds = [a for a in argv[1:] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)]
        if len(ds) != 2:
            print("usage: ./np slack-post archive FROM TO")
            return 2
        a, b = (dt.date.fromisoformat(x) for x in ds)
        days = [(a + dt.timedelta(days=k)).isoformat() for k in range((b - a).days + 1)]
        if "--preview" in argv:
            print(slackpost.build_archive(ROOT, cfg, days))
            return 0
        r = slackpost.post_archive(ROOT, cfg, days, log=print)
        print(r if not r.get("ok") else "posted")
        return 0 if r.get("ok") else 1
    if sub == "deepdive":
        r = slackpost.post_dd(ROOT, cfg, day, log=print)
        print(r if not r.get("ok") else "posted")
        return 0 if r.get("ok") else 1
    r = slackpost.post(ROOT, cfg, day, log=print)
    print(r if not r.get("ok") else "posted")
    return 0 if r.get("ok") else 1


def cmd_rescue(cfg: dict, argv: list) -> int:
    """./np rescue DAY ITEM_ID: an item the filter dropped is analysed now (summary, importance) and recorded as kept
    for DAY, so a rebuild before the cutoff (or tomorrow's run, as "earlier" context) can use it. From the dashboard's
    Selection page (selection review, 2026-11-13). Nothing is published here."""
    if len(argv) < 2 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", argv[0]):
        print(cmd_rescue.__doc__)
        return 2
    day, iid = argv[0], argv[1]
    from pipeline import llm as _llm, stages
    it = stages.raw_items(ROOT, [iid]).get(iid)
    if not it:
        print(f"rescue: no fetched item {iid}")
        return 1
    paths = cfg["paths"]
    from pipeline import perspective
    system, _ = stages.system_prompt(perspective.load(ROOT / paths["perspective"]).raw)
    acfg = cfg.get("analysis", {})
    class _L:
        info = staticmethod(lambda m, *a: print(m % a if a else m))
        warning = staticmethod(lambda m, *a: print("WARNING " + (m % a if a else m)))
    summaries, v, errs = stages.run_summarize(_llm.for_stage(cfg, "rank"), [it], system, acfg, _L)
    if errs or iid not in summaries:
        print(f"rescue: summary failed: {errs}")
        return 1
    decisions = {iid: {"keep": True, "reason": "rescued by Steven (dashboard)", "rescued": True}}
    meta = {"run_id": f"rescue-{dt.datetime.now():%Y%m%dT%H%M%S}", "day": day,
            "models": {"rank": _llm.for_stage(cfg, "rank").label}, "prompt_versions": {"summarize": v}}
    recs = stages.build_records([it], decisions, summaries, {}, meta)
    stages.append_records(ROOT / paths["summaries"], day, recs)
    s = summaries[iid]
    print(f"rescued: {it.get('person', '')} · {it.get('title', '')[:90]} · importance {s.get('importance')} · "
          f"{s.get('claim', '')[:120]}")
    print("It joins today's edition on a rebuild before the cutoff; otherwise it is context for tomorrow's run.")
    return 0


def cmd_pronounce(cfg: dict, argv: list) -> int:
    """./np pronounce lint [DAYS]: tokens the voice may have garbled in the last DAYS days (default 14), with counts,
    for pronunciations.yaml. ./np pronounce review [DAYS]: the weekly pronunciation review (default 7 days): misheard
    names, lint tokens, prefix compounds, unknown words, with proposed entries. ./np pronounce auto [DAY] [--dry]
    [--no-research]: the daily auto step and the research step by hand (pipeline/pronauto.py). ./np pronounce check
    [DAYS]: acronym entries not said as their letters, with the fix, and the last DAYS episodes' misheard names."""
    if argv and argv[0] == "review":
        from pipeline import pronreview
        return pronreview.main(ROOT, cfg, argv[1:])
    if argv and argv[0] == "check":                     # acronym entries not said as letters; what Whisper misheard
        from pipeline import pronauto
        return pronauto.check_cmd(ROOT, cfg, argv[1:])
    if argv and argv[0] == "auto":
        from pipeline import pronauto
        code = pronauto.main(ROOT, cfg, argv[1:])
        if not {"--dry", "dry"} & set(argv) and cfg.get("archive", {}).get("git_commit", True):
            print("git:", Archive(ROOT, cfg["paths"]).git_commit("pronunciations: auto and research by hand",
                                                                paths=("pronunciations.yaml", "data/pronunciation")))
        return code
    import collections
    days = int(next((a for a in argv[1:] if a.isdigit()), 14))
    since = (dt.date.today() - dt.timedelta(days=days)).strftime("%Y%m%d")
    seen = collections.Counter()
    for p in sorted((ROOT / "logs").glob("run-*.log")):
        if p.stem[4:12] < since:
            continue
        for ln in p.read_text("utf-8", errors="replace").splitlines():
            if "pronunciation: check these" in ln:
                for w in ln.split("yaml:", 1)[-1].split(","):
                    if w.strip():
                        seen[w.strip()] += 1
    if not seen:
        print(f"nothing flagged in the last {days} days")
        return 0
    for w, n in seen.most_common():
        print(f"  {n:3}  {w}")
    print("Add the ones that matter to pronunciations.yaml (with a source comment); test with ./np say \"...\".")
    return 0


def cmd_jev(cfg: dict, argv: list) -> int:
    """./np jev report [DAYS]: the shadow filter's agreement with the local model and the disagreements to look at."""
    from pipeline import jev
    days = int(next((a for a in argv[1:] if a.isdigit()), 7))
    r = jev.report(ROOT, days)
    print(f"Jev shadow, last {days} days: {r['asked']} items asked, agreement {r['agreement']} on {r['settled']} settled")
    for label, k in (("Jev would DROP, local kept", "would_drop_kept"), ("Jev would KEEP, local dropped", "would_keep_dropped")):
        if r[k]:
            print(f"  {label}:")
            for x in r[k]:
                print(f"    {x['day']} p={x['p_keep']:.2f}  {x['title']}")
    return 0


def cmd_schedule(cfg: dict, argv: list) -> int:
    """./np schedule: the day's schedule, what goes where, and the feedback window for each piece."""
    from pipeline import schedule_page
    print(schedule_page.text(cfg))
    return 0


def cmd_ntfy(cfg: dict, argv: list) -> int:
    """./np ntfy test | status: phone notifications (pipeline/ntfy.py)."""
    from pipeline import ntfy
    sub = (argv or ["status"])[0]
    if not ntfy.enabled():
        print("phone notifications are off: queue the ntfy-setup job")
        return 1
    if sub == "test":
        ok = ntfy.notify(cfg, "AI Briefing · hello", "Phone notifications work. Approvals and nudges arrive here.",
                         click=ntfy.owner_link(cfg, "q"))
        print("test notification", "sent" if ok else "NOT sent")
        return 0 if ok else 1
    print("phone notifications: on")
    return 0


def cmd_drive(cfg: dict, argv: list) -> int:
    """./np drive save [DAY] [draft]: write DAY's edition and deep dive to the Briefings folder in Drive."""
    from pipeline import drivedocs
    if (argv or ["save"])[0] != "save":
        print("usage: ./np drive save [DAY] [draft]")
        return 2
    day = next((a for a in argv[1:] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), dt.date.today().isoformat())
    out = drivedocs.save_day(ROOT, cfg, day, final="draft" not in argv, log=print)
    for k, v in out.items():
        print(f"  {k}: {v or 'not saved'}")
    return 0 if out and all(out.values()) else 1


def cmd_mailer(cfg: dict, argv: list) -> int:
    """./np mailer status | setup SCRIPT_ID | deploy: the mail script via clasp (pipeline/clasp.py)."""
    from pipeline import clasp
    from pipeline.version import full
    sub = (argv or ["status"])[0]
    try:
        if sub == "setup" and len(argv) > 1:
            print(clasp.setup(ROOT, argv[1]))
            return 0
        if sub == "deploy":
            print(clasp.deploy(ROOT, cfg, f"v{full(ROOT)}"))
            return 0
        s = clasp.status(ROOT, cfg)
        print(f"clasp installed: {'yes' if s['clasp'] else 'no (npm install -g @google/clasp)'}")
        print(f"logged in: {'yes' if s['logged_in'] else 'no (clasp login, as the mailer account)'}")
        print(f"script ID: {'set' if s['script_id'] else 'not set (./np mailer setup SCRIPT_ID)'}")
        print(f"deployment: {'from email.script_url' if s['deployment'] else 'missing'}")
        if s.get("matches") is not None:
            print("live script: " + ("matches the repo" if s["matches"] else "DIFFERS from the repo: deploy it (deploy-mailer)"))
        if s.get("error"):
            print(f"error: {s['error']}")
        return 0 if s.get("matches") in (True, None) and not s.get("error") else 1
    except clasp.ClaspError as e:
        print(f"Mailer: {e}")
        return 1


def cmd_secrets(cfg: dict, argv: list) -> int:
    """./np secrets status | set NAME | migrate: where secrets live (never prints values); hidden-prompt entry; .env -> Keychain"""
    from pipeline import vault
    sub = argv[0] if argv else "status"
    if sub == "set" and len(argv) > 1:              # typed at a hidden prompt: never in chat, argv or history
        import getpass
        if not sys.stdin.isatty():
            print("run this in Terminal: ./np secrets set NAME")
            return 1
        name = argv[1].upper()
        if name not in vault.NAMES:
            print("one of: " + ", ".join(vault.NAMES))
            return 1
        v = getpass.getpass(f"{name} (input hidden): ").strip().replace(" ", "") if name == "GMAIL_APP_PASSWORD" \
            else getpass.getpass(f"{name} (input hidden): ").strip()
        print("stored in the Keychain" if v and vault.set_keychain(name, v) else "not stored")
        return 0
    if sub == "migrate":
        try:
            done = vault.migrate()
        except RuntimeError as e:
            print(e)
            return 1
        print("Stored in the Keychain (service news-pipeline): " + (", ".join(done) or "nothing"))
        if done:
            print("Check with ./np secrets status, then delete those lines from .env yourself.")
        return 0
    for n in vault.NAMES:
        print(f"  {n:22} {vault.where(n)}")
    print(f"  .env permissions: {'ok (owner only)' if vault.env_file_mode_ok() else 'TOO OPEN: run chmod 600 .env'}")
    return 0


def cmd_note(cfg: dict, argv: list) -> int:
    """./np note [preview|send] [DAY]: Steven's private note (the deep-dive queue, suggestions, watchlist). Since 12-15
    it goes out inside the 15:30 draft email: preview shows that email (the note alone when tomorrow isn't drafted;
    the HTML is saved to logs/note-preview.html); send sends it again (the draft email with the note), or says why not."""
    from pipeline import editor_note
    sub = argv[0] if argv else "preview"
    day = argv[1] if len(argv) > 1 else dt.date.today().isoformat()
    if sub == "preview":
        m = editor_note.preview(ROOT, cfg, day)
        out = ROOT / "logs" / "note-preview.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(m["html"], "utf-8")
        print(m["subject"] + "\n\n" + m["text"] + f"\n\n(HTML: {out})")
        return 0
    if sub == "send":
        return _note_send(cfg, day)
    print(cmd_note.__doc__)
    return 1


def _note_send(cfg: dict, day: str) -> int:
    from pipeline import editor_note
    if editor_note.mode(cfg) != "draft":
        print(editor_note.send(ROOT, cfg, day, force=True))
        return 0
    target = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    rec = editor_note.drafted(ROOT, target)
    if not rec:
        print(f"The editor's note now goes out with the 15:30 draft email, and {target} has no draft yet. "
              f"./np advance drafts it and sends the email with the note; ./np note preview shows the note.")
        return 1
    from pipeline import takes
    review = takes.upload_dd_review(ROOT, cfg, target, rec.get("title", ""))
    print(editor_note.send_draft(ROOT, cfg, target, rec.get("title", ""), doc=editor_note._doc(ROOT, day, target),
                                 review=review, log=print))
    return 0


def cmd_watchlist(cfg: dict, argv: list) -> int:
    """./np watchlist [list] | fetch | weekly | backfill [DAYS] | add NAME [relation] | remove NAME | test"""
    import json as _json
    from pipeline import watchlist as wl
    sub = argv[0] if argv else "list"
    commit = lambda m: print("git:", Archive(ROOT, cfg["paths"]).git_commit(m, paths=(wl.FILE, "data/watchlist"))) \
        if cfg.get("archive", {}).get("git_commit", True) else None
    if sub == "list":
        ms = wl.mentions(ROOT, 30)
        for c in wl.load(ROOT):
            mine = [m for m in ms if m["company"] == c["name"]]
            print(f"{c['name']:18} {c.get('relation', ''):13} {len(mine):3} mention(s) in 30 days · search: {wl.query_of(c)}")
            for m in mine[:3]:
                print(f"{'':20}{(m.get('published') or m['found'])[:10]}  [{m['source']}] {m['title'][:80]}")
        return 0
    if sub in ("fetch", "test"):                 # ./np watchlist fetch [DAYS]: DAYS of Google News (default 2)
        nd = int(argv[1]) if len(argv) > 1 and str(argv[1]).isdigit() else 2
        r = wl.fetch(ROOT, cfg, print, news_days=min(nd, 90))
        if sub == "test":
            print("GDELT news search: " + ("OK" if not r["errors"] else "FAILED for " + ", ".join(r["errors"])))
        if r["new"]:
            commit(f"watchlist: {len(r['new'])} new mention(s)")
        return 0 if not r["errors"] or sub == "fetch" else 1
    if sub == "weekly":
        new = wl.weekly_search(ROOT, cfg, log=print)
        commit(f"watchlist: weekly search, {len(new)} new")
        return 0
    if sub == "backfill":
        days = int(argv[1]) if len(argv) > 1 else 14
        items = []
        for d in sorted((ROOT / cfg["paths"]["raw"]).glob("????-??-??"))[-days:]:
            f = d / "items.jsonl"
            if f.exists():
                items += [_json.loads(ln) for ln in f.read_text("utf-8").splitlines() if ln.strip()]
        new = wl.add_mentions(ROOT, wl.scan_items(wl.load(ROOT), items))
        print(f"Watchlist backfill: {len(new)} mention(s) found in {len(items)} archived items")
        commit(f"watchlist: backfill {days} days")
        return 0
    if sub == "add" and len(argv) > 1:
        try:
            wl.add(ROOT, argv[1], argv[2] if len(argv) > 2 else "other")
        except ValueError as e:
            print(e)
            return 1
        commit(f"watchlist: add {argv[1]}")
        return 0
    if sub == "remove" and len(argv) > 1:
        print("removed" if wl.remove(ROOT, argv[1]) else "not on the list")
        commit(f"watchlist: remove {argv[1]}")
        return 0
    print(cmd_watchlist.__doc__)
    return 1


def cmd_deepdive(cfg: dict, argv: list) -> int:
    """./np deepdive [DAY] [--topic "..."] [--force] [--no-audio]: today's topical deep-dive episode"""
    from pipeline import deepdive
    day, topic, force, tts = dt.date.today().isoformat(), "", False, True
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--topic" and i + 1 < len(argv):
            topic, i = argv[i + 1], i + 1
        elif a == "--force":
            force = True
        elif a == "--no-audio":
            tts = False
        elif re.match(r"^\d{4}-\d{2}-\d{2}$", a):
            day = a
        i += 1
    try:
        rec = deepdive.run(ROOT, cfg, day, print, topic=topic, force=force or bool(topic), tts=tts)
        if rec.get("status") == "published":
            deepdive.make_podcast(ROOT, cfg, day)
    except Exception as e:  # noqa: BLE001
        print(f"Deep dive failed: {type(e).__name__}: {e}")
        return 1
    if rec.get("status") in ("published", "written") and cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"deep dive {day}: {rec.get('title', '')[:60]}",
                                                         paths=(deepdive.DIR, deepdive.LOG, "data/episodes.json")))
    elif cfg.get("archive", {}).get("git_commit", True):
        Archive(ROOT, cfg["paths"]).git_commit(f"deep dive {day}: {rec.get('status')}", paths=(deepdive.LOG,))
    if topic and rec.get("status") not in ("published", "written"):
        print("Deep dive: no dive was written for the given topic")   # a rebuild must not go on to record a correction
        return 1
    return 0 if rec.get("status") in ("published", "written", "skipped") else 1


def factcheck_finder(cfg: dict, ids: list, log=None):
    """Search-before-cut for the fact check (pipeline/factsearch.py); None when switched off or offline."""
    if not (cfg.get("factcheck") or {}).get("search", True):
        return None
    from pipeline import factsearch, netguard, reader
    try:
        ua = (cfg.get("fetch") or {}).get("user_agent", "news-pipeline/0.1")
        c = netguard.client(follow_redirects=True, timeout=12, headers={"User-Agent": ua})
    except Exception as e:  # noqa: BLE001
        if log:
            log.warning("fact search: no HTTP client (%s)", e)
        return None
    raw = stages.raw_items(ROOT, list(dict.fromkeys(ids)), days=30)
    own = [u for it in raw.values() for u in reader.candidates(it) if not reader._text_path(ROOT, u).exists()]
    return factsearch.Finder(c, own[:12], log)


def cmd_factcheck(cfg: dict, argv: list) -> int:
    """./np factcheck [DAY] | probe "sentence" FIGURE: dry run of the fact check (with search-before-cut) on a
    saved briefing, or one live search. Nothing is edited; requests go to logs/news-search.jsonl."""
    import json
    from pipeline import factcheck, factsearch
    if argv and argv[0] == "probe":
        if len(argv) < 3:
            print('usage: ./np factcheck probe "sentence with the figure" FIGURE')
            return 2
        snt, raw = argv[1], argv[2]
        figs = [f for f in factcheck.values(raw)] or factcheck.values(snt)
        if not figs:
            print("no figure found in", raw)
            return 2
        v, r_, k, b = figs[0]
        f = factcheck_finder(cfg, [], None)
        print("names:", factsearch.entities(snt), "| query:", factsearch.query(snt, raw))
        hit = f(raw, v, k, b, snt) if f else None
        print("found:", json.dumps(hit) if hit else "no page with that figure near the name",
              f"({getattr(f, 'requests', 0)} requests)")
        return 0
    day = argv[0] if argv else sorted(p.stem for p in (ROOT / "briefings").glob("????-??-??.md"))[-1]
    md = (ROOT / "briefings" / f"{day}.md").read_text("utf-8")
    recs = [r for r in stages.read_jsonl(ROOT / "data" / "briefings.jsonl") if r.get("day") == day]
    rec = recs[-1] if recs else {}
    ids = rec.get("item_ids") or [i for s_ in rec.get("stories", []) for i in s_.get("ids", [])]
    f = factcheck_finder(cfg, ids, None)
    _md, fc = factcheck.check(md, factcheck.corpus(ROOT, ids), find=f)
    print(f"{day}: {fc['checked']} figures checked, {len(ids)} source items, {getattr(f, 'requests', 0)} requests")
    for c in fc["sourced"]:
        print(f"  FOUND  {c['figure']} via {c['how']}: {c['url']}  ({c['text']})")
    for c in fc["cut"]:
        print("  CUT   ", c)
    for c in fc["flagged"]:
        print("  FLAG  ", c)
    return 0


def cmd_reader(cfg: dict, argv: list) -> int:
    """./np reader check [DAYS]: try the article reader on the last DAYS' critiqued items (no model, no edits)"""
    from collections import Counter
    from urllib.parse import urlparse
    from pipeline import reader
    days = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 5
    files = sorted((ROOT / "data" / "summaries").glob("????-??-??.jsonl"))[-days:]
    ids, verdict = [], {}
    for f in files:
        for r in stages.read_jsonl(f):
            if isinstance(r.get("critique_detail"), dict):
                ids.append(r["id"])
                verdict[r["id"]] = r["critique_detail"].get("verdict", "")
    raw = stages.raw_items(ROOT, list(dict.fromkeys(ids)))
    items = [dict(it) for it in raw.values()]
    old = reader.MAX_FETCH
    reader.MAX_FETCH = 200
    try:
        st = reader.read_thin(ROOT, items, cfg)
    finally:
        reader.MAX_FETCH = old
    print(f"{len(items)} critiqued item(s) over {len(files)} day(s): {st['thin']} headline-only; "
          f"{st['read']} article(s) read, {st['unreadable']} unreadable -> Unverified, "
          f"{st['no_link']} posts with no link (judged as posts) ({st['fetched']} fetched)")
    was = Counter(verdict.get(it["id"], "") for it in items if it.get("thin") or it.get("read_text"))
    print("their old verdicts:", dict(was))
    print("still unreadable, by site:", dict(Counter(urlparse((reader.candidates(it) or [it.get("url", "")])[0]).netloc
                                                     for it in items if it.get("thin")).most_common(8)))
    return 0


def cmd_quality(cfg: dict, argv: list) -> int:
    """./np quality [DAY | all] | rate DAY SCORE [note] | pull: the daily scorecard (data/quality/), ratings"""
    from pipeline import quality
    if argv and argv[0] == "pull":
        print(f"{quality.pull_stars(ROOT, cfg)} star rating(s) pulled (email.ratings must be true)")
        argv = argv[1:]
    elif not argv or argv[0] == "all":
        try:
            quality.pull_stars(ROOT, cfg)
        except Exception as e:  # noqa: BLE001
            print(f"(star ratings not pulled: {e})")
    if argv and argv[0] == "rate":
        if len(argv) < 3:
            print(cmd_quality.__doc__)
            return 1
        quality.add_rating(ROOT, argv[1], int(argv[2]), "steven", " ".join(argv[3:]))
        quality.score_day(ROOT, cfg, argv[1])
        print(f"{argv[1]} rated {argv[2]}/5")
        return 0
    bdir = ROOT / cfg["paths"]["briefings"]
    days = sorted(f.stem for f in bdir.glob("????-??-??.md"))
    if argv and argv[0] != "all":
        days = [argv[0]]
    elif not argv:
        days = days[-7:]
    rows = [r for r in (quality.score_day(ROOT, cfg, d) for d in days) if r]
    for r in rows:
        bad = [f"{c['label']} {quality.fmt(c['value'])} (target {c['target']})" for c in r["checks"] if not c["ok"]]
        rate = f" · you {r['rating_steven']}/5" if r["rating_steven"] else ""
        rate += f" · readers {r['rating_readers']}/5 ({r['n_reader_ratings']})" if r["rating_readers"] else ""
        rate += f" · site {r['rating_web']}/5 ({r['n_web_ratings']})" if r.get("rating_web") else ""
        print(f"{r['day']}  {r['passed']}/{r['total']} checks{rate}")
        for b in bad:
            print(f"      ✗ {b}")
        for d in r["privacy_details"]:
            print(f"      privacy: {d}")
    return 0


def cmd_profiles(cfg: dict, argv: list) -> int:
    """./np profiles [DAYS]: sites and sources seen recently with no entry in source_profiles.yaml"""
    from pipeline import profiles
    days = int(argv[0]) if argv else 14
    u = profiles.unprofiled(ROOT, days)
    t = profiles.table()
    print(f"source_profiles.yaml: {len(t['outlets'])} sites, {len(t['sources'])} sources profiled")
    print(f"Sites cited in the last {days} days with no profile (add under outlets:):")
    for h, n in u["sites"][:30]:
        print(f"  {n:4}  {h}")
    print("Sources with no profile of their own (they get the default for their kind; add under sources:):")
    for p, n in u["sources"][:30]:
        print(f"  {n:4}  {p}")
    return 0


def cmd_relink(cfg: dict, day: str) -> int:
    """./np relink DAY: fix an already-written briefing's links and labels (no model, no audio); then ./np publish"""
    from pipeline import links
    p = ROOT / cfg["paths"]["briefings"] / f"{day}.md"
    if not p.is_file():
        print(f"no briefing for {day}")
        return 1
    md, rep = links.relink_markdown(ROOT, p.read_text("utf-8"), cfg)
    names = stages.private_names()
    md, hits = stages.scrub_private(md, names, stages.allowed_names(names, []))
    if hits:
        print(f"{day}: removed {len(hits)} private name(s) from the written edition")
    p.write_text(md, "utf-8")
    print(f"{day}: {rep['trackers']} tracker link(s), {rep['resolved']} resolved to the article, "
          f"{rep['removed']} personal link(s)/address(es) removed; labels and number style updated")
    left = [u for u in re.findall(r"\]\((https?://[^)]+)\)", md) if links.personal(u, cfg)]
    print("personal links left: " + (str(len(left)) if left else "none"))
    if cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"relink {day}: no personal links", paths=(str(p.relative_to(ROOT)),)))
    print("Next: ./np publish   (the site page updates; the episode and its audio are untouched)")
    return 0 if not left else 1


def cmd_feedback(cfg: dict, argv: list) -> int:
    """./np feedback [list|all] | fetch [DAYS] | triage | set ID STATUS [note] | todo ID: replies to the daily email"""
    from pipeline import feedback as fb
    sub = argv[0] if argv else "list"
    commit = lambda m: print("git:", Archive(ROOT, cfg["paths"]).git_commit(m, paths=(fb.STORE,))) \
        if cfg.get("archive", {}).get("git_commit", True) else None
    if sub == "fetch":
        try:
            r = fb.fetch(ROOT, cfg, print, int(argv[1]) if len(argv) > 1 else None)
        except Exception as e:  # noqa: BLE001
            print(f"Feedback fetch failed: {e}")
            return 1
        if r["added"]:
            commit(f"feedback: {r['added']} new repl(ies)")
        return 0
    if sub == "triage":
        try:
            r = fb.triage(ROOT, cfg)
        except Exception as e:  # noqa: BLE001
            print(f"Feedback triage failed: {e}")
            return 1
        if r.get("triaged"):
            commit(f"feedback: triaged {r['triaged']}")
        return 0
    if sub in ("set", "todo"):
        if len(argv) < 2 + (sub == "set"):
            print(cmd_feedback.__doc__)
            return 1
        try:
            if sub == "set":
                it = fb.set_status(ROOT, argv[1], argv[2], " ".join(argv[3:]))
                print(f"{it['id']} -> {it['status']}")
            else:
                from pipeline import todos
                it = next(i for i in fb.load(ROOT)["items"] if i["id"] == argv[1])
                t = it.get("triage") or {}
                todos.add(ROOT, ("Feedback: " + (t.get("summary") or it["text"][:100]))[:160], "feedback", "claude",
                          detail=t.get("action", ""))
                fb.set_status(ROOT, it["id"], "acting", "to-do created")
                print(f"{it['id']} -> to-do created, status acting")
        except (KeyError, StopIteration, ValueError) as e:
            print(f"Feedback: {e}")
            return 1
        commit(f"feedback: {sub} {argv[1]}")
        return 0
    if sub in ("list", "all"):
        d = fb.load(ROOT)
        c = fb.counts(ROOT)
        print(f"Feedback: {c['total']} repl(ies), {c['open']} open, {c['new']} not triaged, {c['high']} high"
              + (f"  (triaged {d['triaged_at'][:16]})" if d["triaged_at"] else ""))
        rank = {"high": 0, "medium": 1, "low": 2}
        rows = d["items"] if sub == "all" else [i for i in d["items"] if i.get("status") in fb.OPEN]
        for it in sorted(rows, key=lambda i: (rank.get((i.get("triage") or {}).get("severity"), 3), i["received"])):
            t = it.get("triage") or {}
            print(f"  {it['id']}  {t.get('severity', '-'):6} {t.get('category', 'new'):17} {it['status']:8} "
                  f"{it.get('day') or it['received'][:10]}  {(t.get('summary') or it['text'])[:80]}")
            if t.get("action"):
                print(f"{'':14}-> {t['action'][:110]}")
        for th in d["themes"]:
            print(f"  theme ({th['count']}): {th['theme']} -> {th['suggestion'][:100]}")
        return 0
    print(cmd_feedback.__doc__)
    return 1


def cmd_linkedin(cfg: dict, argv: list) -> int:
    """./np linkedin import [PATH] | list [N]: Steven's own posts from LinkedIn's data export (data/inbox/)"""
    from pipeline import linkedin as li
    sub = argv[0] if argv else "list"
    if sub == "import":
        try:
            r = li.import_export(ROOT, Path(argv[1]).expanduser() if len(argv) > 1 else None)
        except (FileNotFoundError, OSError, ValueError) as e:
            print(f"LinkedIn import: {e}")
            return 1
        print(f"Read {r['file']}")
        print(f"  {r['posts']} post(s), {r['articles']} article(s), {r['from']} to {r['to']}")
        print(f"  {r['public']} public (only these feed the public record), {r['with_article']} shared an article")
        print(f"  {r['added']} new -> {li.STORE}")
        top = li.domains(li.load(ROOT))
        if top:
            print("  most-shared sites: " + ", ".join(f"{h} ({n})" for h, n in top))
        print("Next: ./np record words  (proposes 'In my own words' lines from these posts for author.md)")
        if r["added"] and cfg.get("archive", {}).get("git_commit", True):
            print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"public record: {r['added']} LinkedIn post(s)",
                                                                  paths=(li.STORE,)))
        return 0
    if sub == "list":
        n = int(argv[1]) if len(argv) > 1 else 15
        rows = sorted(li.load(ROOT), key=lambda p: p.get("date", ""), reverse=True)
        print(f"{len(rows)} LinkedIn post(s) stored ({sum(1 for p in rows if li._public(p['visibility']))} public)")
        for p in rows[:n]:
            txt = re.sub(r"\s+", " ", p.get("title") or p.get("text", ""))[:90]
            print(f"  {p.get('date', ''):10}  {p['kind']:7} {'pub ' if li._public(p['visibility']) else 'conn'}  {txt}")
        return 0
    print(cmd_linkedin.__doc__)
    return 1


def cmd_slack(cfg: dict, argv: list) -> int:
    """./np slack test | fetch [HOURS] | archive CHANNEL [DAYS|all]: links shared in Slack (read-only; bot path
    slack.channels, and the old user-token path while slack.enabled)"""
    import httpx
    import logging
    from pipeline import slacksource as ss
    sub = argv[0] if argv else "test"
    s = ss.scfg(cfg)
    if sub == "test":
        bad = 0
        with httpx.Client(timeout=20) as c:
            for ch in ss.channels(cfg):             # the bot path (primary since 12-14)
                try:
                    info = ss.channel_by_id(c, ch["channel_id"], call=ss.bot_call)
                    if not info.get("is_member"):
                        raise ss.SlackError(f"channel {ch['channel_id']}: {ss.reason('not_in_channel')}")
                    d = ss.bot_call(c, "conversations.history", channel=ch["channel_id"], limit=100)
                    who = {str(a) for a in ch.get("authors") or []}
                    msgs = [m for m in d.get("messages", []) if m.get("user") and not m.get("bot_id")]
                    mine = sum(1 for m in msgs if m.get("user") in who)
                    print(f"bot: #{info.get('name')} readable; last {len(msgs)} post(s)"
                          + (f", {mine} by the listed authors" if who else "")
                          + ("; archived" if ch.get("archive") else ""))
                except ss.SlackError as e:
                    bad += 1
                    print(f"bot: #{ch.get('channel', ch['channel_id'])}: {e}")
        if not s.get("enabled"):
            return 1 if bad else 0
        with httpx.Client(timeout=20) as c:
            try:
                me = ss._call(c, "auth.test")
                print(f"Slack: signed in as {me.get('user')} in {me.get('team')}")
                ch = ss.find_channel(c, s["channel"])
                print(f"channel #{ch['name']} found ({'shared' if ch.get('is_shared') or ch.get('is_ext_shared') else 'not shared'})")
                d = ss._call(c, "conversations.history", channel=ch["id"], limit=100)
                posters = {}
                for m in d.get("messages", []):
                    if m.get("user"):
                        posters[m["user"]] = posters.get(m["user"], 0) + 1
                print("who posts there (put Steven's ID in config.yaml slack.authors):")
                for uid, n in sorted(posters.items(), key=lambda x: -x[1]):
                    try:
                        u = ss._call(c, "users.info", user=uid)["user"]
                        name = u.get("real_name") or u.get("name")
                    except ss.SlackError:
                        name = "?"
                    print(f"  {uid}  {name:28} {n} message(s)")
            except ss.SlackError as e:
                print(f"Slack: {e}")
                return 1
        return 0
    if sub == "fetch":
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        logging.getLogger("httpx").setLevel(logging.WARNING)
        hours = int(argv[1]) if len(argv) > 1 else None
        res = {"items": [], "sources": []}
        if s.get("enabled"):
            res = ss.fetch(ROOT, cfg, "manual", logging.getLogger("slack"), hours)
        cres = ss.fetch_channels(ROOT, cfg, "manual", logging.getLogger("slack"), hours)
        res["items"] += cres["items"]
        mine = sum(1 for i in res["items"] if i.get("person") == "Shared by Steven")
        print(f"{mine} shared by Steven, {len(res['items']) - mine} shared by others.")
        archive = Archive(ROOT, cfg["paths"])
        added = archive.add_items(res["items"], dt.date.today().isoformat())
        print(f"{len(res['items'])} shared link(s), {added} new archived.")
        if added and cfg.get("archive", {}).get("git_commit", True):
            print("git:", archive.git_commit(f"archive: {added} link(s) Steven shared"))
        return 0
    if sub == "archive" and len(argv) > 1:
        days = None if len(argv) < 3 or argv[2] == "all" else int(argv[2])
        try:
            n = ss.archive_history(ROOT, cfg, argv[1], days)
        except ss.SlackError as e:
            print(f"Slack: {e}")
            return 1
        if n and cfg.get("archive", {}).get("git_commit", True):
            print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"slack: {n} post(s) archived from #{argv[1]}"))
        return 0
    print(cmd_slack.__doc__)
    return 2


def cmd_say(cfg: dict, text: str) -> int:
    """./np say "TEXT": hear how the voice says TEXT with the pronunciation table -> briefings/voice-samples/say.mp3"""
    from pipeline import audio, speech
    compare = text.startswith("compare: ")
    text = text.removeprefix("compare: ")
    said = speech.spoken(text, speech.load_table(ROOT))
    print("spoken as:", said)
    eng = audio.engine_from(cfg)
    eng.check()
    out = ROOT / "briefings" / "voice-samples" / "say.mp3"
    if compare:                                  # a take read as before (one breath) and as now (pauses at commas)
        before, after = out.with_name("take-before.mp3"), out.with_name("take-after.mp3")
        audio.render_mp3(eng, [("say", said)], before, "take, before")
        audio.render_mp3(eng, [("Take 1", said)], after, "take, after")
        print("phrases:", [p for p, _ in audio.take_phrases(said)])
        print(f"-> {before.relative_to(ROOT)} and {after.relative_to(ROOT)}")
        return 0
    audio.render_mp3(eng, [("say", said)], out, "say")
    print(f"-> {out.relative_to(ROOT)}  (open it: open {out})")
    return 0


def cmd_voices(cfg: dict) -> int:
    """Make the same ~60-second sample in each candidate voice: briefings/voice-samples/."""
    from pipeline import audio
    a = cfg.get("audio", {})
    text = a.get("sample_text") or (
        "Good morning. This is your AI briefing for Monday, October 5th. Three threads matter today. "
        "First, agent security has moved from theory to real incidents: OpenAI paused training after its agents "
        "reached data beyond their scope. Second, Reuters puts Anthropic's non-cancelable compute obligations at "
        "252 billion dollars. Our critical read: the Reuters figure is solid, the loss estimates are not. "
        "The editor's view: ask every AI-native company what happens to gross margin if model prices rise 30 percent.")
    out = ROOT / "briefings" / "voice-samples"
    out.mkdir(parents=True, exist_ok=True)
    ok = 0
    for v in a.get("sample_voices", []):
        if isinstance(v, dict):                      # YAML reads a bare `say:` as a mapping
            v = next(iter(v)) + ":"
        eng_name, _, voice = str(v).partition(":")
        voice = "" if voice == "default" else voice
        eng = audio.MacSay(voice, a.get("speed", 1.0)) if eng_name == "say" else audio.Kokoro(voice, a.get("speed", 1.0))
        try:
            eng.check()
            mins = audio.render_mp3(eng, [("sample", text)], out / f"{eng_name}-{voice or 'default'}.mp3", f"Sample {v}")
            print(f"  OK   {v}  ({mins * 60:.0f}s)")
            ok += 1
        except Exception as e:  # noqa: BLE001
            print(f"  FAIL {v}: {e}")
    print(f"{ok} samples in briefings/voice-samples/. Listen: " + __import__("pipeline.localport", fromlist=["url"]).url("/voices"))
    return 0 if ok else 1


def pending_items(cfg: dict, archive: Archive, day: str, reprocess_day=None, limit=None) -> list:
    """Items that still need LLM processing (or every item first seen on reprocess_day)."""
    paths = cfg["paths"]
    archive_index = stages.read_jsonl(archive.index_path)
    rows = archive_index
    if reprocess_day:
        rows = [r for r in archive_index if r.get("first_seen") == reprocess_day]
    else:
        done = stages.latest_summaries(ROOT / paths["summaries"])
        days = cfg.get("analysis", {}).get("process_days", 3)
        cutoff = (dt.date.fromisoformat(day) - dt.timedelta(days=days - 1)).isoformat()
        rows = [r for r in archive_index if r["id"] not in done and r.get("first_seen", "") >= cutoff]
    by_file = {}
    for r in rows:
        by_file.setdefault(r["raw"], set()).add(r["id"])
    items = []
    for raw, ids in by_file.items():
        items += [it for it in stages.read_jsonl(ROOT / raw) if it["id"] in ids]
    items.sort(key=lambda it: it.get("published") or "", reverse=True)
    return items[:limit] if limit else items


def llm_stage_names(acfg: dict, rebrief: bool = False) -> list:
    """The model-backed stages a run needs. A rebrief reuses the filter and rank results but still needs the
    critique model: the v2 verify stage (evidence check on every Must read) calls it (fixed in v0.1.5)."""
    names = ["filter", "rescue", "rank", "critique", "write"]
    if acfg.get("briefing_format", "v2") == "v2":
        names[4:4] = ["cluster", "select", "merge", "editorial"]
    if rebrief:
        names = [s for s in names if s not in ("filter", "rescue", "rank")]
    return names


def _rebrief_ids(archive: Archive, briefings_log: Path, day: str) -> set:
    """The items a rebuild of DAY works from: what that day's edition considered (briefings log), plus everything
    first seen that day. 2026-11-04: since the overnight runs, many of a day's items are first seen the evening before,
    so "first seen that day" alone rebuilt 11-04 with no Must read and the 0.2.54 soak stopped."""
    ids = {row["id"] for row in stages.read_jsonl(archive.index_path) if row.get("first_seen") == day}
    for b in stages.read_jsonl(briefings_log):
        if b.get("day") == day and not b.get("experiment"):
            ids.update(b.get("considered_ids") or [])
            ids.update(b.get("item_ids") or [])
    return ids


def _deepdive_missing(run: Run, cfg: dict) -> None:
    """After the deep-dive step: if today has no written deep dive, say so (notification + email) and put today's
    topic back at the top of Up next. 11-22 → 11-30 nine days passed without one and without a word."""
    try:
        from pipeline import deepdive
        rec = deepdive.latest(ROOT, run.day) or {}
        if rec.get("status") in ("written", "published"):
            return
        why = rec.get("reason") or (run.record.get("editor") or {}).get("detail") or "no deep dive record for the day"
        back = deepdive.requeue_stranded(ROOT, (dt.date.fromisoformat(run.day) + dt.timedelta(days=1)).isoformat(),
                                         run.log.info)
        run.record["deepdive_missing"] = str(why)[:200]
        run.log.warning("deep dive: none for %s (%s)", run.day, str(why)[:160])
        _notify("News pipeline: no deep dive today", f"{str(why)[:120]}" + (f" Back in Up next: {back[0][:60]}" if back else ""))
        _alert(cfg, "deepdive", day=run.day, detail=f"{why}" + (f"\nBack at the top of Up next: {'; '.join(back)}" if back else ""))
    except Exception as e:  # noqa: BLE001
        run.log.warning("deep dive check skipped: %s", e)


def _editor_check(run: Run, cfg: dict, backends: dict) -> None:
    """Before the Claude stages: is `claude -p` answering? If not, wait (llm.claude_code.wait_minutes, probing every
    retry_every_minutes), then carry on degraded but SAY SO: run.record["editor"], a Mac notification and an email.
    11-22 → 11-30 eight editions shipped as shells with no word to anyone."""
    cc = next((b for b in backends.values() if hasattr(b, "wait_until_answering")), None)
    if cc is None or not shutil.which(getattr(cc, "cmd", "claude")):
        return
    ccfg = (cfg.get("llm") or {}).get("claude_code") or {}
    minutes = float(ccfg.get("wait_minutes", 60))
    if "network down" in str(run.record.get("limited") or ""):
        minutes = 0.0        # Steven, 12-13: past the 07:30 network wait Claude can't answer either; probe once, go on
    try:
        r = cc.wait_until_answering(minutes, float(ccfg.get("retry_every_minutes", 10)), log=run.log.warning)
    except Exception as e:  # noqa: BLE001
        run.log.warning("editor check skipped: %s", e)
        return
    if r["ok"]:
        run.record["editor"] = {"status": "ok", "ms": r["ms"]}
        return
    run.record["editor"] = {"status": "down", "detail": r["detail"][:200]}
    run.log.error("editor: claude -p is not answering after the wait: %s; this edition is written without it", r["detail"][:200])
    _notify("News pipeline: today's edition is written without Claude",
            f"claude -p: {r['detail'][:100]}. Run `claude /login` on the Mac; then queue a remaster for the day.")
    _alert(cfg, "claude-run", day=run.day, detail=r["detail"])


def run_llm_stages(run: Run, cfg: dict, archive: Archive, reprocess_day=None, limit=None, rebrief_day=None,
                   experiment=None, analyze_only: bool = False) -> str:
    """filter → summarize → critique → write. Returns 'ok', 'partial' or 'error'."""
    paths = cfg["paths"]
    acfg = cfg.get("analysis", {})
    summaries_dir = ROOT / paths["summaries"]
    briefings_log = ROOT / paths.get("briefings_log", "data/briefings.jsonl")
    persp = perspective.load(ROOT / paths["perspective"])
    system, sys_v = stages.system_prompt(persp.raw)
    llm_stages = llm_stage_names(acfg, bool(rebrief_day))
    backends = {s: llm.for_stage(cfg, s) for s in llm_stages}
    status = "ok"

    # Pre-flight: one check per distinct backend, with a clear message.
    checked = {}
    for s, b in backends.items():
        key = (b.name, b.model)
        if key not in checked:
            try:
                checked[key] = b.check()
            except llm.LLMError as e:
                checked[key] = str(e)
        if checked[key] != "ok":
            run.record["stages"][s] = {"status": "error", "error": f"{b.label}: {checked[key]}"}
            run.log.error("stage %s: %s unavailable: %s", s, b.label, checked[key])
    if any(run.record["stages"].get(s, {}).get("status") == "error" for s in backends):
        for s in backends:
            if run.record["stages"].get(s, {}).get("status") != "error":
                run.skip(s, "LLM backend unavailable")
        return "error"
    _editor_check(run, cfg, backends)

    items = [] if rebrief_day else pending_items(cfg, archive, run.day, reprocess_day, limit)
    labels_by_host = {}
    src_file = ROOT / paths["sources"]
    if src_file.exists():
        for row in (yaml.safe_load(src_file.read_text("utf-8")) or {}).get("sources") or []:
            if row.get("label"):
                labels_by_host[stages._host(row["url"])] = row["label"]
    stages.apply_labels(items, labels_by_host)
    meta = {"run_id": run.run_id, "day": run.day,
            "models": {k: backends[s].label for k, s in (("filter", "filter"), ("summarize", "rank"),
                                                       ("critique", "critique")) if s in backends},
            "prompt_versions": {"system": sys_v}}

    if rebrief_day:
        for s in ("filter", "rank", "critique"):
            run.skip(s, f"rebrief {rebrief_day}: reusing existing analyses")
        decisions, summaries, critiques = {}, {}, {}
    if not rebrief_day:
        with run.stage("filter") as st:
            known_urls = {row["url"] for row in stages.read_jsonl(archive.index_path)}
            excl = sorted({x for row in (yaml.safe_load((ROOT / paths["sources"]).read_text("utf-8")) or {}).get("sources", [])
                           if row.get("kind") == "pages" for x in (row.get("exclude") or [])
                           if not stages._LOCALE_RE.match(x)}) \
                if (ROOT / paths["sources"]).exists() else []
            from pipeline.slacksource import PRIVATE_HOSTS
            excl = excl + [h for h in PRIVATE_HOSTS if h != "slack.com"]   # private documents never reach a model
            to_llm, pre = stages.prefilter(items, known_urls, acfg.get("min_content_chars", 25), exclude=excl)
            from pipeline import linkedin               # Steven's own LinkedIn posts: public record, never news
            own = [it for it in items if linkedin.is_own_post(it, cfg)]
            if own:
                linkedin.add_posts(ROOT, [linkedin.from_item(it) for it in own])
                for it in own:
                    pre[it["id"]] = {"keep": False, "rule": True, "reason": "Steven's own LinkedIn post (public record)"}
                to_llm = [it for it in to_llm if it["id"] not in pre]
            if acfg.get("read_before_filter", True):   # feeds that carry only the headline: read the article first
                from pipeline import reader
                thin_pubs = [it for it in to_llm if it.get("source_kind") in stages._PUBLICATION_KINDS
                             and len(stages._clean(stages.content_text(it))) < reader.MIN_CHARS]
                if thin_pubs:
                    try:
                        st["reader"] = reader.read_thin(ROOT, thin_pubs, cfg, run.log, headless=True,
                                                        max_fetch=int(acfg.get("read_before_filter_max", 60)))
                    except Exception as e:  # noqa: BLE001 - never blocks the filter
                        run.log.warning("reader before filter skipped: %s", e)
            decisions, v, errs = stages.run_filter(backends["filter"], to_llm, system, acfg, run.log)
            decisions.update(pre)
            meta["prompt_versions"]["filter"] = v
            if acfg.get("rescue", True):          # Claude's second look at the model's drops (selection review 11-13)
                rescued, rv, rerrs = stages.run_rescue(backends["rescue"], to_llm,
                                                       decisions, system, acfg, run.log)
                meta["prompt_versions"]["rescue"] = rv
                errs = errs + rerrs
                st["rescued"] = len(rescued)
            kept = [it for it in items if decisions[it["id"]]["keep"]]
            st.update({"items_in": len(items), "kept": len(kept), "dropped": len(items) - len(kept),
                       "dropped_by_rule": len(pre),
                       "model": backends["filter"].label, "errors": errs[:10]})
            if errs:
                st["status"] = "partial"
            run.log.info("filter: %d in, %d kept", len(items), len(kept))
            try:                                 # Jev in the shadow: logged next to the local filter, changes nothing (v0.2.32)
                from pipeline import jev
                js = jev.shadow(ROOT, cfg, run.day, items, decisions, log=run.log.info)
                if js:
                    st["jev"] = js
            except Exception as e:  # noqa: BLE001
                run.log.warning("jev shadow skipped: %s", e)

        with run.stage("rank") as st:
            summaries, v, errs = stages.run_summarize(backends["rank"], kept, system, acfg, run.log)
            meta["prompt_versions"]["summarize"] = v
            tags = [s["tag"] for s in summaries.values()]
            st.update({"items_in": len(kept), "summarized": len(summaries), "failed": len(errs),
                       "full_read": tags.count("FULL READ"), "model": backends["rank"].label,
                       "errors": errs[:10]})
            if errs:
                st["status"] = "partial"

        with run.stage("critique") as st:
            targets = [it for it in kept if it["id"] in summaries and stages.needs_critique(it, summaries[it["id"]])]
            if acfg.get("read_thin", True):            # read the article behind headline-only posts first
                try:
                    from pipeline import reader
                    st["reader"] = reader.read_thin(ROOT, targets, cfg, run.log)
                except Exception as e:  # noqa: BLE001 - never blocks the critique
                    run.log.warning("reader skipped: %s", e)
            critiques, v, errs = stages.run_critique(backends["critique"], targets, summaries, system, acfg, run.log)
            meta["prompt_versions"]["critique"] = v
            verdicts = [c["verdict"] for c in critiques.values()]
            st.update({"items_in": len(targets), "critiqued": len(critiques),
                       "verdicts": {x: verdicts.count(x) for x in stages.VERDICTS if x in verdicts},
                       "model": backends["critique"].label, "errors": errs[:10]})
            if errs:
                st["status"] = "partial"

    recs = stages.build_records(items, decisions, summaries, critiques, meta)
    if recs:
        stages.append_records(summaries_dir, run.day, recs)
    if analyze_only:                             # overnight (2026-11-03): items are read and judged as they arrive;
        for s in ("cluster", "editorial", "write"):          # the 05:00 run only writes the edition
            run.skip(s, "overnight: analysis only")
        return "partial" if any(run.record["stages"].get(s, {}).get("status") in ("partial", "error")
                                for s in ("filter", "rank", "critique")) else "ok"

    latest = stages.latest_summaries(summaries_dir)
    this_run = {r["id"] for r in recs if r.get("keep")}
    if rebrief_day:
        day_ids = _rebrief_ids(archive, briefings_log, rebrief_day)
        entries = [latest[i] for i in day_ids if i in latest and latest[i].get("keep") and latest[i].get("claim")]
    elif reprocess_day:
        entries = [latest[i] for i in this_run]
    else:
        already = stages.briefed_ids(briefings_log)
        entries = [r for r in latest.values() if r.get("keep") and r.get("claim")
                   and (r["id"] in this_run or r["id"] not in already)
                   and r.get("day", "") >= (dt.date.fromisoformat(run.day)
                                            - dt.timedelta(days=acfg.get("process_days", 3) - 1)).isoformat()]
    stages.apply_labels(entries, labels_by_host)
    entries = [r for r in entries if (r.get("importance") or 0) > 1 or r.get("tag") == "FULL READ"]
    # Translated copies of the same post (e.g. example.ai/de/... and /fr/...) never both reach a briefing,
    # even when they were analyzed before the translation rule existed.
    seen_canon, deduped = {}, []
    for r in sorted(entries, key=lambda r: (stages.canonical_url(r["url"]) != r["url"], -(r.get("importance") or 0))):
        c = stages.canonical_url(r["url"])
        if c not in seen_canon:
            seen_canon[c] = r["id"]
            deduped.append(r)
    entries = deduped
    day = rebrief_day or reprocess_day or run.day
    dropped = sum(1 for r in recs if not r.get("keep"))
    if rebrief_day:
        day_ids = _rebrief_ids(archive, briefings_log, rebrief_day)
        dropped = sum(1 for i in day_ids if i in latest and not latest[i].get("keep"))
    v2 = acfg.get("briefing_format", "v2") == "v2"
    if not entries:
        for s in ("cluster", "editorial", "write"):
            run.skip(s, "nothing new to brief")
    elif v2:
        write_v2(run, cfg, backends, system, entries, day, dropped, meta, briefings_log, experiment)
    else:
        run.skip("cluster", "briefing_format v1")
        run.skip("editorial", "briefing_format v1")
        with run.stage("write") as st:
            md0, order = stages.render_briefing(day, entries, [], {}, 0, acfg.get("max_full_read", 6),
                                                acfg.get("max_worth_knowing", 12))
            numbered = {i: n for n, i in enumerate(order, 1)}
            top = sorted((r for r in entries if r["id"] in numbered),
                         key=lambda r: numbered[r["id"]])[:acfg.get("topline_items", 8)]
            bullets, tv = stages.topline(backends["write"], [(numbered[r["id"]], r) for r in top], system, run.log)
            models = sorted({b.label for b in backends.values()})
            md, order = stages.render_briefing(day, entries, bullets, {
                "models": ", ".join(models),
                "generated": dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")}, dropped,
                acfg.get("max_full_read", 6), acfg.get("max_worth_knowing", 12))
            st.update(save_briefing(run, cfg, day, md, order, entries, models,
                                    {**meta["prompt_versions"], "topline": tv}, briefings_log))
            st["topline_bullets"] = len(bullets)
    for s in ("filter", "rank", "critique", "cluster", "editorial", "write"):
        if run.record["stages"].get(s, {}).get("status") in ("partial", "error"):
            status = "partial"
    return status


def _fetch_more(run: Run, budget, res: dict, row: dict, fn) -> dict | None:
    """One more fetcher in the fetch stage (Gmail, Bluesky, Slack, X) under the stage's wall clock
    (pipeline/fetchbudget.py). Its items and source rows are merged into res. It can never fail the run: 12-08 a Gmail
    BrokenPipeError after a 13-hour read failed the whole run and there was no edition. -> its result, or None."""
    from pipeline import fetchbudget
    state, out = fetchbudget.call(fn, budget, name=f"fetch-{row['kind']}")
    if state == "ok":
        res["items"] += out["items"]
        res["sources"] += out["sources"]
        res["skipped"] = (res.get("skipped") or []) + list(out.get("skipped") or [])
        res["cadence_skipped"] = (res.get("cadence_skipped") or []) + list(out.get("cadence_skipped") or [])
        return out
    if state == "skipped":
        res["skipped"] = (res.get("skipped") or []) + [row["person"]]
        run.log.warning("  SKIP %s: %s", row["person"], out)
    else:
        res["sources"].append({**row, "status": "error", "error": out})
        run.log.warning("  FAIL %s: %s", row["person"], out)
    return None


def cmd_run(cfg: dict, lookback_hours=None, commit=True, no_llm=False, stages_only=False,
            reprocess_day=None, limit=None, rebrief_day=None, experiment=None, analyze_only: bool = False,
            light: bool = False, net: dict | None = None) -> int:
    """light=True: feeds, Bluesky and X only (no newsletters, no Slack) — the morning check's quick look (R4).
    net: cmd_daily's network wait ({"ok", "note"}, pipeline/netcheck.py); None = check DNS once here, no wait."""
    paths = cfg["paths"]
    src_file = ROOT / paths["sources"]
    if not src_file.exists() and not (stages_only or reprocess_day or rebrief_day):
        print("No sources.yaml yet. Run: python run.py --verify-sources")
        return 1
    rows = (yaml.safe_load(src_file.read_text("utf-8")) or {}).get("sources") or [] if src_file.exists() else []
    archive = Archive(ROOT, paths)
    run = Run(archive, ROOT / paths["logs"], cfg)
    run.record["profile"] = cfg.get("tuning_profile") or {}
    if experiment:
        run.record["experiment"] = experiment
    status = "ok"
    try:
        fetching = not (stages_only or reprocess_day or rebrief_day)
        if fetching:
            from pipeline import netcheck              # 12-01 → 12-08: no DNS, 80 sources "failing" at once
            if net is None:
                net = netcheck.wait(cfg, until_deadline=False, log=run.log.warning)
            if net.get("note"):
                run.record["network"] = net["note"]       # process info for the owner; never in the edition
        if not fetching:
            run.skip("fetch", "stages-only run" if stages_only else f"reprocess {reprocess_day or rebrief_day}")
        elif not net["ok"]:
            run.skip("fetch", net.get("skip_reason") or "network down")
            if analyze_only:                           # overnight / morning check: nothing new to read; next slot
                for s in ("filter", "rank", "critique", "cluster", "editorial", "write", "audio"):
                    run.skip(s, "network down")
                no_llm = True
            else:                                      # the daily run, past the wait: write from the archive
                run.record["limited"] = net.get("limited") or "built from archive: network down"
                run.log.warning("%s: building from the archived items, no live fetch",
                                net.get("skip_reason") or "network still down")
            status = "partial"
        else:
            with run.stage("fetch") as st:
                from pipeline import sourcedecisions       # 12-15: weekly / monthly / paused sources (source_decisions.yaml)
                plan = sourcedecisions.plan(ROOT)
                rows = plan.filter_rows(rows, float(lookback_hours or (cfg.get("fetch") or {}).get("lookback_hours", 36)))
                run.log.info("fetching %d sources%s", len(rows),
                             f" ({len(plan.skipped)} not due today)" if plan.skipped else "")
                from pipeline import fetchbudget           # quality push 2: a wall clock on the whole stage (12-08)
                budget = fetchbudget.from_cfg(cfg)
                res = fetch.fetch_all(rows, cfg, archive, run.run_id, run.log, lookback_hours, budget=budget)
                res["cadence_skipped"] = list(plan.skipped)
                res, out = netcheck.retry_on_outage(
                    res, rows, lambda again: fetch.fetch_all(again, cfg, archive, run.run_id, run.log, lookback_hours,
                                                             budget=budget),
                    cfg, log=run.log.warning)
                if out:
                    st["outage"] = out
                    run.record["network"] = "; ".join(x for x in (run.record.get("network"), (
                        f"outage during fetch at {out['at']}, retried at {out['retried_at']}"
                        + (" (still down)" if out["still_down"] else " (back)"))) if x)
                    if out["still_down"] and not analyze_only:
                        run.record["limited"] = "built from archive: network down during fetch"
                if (cfg.get("email_sources") or {}).get("enabled") and not light:
                    from pipeline import mailsource
                    mres = _fetch_more(run, budget, res, {"person": "Gmail newsletters", "kind": "email", "url": "gmail"},
                                       lambda: mailsource.fetch(ROOT, cfg, run.run_id, run.log, budget=budget))
                    if mres is not None:
                        st["newsletters"] = {"new": len(mres["items"]), "unlisted": len(mres["unlisted"])}
                        run.log.info("  gmail newsletters: %d new item(s), %d unlisted sender(s)",
                                     len(mres["items"]), len(mres["unlisted"]))
                if (cfg.get("bluesky") or {}).get("lists") or (cfg.get("bluesky") or {}).get("own"):
                    from pipeline import bluesky
                    bres = _fetch_more(run, budget, res, {"person": "Bluesky", "kind": "bluesky", "url": "bluesky"},
                                       lambda: bluesky.fetch(cfg, run.run_id, run.log, lookback_hours, budget=budget))
                    if bres is not None:
                        st["bluesky_lists"] = {"new": len(bres["items"])}
                if (cfg.get("slack") or {}).get("enabled") and not light:
                    from pipeline import slacksource
                    sres = _fetch_more(run, budget, res, {"person": "Links Steven shared", "kind": "shared", "url": "slack"},
                                       lambda: slacksource.fetch(ROOT, cfg, run.run_id, run.log, lookback_hours))
                    if sres is not None:
                        st["shared_links"] = {"new": len(sres["items"])}
                if (cfg.get("slack") or {}).get("channels") and not light:
                    from pipeline import slacksource as _ss       # more channels' links, read by the bot (10-31)
                    cres = _fetch_more(run, budget, res, {"person": "Slack channels", "kind": "shared", "url": "slack"},
                                       lambda: _ss.fetch_channels(ROOT, cfg, run.run_id, run.log, lookback_hours))
                    if cres is not None:
                        st["shared_channels"] = {"new": len(cres["items"])}
                if (ROOT / "x.yaml").exists() and (cfg.get("x") or {}).get("enabled", True):
                    from pipeline import xsource
                    covered = set()
                    try:                                # 12-23 X-Relay: Steven's lists, one request per list
                        from pipeline import xrelay
                        rel = xrelay.run(ROOT, cfg, xsource.load_x(ROOT)["instances"], log=run.log.info)
                        covered = rel["covered"]
                        st["x_relay"] = {"lists": len(rel["lists"]), "posts": sum(l["posts"] for l in rel["lists"])}
                        if rel["backup"]:               # the paid backup read lists the free mirrors could not
                            st["x_relay"]["backup_usd"] = round(sum(b["usd"] for b in rel["backup"]), 4)
                            run.log.warning("  X-Relay: paid backup (SocialData) read %d list(s), $%.4f",
                                            len(rel["backup"]), st["x_relay"]["backup_usd"])
                        bal = xrelay.balance(ROOT, cfg, refresh=bool(rel["backup"]), log=run.log.info)
                        if bal and bal["usd"] is not None:
                            st["x_relay"]["socialdata_usd"] = bal["usd"]
                            if bal["alert"] and not analyze_only:     # Steven, 12-23: a week left, at the past rate
                                _alert(cfg, "socialdata-low", day=run.day, detail=xrelay.runway_text(bal))
                        if rel["down"]:
                            st["x_relay"]["down"] = rel["down"]
                            run.log.warning("  FAIL X-Relay: %s", rel["down"])
                            if not analyze_only and xrelay.should_alert(ROOT):
                                _alert(cfg, "x-relay", day=run.day, detail=rel["down"])
                    except Exception as e:  # noqa: BLE001 - never blocks the briefing
                        run.log.warning("X-Relay not read: %s", e)
                    xres = _fetch_more(run, budget, res, {"person": "X", "kind": "x", "url": "x"},
                                       lambda: xsource.fetch(ROOT, cfg, run.run_id, run.log, lookback_hours, budget=budget,
                                                             covered=covered))
                    if xres is not None:
                        st["x"] = {"new": len(xres["items"]), "mirror": xres["instance"]}
                        if xres.get("down"):            # 12-21: a stale reader is an alert, not three silent days
                            st["x"]["down"] = xres["down"]
                    pulled = 0
                    try:                                # 12-21: Steven's X lists, read at 04:00 in the reading Chrome
                        from pipeline import xbrowser   # (or saved by hand): data/raw/x-pulls/, imported once
                        pulls = xbrowser.pending_pulls(ROOT, dt.date.today())
                        for f in pulls:
                            got = xsource.import_pull(ROOT, cfg, f, run.run_id)["items"]
                            res["items"] += got
                            pulled += len(got)
                        if pulls:
                            res["sources"].append({"person": "X lists", "kind": "x", "url": "https://x.com/i/lists",
                                                   "status": "ok", "new": pulled, "entries": pulled})
                            st["x_lists"] = {"files": len(pulls), "posts": pulled}
                            xbrowser.mark_imported(ROOT, [f.name for f in pulls])
                            run.log.info("  X lists (relay or capture): %d file(s), %d post(s)", len(pulls), pulled)
                    except Exception as e:  # noqa: BLE001 - never blocks the briefing
                        run.log.warning("X list pulls not imported: %s", e)
                    if xres is not None and xres.get("down") and not pulled and not analyze_only:
                        _alert(cfg, "x", day=run.day, detail=xres["down"])
                if (cfg.get("guests") or {}).get("enabled") and (ROOT / "perspective.md").exists():
                    from pipeline import guests         # 12-23: tracked voices on vetted channels + Steven's picks
                    gres = _fetch_more(run, budget, res, {"person": "Guest sweep", "kind": "guests", "url": "guests"},
                                       lambda: guests.fetch(ROOT, cfg, run.run_id, run.log))
                    if gres is not None:
                        st["guests"] = {"new": len(gres["items"])}
                if res.get("cadence_skipped"):          # not due today: never a failure, never "partial"
                    st["cadence"] = {"skipped": len(res["cadence_skipped"]), "sources": res["cadence_skipped"][:200]}
                    run.log.info("not due today (source_decisions.yaml): %d source(s)", len(res["cadence_skipped"]))
                try:
                    noted = sourcedecisions.record(ROOT, res["sources"])
                    if noted:
                        st.setdefault("cadence", {})["recorded"] = noted
                except Exception as e:  # noqa: BLE001 - never blocks the briefing
                    run.log.warning("source cadence state not saved: %s", e)
                if res.get("skipped"):
                    st["budget"] = {"minutes": round(budget.seconds / 60, 1), "skipped": res["skipped"]}
                    st["status"] = "partial"
                    status = "partial"
                    run.log.warning("fetch budget (%.0f min) spent: skipped %s", budget.seconds / 60,
                                    ", ".join(res["skipped"])[:300])
                before = archive.known_ids()
                added = archive.add_items(res["items"], run.day)
                try:                            # public record: who/what of Steven's world is mentioned
                    from pipeline import record
                    fresh = [it for it in res["items"] if it.get("id") not in before]
                    st["mentions"] = record.log_mentions(ROOT, run.day, run.run_id, record.scan(fresh, cfg), cfg)
                except Exception as e:  # noqa: BLE001 - never blocks the briefing
                    run.log.warning("mention scan failed: %s", e)
                failed = [s for s in res["sources"] if s["status"] != "ok"]
                st.update({"sources_total": len(rows), "sources_failed": len(failed),
                           "items_new": added, "window_since": res["since"],
                           "raw_file": str(archive.raw_file(run.day).relative_to(ROOT)) if added else "",
                           "per_source": res["sources"]})
                if failed:
                    st["status"] = "partial"
                    status = "partial"
        if no_llm:
            for s in ("filter", "rank", "critique", "cluster", "editorial", "write", "audio"):
                if s not in run.record["stages"] or run.record["stages"][s].get("status") != "skipped":
                    run.skip(s, "--no-llm")
        else:
            if analyze_only:
                run.record["kind"] = "overnight"
            s2 = run_llm_stages(run, cfg, archive, reprocess_day, limit, rebrief_day, experiment, analyze_only)
            if s2 == "error":
                status = "partial" if run.record["stages"]["fetch"].get("status") in ("ok", "partial") else "error"
            elif s2 == "partial":
                status = "partial"
            if run.record["stages"].get("write", {}).get("status") == "ok":
                if not (experiment or rebrief_day or reprocess_day) and (cfg.get("deepdive") or {}).get("enabled"):
                    try:                         # write and check today's deep dive now: the briefing hands off
                        from pipeline import deepdive   # to it only if its script passed the checks
                        prev = deepdive.latest(ROOT, run.day) or {}
                        if prev.get("draft"):    # drafted yesterday afternoon (a failed draft is "advance", not "draft")
                            fb = deepdive.apply_draft_feedback(ROOT, cfg, run.day, log=run.log.info)
                            run.log.info("deep dive: yesterday's draft%s%s", " + your take" if fb.get("take") else "",
                                         " · revised from your notes" if fb.get("revised") else "")
                        else:                    # no usable draft (12-16: the 15:30 draft failed): write one now
                            run.record["deepdive_no_draft"] = str(prev.get("reason") or "no draft from yesterday")[:200]
                            run.log.info("deep dive: no draft for today (%s); writing it now",
                                         run.record["deepdive_no_draft"][:160])
                            if deepdive.plan_today(ROOT, cfg, run.day, log=run.log.info):
                                deepdive.run_or_next(ROOT, cfg, run.day, log=run.log.info, tts=False)
                    except Exception as e:  # noqa: BLE001
                        run.log.warning("deep dive skipped: %s", e)
                    _align_with_deepdive(run, cfg, run.day)
                    _deepdive_missing(run, cfg)
                if not experiment and (cfg.get("analysis") or {}).get("presend_check", True):
                    _presend_check(run, cfg, rebrief_day or reprocess_day or run.day)   # before the audio and the takes
                if not experiment:
                    _fidelity(run, cfg, rebrief_day or reprocess_day or run.day)
                    _ledger(run, cfg, rebrief_day or reprocess_day or run.day)
                make_audio(run, cfg, rebrief_day or reprocess_day or run.day, experiment)
    except Exception as e:  # noqa: BLE001
        import traceback
        run.log.error("run failed: %s\n%s", e, traceback.format_exc())
        status = "error"
    finally:
        run.finish(status)
        if commit and cfg.get("archive", {}).get("git_commit", True):
            fs = run.record["stages"]["fetch"]
            ws = run.record["stages"]["write"]
            msg = (f"archive: run {run.run_id} ({status}), {fs.get('items_new', 0)} new items"
                   + (f", briefing {ws['file']}" if ws.get("file") else ""))
            if experiment:
                msg = f"experiment: {experiment} on {rebrief_day} ({status}), {ws.get('file', '')}"
            run.log.info("git: %s", archive.git_commit(msg))
            if cfg.get("archive", {}).get("push"):
                from pipeline import publish
                try:
                    run.log.info("backup: %s", publish.backup_push(ROOT))
                except RuntimeError as e:
                    run.log.warning("backup push failed: %s", e)
    st = run.record["stages"]
    print(f"\nRun {run.run_id}: {status}.")
    for name, s in st.items():
        extra = s.get("error") or s.get("reason") or ""
        print(f"  {name:9} {s.get('status', ''):8} {extra}")
    if st["write"].get("file"):
        print(f"Briefing: {st['write']['file']}")
    print(f"Log: {run.record['log']}")
    return 0 if status in ("ok", "partial") else 1


def cmd_doctor(cfg: dict) -> int:
    """Environment check: Python, packages, LLM backends, sources, git, archive size."""
    import importlib
    import platform
    import subprocess
    ok = True

    def line(status, what, detail=""):
        nonlocal ok
        ok = ok and status != "FAIL"
        print(f"  {status:4} {what}" + (f": {detail}" if detail else ""))

    print("news-pipeline doctor")
    v = sys.version_info
    line("OK" if v >= (3, 9) else "FAIL", "python", f"{platform.python_version()} at {sys.executable}")
    for mod in ("feedparser", "httpx", "yaml", "flask", "markdown", "dotenv"):
        try:
            m = importlib.import_module(mod)
            line("OK", f"package {mod}", getattr(m, "__version__", ""))
        except ImportError:
            line("FAIL", f"package {mod}", "missing: run ./np setup")
    seen = set()
    for stage in ("filter", "rank", "critique", "write"):
        b = llm.for_stage(cfg, stage)
        if b.label in seen:
            continue
        seen.add(b.label)
        try:
            b.check()
            line("OK", f"llm {b.label}", f"used for {stage}" + ("" if stage == "filter" else "+"))
        except llm.LLMError as e:
            line("FAIL", f"llm {b.label}", str(e))
    src = ROOT / cfg["paths"]["sources"]
    n = len((yaml.safe_load(src.read_text("utf-8")) or {}).get("sources") or []) if src.exists() else 0
    line("OK" if n else "FAIL", "sources.yaml", f"{n} verified sources")
    g = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True)
    line("OK" if g.returncode == 0 else "FAIL", "git", f"{len(g.stdout.splitlines())} uncommitted change(s)")
    size = sum(f.stat().st_size for f in (ROOT / "data").rglob("*") if f.is_file()) if (ROOT / "data").exists() else 0
    line("OK", "archive size", f"{size / 1e6:.1f} MB in data/")
    print("All good." if ok else "Some checks failed (see FAIL lines).")
    return 0 if ok else 1


def wait_for_network(minutes: int = 10, host: str = "bsky.app") -> bool:
    """True once DNS resolves (the 2026-10-10 runs fired while the Mac had no network)."""
    import socket
    import time
    deadline = time.monotonic() + minutes * 60
    while True:
        try:
            socket.getaddrinfo(host, 443)
            return True
        except OSError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(30)


def _owner() -> dict:
    from pipeline.owner import get
    return get(ROOT)


def _notify(title: str, msg: str) -> None:
    import subprocess
    if sys.platform == "darwin":
        subprocess.run(["osascript", "-e", f'display notification "{msg.replace(chr(34), chr(39))[:220]}" '
                        f'with title "{title}"'], capture_output=True)


def _next_try(cfg: dict) -> str:
    """The next scheduled daily time today ("" if this was the last one)."""
    now = dt.datetime.now().strftime("%H:%M")
    later = [t for t in sorted(str(x) for x in (cfg.get("schedule") or {}).get("times", [])) if t > now]
    return later[0] if later else ""


def _wait_live(cfg: dict, day: str) -> bool:
    """Wait until GitHub Pages serves today's pages (up to publish.wait_live_seconds, default 300; a failed Pages
    build gets one rebuild). False = not live: the caller holds the email (2026-11-09: it went out with links to a
    page Pages had failed to build, and the site served the day before for 9 hours)."""
    try:
        from pipeline import publish
        timeout = int((cfg.get("publish") or {}).get("wait_live_seconds", 300))
        if publish.wait_live(cfg, day, timeout=timeout):
            return True
        if not wait_for_network(minutes=1):      # 11-18: the connection dropped between the push and the check;
            print("site check: no network; waiting for it before deciding")       # that is not a failed build
            if wait_for_network(minutes=int((cfg.get("publish") or {}).get("retry_minutes", 120))):
                return publish.wait_live(cfg, day, timeout=timeout)
        return False
    except Exception as e:  # noqa: BLE001 - a broken check never blocks the email, a failed build does
        print(f"site check skipped: {e}")
        return True


def _publish_and_verify(cfg: dict, today: str, alert: bool = True) -> bool:
    """Publish, wait until live, then check that readers' pages, feeds and audio answer. False = don't email:
    if the live check fails the previous site is put back first (shipped editions never break)."""
    if _publish_with_retry(cfg):
        if alert:
            _alert(cfg, "publish", detail="See logs/last-command.txt for the error. The live site was not changed.",
                   next_try=_next_try(cfg))
        return False
    if not _wait_live(cfg, today):
        _alert(cfg, "publish", detail="The site was pushed but GitHub Pages is not serving today's pages (see the "
                                      "Pages build in logs/last-command.txt). The email is held until a publish "
                                      "passes; the next retry publishes again.", next_try=_next_try(cfg))
        return False
    from pipeline import publish, shipped
    bad = shipped.verify_live(ROOT, (cfg.get("publish") or {}).get("site_url", ""))
    if not bad:
        return True
    try:
        msg = publish.restore(ROOT, cfg)
    except Exception as e:  # noqa: BLE001
        msg = f"restore failed: {e}"
    print(f"After-publish check failed ({'; '.join(bad[:4])}); {msg}")
    _alert(cfg, "publish", detail=f"After publishing, these didn't answer: {'; '.join(bad[:6])}. {msg}. "
                                  "The email is held until a publish passes.", next_try=_next_try(cfg))
    return False


def _publish_with_retry(cfg: dict, sleep=None) -> int:
    """cmd_publish, retried through a flaky connection (11-17/18: the hotel Wi-Fi dropped DNS twice a morning, once
    exactly at the push, and the edition then waited 90 min for the next scheduled slot). Waits for DNS, publishes,
    and on failure tries again every publish.retry_every_minutes (10) for up to publish.retry_minutes (120).
    -> 0 when published; the last non-zero code otherwise."""
    import time
    pc = cfg.get("publish") or {}
    every = max(1, int(pc.get("retry_every_minutes", 10)))
    budget = int(pc.get("retry_minutes", 120))
    sleep = sleep or time.sleep
    deadline = time.monotonic() + budget * 60
    attempt = 0
    while True:
        attempt += 1
        code = cmd_publish(cfg) or 0
        if code == 0:
            if attempt > 1:
                print(f"publish: succeeded on attempt {attempt}")
            return 0
        print(f"publish: attempt {attempt} failed (exit {code})")
        if time.monotonic() >= deadline or budget <= 0:
            print(f"publish: giving up after {attempt} attempt(s) over {budget} min; the next scheduled run retries")
            return code
        sleep(every * 60)
        while not wait_for_network(minutes=every) and time.monotonic() < deadline:
            print("publish: still no network; waiting")


def _publish_standalone(cfg: dict, sleep=None) -> int:
    """./np publish (corrections, takes, queue jobs) retries like the daily run, for publish.standalone_retry_minutes
    (30): on 12-10 one HTTP 408 at the push and the standalone publish gave up until a manual retry the next day."""
    pc = cfg.get("publish") or {}
    return _publish_with_retry({**cfg, "publish": {**pc, "retry_minutes": int(pc.get("standalone_retry_minutes", 30))}},
                               sleep=sleep)


def _alert(cfg: dict, kind: str, **kw) -> None:
    try:
        from pipeline import alerts
        alerts.send(ROOT, cfg, kind, **kw)
    except Exception as e:  # noqa: BLE001 - an alert never breaks the run
        print(f"alert skipped: {e}")


def _gate_alert(cfg: dict, err: str, when: str = "morning") -> None:
    from pipeline import release
    if "approval" in err:
        _alert(cfg, "approval", detail=err, files=release.changed_sensitive(ROOT), when=when,
               next_try=_next_try(cfg) if when == "morning" else "")
    else:
        _alert(cfg, "gate", detail=err, when=when, next_try=_next_try(cfg) if when == "morning" else "")


def _make_podcast(cfg: dict, today: str):
    """One podcast episode: briefing (with any takes), hand-off, deep dive."""
    try:
        from pipeline import deepdive
        if (deepdive.latest(ROOT, today) or {}).get("status") == "published":
            deepdive.make_podcast(ROOT, cfg, today)
            if cfg.get("archive", {}).get("git_commit", True):
                Archive(ROOT, cfg["paths"]).git_commit(f"deep dive {today}: recorded",
                                                       paths=(deepdive.DIR, deepdive.LOG, "data/episodes.json"))
    except Exception as e:  # noqa: BLE001
        print(f"podcast episode skipped: {e}")


def _takes_step(cfg: dict, today: str) -> dict:
    """Steven's takes (pipeline/takes.py): the private email, the hold until takes.cutoff or "done", the privacy
    hold, the takes in the site, email and audio. Never fails the edition: on any error it ships as before."""
    from pipeline import takes
    if not takes.tcfg(cfg)["enabled"]:
        return {}
    import os
    try:
        if (cfg.get("analysis") or {}).get("accuracy_audit", True):
            try:                                  # 2026-11-04: the accuracy audit runs before the takes email, so its
                _accuracy_audit(cfg, today, alert=False)    # findings are choices for Steven, not an alert after sending
            except Exception as e:  # noqa: BLE001
                print(f"accuracy audit skipped: {e}"[:160])
        from pipeline import drivedocs                # the held edition as a Google Doc too (to read anywhere)
        drive = drivedocs.save_day(ROOT, cfg, today, final=False, log=print)
        print(takes.send_email(ROOT, cfg, today, drive=drive.get("briefing", "")))
        takes.mark_pending(ROOT, today, os.getpid())
        print(f"Holding the edition for your takes until {takes.tcfg(cfg)['cutoff']} (or a \"done\" reply)...")
        st = takes.wait(ROOT, cfg, today, log=print)
        if st.get("held") or st.get("unknown"):
            print(takes.report_email(ROOT, cfg, today, st))
        try:                                      # fact-check choices (Steven's, else the recommendation), applied
            from pipeline import factopts         # before anything is published; audio re-recorded if it changed
            fx = factopts.apply(ROOT, cfg, today, st.get("fact_choices") or {}, log=print)
            if fx["deepdive_changed"]:
                from pipeline import deepdive
                deepdive.revoice(ROOT, cfg, today)
            if fx["edition_changed"]:
                cmd_audio(cfg, today)
        except Exception as e:  # noqa: BLE001 - the edition still ships, as written
            print(f"fact-check choices not applied: {e}"[:200])
        print(takes.revoice(ROOT, cfg, today, st, log=print))
        if cfg.get("archive", {}).get("git_commit", True):
            print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"takes {today}: {len(st.get('published', []))} published",
                                                                paths=(takes.DIR, "data/commentary")))
        return st
    except Exception as e:  # noqa: BLE001
        print(f"takes skipped, the edition ships without them: {e}")
        return {}
    finally:
        takes.mark_released(ROOT, today)


def _restore_released(cfg: dict, today: str) -> dict:
    """The daily launch comes first (Steven, 12-20): protected files changed outside a release no longer hold the
    edition. They are set aside and the last release's versions put back (release.restore_released); Steven gets a
    notification and the action-needed email. Off with release.restore_for_launch: false."""
    if (cfg.get("release") or {}).get("restore_for_launch") is False:
        return {}
    try:
        from pipeline import release
        r = release.restore_released(ROOT, log=print)
    except Exception as e:  # noqa: BLE001 - never stops the run; the gate still decides what goes out
        print(f"restore for launch skipped: {e}"[:200])
        return {}
    if r.get("restored") or r.get("removed"):
        files = r["restored"] + r["removed"]
        _notify("News pipeline: protected files put back",
                f"{len(files)} file(s) changed outside a release were set aside so today's edition runs on {r['tag']}.")
        _alert(cfg, "gate", day=today, detail=f"Protected files changed outside a release were set aside in {r['saved']} "
               f"and put back as in {r['tag']}, so today's edition runs on released code: {', '.join(files)[:400]}. "
               "Ship the change through dev, or copy it back and approve it.", files=files)
    elif r.get("error"):
        print(f"restore for launch: {r['error']}")
    return r


def _retry_outbound(cfg: dict, today: str) -> int:
    """A later scheduled run: if today's edition was built but never emailed (the release gate blocked it, say),
    send what was held back once the gate passes. Nothing is sent twice: email and labels skip what is done."""
    from pipeline import mailer, release
    if not (cfg.get("email") or {}).get("enabled") or today in mailer.sent_days(ROOT):
        print("Nothing to do.")
        return 0
    from pipeline import takes
    if takes.waiting(ROOT, today):                # the morning run is holding the edition for Steven's takes
        print(f"Held for your takes until {takes.tcfg(cfg)['cutoff']}: the morning run is waiting; nothing to do.")
        return 0
    _restore_released(cfg, today)
    try:
        release.require(ROOT, cfg, "held-back publish and email")
    except Exception as e:  # noqa: BLE001
        print(f"Still held back: {e}")
        _notify("News pipeline: approval needed", "Today's edition is built but not sent. ./np release-check approve")
        _gate_alert(cfg, str(e))
        return 0
    if takes.tcfg(cfg)["enabled"] and not takes.state(ROOT, today).get("released_at"):
        _takes_step(cfg, today)                  # the morning run stopped before the takes step finished
        _make_podcast(cfg, today)
    print("Sending what the release gate held back...")
    if cfg.get("publish", {}).get("auto") and not _publish_and_verify(cfg, today):
        print("Email held: the site isn't safely published.")
        return 0
    from pipeline import drivedocs
    drivedocs.save_day(ROOT, cfg, today, final=True, log=print)
    if cmd_email(cfg, ["send", today]):
        _alert(cfg, "email", detail="See the latest logs/cmd-daily-*.txt for the error.")
    _morning_note(cfg, today)
    if (cfg.get("email_sources") or {}).get("enabled") and (cfg.get("email_sources") or {}).get("day_labels", True):
        cmd_newsletters(cfg, ["label", today])
    try:                                         # the Slack morning post too (2026-11-01: the held path skipped it)
        from pipeline import slackpost
        if slackpost.pcfg(cfg).get("enabled") and today in mailer.sent_days(ROOT):
            r = slackpost.post(ROOT, cfg, today, log=print)
            if r.get("skipped"):
                print(f"Slack post skipped: {r['skipped']}")
        if slackpost.qcfg(cfg).get("enabled") and slackpost.promo_due(today) and today in mailer.sent_days(ROOT):
            r = slackpost.post_promo(ROOT, cfg, today, log=print)
            if r.get("skipped"):
                print(f"Slack promo skipped: {r['skipped']}")
    except Exception as e:  # noqa: BLE001
        print(f"Slack post skipped: {e}")
    _notify("News pipeline", "Today's edition sent (it had been held back by the release gate).")
    return 0


def cmd_compute(cfg: dict, argv: list) -> int:
    """./np compute [weeks|days [N]|json]: model and run time per ISO week (or day), measured or estimated."""
    import json as _json
    from pipeline import compute
    what = (argv or ["weeks"])[0]
    rows = compute.series(ROOT)
    if what == "json":
        print(_json.dumps({"days": rows, "weeks": compute.weekly(ROOT, rows=rows), "methods": compute.METHODS},
                         indent=1, ensure_ascii=False))
        return 0
    if what == "days":
        n = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 14
        print(compute.table(rows[-n:], "day"))
    else:
        print(compute.table(compute.weekly(ROOT, rows=rows), "week"))
    print("\nminutes; est = yes where model time is estimated from runs.jsonl and the run logs, "
          "no where data/compute/llm-calls.jsonl measured it. Fields: pipeline/compute.py METHODS.")
    return 0


def cmd_review(cfg: dict, argv: list) -> int:
    """./np review weekly [DAY]: the weekly quality review from local files (docs/reviews/<DAY>-weekly-review.md)"""
    from pipeline import review
    if not argv or argv[0] != "weekly":
        print(cmd_review.__doc__)
        return 1
    day = argv[1] if len(argv) > 1 else dt.date.today().isoformat()
    out = review.run(ROOT, cfg, day)
    if cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"weekly quality review {day}",
                                                            paths=(str(out.relative_to(ROOT)),)))
    return 0


def _wake_schedule(cfg: dict | None = None) -> int:
    """Wake (or power on) this Mac before the first overnight run every day. pmset needs an administrator: macOS asks
    for the password in its own dialog; the pipeline never sees it. The overnight job then keeps it awake to 05:45."""
    import subprocess
    if sys.platform != "darwin":
        print("wake schedule: macOS only")
        return 1
    cfg = cfg or load_config()
    from pipeline import clock
    at = clock.wake_at(cfg)                       # 11-21: in the Mac's own clock, from the Toronto schedule
    script = f'do shell script "pmset repeat wakeorpoweron MTWRFSU {at}" with administrator privileges'
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=300)
    if r.returncode:
        print("wake schedule not set:", (r.stderr or r.stdout).strip()[:200])
        return r.returncode
    print(subprocess.run(["pmset", "-g", "sched"], capture_output=True, text=True).stdout.strip())
    return 0


def cmd_overnight(cfg: dict, slot: str = "") -> int:
    """./np overnight (schedule.overnight, 23:30 / 01:30 / 03:30 by default; Steven, 2026-11-03): fetch and judge the
    night's items as they arrive (filter, rank, critical pass), so the 05:00 run only reads the last hour and writes.
    The last slot also checks the day's deep-dive draft sentence by sentence, while there is time to fix it."""
    from pipeline import schedule
    try:                                        # 12-23 guest sweep: once a day, the first overnight slot after midnight,
        from pipeline import guests             # so the 03:30 and 05:00 fetches read its finds (never blocks the run)
        if guests.due(ROOT, cfg):
            r = guests.daily(ROOT, cfg)
            if r["failed"]:
                _alert(cfg, "guests", day=r["day"], detail="guest sweep failed: " + ", ".join(r["failed"]))
    except Exception as e:  # noqa: BLE001
        print(f"guest sweep skipped: {e}")
    import time
    from pipeline import clock, morning, stages
    if _on_battery():                           # 12-24: on battery macOS sleeps in short wakes, the run crawled for 9 h
        print("The Mac is on battery: this overnight run may crawl (caffeinate -s only holds it awake on AC).")
        _alert(cfg, "power", day=dt.date.today().isoformat(), detail="pmset reports Battery Power at the start of the run.")
    dl = morning.overnight_deadline(cfg)
    if dl:                                      # 12-24: stop before the 05:00 run needs the model
        stages.set_stop_at(time.time() + (dl - clock.now(cfg)).total_seconds())
        print(f"Overnight deadline {dl.strftime('%H:%M')}: the run stops there; the rest waits for the 05:00 run")
    try:
        code = cmd_run(cfg, analyze_only=True)
    finally:
        stages.set_stop_at(None)
    last = (schedule.times(cfg, "overnight") or [""])[-1]
    if slot and slot == last:
        from pipeline import deepdive
        day = dt.date.today().isoformat()
        if (ROOT / deepdive.DIR / f"{day}.parts.json").exists():
            try:
                print(f"Overnight: checking today's deep-dive draft ({day})")
                _audit_deepdive_dry(cfg, day)
            except Exception as e:  # noqa: BLE001 - a check, never a failure
                print(f"deep-dive check skipped: {e}")
    return code


def _rebuild_net(why: str) -> dict:
    """cmd_run's `net` for the watchdog's rebuild: skip the fetch, build from the archive, say why on the record."""
    return {"ok": False, "note": why, "skip_reason": why, "limited": f"built from archive: {why}"}


def _daily_pids() -> list:
    """Processes of a daily run (run.py --daily) other than this one; tests never look at the real machine."""
    import os
    import subprocess
    if os.environ.get("NP_TESTING"):
        return []
    r = subprocess.run(["pgrep", "-f", "run.py --daily"], capture_output=True, text=True)
    return [int(x) for x in r.stdout.split() if x.isdigit() and int(x) != os.getpid()]


def _on_battery() -> bool:
    """True when the Mac runs on battery (12-24: caffeinate -s holds the Mac awake on AC only)."""
    import os
    import subprocess
    if os.environ.get("NP_TESTING") or sys.platform != "darwin":
        return False
    try:
        out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "Battery Power" in out


def _stop_stale_run(cfg: dict, who: str) -> dict | None:
    """12-24: an older run still alive at the first daily time holds the model (Ollama): stop it, close its record,
    tell Steven, rather than wait behind it. -> the stale run's description, or None."""
    import os
    from pipeline import morning
    v = morning.stale_run(ROOT, cfg, me=os.getpid())
    if not v:
        return None
    print(f"{who}: {v['why']}; stopping it")
    stopped = morning.stop_run(v["pid"])
    if stopped:
        morning.close_run(ROOT, cfg, v, who=who)
    detail = f"{v['why']}. " + ("It was stopped so today's edition is not held up." if stopped
                                else "It could not be stopped from here.")
    _alert(cfg, "late", day=dt.date.today().isoformat(), detail=detail)
    return {**v, "stopped": stopped}


def _edition_watchdog(cfg: dict, today: str) -> int | None:
    """The 08:00 check's first question (quality push 1): was today's edition built? 12-08 the 05:00 run hung on a
    Gmail read for 13 hours and this check said "nothing to do". If the edition is missing, or the run that should
    write it is stuck (pipeline/morning.py watchdog) or dead, Steven is alerted and the edition is rebuilt from the
    items already archived (cmd_daily with no fetch: takes, publish and email follow as on any morning). A stuck run
    is stopped first; one that can't be stopped is only reported. -> None when there is nothing to do (the usual
    morning check goes on), else the rebuild's exit code."""
    from pipeline import morning, schedule, clock
    w = morning.wcfg(cfg)
    if not w["watchdog"]:
        return None
    first = (schedule.times(cfg, "daily") or ["05:00"])[0]
    if clock.now(cfg).strftime("%H:%M") < first:
        return None                                    # before today's first run (a forced check at night)

    _stop_stale_run(cfg, "the morning check")      # 12-24: an overnight run still going holds the model
    v = morning.watchdog(ROOT, cfg, today, daily_pids=_daily_pids)
    if v["state"] == "built":
        return None
    print(f"watchdog: {v['why']}")
    if v["state"] == "running":
        morning.record(ROOT, today, {"watchdog": "running", "why": v["why"]})
        _alert(cfg, "late", day=today, detail=f"No edition yet at {clock.now(cfg).strftime('%H:%M')}: {v['why']}")
        return None
    if v["state"] == "stuck" and not (v.get("pid") and morning.stop_run(v["pid"])):
        detail = f"{v['why']}. It could not be stopped from here, so no rebuild was started."
        morning.record(ROOT, today, {"watchdog": "stuck", "why": v["why"], "stopped": False})
        _notify("News pipeline: today's run is stuck", detail)
        _alert(cfg, "missing", day=today, detail=detail)
        return 1
    if v["state"] in ("stuck", "dead"):
        morning.close_run(ROOT, cfg, v)
    detail = f"{v['why']}. Rebuilding now from the items already fetched (no new fetch)."
    _notify("News pipeline: rebuilding today's edition", detail)
    _alert(cfg, "missing", day=today, detail=detail)
    rc = cmd_daily(cfg, rebuild=f"watchdog rebuild ({v['state']})")
    morning.record(ROOT, today, {"watchdog": v["state"], "why": v["why"], "rebuilt": rc == 0})
    return rc


def cmd_morning(cfg: dict, force: bool = False) -> int:
    """./np morning (schedule.morning, 08:00, on the daily agent's tick): while the edition is held for takes, a light
    fetch, the new items analysed, and one Claude call on whether anything would displace the lead or enter the top
    three. If so the cutoff is extended, Steven is told, and the edition is rebuilt (pipeline/morning.py; R4)."""
    from pipeline import morning, takes
    m = morning.mcfg(cfg)
    today = dt.date.today().isoformat()
    rc = _edition_watchdog(cfg, today)           # first: was today's edition built at all? (12-08)
    if rc is not None:
        return rc
    if not m["enabled"] and not force:
        print("morning check off (morning.enabled: false)")
        return 0
    if not takes.waiting(ROOT, today):
        print("morning check: no edition is being held today; nothing to do")
        return 0
    from pipeline import clock
    left = (takes._cutoff(cfg, today, ROOT) - clock.now(cfg)).total_seconds() / 60
    if left < m["min_minutes_left"]:
        print(f"morning check: only {left:.0f} min to the cutoff; a rebuild would not finish. Skipped.")
        morning.record(ROOT, today, {"skipped": f"{left:.0f} min left"})
        return 0
    started = dt.datetime.now()
    print("Morning check: light fetch and analysis of what arrived since the edition was written...")
    code = cmd_run(cfg, analyze_only=True, light=True, commit=False)
    items = morning.new_items(ROOT, cfg["paths"], today, started, m["min_importance"])
    must = morning.current_must(ROOT, today)
    if not items and not force:
        print(f"morning check: nothing new at importance >= {m['min_importance']}; the edition stands")
        morning.record(ROOT, today, {"new_strong": 0, "rebuild": False})
        return code
    if force:                                    # Steven asked for the rebuild (dashboard Queue: morning-check)
        verdict = {"rebuild": True, "headline": "re-run asked for by Steven", "why": "forced from the dashboard"}
    else:
        from pipeline import llm as _llm, perspective, stages
        system, _ = stages.system_prompt(perspective.load(ROOT / cfg["paths"]["perspective"]).raw)
        verdict = morning.judge(_llm.for_stage(cfg, "select"), system, must, items, log=print)
    print(f"morning check: {len(items)} new strong item(s); rebuild={verdict['rebuild']}: {verdict.get('why', '')}")
    morning.record(ROOT, today, {"new_strong": len(items), **verdict,
                                 "items": [str(r.get("headline") or r.get("title", ""))[:120] for r in items[:10]]})
    if not verdict["rebuild"]:
        return code
    takes.extend_cutoff(ROOT, today, m["extend_minutes"], why=f"rebuilding for: {verdict.get('headline', '')}")
    note = (f"Breaking: {verdict.get('headline', '')}. {verdict.get('why', '')} Rebuilding Top of mind and the lead now; "
            f"the cutoff moves {m['extend_minutes']} min later. Story numbers may change: a fresh takes email follows.")
    _notify("AI Briefing: rebuilding the edition", note)
    try:
        from pipeline import ntfy
        ntfy.notify(cfg, "AI Briefing · rebuilding", note, tags=("rotating_light",), root=ROOT)
    except Exception:  # noqa: BLE001
        pass
    rc = cmd_run(cfg, rebrief_day=today, commit=False)
    if rc == 0:
        st = takes.state(ROOT, today)
        st.pop("emailed_at", None)                   # a fresh takes email with the new numbering
        st["rebuilt_at"] = dt.datetime.now().isoformat(timespec="seconds")
        takes._save_state(ROOT, today, st)
        try:
            print(takes.send_email(ROOT, cfg, today))
        except Exception as e:  # noqa: BLE001
            print(f"takes email after the rebuild failed: {e}")
        print("Morning check: edition rebuilt; the holder releases it at the extended cutoff.")
    else:
        print("Morning check: the rebuild failed; the edition written at 05:00 stands.")
        _alert(cfg, "morning", detail=f"The rebuild for '{verdict.get('headline', '')}' failed; see logs/cmd-daily-*.txt.")
    morning.record(ROOT, today, {"rebuilt": rc == 0})
    return rc


def cmd_rehearse_queue(cfg: dict) -> int:
    """./np scheduled rehearsal (schedule.rehearsal, 00:30): queue tonight's rehearsal of the dev code (the run queue
    does it, one job at a time): rebuild the latest edition with dev, compare it with production, and record a pass
    so the next ship can skip that 15-minute soak (pipeline/runner.py)."""
    from pipeline import devenv, runner
    if not devenv.dev_path(ROOT, cfg).exists():
        print("no dev checkout: nothing to rehearse")
        return 0
    import json
    if any(json.loads(p.read_text("utf-8")).get("recipe") == "rehearse"
           for p in list(runner.qdir(ROOT, "pending").glob("*.json"))):
        print("a rehearsal is already queued")
        return 0
    print("queued:", runner.enqueue(ROOT, "rehearse", {}, queued_by="schedule (nightly rehearsal)").name)
    return 0


def cmd_special(cfg: dict, argv: list) -> int:
    """./np special ...: occasional special editions, on their own, outside the daily cycle (pipeline/special.py)."""
    from pipeline import special
    sub, rest = (argv[0] if argv else "status"), argv[1:]
    commit = lambda msg: (cfg.get("archive", {}).get("git_commit", True) and print("git:", Archive(ROOT, cfg["paths"]).git_commit(
        msg, paths=(special.DIR, special.LOG, special.EMAIL_LOG, special.SLACK_LOG, "data/audit", "data/deepdive_queue.json"))))
    try:
        if sub == "status":
            for r in special.status(ROOT):
                print(f"{r['day']}  {r['status']:<9} {'emailed' if r['emailed'] else 'not emailed':<12} {r['facts']} check(s)  {r['title']}")
            return 0
        if sub == "draft" and rest:
            r = special.draft(ROOT, cfg, rest[0], log=print)
            print(f"Special edition drafted: {r.get('title')} · {r.get('words')} words; review email sent")
            commit(f"special edition {r['day']}: drafted")
            return 0
        if sub == "revise" and len(rest) >= 2:
            r = special.revise(ROOT, cfg, rest[0], " ".join(rest[1:]), log=print)
            print(f"Special edition revised: {r.get('title')}; review email sent")
            commit(f"special edition {rest[0]}: revised")
            return 0
        if sub == "decide" and len(rest) >= 2:
            print("Fact-check choices:", special.decide(ROOT, rest[0], " ".join(rest[1:])))
            return 0
        if sub == "release" and rest:
            r = special.release(ROOT, cfg, rest[0], log=print)
            print(f"Special edition recorded: {r.get('title')} · {r.get('minutes')} min (publish adds its page)")
            commit(f"special edition {rest[0]}: recorded")
            return 0
        if sub == "slack" and rest:
            r = special.slack(ROOT, cfg, rest[0], log=print)
            print("Special edition Slack post:", r)
            commit(f"special edition {rest[0]}: posted in Slack")
            return 0
        if sub == "email" and rest:
            to = rest[rest.index("--to") + 1] if "--to" in rest else ""
            r = special.email(ROOT, cfg, rest[0], to=to, log=print)
            print("Special edition email:", r)
            commit(f"special edition {rest[0]}: emailed")
            return 0 if r.get("ok") else 1
    except special.SpecialError as e:
        print(f"Special edition: {e}")
        return 1
    print('usage: ./np special draft QID | revise DAY "notes" | decide DAY "F1: B" | release DAY | email DAY [--to ADDR] | slack DAY | status')
    return 2


def cmd_advance(cfg: dict) -> int:
    """./np advance: draft tomorrow's deep dive now (written and checked, not voiced), into Drive for Steven's
    review on the way home (schedule.advance, default 15:30)."""
    from pipeline import deepdive
    if not (cfg.get("deepdive") or {}).get("enabled"):
        print("deep dives are off")
        _note_after_draft(cfg, {})
        return 0
    r = deepdive.draft_tomorrow(ROOT, cfg, log=print)
    print("Advance deep dive:", r.get("status") or r.get("skipped"), "·", r.get("title", ""), "·", r.get("doc", ""))
    _note_after_draft(cfg, r)
    if cfg.get("archive", {}).get("git_commit", True) and r.get("status") == "drafted":
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"deep dive draft {r['day']}", paths=(deepdive.DIR, deepdive.LOG, "data/deepdive_queue.json")))
    _weekly_review(cfg)                          # Sundays, after the draft (Steven, 12-20)
    return 0


def _weekly_review(cfg: dict, force: bool = False) -> dict:
    from pipeline import weeklyreview
    today = dt.date.today().isoformat()
    if not force and not weeklyreview.due(ROOT, cfg, today):
        return {}
    try:
        r = weeklyreview.run(ROOT, cfg, today, log=print)
    except Exception as e:  # noqa: BLE001 - never breaks the advance run
        print(f"weekly review skipped: {e}"[:200])
        return {}
    if r.get("file") and cfg.get("archive", {}).get("git_commit", True):
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"weekly project review {today}", paths=(weeklyreview.DIR,)))
    return r


def cmd_scout(cfg: dict, argv: list) -> int:
    """./np scout [run|preview]: the weekly project review (pipeline/weeklyreview.py)."""
    from pipeline import weeklyreview
    if (argv or ["preview"])[0] == "run":
        r = _weekly_review(cfg, force=True)
        print(r or "not written")
        return 0 if r.get("file") else 1
    print(weeklyreview.readings(ROOT, dt.date.today().isoformat())[:4000])
    return 0


def _morning_note(cfg: dict, today: str) -> None:
    """The separate editor's note after the morning email: only with email.editor_note: true / "morning". Since
    12-15 the default ("draft") folds it into the 15:30 draft email (pipeline/editor_note.py)."""
    try:
        from pipeline import editor_note
        if not editor_note.in_morning(cfg):
            print(f"Editor's note: goes out with the {(cfg.get('schedule') or {}).get('advance', '15:30')} draft email"
                  if editor_note.mode(cfg) == "draft" else "Editor's note: off")
            return
        r = editor_note.send(ROOT, cfg, today)          # Steven only: tomorrow's deep dive, suggestions, watchlist
        print(f"Editor's note: {r.get('subject') or r.get('skipped') or r.get('error')}")
    except Exception as e:  # noqa: BLE001
        print(f"editor's note skipped: {e}")


def _note_after_draft(cfg: dict, r: dict) -> None:
    """15:30 (12-15): the note rode in the draft email, or goes on its own when no draft email went out."""
    try:
        from pipeline import editor_note
        editor_note.after_draft(ROOT, cfg, dt.date.today().isoformat(), r, log=print)
    except Exception as e:  # noqa: BLE001
        print(f"editor's note skipped: {e}")


def _claude_probe(cfg: dict) -> bool:
    """The evening login check for `claude -p` (11-30). False = tomorrow's edition would ship without its editor."""
    try:
        from pipeline import llm as _llm
        b = _llm.for_stage(cfg, "editorial")
        if not hasattr(b, "probe"):
            return True
        r = b.probe()
    except Exception as e:  # noqa: BLE001
        print(f"Claude check skipped: {e}"[:160])
        return True
    if r["ok"]:
        print(f"Claude CLI: answering ({r['ms']} ms)")
        _signin_check(cfg)
        return True
    print(f"Claude CLI: NOT answering: {r['detail']}")
    _notify("News pipeline: Claude Code needs a login", f"claude -p says: {r['detail'][:120]}. Run: claude /login")
    _alert(cfg, "claude", detail=r["detail"])
    return False


def _signin_check(cfg: dict) -> None:
    """The sign-in's end date (12-22, Steven: "on the dashboard and on email two days ahead"): the tile reads the
    record; within claudeauth.EMAIL_DAYS the owner gets the action-needed email (one a day)."""
    try:
        from pipeline import claudeauth
        rec = claudeauth.check(ROOT)
        n = claudeauth.days_left(rec, dt.date.today())
        line = claudeauth.note(rec, dt.date.today())
        if line:
            print(line)
        if n is not None and n <= claudeauth.EMAIL_DAYS:
            _notify("News pipeline: Claude sign-in ends soon", line[:150])
            _alert(cfg, "claude-signin", detail=line)
    except Exception as e:  # noqa: BLE001 - never fails the check
        print(f"Claude sign-in check skipped: {e}"[:160])


def _advance_retry(cfg: dict) -> dict:
    """The evening check redrafts tomorrow's deep dive once when the 15:30 draft failed on the network, the usage
    limit or a timeout (deepdive.retry_advance; 12-16 → 12-17 lost a dive to one ENOTFOUND). Never fails the check."""
    if not (cfg.get("deepdive") or {}).get("enabled"):
        return {}
    try:
        from pipeline import deepdive
        r = deepdive.retry_advance(ROOT, cfg, log=print)
    except Exception as e:  # noqa: BLE001 - a retry, never a failure of the evening check
        print(f"advance retry skipped: {type(e).__name__}: {e}"[:200])
        return {}
    print("Advance retry:", r.get("status") or r.get("skipped"), "·", r.get("title", ""))
    if cfg.get("archive", {}).get("git_commit", True) and r.get("status") == "drafted":
        print("git:", Archive(ROOT, cfg["paths"]).git_commit(f"deep dive draft {r['day']} (evening retry)",
                                                             paths=(deepdive.DIR, deepdive.LOG, "data/deepdive_queue.json")))
    return r


def cmd_preflight(cfg: dict) -> int:
    """./np preflight: the evening check: would tomorrow's run be allowed to publish and email? (notifies if not)
    First, when Claude answers, a 15:30 deep-dive draft that failed on the line is tried once more (_advance_retry)."""
    if _claude_probe(cfg):
        _advance_retry(cfg)
    from pipeline import release
    ok, why = release.check_approval(ROOT)
    if ok:
        fp, sfp = release.fingerprint(release.CODE, ROOT), release.fingerprint(release.SENSITIVE, ROOT)
        if not release.passed_before(ROOT, fp, sfp):     # test it tonight, not at 05:00 during the run
            print("Preflight: this code hasn't passed the full gate yet; running it now...")
            rec = release.run(ROOT, cfg)
            if not rec["passed"]:
                bad = "; ".join(f"{k}: {v['detail']}" for k, v in rec["checks"].items() if not v["ok"])
                _notify("News pipeline: fix before morning", "The release gate fails tonight: " + bad[:150])
                _alert(cfg, "gate", day=(dt.date.today() + dt.timedelta(days=1)).isoformat(), detail=bad,
                       when="evening")
                return 1
        print("Preflight: approved and tested; tomorrow's run can publish and email without re-testing.")
        return 0
    changed = release.changed_sensitive(ROOT) if hasattr(release, "changed_sensitive") else []
    print("Preflight: APPROVAL NEEDED before tomorrow's run. " + why)
    for f in changed:
        print(f"  changed: {f}")
    _notify("News pipeline: approve before morning",
            "Security-sensitive files changed" + (f" ({', '.join(changed[:3])})" if changed else "")
            + ". Run ./np release-check approve tonight or the briefing won't send.")
    _alert(cfg, "approval-evening", day=(dt.date.today() + dt.timedelta(days=1)).isoformat(), detail=why,
           files=changed, when="evening")
    return 1


def _network_alert(cfg: dict, day: str, net: dict, notify: bool = True) -> None:
    """Owner only: a Mac notification and the action-needed email. Never in the edition, email, site or podcast."""
    until = (cfg.get("network") or {}).get("wait_until", "07:30")
    detail = f"Network {net.get('note', 'down')}; still down at {until}. Today's edition is built from the archive."
    if notify:
        _notify("News pipeline: no network", detail)
    _alert(cfg, "network", day=day, detail=detail)


def cmd_daily(cfg: dict, rebuild: str = "") -> int:
    """Scheduled entry point: run once per day, skip if today's briefing already came from a good run.
    rebuild: the 08:00 watchdog's reason (_edition_watchdog): no fetch, the edition is built from the archived items."""
    import subprocess
    from pipeline.archive import read_jsonl
    today = dt.date.today().isoformat()
    runs = read_jsonl(ROOT / cfg["paths"]["runs"])
    done = [r for r in runs if r.get("day") == today and not r.get("experiment")
            and (r["stages"].get("fetch", {}).get("status") in ("ok", "partial") or r.get("limited"))
            and r["stages"].get("write", {}).get("status") == "ok"]
    if done:
        print(f"Today's briefing already produced by run {done[-1]['run_id']}.")
        return _retry_outbound(cfg, today)
    if not rebuild:
        _stop_stale_run(cfg, "the 05:00 run")      # 12-24: never wait behind an older run that holds the model
    from pipeline import netcheck                # 12-01 → 12-08: no DNS on five mornings. Wait for it until
    net = (_rebuild_net(rebuild) if rebuild       # network.wait_until (07:30), then write from the archive
           else netcheck.wait(cfg, until_deadline=True))
    if not net["ok"] and not rebuild:
        _network_alert(cfg, today, net)
    try:                                         # Steven's clicks on the email queue page, before today's pick
        from pipeline import deepdive
        if (cfg.get("email") or {}).get("queue_page", True) and net["ok"]:
            deepdive.apply_remote(ROOT, cfg)
    except Exception as e:  # noqa: BLE001
        print(f"deep-dive queue page skipped: {e}")
    _restore_released(cfg, today)                # protected files changed outside a release: run on released code
    code = cmd_run(cfg, net=net)
    if not net["ok"] and not rebuild:
        _network_alert(cfg, today, net, notify=False)   # the email again, once the network may be back (sent once a day)
    runs = read_jsonl(ROOT / cfg["paths"]["runs"])
    last = runs[-1] if runs else {}
    w = last.get("stages", {}).get("write", {})
    if w.get("status") == "ok":
        au = last.get("stages", {}).get("audio", {})
        msg = f"Briefing ready: {w.get('items', 0)} items" + (f", {au['minutes']} min audio" if au.get("minutes") else ", no audio")
    else:
        bad = [f"{k}: {v.get('error') or v.get('reason') or v.get('status')}" for k, v in last.get("stages", {}).items()
               if v.get("status") in ("error", "skipped", "partial")]
        msg = "News run problem: " + ("; ".join(bad)[:150] or last.get("status", "unknown"))
        nt = _next_try(cfg)
        _alert(cfg, "run", detail="; ".join(bad)[:800] or str(last.get("status", "unknown")), next_try=nt)
    if sys.platform == "darwin":
        subprocess.run(["osascript", "-e", f'display notification "{msg.replace(chr(34), chr(39))}" '
                        f'with title "News pipeline"'], capture_output=True)
    print(msg)
    gate_blocked = False
    try:                                         # release gate: nothing outbound unless this code passed it
        from pipeline import release
        release.require(ROOT, cfg, "today's publish and email")
    except Exception as e:  # noqa: BLE001
        gate_blocked = True
        gate_msg = f"News pipeline: outbound blocked by the release gate. {e}"[:220]
        print(gate_msg)
        if w.get("status") == "ok":
            _gate_alert(cfg, str(e))
        if sys.platform == "darwin":
            subprocess.run(["osascript", "-e", f'display notification "{gate_msg.replace(chr(34), chr(39))}" '
                            f'with title "News pipeline: release gate"'], capture_output=True)
    if w.get("status") == "ok" and (cfg.get("deepdive") or {}).get("enabled"):
        try:                                     # the deep dive planned before the briefing audio: write and voice it now
            print("Deep dive...")
            from pipeline import deepdive
            if (deepdive.latest(ROOT, today) or {}).get("status") == "written":
                deepdive.voice(ROOT, cfg, today)        # written + checked before the briefing audio; record it
        except Exception as e:  # noqa: BLE001
            print(f"deep dive skipped: {e}")
    if w.get("status") == "ok" and not gate_blocked:
        _takes_step(cfg, today)                  # Steven's takes: email him, hold until the cutoff, splice them in
    if w.get("status") == "ok" and (cfg.get("deepdive") or {}).get("enabled"):
        _make_podcast(cfg, today)
    published = True
    if w.get("status") == "ok" and cfg.get("publish", {}).get("auto"):
        published = _publish_and_verify(cfg, today, alert=not gate_blocked)
        if published and not gate_blocked:
            from pipeline import drivedocs            # the published edition (with takes) and deep dive in Drive
            drivedocs.save_day(ROOT, cfg, today, final=True, log=print)
    if w.get("status") == "ok" and (cfg.get("email") or {}).get("enabled") and not published:
        print("Email held: the site isn't safely published (it goes out once a publish passes).")
    elif w.get("status") == "ok" and (cfg.get("email") or {}).get("enabled"):
        print("Emailing subscribers...")
        if cmd_email(cfg, ["send", today]) and not gate_blocked:
            _alert(cfg, "email", detail="See logs/last-command.txt for the error.", next_try=_next_try(cfg))
    if w.get("status") == "ok" and published and not gate_blocked and (cfg.get("email") or {}).get("enabled"):
        try:                                     # the morning post in the team channel, once the email is out (v0.2.27)
            from pipeline import slackpost
            from pipeline.mailer import sent_days as _sd
            if slackpost.pcfg(cfg).get("enabled") and today in _sd(ROOT):
                r = slackpost.post(ROOT, cfg, today, log=print)
                if r.get("skipped"):
                    print(f"Slack post skipped: {r['skipped']}")
            if slackpost.qcfg(cfg).get("enabled") and slackpost.promo_due(today) and today in _sd(ROOT):
                r = slackpost.post_promo(ROOT, cfg, today, log=print)     # first Monday: the channel promo
                if r.get("skipped"):
                    print(f"Slack promo skipped: {r['skipped']}")
        except Exception as e:  # noqa: BLE001
            print(f"Slack post failed: {e}"[:200])
        try:                                     # confirmation reminders (2 days after sign-up) and the pending check
            from pipeline import mailer as _m
            rem = _m.remind(cfg).get("reminded") or []
            if rem:
                print(f"Reminded {len(rem)} pending sign-up(s) to confirm")
            try:
                _m.snapshot_engagement(ROOT, cfg)
            except Exception as e:  # noqa: BLE001
                print(f"engagement snapshot skipped: {e}"[:160])
            st = _m.snapshot_pending(ROOT, cfg)
            if st["count"]:
                print(f"{st['count']} sign-up(s) pending more than {st['days']} days")
        except Exception as e:  # noqa: BLE001
            print(f"reminders skipped: {e}"[:160])
        try:                                     # pending 14 days after sign-up, quiet a week -> expired (kept)
            from pipeline import mailer as _m
            gone = _m.expire(cfg).get("expired") or []
            if gone:
                print(f"Expired {len(gone)} pending sign-up(s) 14 days after their reminder")
        except Exception as e:  # noqa: BLE001
            print(f"expiry skipped: {e}"[:160])
    if w.get("status") == "ok" and published and not gate_blocked and (cfg.get("audio") or {}).get("listen_check", True):
        _listen_check(cfg, today)                # hear what was published: the as-published transcript (v0.2.17)
    try:                                         # the status board's one line, after the morning (Steven, 11-11)
        from pipeline import health, ntfy
        b = health.board(ROOT, cfg)
        print("System:", b["headline"])
        if b["problems"]:
            ntfy.notify(cfg, "AI Briefing · " + b["headline"], "\n".join(f"{t['name']}: {t['note']}" for t in b["tiles"]
                                                                       if t["state"] == "bad")[:400], tags=("warning",), root=ROOT)
    except Exception as e:  # noqa: BLE001
        print(f"status board skipped: {e}"[:160])
    if w.get("status") == "ok" and published and not gate_blocked:
        from pipeline.audit import DIR as _ADIR
        if (cfg.get("analysis") or {}).get("accuracy_audit", True) and not (ROOT / _ADIR / f"{today}.json").exists():
            _accuracy_audit(cfg, today)          # no takes step today: the audit runs after sending, as before
        from pipeline import houseviews
        if houseviews.weekly_due(dt.date.fromisoformat(today)):
            _score_positions(cfg, today)         # Sundays: score the calls whose check date has come
    try:
        from pipeline import record
        if record.search_due(ROOT, cfg):
            print("Weekly public-record search...")
            cmd_record(cfg, ["search"])
    except Exception as e:  # noqa: BLE001
        print(f"public-record search skipped: {e}")
    try:                                         # company watchlist: today's mentions + news search; weekly web search
        from pipeline import watchlist as wl
        if wl.load(ROOT):
            cmd_watchlist(cfg, ["fetch"])
            if wl.weekly_due(ROOT):
                cmd_watchlist(cfg, ["weekly"])
    except Exception as e:  # noqa: BLE001
        print(f"watchlist skipped: {e}")
    if (cfg.get("email") or {}).get("enabled"):
        _morning_note(cfg, today)
    try:
        from pipeline import quality
        try:                                     # yesterday's stars arrive after its scorecard: rescore the week
            n = quality.pull_stars(ROOT, cfg)
            if n:
                for d in sorted(f.stem for f in (ROOT / cfg["paths"]["briefings"]).glob("????-??-??.md"))[-8:-1]:
                    quality.score_day(ROOT, cfg, d)
                print(f"Ratings: {n} star rating(s) pulled")
        except Exception as e:  # noqa: BLE001
            print(f"star ratings skipped: {e}")
        q = quality.score_day(ROOT, cfg, today)
        if q:
            print(f"Quality: {q['passed']}/{q['total']} checks · privacy {q['values']['privacy']}")
    except Exception as e:  # noqa: BLE001
        print(f"quality scorecard skipped: {e}")
    if w.get("status") == "ok" and (cfg.get("email_sources") or {}).get("enabled") \
            and (cfg.get("email_sources") or {}).get("day_labels", True):
        cmd_newsletters(cfg, ["label", today])          # Gmail: which source emails fed today's briefing
    try:                                         # Fridays: the weekly quality review, on this Mac, from local files
        from pipeline import review
        if review.due(ROOT, cfg, today):
            cmd_review(cfg, ["weekly", today])
    except Exception as e:  # noqa: BLE001
        print(f"weekly review skipped: {e}")
    if (cfg.get("feedback") or {}).get("enabled", True) and (cfg.get("email_sources") or {}).get("enabled"):
        try:                                   # readers' replies to the email: collect + triage every day
            if cmd_feedback(cfg, ["fetch"]) == 0:
                cmd_feedback(cfg, ["triage"])
        except Exception as e:  # noqa: BLE001
            print(f"feedback skipped: {e}")
    try:
        from pipeline import xdigest
        if (cfg.get("x") or {}).get("enabled") and xdigest.due(ROOT):
            print("Weekly X digest (Claude web search)...")
            cmd_x(cfg, ["digest"])
    except Exception as e:  # noqa: BLE001
        print(f"X digest skipped: {e}")
    _weekly_report(cfg, today)                   # Saturdays: the weekly report, if the critic session hasn't sent it
    if w.get("status") == "ok":
        _minicritic_after_send(cfg, today)       # local model, in the background: data/minicritic/DAY.json
        _pron_research(cfg, today)               # last: never before the send, never delaying it
    return code


def _weekly_report(cfg: dict, today: str) -> str:
    """Saturday (weekly_report.weekday, 5): send the weekly report to the owner when nothing has gone out for today
    yet. The Saturday critic session normally sends it (critic-email job, about 07:00) with its scores; this sends
    the numbers alone if it hasn't. Never raises."""
    wr = cfg.get("weekly_report") or {}
    try:
        if not wr.get("enabled", True) or dt.date.fromisoformat(today).weekday() != int(wr.get("weekday", 5)):
            return ""
        from pipeline import critic
        if critic.sent_on(ROOT, today):
            return "already sent"
        r = critic.send(ROOT, cfg, today)
        print(r)
        return r
    except Exception as e:  # noqa: BLE001
        print(f"weekly report skipped: {type(e).__name__}: {e}"[:200])
        return f"skipped: {e}"


def _pron_research(cfg: dict, today: str) -> dict:
    """After the edition is sent: research how the week's unknown names are said (pipeline/pronauto.py, step 2).
    Skipped when the email has not gone out yet; never raises."""
    try:
        from pipeline import pronauto
        ok, why = pronauto.research_due(ROOT, cfg, today)
        if not ok:
            print(f"Pronunciation research skipped: {why}")
            return {"skipped": why}
        print("Pronunciation research...")
        r = pronauto.research(ROOT, cfg, today)
        if cfg.get("archive", {}).get("git_commit", True) and (r["entries"] or r["fine"] or r["unsure"]):
            Archive(ROOT, cfg["paths"]).git_commit(f"pronunciations {today}: {len(r['entries'])} researched",
                                                   paths=("pronunciations.yaml", "data/pronunciation"))
        return r
    except Exception as e:  # noqa: BLE001
        print(f"pronunciation research skipped: {type(e).__name__}: {e}"[:200])
        return {"skipped": str(e)}


def cmd_service(cfg: dict, sub: str, kind: str = "") -> int:
    """./np service install|remove|status|restart|run|pause|resume [daily|dashboard|preflight]  (+ ollama restart)."""
    from pipeline import service
    kinds = [kind] if kind in service.LABELS else list(service.LABELS)
    if sub == "status":
        s = service.all_status(ROOT, cfg)
        for k in service.LABELS:
            v = s[k]
            state = v.get("state", "loaded" if v["loaded"] else ("installed, not loaded" if v["installed"] else "not installed"))
            extra = f" · times {', '.join(v['times'])}" if v.get("times") else ""
            extra += f" · last exit {v['last_exit']}" if v.get("last_exit") else ""
            print(f"  {k:9} {state}{extra}")
        o = s["ollama"]
        print(f"  ollama    {'up' if o['reachable'] else 'DOWN'} at {o['url']} · models: {', '.join(o['models']) or '-'}")
        c = s["claude"]
        print(f"  claude    {c.get('version', 'not installed')}")
        return 0
    if kind == "ollama" and sub == "restart":
        print(service.restart_ollama())
        return 0
    actions = {"install": lambda k: service.install(k, ROOT, cfg), "remove": service.remove,
               "pause": service.pause, "resume": service.resume,
               "restart": lambda k: service.kick(k, kill=True), "run": lambda k: service.kick(k)}
    if sub not in actions:
        print(f"unknown: {sub}. Use install | remove | status | restart | run | pause | resume")
        return 1
    if sub == "run":
        kinds = [kind or "daily"]
    if sub == "install":
        home = Path.home()
        protected = [home / d for d in ("Documents", "Desktop", "Downloads")] + [home / "Library" / "Mobile Documents"]
        if any(ROOT == d or d in ROOT.parents for d in protected):
            print(f"WARNING: {ROOT} is inside a macOS-protected folder. Background jobs (launchd) are blocked there\n"
                  "         ('Operation not permitted') unless /bin/bash has Full Disk Access.\n"
                  "         Recommended: move the project, e.g. mkdir -p ~/Developer && mv ~/Documents/news-pipeline ~/Developer/,\n"
                  "         then ./np setup --rebuild and ./np service install. See docs/OPERATIONS.md.")
    for k in kinds:
        print(actions[sub](k))
    return 0


def cmd_backup(cfg: dict, sub: str = "push") -> int:
    from pipeline import publish
    repo = cfg.get("archive", {}).get("remote_repo", "")
    if not repo:
        print("Set archive.remote_repo in config.yaml (a PRIVATE repo, e.g. sgwoods/news-pipeline).")
        return 1
    try:
        print(publish.backup_setup(ROOT, repo) if sub == "setup" else
              publish.backup_dev(ROOT, cfg) if sub == "dev" else publish.backup_push(ROOT))
    except RuntimeError as e:                  # includes the release gate's refusal (staging, unapproved code)
        print(f"Backup failed: {e}")
        return 1
    return 0


def cmd_site(cfg: dict) -> int:
    from pipeline import site
    pc = cfg.get("publish", {})
    res = site.build(ROOT, cfg, base_url=pc.get("site_url", ""), audio_days=pc.get("audio_days", 14))
    print(f"Built {res['out']}: {res['days']} briefings, {res['audio']} MP3s. Preview: open site/index.html")
    return 0


def cmd_publish(cfg: dict, sub: str = "run") -> int:
    from pipeline import publish, site
    pc = cfg.get("publish", {})
    repo = pc.get("repo", "")
    if not repo:
        print("Set publish.repo in config.yaml (e.g. sgwoods/ai-briefing).")
        return 1
    try:
        if sub == "setup":
            print(publish.setup(ROOT, repo))
        if sub == "restore":                     # put the previous live site back
            print(publish.restore(ROOT, cfg))
            return 0
        res = site.build(ROOT, cfg, base_url=pc.get("site_url", ""), audio_days=pc.get("audio_days", 30))
        url = publish.push(ROOT, ROOT / "site", repo, f"Publish {dt.datetime.now():%Y-%m-%d %H:%M}", cfg)
        try:                                     # after a publication: the public hub's status (pipeline/hub.py)
            from pipeline import hub
            hub.push(ROOT, cfg)
        except Exception as e:  # noqa: BLE001 - the hub status never blocks a publish
            print(f"hub export skipped: {e}"[:400])
        from pipeline import episodes as eps
        eps.mark_published(ROOT, res.get("episode_keys") or [])
    except RuntimeError as e:
        print(f"Publish failed: {e}")
        return 1
    print(f"Published {res['days']} briefings ({res['audio']} MP3s) to {repo}.\nSite: {url}  "
          "(first publish: Pages can take a minute or two)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--verify-sources", action="store_true",
                    help="resolve + verify feeds, write sources.yaml and a report in logs/")
    ap.add_argument("--lookback-hours", type=int, default=None,
                    help="override fetch window (e.g. 168 to back-fill a week)")
    ap.add_argument("--no-commit", action="store_true", help="don't git-commit the archive")
    ap.add_argument("--no-llm", action="store_true", help="fetch + archive only")
    ap.add_argument("--stages-only", action="store_true", help="skip fetch; run LLM stages on pending items")
    ap.add_argument("--reprocess", metavar="YYYY-MM-DD", help="re-run LLM stages for items first seen that day "
                    "(appends new versions; nothing is overwritten)")
    ap.add_argument("--correct", metavar="NOTE", help="with --rebrief/--reprocess/--remaster on a shipped day: what the "
                                                    "correction changes (shown on the page)")
    ap.add_argument("--rebrief", metavar="YYYY-MM-DD", help="rebuild only the briefing for a day (cluster, merge, "
                    "editorial, write) from existing analyses; fast, for tuning")
    ap.add_argument("--limit", type=int, help="process at most N items (for testing)")
    ap.add_argument("--force", action="store_true", help="with --verify-sources: overwrite even if far fewer feeds verify")
    ap.add_argument("--dashboard", action="store_true", help="start the local dashboard (127.0.0.1)")
    ap.add_argument("--status", action="store_true",
                    help="with --dashboard: which local projects are running, on which port and version (local-ports.tsv)")
    ap.add_argument("--service", nargs="+", metavar="ARG", help="install|remove|status|restart|run|pause|resume [daily|dashboard|ollama]")
    ap.add_argument("--backup", nargs="?", const="push", choices=["push", "setup", "dev"],
                    help="push this repo to its private GitHub remote (dev: unshipped branches as backup/*)")
    ap.add_argument("--site", action="store_true", help="build the static public site into site/")
    ap.add_argument("--publish", nargs="?", const="run", choices=["run", "setup", "restore"],
                    help="build + push the site to the public GitHub repo (setup: create the repo first)")
    ap.add_argument("--audio", nargs="?", const="", metavar="YYYY-MM-DD", help="(re)build only the spoken MP3 for a day")
    ap.add_argument("--script-preview", nargs="*", metavar="ARG", help="DAY [tts]: write DAY's audio script (and MP3) "
                    "to briefings/experiments/DAY/ without touching the real episode")
    ap.add_argument("--say", metavar="TEXT", help="hear TEXT with the pronunciation table")
    ap.add_argument("--release-check", nargs="*", metavar="ARG", help='[live] | approve "note" | install-hooks')
    ap.add_argument("--secrets", nargs="*", metavar="ARG", help="status | migrate (Keychain)")
    ap.add_argument("--note", nargs="*", metavar="ARG", help="preview | send [DAY]: Steven's private evening note")
    ap.add_argument("--watchlist", nargs="*", metavar="ARG", help="list | fetch | weekly | backfill [DAYS] | add NAME | remove NAME | test")
    ap.add_argument("--deepdive", nargs="*", metavar="ARG", help='[DAY] [--topic "..."] [--force] [--no-audio]: topical deep-dive episode')
    ap.add_argument("--review", nargs="*", metavar="ARG", help="weekly [DAY]: the weekly quality review")
    ap.add_argument("--print-slot", action="store_true", help="with --due: print the scheduled time that matched")
    ap.add_argument("--due", metavar="KIND", help="daily|preflight|advance|overnight|rehearsal|morning: exit 0 if a scheduled time just passed (local clock)")
    ap.add_argument("--preflight", action="store_true", help="evening check: is the release gate approval current?")
    ap.add_argument("--special", nargs="*", metavar="ARG",
                    help='draft QID | revise DAY "notes" | decide DAY "F1: B" | release DAY | email DAY [--to ADDR] | status')
    ap.add_argument("--advance", action="store_true", help="draft tomorrow's deep dive into Drive (schedule.advance)")
    ap.add_argument("--overnight", nargs="?", const="", default=None, metavar="SLOT",
                    help="overnight analysis: fetch and judge new items, no edition (schedule.overnight)")
    ap.add_argument("--rehearse-queue", action="store_true", help="queue tonight's rehearsal of the dev code")
    ap.add_argument("--runner", nargs="*", metavar="ARG", help="status | tick | approve ID | reject ID | install | remove")
    ap.add_argument("--agents", nargs="*", metavar="ARG", help='list | start NAME "goal" [category] | stop NAME ["result"]')
    ap.add_argument("--scout", nargs="*", metavar="ARG", help="run | preview: the weekly project review")
    ap.add_argument("--listen", nargs="*", metavar="ARG", help="[DAY]: transcribe the published episode and check it")
    ap.add_argument("--drive", nargs="*", metavar="ARG", help="save [DAY] [draft]: the edition and deep dive as Google Docs")
    ap.add_argument("--audit", nargs="*", metavar="ARG", help="[DAY]: the accuracy audit (claims against their sources)")
    ap.add_argument("--ntfy", nargs="*", metavar="ARG", help="test | status: phone notifications")
    ap.add_argument("--schedule", action="store_true", help="the day's schedule and feedback windows")
    ap.add_argument("--jev", nargs="*", metavar="ARG", help="report [DAYS]: the Jev shadow filter")
    ap.add_argument("--pronounce", nargs=argparse.REMAINDER, metavar="ARG",
                    help="lint [DAYS] | review [DAYS] | auto [DAY] [--dry] [--no-research]")
    ap.add_argument("--rescue", nargs="*", metavar="ARG", help="DAY ITEM_ID: analyse a filter-dropped item now and keep it")
    ap.add_argument("--health", action="store_true", help="the system status board: what is live and what is broken")
    ap.add_argument("--awake-until", action="store_true", help="Mac-local HH:MM the overnight job keeps the Mac awake to (np)")
    ap.add_argument("--brand", nargs="*", metavar="ARG", help="show | build [--covers]: the brand template (brand/brand.yaml)")
    ap.add_argument("--slack-post", nargs="*", metavar="ARG", help="preview DAY | send DAY: the morning post in the team channel")
    ap.add_argument("--positions", nargs="*", metavar="ARG", help="list | score [DAY]: the house-view calls ledger")
    ap.add_argument("--mailer", nargs="*", metavar="ARG", help="status | setup SCRIPT_ID | deploy: the mail script via clasp")
    ap.add_argument("--critic", nargs="*", metavar="ARG", help="preview | email | list [DATE]: the weekly critic")
    ap.add_argument("--minicritic", nargs="*", metavar="ARG", help="DAY [--calibrate | --noise]: the daily mini-critic")
    ap.add_argument("--takes", nargs="*", metavar="ARG", help="status | email | preview | done [DAY]: Steven's takes")
    ap.add_argument("--consistency", nargs="*", metavar="ARG", help="[DAY|all]: first-lines and cross-day checks, dry run")
    ap.add_argument("--hub", nargs="*", metavar="ARG", help="status | push: status on the public project hub")
    ap.add_argument("--dev", nargs="*", metavar="ARG", help="setup: create the development checkout")
    ap.add_argument("--staging", nargs="*", metavar="ARG", help="sync | run [DAY] [--email] | reset | status (dev checkout)")
    ap.add_argument("--release", nargs="*", metavar="ARG", help='VERSION "reviewed: ...": promote dev to production')
    ap.add_argument("--rollback", nargs="*", metavar="ARG", help='"reviewed: ...": back to the previous release')
    ap.add_argument("--correct-day", nargs="*", metavar="ARG", help='DAY "what changed": record a hand edit to a shipped edition')
    ap.add_argument("--remaster", metavar="DAY", help="rebuild DAY's podcast in the current style and publish")
    ap.add_argument("--factcheck", nargs="*", metavar="ARG", help="[DAY] | probe SENTENCE FIGURE: fact-check dry run")
    ap.add_argument("--reader", nargs="*", metavar="ARG", help="check [DAYS]: try the article reader on past items")
    ap.add_argument("--quality", nargs="*", metavar="ARG", help="[DAY|all] | rate DAY SCORE: daily quality scorecard")
    ap.add_argument("--compute", nargs="*", metavar="ARG", help="weeks | days [N] | json: compute used per week/day")
    ap.add_argument("--profiles", nargs="*", metavar="DAYS", help="sites/sources with no profile in source_profiles.yaml")
    ap.add_argument("--relink", metavar="YYYY-MM-DD", help="fix links + labels in an existing briefing (no model, no audio)")
    ap.add_argument("--feedback", nargs="*", metavar="ARG", help="list | fetch [DAYS] | triage | set ID STATUS | todo ID")
    ap.add_argument("--linkedin", nargs="*", metavar="ARG", help="import [PATH] | list [N]  (Steven's LinkedIn export)")
    ap.add_argument("--slack", nargs="*", metavar="ARG", help="test | fetch [HOURS] | archive CHANNEL [DAYS|all]  (links shared in Slack)")
    ap.add_argument("--profile", metavar="NAME", help="use this tuning profile instead of the active one")
    ap.add_argument("--preview", metavar="YYYY-MM-DD", help="rebuild DAY's briefing + audio with --profile into "
                    "briefings/experiments/DAY/ (the real briefing is untouched)")
    ap.add_argument("--x", nargs="*", metavar="ARG", help="status | fetch [HOURS]  (X accounts via Nitter mirrors)")
    ap.add_argument("--todo", nargs="*", metavar="ARG", help="list | seed | done ID | reopen ID | add TITLE [GROUP]")
    ap.add_argument("--bluesky", nargs="*", metavar="ARG", help="status | fetch [HOURS]  (Bluesky lists + own posts)")
    ap.add_argument("--newsletters", nargs="*", metavar="ARG", help="status | test | fetch [DAYS] | merges  (Gmail label as a source)")
    ap.add_argument("--email", nargs="*", metavar="ARG", help="status | list | add EMAIL | remove EMAIL | test [EMAIL] [DAY] | send [DAY] | attachments list [DAY] | attachments backfill [--days N] [--dry-run]")
    ap.add_argument("--rebuild-history", nargs="*", metavar="DAY", help="rebuild every briefing + audio with the current "
                    "profile (optionally FROM [TO]); older versions are kept")
    ap.add_argument("--record", nargs="*", metavar="ARG", help="public record: list | search | words | apply-words | accept ID | deny ID | export")
    ap.add_argument("--dive", nargs=2, metavar=("DAY", "STORY"), help="deep dive on one story of a briefing")
    ap.add_argument("--sources", nargs="*", metavar="ARG",
                    help="list | suggest [N] | find NAME [NOTE] | accept ID | deny ID | remove URL | ...")
    ap.add_argument("--voices", action="store_true", help="make a sample clip in each candidate voice")
    ap.add_argument("--daily", action="store_true", help="scheduled run: once per day, then notify")
    ap.add_argument("--morning", nargs="*", metavar="ARG", help="the 08:00 check while the edition is held: rebuild if news broke (--force: rebuild regardless)")
    ap.add_argument("--doctor", action="store_true", help="check environment, packages, LLM, sources, git")
    ap.add_argument("--report", action="store_true", help="write + print logs/last-report.md")
    ap.add_argument("--cmd", default="", help=argparse.SUPPRESS)
    ap.add_argument("--exit-code", type=int, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--output-file", default="", help=argparse.SUPPRESS)
    argv = sys.argv[1:]                          # a subcommand that takes ARG... gets everything after it, flags too
    multi = {o: a.dest for a in ap._actions if a.nargs == "*" for o in a.option_strings}   # (10-31: --topic, --force)
    k = next((i for i, a in enumerate(argv) if a in multi), None)
    own = None
    if k is not None:
        argv, own = argv[:k + 1], argv[k + 1:]
    args = ap.parse_args(argv)
    if own is not None:
        setattr(args, multi[argv[k]], own)
    cfg = load_config(args.profile)
    if args.report:
        from pipeline import report
        out = report.write(ROOT, cfg, cmd=args.cmd, exit_code=args.exit_code, output_file=args.output_file)
        print("\n===== REPORT (also saved to " + str(out.relative_to(ROOT)) + ") =====")
        print(out.read_text("utf-8"), end="")
        print("===== END REPORT =====")
        return 0
    if args.doctor:
        return cmd_doctor(cfg)
    if args.due:                                 # ./np scheduled: quiet, fast; launchd ticks every half hour
        from pipeline.schedule import due
        slot = due(cfg, args.due)
        if slot and args.print_slot:
            print(slot)
        return 0 if slot else 1
    if args.daily:
        return cmd_daily(cfg)
    if args.audio is not None:
        return cmd_audio(cfg, args.audio or None)
    if args.script_preview is not None:
        return cmd_script_preview(cfg, args.script_preview)
    if args.say:
        return cmd_say(cfg, args.say)
    if args.slack is not None:
        return cmd_slack(cfg, args.slack)
    if args.release_check is not None:
        return cmd_release_check(cfg, args.release_check)
    if args.secrets is not None:
        return cmd_secrets(cfg, args.secrets)
    if args.note is not None:
        return cmd_note(cfg, args.note)
    if args.watchlist is not None:
        return cmd_watchlist(cfg, args.watchlist)
    if args.deepdive is not None:
        return cmd_deepdive(cfg, args.deepdive)
    if args.quality is not None:
        return cmd_quality(cfg, args.quality)
    if args.compute is not None:
        return cmd_compute(cfg, args.compute)
    if args.consistency is not None:
        return cmd_consistency(cfg, args.consistency)
    if args.takes is not None:
        return cmd_takes(cfg, args.takes)
    if args.critic is not None:
        return cmd_critic(cfg, args.critic)
    if args.minicritic is not None:
        return cmd_minicritic(cfg, args.minicritic)
    if args.mailer is not None:
        return cmd_mailer(cfg, args.mailer)
    if args.drive is not None:
        return cmd_drive(cfg, args.drive)
    if args.audit is not None:
        return cmd_audit(cfg, args.audit)
    if args.ntfy is not None:
        return cmd_ntfy(cfg, args.ntfy)
    if args.schedule:
        return cmd_schedule(cfg, [])
    if args.jev is not None:
        return cmd_jev(cfg, args.jev or ["report"])
    if args.awake_until:
        from pipeline import clock
        print(clock.awake_until(cfg))
        return 0
    if args.health:
        from pipeline import health
        b = health.board(ROOT, cfg)
        print(health.text(b))
        return 1 if b["problems"] else 0
    if args.rescue is not None:
        return cmd_rescue(cfg, args.rescue)
    if args.pronounce is not None:
        return cmd_pronounce(cfg, args.pronounce or ["lint"])
    if args.slack_post is not None:
        return cmd_slack_post(cfg, args.slack_post)
    if args.brand is not None:
        return cmd_brand(cfg, args.brand)
    if args.positions is not None:
        return cmd_positions(cfg, args.positions)
    if args.listen is not None:
        return cmd_listen(cfg, args.listen)
    if args.agents is not None:
        return cmd_agents(args.agents)
    if args.scout is not None:
        return cmd_scout(cfg, args.scout)
    if args.runner is not None:
        return cmd_runner(cfg, args.runner)
    if args.overnight is not None:
        return cmd_overnight(cfg, args.overnight)
    if args.morning is not None:
        return cmd_morning(cfg, force="--force" in args.morning)
    if args.rehearse_queue:
        return cmd_rehearse_queue(cfg)
    if args.special is not None:
        return cmd_special(cfg, args.special)
    if args.advance:
        return cmd_advance(cfg)
    if args.preflight:
        return cmd_preflight(cfg)
    if args.review is not None:
        return cmd_review(cfg, args.review)
    if args.hub is not None:
        return cmd_hub(cfg, args.hub)
    if args.dev is not None:
        return cmd_dev(cfg, args.dev)
    if args.staging is not None:
        return cmd_staging(cfg, args.staging)
    if args.release is not None:
        return cmd_release(cfg, args.release + (["--force"] if args.force else []))   # argparse takes --force (10-27)
    if args.rollback is not None:
        return cmd_release(cfg, args.rollback, rollback=True)
    if args.correct_day is not None:
        return cmd_correct(cfg, args.correct_day)
    changed_day = args.remaster or args.rebrief or args.reprocess
    if changed_day:                              # a shipped edition changes only as a visible correction
        from pipeline import env, shipped
        if not env.staging(ROOT) and shipped.is_shipped(ROOT, changed_day):
            if not (args.correct or "").strip():
                print(f"{changed_day} has shipped (its email went out). Change it only as a correction, shown on the "
                      f"page:\n  add --correct \"what this changes\"")
                return 1
            before = shipped._sha(ROOT / "briefings" / f"{changed_day}.md")
            code = cmd_remaster(cfg, args.remaster) if args.remaster else cmd_run(
                cfg, args.lookback_hours, commit=not args.no_commit, reprocess_day=args.reprocess,
                rebrief_day=args.rebrief)
            if code == 0:
                print("correction recorded:", shipped.correct(ROOT, changed_day, args.correct, before)["note"])
                if args.remaster:                # remaster published before the note existed: show it now
                    code = cmd_publish(cfg)
            return code
    if args.remaster:
        return cmd_remaster(cfg, args.remaster)
    if args.factcheck is not None:
        return cmd_factcheck(cfg, args.factcheck)
    if args.reader is not None:
        return cmd_reader(cfg, args.reader or ["check"])
    if args.profiles is not None:
        return cmd_profiles(cfg, args.profiles)
    if args.relink:
        return cmd_relink(cfg, args.relink)
    if args.feedback is not None:
        return cmd_feedback(cfg, args.feedback)
    if args.linkedin is not None:
        return cmd_linkedin(cfg, args.linkedin)
    if args.voices:
        return cmd_voices(cfg)
    if args.sources is not None:
        return cmd_sources(cfg, args.sources)
    if args.service:
        return cmd_service(cfg, args.service[0], args.service[1] if len(args.service) > 1 else "")
    if args.backup:
        return cmd_backup(cfg, args.backup)
    if args.site:
        return cmd_site(cfg)
    if args.publish:
        return _publish_standalone(cfg) if args.publish == "run" else cmd_publish(cfg, args.publish)
    if args.dashboard:
        from pipeline import localport
        if args.status:                                  # every registered project's /whoami (shared agreement)
            localport.status()
            return 0
        from dashboard.app import main as dash
        dash(port=int(cfg.get("dashboard", {}).get("port", localport.DEFAULT)))
        return 0
    if args.verify_sources:
        return cmd_verify_sources(cfg, args.force)
    if args.preview:
        from pipeline import tuning
        name = args.profile or tuning.active_name(cfg)
        return cmd_run(cfg, rebrief_day=args.preview, experiment=name)
    if args.dive:
        return cmd_dive(cfg, *args.dive)
    if args.email is not None:
        return cmd_email(cfg, (args.email) + (["--force"] if args.force else []))
    if args.newsletters is not None:
        return cmd_newsletters(cfg, args.newsletters)
    if args.bluesky is not None:
        return cmd_bluesky(cfg, args.bluesky)
    if args.x is not None:
        return cmd_x(cfg, args.x)
    if args.todo is not None:
        return cmd_todo(cfg, args.todo)
    if args.rebuild_history is not None:
        return cmd_rebuild_history(cfg, *(args.rebuild_history[:2]))
    if args.record is not None:
        return cmd_record(cfg, args.record)
    return cmd_run(cfg, args.lookback_hours, commit=not args.no_commit, no_llm=args.no_llm,
                   stages_only=args.stages_only, reprocess_day=args.reprocess, limit=args.limit,
                   rebrief_day=args.rebrief)


if __name__ == "__main__":
    sys.exit(main())
