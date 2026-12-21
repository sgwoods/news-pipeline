"""Source decisions (Steven, 12-15): one register of how often each source is read, so sources that never reach an
edition stop costing fetches, and the choice is written down with its reason and a date to look again.

source_decisions.yaml (repo root) is live content, like sources.yaml and source_hints.yaml: edited in production
(`./np sources decide ...`), never committed on dev. A missing file means "no decisions": every source daily.
source_decisions.example.yaml shows the format. Each entry under `decisions:`

    source    the name the fetchers and the yield report use: the item's `person` (a feed's person, an X account's
              name, a Bluesky author's display name, a newsletter's name)
    channel   Web feed | Web page | X | Bluesky | Email | Slack (yieldreport.channel of the fetch kind)
    handle    optional, X or Bluesky: the account handle ("@" optional); for list members, which can be paused by
              handle without editing x.yaml or the lists
    url       optional: one fetch URL, when a source has several on one channel
    cadence   daily | weekly | monthly | occasional (a health check about every 90 days) | paused (not fetched until
              the review date, or until the entry is removed)
    why, decided (date), by ("Steven" or "proposed"), review (optional date)

Matching (`find`): the channel must agree when the entry names one; then the most specific identifier both sides
have decides: the handle, else the URL (host and path), else the name. So a renamed display name still matches by
handle, and one of two feeds of a person can be decided on its own.

Applied in the fetch (run.py's fetch stage for sources.yaml rows; xsource.fetch per account; bluesky.fetch per
handle, per list, and per list member; mailsource.fetch per newsletter). A source that is not due is left out of the
fetch: it is not in the run's `per_source`, so source health and the yield report never count it as a failure, and it
is listed in the fetch stage's `cadence` record instead of `skipped` (which means the budget ran out). A weekly,
monthly or occasional fetch looks back to the last fetch under cadence (data/state/source-cadence.json, written after
each fetch stage from the sources that answered), so nothing is lost between fetches, as far as the feed still holds
it. A failed fetch of such a source counts as its check (12-21): it is tried again one period later, not
every day, so an account that never answers can be checked weekly (`<key>|tried` in the same state file). Push and shared channels: an email cannot be "not fetched", so only `paused` applies to a newsletter (its issues
are dropped as they arrive, still marked read); Bluesky list members come with their list's daily feed, so only
`paused` applies to them (their posts are dropped). Other cadences there read as daily and `list` says so.

`./np sources decide --propose` turns the current yield report into proposed entries
(data/state/source-decisions-proposed.yaml); `--apply-proposed` merges them into the register; `list` prints it.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from urllib.parse import urlsplit

FILE = "source_decisions.yaml"
STATE = "data/state/source-cadence.json"
TRIED = "|tried"                                 # state key suffix: the last failed check (12-21)
PROPOSED = "data/state/source-decisions-proposed.yaml"
CADENCES = ("daily", "weekly", "monthly", "occasional", "annual", "paused")   # annual: a yearly report (12-15)
PERIOD = {"daily": 1, "weekly": 7, "monthly": 30, "occasional": 90, "annual": 365}
RANK = {"paused": 0, "annual": 1, "occasional": 1, "monthly": 2, "weekly": 3, "daily": 4}
CHANNELS = ("Web feed", "Web page", "X", "Bluesky", "Email", "Slack")
PUSH = ("Email",)                       # arrives by itself: only `paused` applies
PAUSE_REVIEW_DAYS = 90
NEW_REVIEW_DAYS = 30
HEADER = ("# Source decisions: how often each source is read (pipeline/sourcedecisions.py). Live content: edited in\n"
          "# production (./np sources decide), never committed on dev. Written by the app; safe to hand-edit, but\n"
          "# comments below this header are not kept when the app rewrites it. Format: source_decisions.example.yaml\n")


def _today(today=None) -> dt.date:
    if isinstance(today, dt.date):
        return today
    return dt.date.fromisoformat(str(today)[:10]) if today else dt.date.today()


def _date(v) -> dt.date | None:
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def norm_handle(h) -> str:
    return str(h or "").strip().lstrip("@").lower()


def norm_url(u) -> str:
    s = urlsplit(str(u or "").strip())
    return (s.netloc.lower().removeprefix("www.") + s.path.rstrip("/")).lower()


def handle_of(url: str) -> str:
    """The X or Bluesky handle in a profile, post or fetch URL ("" for anything else)."""
    s = urlsplit(str(url or ""))
    host = s.netloc.lower().removeprefix("www.")
    parts = [p for p in s.path.split("/") if p]
    if host in ("x.com", "twitter.com") and parts:
        return norm_handle(parts[0])
    if host == "bsky.app" and len(parts) >= 2 and parts[0] == "profile" and (len(parts) < 3 or parts[2] not in ("lists", "feed")):
        return norm_handle(parts[1])                     # a list or custom feed URL names its owner, not an author
    return ""


def channel(kind: str) -> str:
    from .yieldreport import channel as ch
    return ch(kind)


# ---------- the register ----------

def normalize(e: dict) -> dict | None:
    """One entry as read from the file -> a clean dict, or None when it can't match anything or has no cadence."""
    if not isinstance(e, dict):
        return None
    cad = str(e.get("cadence") or "").strip().lower()
    if cad not in CADENCES:
        return None
    out = {"source": str(e.get("source") or "").strip(), "channel": str(e.get("channel") or "").strip(),
           "handle": norm_handle(e.get("handle")), "url": str(e.get("url") or "").strip(), "cadence": cad,
           "why": " ".join(str(e.get("why") or "").split()), "decided": str(e.get("decided") or "")[:10],
           "by": str(e.get("by") or "proposed"), "review": str(e.get("review") or "")[:10],
           # importance high (Steven, 12-15: Mollick; the accounts Noah selected): never paused or slowed on volume;
           # reviewed on importance, popularity, our ratings and the accuracy of what it supplied, looking back.
           "importance": "high" if str(e.get("importance") or "").strip().lower() == "high" else "",
           "selected_by": str(e.get("selected_by") or "").strip(),   # private: never shown in a prompt or output
           "category": str(e.get("category") or "").strip()}         # e.g. science-AI forward, workflow adoption
    if not (out["source"] or out["handle"] or out["url"]):
        return None
    return out


