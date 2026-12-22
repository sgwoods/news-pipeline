"""Reading Steven's X lists in a real, logged-in Chrome (Steven, 12-21: "shall we do B, and A plus C as you suggest").

Why: from 2026-12-18 x.com serves no posts to logged-out readers, so the local scraper (xsource, 127.0.0.1:8787) went
dark. Every automated read is against X's rules; what gets accounts suspended in late 2026 is exported cookies in
headless tools reading thousands of posts in minutes (docs/research/x-reading-2026-12-21.md). This reads the way a
person checks a few lists before breakfast, and stops at the first sign of trouble.

How (option B): a dedicated Chrome profile (PROFILE, outside the repo; Steven logs in to X there once himself, the
pipeline never types a password or touches cookies), visible, driven by `chrome-devtools-axi` in its own session.
Once a day, from a random start in the window, it opens each list in x.yaml `browser_lists` (default: all of Steven's
lists) in one tab, one after another, scrolls with human pauses, and reads the posts on screen. Nothing is clicked,
typed, liked or followed; no home timeline, search or profile pages.

Guardrails (all enforced here, not by convention):
    at most MAX_LOADS page loads and MAX_POSTS posts a day; one tab; 3-8 s between scrolls, 45-120 s between lists
    hard stop at the window's end; no retries
    stop on: the page leaving the list URL (login, account access), a captcha or "unusual activity" / "rate limit"
      text, or two empty lists in a row; a stop is recorded in STATE and Steven is told
    two stops in 7 days: off for 7 days (STATE `off_until`)

Each list read is written as data/raw/x-pulls/DAY-<list>.json in the format `xsource.import_pull` already reads (the
same file the manual capture, option A, writes), and the fetch stage imports today's pulls (`pending_pulls`).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import re
import subprocess
import time
from pathlib import Path

PULLS = "data/raw/x-pulls"
STATE = "data/state/x-browser.json"
PROFILE = Path.home() / "Library" / "Application Support" / "news-pipeline" / "x-chrome"
SESSION = "xread"
MAX_LOADS = 6
MAX_POSTS = 400
MAX_SCROLLS = 14                     # per list
SCROLL_PAUSE = (3.0, 8.0)
LIST_PAUSE = (45.0, 120.0)
WINDOW = ("03:55", "04:45")          # start is random in the first 20 minutes; nothing starts after the end
HOURS_BACK = 30                      # stop scrolling a list once its posts are older than this
TRIP = re.compile(r"unusual activity|rate limit|try again later|verify (?:you|it's you)|are you a robot|captcha|"
                  r"account (?:is )?(?:locked|suspended)|something went wrong", re.I)

# The posts on screen, in the importer's format. Reads only; returns JSON text. Two layouts: the one up to 12-21
# (article[data-testid="tweet"], <time datetime>) and X's new one seen 12-22 (plain <article>, the time only as "16h"
# on the post's /status/ link, author in [id$="-author"], text in [id$="-text"], a quoted post in an
# embedded-tweet-frame). The new one has no datetime: the post id is a snowflake id, which carries its time.
EXTRACT = r"""JSON.stringify((() => {
  const when = (id) => { try { return new Date(Number((BigInt(id) >> 22n) + 1288834974657n)).toISOString(); }
                         catch (e) { return ''; } };
  const out = [];
  for (const art of document.querySelectorAll('article')) {
    if (art.parentElement && art.parentElement.closest('article')) continue;   /* a quoted post inside a post */
    const old = art.matches('[data-testid="tweet"]');
    const frame = art.querySelector('[data-slot="embedded-tweet-frame"]');
    const t = art.querySelector('time');
    let a = old ? (t && t.closest('a')) : art.querySelector('a[id$="-time"]');
    if (!a) a = [...art.querySelectorAll('a[href*="/status/"]')].find(x => !(frame && frame.contains(x)));
    const m = a && a.href.match(/\/status\/(\d+)/);
    if (!m) continue;
    const textEl = old ? art.querySelector('[data-testid="tweetText"]') : art.querySelector('[id$="-text"]');
    let quote = '';
    if (old) { const tt = art.querySelectorAll('[data-testid="tweetText"]'); quote = tt[1] ? tt[1].innerText : ''; }
    else if (frame) { const q = frame.querySelector('div[dir="auto"][lang]'); quote = q ? q.innerText : ''; }
    const whoEl = old ? art.querySelector('[data-testid="User-Name"]') : art.querySelector('[id$="-author"]');
    const ctxEl = old ? art.querySelector('[data-testid="socialContext"]') : art.querySelector('[id$="-social-context"]');
    const links = [];
    for (const l of art.querySelectorAll('a')) {
      if (frame && frame.contains(l)) continue;
      const s = (l.textContent || '').replace(/…$/, '').trim();
      if (/^https?:\/\//.test(s)) links.push(s);
      else if (l.hostname === 't.co') links.push(l.href);
    }
    out.push({url: a.href.split('?')[0], at: (t && t.getAttribute('datetime')) || when(m[1]),
              who: ((whoEl || {}).innerText || '').replace(/\n/g, ' '), context: ((ctxEl || {}).innerText || ''),
              text: textEl ? textEl.innerText : '', quote, links: [...new Set(links)]});
  }
  /* the page minus the posts: a post that says "rate limit" is no trip */
  let rest = document.body ? document.body.innerText : '';
  for (const art of document.querySelectorAll('article')) rest = rest.split(art.innerText).join(' ');
  return {href: location.href, title: document.title, trip: rest.slice(0, 4000), posts: out};
})())"""


class Stop(Exception):
    """A guardrail tripped: stop for today, record it, tell Steven."""


def _env() -> dict:
    return {**os.environ, "CHROME_DEVTOOLS_AXI_SESSION": SESSION, "CHROME_DEVTOOLS_AXI_HEADED": "1",
            "CHROME_DEVTOOLS_AXI_USER_DATA_DIR": str(PROFILE)}


def axi(*args, timeout: int = 90) -> str:
    """One chrome-devtools-axi command in the reading session -> its output."""
    r = subprocess.run(["chrome-devtools-axi", *args], capture_output=True, text=True, timeout=timeout, env=_env())
    return (r.stdout or "") + (r.stderr or "")


def eval_json(out: str):
    """The value of `result: ...` in an `eval` output (a JSON string, possibly encoded twice)."""
    m = re.search(r"^result:\s*(.+)$", out, re.M)
    if not m:
        raise ValueError(out[:200])
    v = json.loads(m.group(1))
    while isinstance(v, str):
        v = json.loads(v)
    return v


def load_state(root: Path) -> dict:
    try:
        return json.loads((root / STATE).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(root: Path, st: dict) -> None:
    p = root / STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, indent=1) + "\n", "utf-8")


def off(st: dict, today: dt.date) -> str:
    """Why the reader is off today ("" when it may run)."""
    until = st.get("off_until") or ""
    if until and today.isoformat() < until:
        return f"off until {until} after two stops in 7 days"
    if st.get("last_day") == today.isoformat():
        return "already ran today"
    return ""


def record_stop(st: dict, today: dt.date, why: str) -> dict:
    stops = [d for d in st.get("stops", []) if (today - dt.date.fromisoformat(d["day"])).days < 7]
    stops.append({"day": today.isoformat(), "why": why[:200]})
    st["stops"] = stops
    if len(stops) >= 2:
        st["off_until"] = (today + dt.timedelta(days=7)).isoformat()
    return st


def check_page(page: dict, list_url: str) -> None:
    href = str(page.get("href") or "")
    if not href.startswith(list_url):
        raise Stop(f"left the list page: {href[:80]} (logged out or an account check)")
    m = TRIP.search(str(page.get("trip") or ""))
    if m:
        raise Stop(f"X showed \"{m.group(0)}\"")


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "list"


def read_list(lst: dict, now: dt.datetime, budget: dict, sleep=time.sleep, run=axi) -> dict:
    """One list: open, scroll, read. budget: {"loads", "posts"} left for today, updated."""
    if budget["loads"] <= 0:
        raise Stop("page-load budget for today used")
    url = lst["url"].rstrip("/")
    run("open", url)
    budget["loads"] -= 1
    sleep(random.uniform(*SCROLL_PAUSE))
    seen, oldest = {}, None
    for _ in range(MAX_SCROLLS):
        page = eval_json(run("eval", "--full", EXTRACT))       # --full: axi cuts long results otherwise
        check_page(page, url)
        for p in page.get("posts") or []:
            if p.get("url") and p["url"] not in seen:
                seen[p["url"]] = p
        ats = [p["at"] for p in seen.values() if p.get("at")]
        oldest = min(ats) if ats else None
        if len(seen) >= budget["posts"]:
            break
        if oldest and dt.datetime.fromisoformat(oldest.replace("Z", "+00:00")) < now - dt.timedelta(hours=HOURS_BACK):
            break
        run("scroll", "down")
        sleep(random.uniform(*SCROLL_PAUSE))
    posts = list(seen.values())[:max(0, budget["posts"])]
    budget["posts"] -= len(posts)
    return {"list": lst["name"], "id": lst.get("id", ""), "pulled": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "via": "browser-read", "posts": posts}


def lists_to_read(root: Path) -> list:
    from .xsource import lists
    import yaml
    try:
        want = (yaml.safe_load((root / "x.yaml").read_text("utf-8")) or {}).get("browser_lists")
    except OSError:
        want = None
    have = [l for l in lists(root) if l.get("url")]
    return [l for l in have if want is None or l["name"] in want]


def in_window(t: dt.time) -> bool:
    return dt.time.fromisoformat(WINDOW[0]) <= t < dt.time.fromisoformat(WINDOW[1])


def run_today(root: Path, now: dt.datetime | None = None, sleep=time.sleep, run=axi, jitter: bool = True,
              log=print, clock=dt.datetime.now) -> dict:
    """The morning read. -> {"status": "ok" | "stopped" | "off" | "outside window", ...}"""
    now = now or dt.datetime.now()
    today = now.date()
    st = load_state(root)
    why = off(st, today)
    if why:
        return {"status": "off", "why": why}
    if not in_window(now.time()):
        return {"status": "outside window", "why": f"runs {WINDOW[0]}-{WINDOW[1]} only"}
    if jitter:
        sleep(random.uniform(0, 20 * 60))
    end = dt.datetime.combine(today, dt.time.fromisoformat(WINDOW[1]))
    budget = {"loads": MAX_LOADS, "posts": MAX_POSTS}
    out, empty, files = {"status": "ok", "lists": []}, 0, []
    st["last_day"] = today.isoformat()
    try:
        for k, lst in enumerate(lists_to_read(root)):
            if k:
                sleep(random.uniform(*LIST_PAUSE))
            if clock() >= end:
                raise Stop(f"window ended at {WINDOW[1]}")
            pull = read_list(lst, dt.datetime.now(dt.timezone.utc), budget, sleep, run)
            empty = empty + 1 if not pull["posts"] else 0
            if empty >= 2:
                raise Stop("two lists in a row showed no posts")
            p = root / PULLS / f"{today.isoformat()}-{slug(lst['name'])}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(pull, ensure_ascii=False, indent=0) + "\n", "utf-8")
            files.append(str(p.relative_to(root)))
            out["lists"].append({"list": lst["name"], "posts": len(pull["posts"])})
            log(f"  X lists (browser): {lst['name']}: {len(pull['posts'])} post(s)")
    except Stop as e:
        out.update(status="stopped", why=str(e))
        st = record_stop(st, today, str(e))
        log(f"  STOP X lists (browser): {e}")
    except Exception as e:  # noqa: BLE001 - a broken tool is a stop too, never a retry loop
        out.update(status="stopped", why=f"{type(e).__name__}: {e}"[:200])
        st = record_stop(st, today, out["why"])
    out.update(files=files, loads=MAX_LOADS - budget["loads"], posts=MAX_POSTS - budget["posts"])
    st["last"] = {"at": now.isoformat(timespec="seconds"), **{k: v for k, v in out.items() if k != "files"}}
    save_state(root, st)
    return out


DOWNLOADS = Path.home() / "Downloads"


def collect_downloads(root: Path, src: Path = DOWNLOADS) -> list:
    """Option A: files the capture bookmarklet saved (~/Downloads/x-pull-DAY-list.json) moved into PULLS."""
    moved = []
    try:
        found = sorted(src.glob("x-pull-*.json"))
    except OSError:                                      # no folder access (macOS privacy): `./np x pulls` by hand
        return moved
    for f in found:
        dest = root / PULLS / f.name.removeprefix("x-pull-")
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            json.loads(f.read_text("utf-8"))
            f.replace(dest)
            moved.append(dest)
        except (OSError, ValueError):
            continue
    return moved


def bookmarklet() -> str:
    """Option A: a bookmarklet for an open X list page; saves the posts on screen as ~/Downloads/x-pull-DAY-list.json
    (scroll first to load more). Reads the page only, like EXTRACT."""
    js = EXTRACT.removeprefix("JSON.stringify(")[:-1]          # the object itself, not its JSON text
    body = ("(()=>{const r=" + js + ";const name=(document.title||'list').replace(/^\\(\\d+\\)\\s*/,'')"
            ".replace(/\\s*\\/\\s*X$/,'').trim();const id=(location.pathname.match(/lists\\/(\\d+)/)||[])[1]||'';"
            "const day=new Date().toISOString().slice(0,10);const d={list:name,id:id,pulled:new Date().toISOString(),"
            "via:'manual capture',posts:r.posts};const a=document.createElement('a');"
            "a.href=URL.createObjectURL(new Blob([JSON.stringify(d)],{type:'application/json'}));"
            "a.download='x-pull-'+day+'-'+name.toLowerCase().replace(/[^a-z0-9]+/g,'-')+'.json';a.click();"
            "alert(r.posts.length+' posts saved');})()")
    return "javascript:" + " ".join(body.split())


def pending_pulls(root: Path, today: dt.date) -> list:
    """Today's and yesterday's pull files not yet imported (the browser read and Steven's manual capture alike)."""
    collect_downloads(root)
    st = load_state(root)
    done = set(st.get("imported", []))
    days = {today.isoformat(), (today - dt.timedelta(days=1)).isoformat()}
    return [p for p in sorted((root / PULLS).glob("*.json")) if p.name[:10] in days and p.name not in done]


def mark_imported(root: Path, names: list) -> None:
    st = load_state(root)
    st["imported"] = sorted(set(st.get("imported", [])) | set(names))[-200:]
    save_state(root, st)