def _read_yaml(p: Path):
    import yaml
    try:
        return yaml.safe_load(p.read_text("utf-8"))
    except OSError:
        return None


def load(root, path: str = FILE) -> list:
    """The register's entries (normalized); a missing or empty file is no decisions. Bad entries are left out."""
    d = _read_yaml(Path(root) / path)
    rows = d.get("decisions") if isinstance(d, dict) else d if isinstance(d, list) else []
    return [n for n in (normalize(e) for e in rows or []) if n]


def save(root, entries: list, path: str = FILE) -> Path:
    import yaml
    p = Path(root) / path
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = [{k: v for k, v in e.items() if v not in ("", None)} for e in entries]
    p.write_text(HEADER + yaml.safe_dump({"decisions": rows}, sort_keys=False, allow_unicode=True, width=110), "utf-8")
    return p


def key(e: dict) -> str:
    """A stable id for an entry (the cadence state is kept per entry)."""
    return "|".join((e.get("channel") or "", e.get("source") or "", norm_handle(e.get("handle")), norm_url(e.get("url"))))


def find(entries: list, name: str = "", chan=None, urls=(), handles=()) -> dict | None:
    """The entry that decides this source, or None (daily). chan: a channel, or a set of possible channels, or None.
    urls / handles: a string or a list (a yield row can have several fetch URLs)."""
    urls = [urls] if isinstance(urls, str) else list(urls or ())
    handles = [handles] if isinstance(handles, str) else list(handles or ())
    nu = {norm_url(u) for u in urls if u}
    nh = {norm_handle(h) for h in handles if h} | {handle_of(u) for u in urls if handle_of(u)}
    chans = {chan} if isinstance(chan, str) else set(chan or ())
    for e in entries:
        if e["channel"] and chans and e["channel"] not in chans:
            continue
        if e["handle"] and nh:
            hit = e["handle"] in nh
        elif e["url"] and nu:
            hit = norm_url(e["url"]) in nu
        else:
            hit = bool(e["source"]) and e["source"] == name
        if hit:
            return e
    return None


def cadence_for(entries, name: str = "", chan=None, urls=(), handles=()) -> str:
    """'daily' unless the register says otherwise. entries: the loaded list, or the repo root to load it from."""
    if not isinstance(entries, list):
        entries = load(entries)
    e = find(entries, name, chan, urls, handles)
    return e["cadence"] if e else "daily"


def due(entry: dict | None, last_fetched, today=None) -> bool:
    """Is a source with this decision fetched today? No entry or daily: always. Paused: only from its review date.
    Weekly / monthly / occasional: when its period has passed since the last fetch under cadence (or never fetched)."""
    if not entry or entry["cadence"] == "daily":
        return True
    t = _today(today)
    if entry["cadence"] == "paused":
        r = _date(entry.get("review"))
        return bool(r and t >= r)
    last = _date(last_fetched)
    return last is None or (t - last).days >= PERIOD[entry["cadence"]]


def lookback_hours(entry: dict | None, last_fetched, today=None, default: float = 36) -> float:
    """How far back a due fetch reads: the whole time since the last fetch under cadence (or one period when there
    was none), plus a day, never less than the usual window."""
    if not entry or entry["cadence"] not in ("weekly", "monthly", "occasional", "annual"):
        return default
    last = _date(last_fetched)
    days = (_today(today) - last).days if last else PERIOD[entry["cadence"]]
    return max(default, (days + 1) * 24)


# ---------- state: when each decided source was last fetched ----------

def load_state(root) -> dict:
    try:
        d = json.loads((Path(root) / STATE).read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def record(root, per_source: list, today=None, entries: list | None = None) -> int:
    """After a fetch stage: note today against every decided (not daily) source that answered. -> entries noted."""
    entries = load(root) if entries is None else entries
    decided = [e for e in entries if e["cadence"] != "daily"]
    if not decided:
        return 0
    st = load_state(root)
    t = _today(today).isoformat()
    n = tried = 0
    for s in per_source or []:
        e = find(decided, s.get("person") or "", channel(s.get("kind", "")), s.get("url") or "")
        if not e:
            continue
        # A failed fetch of a weekly / monthly / occasional source counts as its check (Steven, 12-21, on three
        # accounts that never answer: "skip them on a daily basis but check in on these weekly"): it is tried again
        # one period later, not every day. The lookback still runs from the last fetch that answered (key(e)).
        if s.get("status") != "ok" and e["cadence"] == "paused":
            continue
        if s.get("status") != "ok":
            if st.get(key(e) + TRIED) != t:
                st[key(e) + TRIED] = t
                tried += 1                               # saved, but n counts fetches that answered
            continue
        if st.get(key(e)) != t:
            st[key(e)] = t
            n += 1
    if n or tried:
        p = Path(root) / STATE
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(st, indent=1, sort_keys=True) + "\n", "utf-8")
    return n


class Plan:
    """Today's decisions for one fetch: check(...) -> (fetch it?, lookback hours, entry). Skips are collected in
    `skipped` as "name (cadence)" so the run can list them."""

    def __init__(self, entries: list, state: dict, today=None):
        self.entries, self.state, self.today = entries, state, _today(today)
        self.skipped: list = []

    def check(self, name: str, chan, url: str = "", handle: str = "", default_hours: float = 36,
              push: bool = False) -> tuple:
        e = find(self.entries, name, chan, url or (), handle or ())
        if e and (push or (chan in PUSH)) and e["cadence"] != "paused":
            e = None                                     # a push channel: only `paused` applies
        last = self.state.get(key(e)) if e else None
        tried = self.state.get(key(e) + TRIED) if e else None
        if not due(e, max(str(last or ""), str(tried or "")) or None, self.today):   # ISO dates: the later one
            self.skipped.append(f"{name or handle or url} ({e['cadence']})")
            return False, default_hours, e
        return True, lookback_hours(e, last, self.today, default_hours), e

    def filter_rows(self, rows: list, default_hours: float = 36) -> list:
        """sources.yaml rows due today; a longer lookback is set on the row as `lookback_hours` (fetch.fetch_all)."""
        out = []
        for r in rows:
            ok, hours, _ = self.check(r.get("person", ""), channel(r.get("kind", "")), r.get("url", ""),
                                      handle_of(r.get("url", "")), default_hours)
            if ok:
                out.append({**r, "lookback_hours": hours} if hours > default_hours else r)
        return out


def plan(root, today=None) -> Plan:
    return Plan(load(root), load_state(root), today)


# ---------- proposals from the yield report ----------

def _host(u: str) -> str:
    return urlsplit(str(u or "")).netloc.lower().removeprefix("www.")


def recommend(r: dict, core_web: dict | None = None, newsletters: dict | None = None) -> tuple:
    """A yield row -> (cadence or None, why, review days or None). None: no entry (daily, or kept on purpose, or
    broken: fix it rather than slow it). core_web: {host: name} of the core web feeds (core_web()); an email copy of
    one of them (same name, or the newsletter's `web` host) is paused as a duplicate, whatever its own tier."""
    prop = r.get("proposal") or ""
    if r.get("container"):
        return None, "", None
    nl = (newsletters or {}).get(r["name"]) or {}
    if r["channel"] == "Email" and core_web and not prop.startswith("keep (") and not nl.get("backup"):
        h = _host(nl.get("web"))                          # a backup email is kept on purpose, duplicate or not
        if r["name"] in core_web.values() or (h and any(h == c or h.endswith("." + c) for c in core_web)):
            return "paused", "duplicate of the web feed", PAUSE_REVIEW_DAYS
    if r["tier"] in ("core", "watch", "broken") or prop.startswith("keep"):   # keep: watchlist, backup, own posts
        return None, "", None
    if prop == "too new to judge":
        return "daily", "too new to judge: " + r["why"], NEW_REVIEW_DAYS
    if r["fetched"] == 0:
        return "monthly", r["why"], None
    if r["kept"] == 0:
        return "paused", r["why"], PAUSE_REVIEW_DAYS
    return "weekly", r["why"], None


def core_web(rep: dict) -> dict:
    """{host: name} of the web feeds that are core in the yield report (an email copy of one is a duplicate)."""
    out = {}
    for r in rep["rows"]:
        if r["tier"] == "core" and r["channel"] in ("Web feed", "Web page"):
            for u in list(r.get("urls") or ()) + list(r.get("feeds") or ()):
                h = _host(u)
                if h and not h.endswith("bsky.app"):
                    out[h] = r["name"]
    return out


def _newsletters(root: Path) -> dict:
    try:
        from .mailsource import load_newsletters
        return {n["name"]: n for n in load_newsletters(Path(root))}
    except Exception:  # noqa: BLE001 - a broken newsletters file only loses the duplicate check
        return {}


def _entry_for(r: dict, cadence: str, why: str, review_days, today: dt.date) -> dict:
    e = {"source": r["name"], "channel": r["channel"]}
    hs = list(r.get("handles") or ())
    if r["channel"] in ("X", "Bluesky") and len(hs) == 1:
        e["handle"] = hs[0]
    e.update({"cadence": cadence, "why": why[:160], "decided": today.isoformat(), "by": "proposed"})
    if review_days:
        e["review"] = (today + dt.timedelta(days=review_days)).isoformat()
    return e


def propose(rep: dict, root, today=None, entries: list | None = None) -> list:
    """Proposed entries for every quiet source the register doesn't already decide (Steven's entries are never
    re-proposed; an earlier proposal is replaced when the data now says something else)."""
    t = _today(today)
    entries = load(root) if entries is None else entries
    hosts, nls = core_web(rep), _newsletters(root)
    out = []
    for r in rep["rows"]:
        cad, why, rev = recommend(r, hosts, nls)
        if not cad:
            continue
        have = find(entries, r["name"], r["channel"], list(r.get("urls") or ()), list(r.get("handles") or ()))
        if have and (have["by"] != "proposed" or have["cadence"] == cad or have.get("importance") == "high"):
            continue
        out.append(_entry_for(r, cad, why, rev, t))
    return out


def save_proposals(path: Path, rows: list, rep: dict) -> Path:
    import yaml
    path.parent.mkdir(parents=True, exist_ok=True)
    head = (f"# Proposed source decisions from the yield report {rep['start']} to {rep['end']} ({rep['days']} days).\n"
            "# Nothing here applies until `./np sources decide --apply-proposed` merges it into source_decisions.yaml.\n")
    path.write_text(head + yaml.safe_dump({"decisions": rows}, sort_keys=False, allow_unicode=True, width=110), "utf-8")
    return path


def merge(entries: list, proposals: list, by: str = "proposed") -> tuple:
    """Proposals into the register: Steven's entries are kept as they are; an earlier proposal for the same source is
    replaced. -> (entries, added, replaced)."""
    out = list(entries)
    added = replaced = 0
    for p in proposals:
        p = normalize({**p, "by": by})
        if not p:
            continue
        hit = next((i for i, e in enumerate(out) if key(e) == key(p) or (
            e["channel"] == p["channel"] and e["source"] and e["source"] == p["source"])), None)
        if hit is None:
            out.append(p)
            added += 1
        elif out[hit]["by"] == "proposed" or by != "proposed":
            out[hit] = p
            replaced += 1
    return out, added, replaced


# ---------- the yield report's view ----------

def reconcile(r: dict, e: dict | None, today=None, data_cadence: str | None = None) -> str:
    """The yield report's proposal for a row that has a decision: "" when the data agrees with it (the report then says
    "as decided"), else the change the data suggests."""
    if not e:
        return ""
    t = _today(today)
    rev = _date(e.get("review"))
    if rev and t >= rev:
        return f"review due ({e['cadence']} since {e['decided'] or '?'}, review {e['review']})"
    if e["cadence"] == "paused":
        return ""                                         # not fetched: the data can't disagree before the review
    if r["tier"] == "broken":
        return r.get("proposal", "")
    if r["tier"] == "core" and e["cadence"] != "daily":
        return f"back to daily? (used on {len(r['used_days']) if isinstance(r['used_days'], set) else r['used_days']} days)"
    if data_cadence and RANK.get(data_cadence, 4) < RANK[e["cadence"]] and (
            e["cadence"] == "daily" or data_cadence == "paused"):
        return f"{data_cadence}? ({r['why']})"
    return ""


# ---------- output ----------

def render_list(entries: list, state: dict, today=None) -> str:
    t = _today(today)
    L = [f"Source decisions: {len(entries)} ({FILE})"]
    if not entries:
        return L[0] + "\n  none: every source is read daily (./np sources decide --propose to draft some)"
    for cad in ("paused", "annual", "occasional", "monthly", "weekly", "daily"):
        rows = [e for e in entries if e["cadence"] == cad]
        if not rows:
            continue
        L += ["", f"{cad.upper()} ({len(rows)})"]
        for e in sorted(rows, key=lambda e: (e["channel"], e["source"].lower(), e["handle"])):
            who = e["source"] or e["handle"] or e["url"]
            if e["handle"]:
                who += f" (@{e['handle']})"
            last = state.get(key(e))
            notes = [f"by {e['by']} {e['decided']}".strip()]
            if e["review"]:
                notes.append(("REVIEW DUE " if _date(e["review"]) and t >= _date(e["review"]) else "review ") + e["review"])
            if last:
                notes.append(f"last fetched {last}")
            if cad not in ("paused", "daily") and (e["channel"] in PUSH):
                notes.append("email arrives by itself: read as daily")
            L.append(f"  {who[:48]:48} {e['channel'] or '-':9} {e['why'][:70]}")
            L.append(f"  {'':48} {'':9} {'; '.join(notes)}")
    return "\n".join(L)


def render_proposals(rows: list) -> str:
    by = {}
    for p in rows:
        by.setdefault(p["cadence"], []).append(p)
    L = [f"Proposed decisions: {len(rows)} (" + ", ".join(f"{c} {len(by[c])}" for c in CADENCES if c in by) + ")"]
    for c in CADENCES:
        for p in by.get(c, []):
            L.append(f"  {c:10} {p['source'][:40]:40} {p['channel']:9} {p['why'][:60]}"
                     + (f"  (review {p['review']})" if p.get("review") else ""))
    return "\n".join(L)


def main(argv: list, root: Path) -> int:
    """./np sources decide [list] | --propose [DAYS] [--end DAY] [--out FILE] | --apply-proposed [--by Steven] [--from FILE]
    (--root PATH reads another checkout; with --propose, write the proposals with --out so nothing lands there)"""
    args = list(argv)
    mode, days, end, out, by, src = "list", None, None, None, "proposed", None
    while args:
        a = args.pop(0)
        if a in ("list", "--list"):
            mode = "list"
        elif a == "--propose":
            mode = "propose"
        elif a == "--apply-proposed":
            mode = "apply"
        elif a == "--by" and args:
            by = args.pop(0)
        elif a == "--end" and args:
            end = args.pop(0)
        elif a == "--out" and args:
            out = Path(args.pop(0)).expanduser()
        elif a == "--from" and args:
            src = Path(args.pop(0)).expanduser()
        elif a == "--root" and args:
            root = Path(args.pop(0)).expanduser()
        elif a.isdigit():
            days = int(a)
        else:
            print(main.__doc__)
            return 2
    root = Path(root)
    if mode == "list":
        print(render_list(load(root), load_state(root)))
        return 0
    if mode == "propose":
        from . import yieldreport
        rep = yieldreport.collect(root, days or yieldreport.DAYS, end)
        rows = propose(rep, root, end)
        p = save_proposals(out or root / PROPOSED, rows, rep)
        print(render_proposals(rows))
        print(f"\nwritten: {p}\nNothing applies until: ./np sources decide --apply-proposed")
        return 0
    rows = load(src.parent, src.name) if src else load(root, PROPOSED)
    if not rows:
        print(f"No proposals in {src or root / PROPOSED}: run ./np sources decide --propose first")
        return 1
    merged, added, replaced = merge(load(root), rows, by)
    p = save(root, merged)
    print(f"{added} added, {replaced} replaced, by {by}: {p}")
    print(render_list(merged, load_state(root)))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:], Path(__file__).resolve().parent.parent))
