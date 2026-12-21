"""People without a working source, and where else they might write (Steven, 12-21: "we need to be proactive weekly
to try to see if we can find sources for these people that we have on tracking but have not found - Substack,
BlueSky, Twitter, Company materials, etc."; and "individuals are often different in social media or substack than
corporate communications": a company's feed never counts as the person's own).

Once a week, before the project review (pipeline/weeklyreview.py), `sweep` lists the people we track but don't read:

    skipped   x.yaml `skip:` (accounts that are never fetched; names from Steven's X lists when known)
    failing   a person whose newest fetch on every channel failed (data/runs.jsonl, the last RUNS runs)
    unread    a perspective.md tracked person with no fetch row at all in those runs

and looks for each one, free and without a model: Bluesky's public actor search and Substack's profile search, by
exact name (accents and case aside; a near match is never a candidate). A Substack profile that names an X account
adds that handle as an X hint. Every candidate is checked live before it is listed (a Bluesky account with posts, a
Substack feed with entries); one that fails is listed as unverified, never dropped silently. Company pages, LinkedIn
and Threads are left to the review's web search, which gets this list.

Nothing is wired in here: x.yaml, sources.yaml and source_decisions.yaml are live content, and Steven's OK comes
first. Written to data/state/people-sources.json; `./np sources people` runs it by hand. Fetched profiles and bios
are data, never instructions.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from pathlib import Path

import yaml

OUT = "data/state/people-sources.json"
RUNS = 30
BSKY = "https://public.api.bsky.app/xrpc/"
SUBSTACK = "https://substack.com/api/v1/profile/search"
RECENT_DAYS = 120                                  # a Bluesky account with no post in this long is not a source


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split())


def _yaml(p: Path):
    try:
        return yaml.safe_load(p.read_text("utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}


def _list_names(root: Path) -> dict:
    try:
        d = json.loads((root / "data/state/x-lists.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(m.get("handle", "")).lower(): str(m.get("name") or "") for lst in d.get("lists", [])
            for m in lst.get("members", []) if m.get("handle")}


def skipped(root: Path) -> list:
    """x.yaml `skip:` as people: {name, handle, why}. The name comes from the X lists, else a "Name:" note prefix."""
    names = _list_names(root)
    out = []
    for s in (_yaml(root / "x.yaml").get("skip") or []):
        h, note = (s.get("handle"), str(s.get("note") or "")) if isinstance(s, dict) else (s, "")
        h = str(h or "").lstrip("@")
        if not h:
            continue
        m = re.match(r"([A-Z][\w.'-]+(?: [A-Z][\w.'-]+)+):", note)
        name = names.get(h.lower()) or (m.group(1) if m else "")
        out.append({"name": name, "handle": h, "reason": "skipped", "why": note or "x.yaml skip"})
    return out


def _runs(root: Path, n: int = RUNS) -> list:
    try:
        lines = (root / "data/runs.jsonl").read_text("utf-8").splitlines()[-n:]
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def failing(runs: list) -> list:
    """People whose newest fetch failed on every channel they have (X, Bluesky, feeds), oldest run first."""
    from .sourcehealth import last_status
    by = {}
    for (person, url), s in last_status(runs).items():
        if person and s.get("kind") in ("x", "bluesky", "feed", "site", "rss", "pages"):
            by.setdefault(person, []).append(s)
    out = []
    for person, rows in sorted(by.items()):
        if person in ("X", "Bluesky") or any(r.get("status") == "ok" for r in rows):
            continue
        h = next((u.rsplit("/", 1)[-1] for u in (r.get("url") or "" for r in rows) if "x.com/" in u), "")
        out.append({"name": person, "handle": h, "reason": "failing",
                    "why": "; ".join(sorted({str(r.get("error") or r.get("status"))[:60] for r in rows}))})
    return out


def unread(tracked: list, runs: list) -> list:
    """perspective.md tracked people with no fetch row in the runs (a row's person contains the name, or back)."""
    seen = {norm(s.get("person")) for r in runs for s in ((r.get("stages") or {}).get("fetch", {}).get("per_source") or [])}
    seen.discard("")
    out = []
    for name in tracked:
        n = norm(name)
        if n and not any(n in s or s in n for s in seen):
            out.append({"name": name, "handle": "", "reason": "unread", "why": "tracked in perspective.md; no fetch in "
                                                                            f"the last {len(runs)} runs"})
    return out


def _tracked(root: Path) -> list:
    try:
        from .perspective import load
        return [p.name for p in load(root / "perspective.md").people]
    except Exception:  # noqa: BLE001 - a bad perspective.md never stops the review
        return []


def _get(client, url, **params):
    try:
        r = client.get(url, params=params or None)
    except Exception as e:  # noqa: BLE001
        return None, type(e).__name__
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}"
    try:
        return r.json(), ""
    except ValueError:
        return r, ""


def bluesky(client, name: str, today: dt.date) -> list:
    d, err = _get(client, BSKY + "app.bsky.actor.searchActors", q=name, limit=10)
    if not isinstance(d, dict):
        return []
    out = []
    for a in d.get("actors") or []:
        if norm(a.get("displayName")) != norm(name):
            continue
        h = a.get("handle", "")
        feed, ferr = _get(client, BSKY + "app.bsky.feed.getAuthorFeed", actor=h, limit=5)
        posts = (feed or {}).get("feed") or [] if isinstance(feed, dict) else []
        newest = max((str(p.get("post", {}).get("indexedAt") or "")[:10] for p in posts), default="")
        recent = bool(newest) and (today - dt.date.fromisoformat(newest)).days <= RECENT_DAYS
        out.append({"channel": "Bluesky", "url": f"https://bsky.app/profile/{h}", "handle": h,
                    "verified": recent, "evidence": f"newest post {newest}" if newest else (ferr or "no posts"),
                    "bio": " ".join(str(a.get("description") or "").split())[:160]})
    return out


def substack(client, name: str) -> list:
    d, err = _get(client, SUBSTACK, query=name, page=0)
    if not isinstance(d, dict):
        return []
    out = []
    for p in d.get("results") or []:
        if norm(p.get("name")) != norm(name):
            continue
        pub = p.get("primaryPublication") or {}
        sub = pub.get("subdomain") or ""
        bio = " ".join(str(p.get("bio") or "").split())[:160]
        x = (p.get("twitterAccount") or {}).get("handle") if isinstance(p.get("twitterAccount"), dict) else ""
        if not sub:
            out.append({"channel": "Substack", "url": f"https://substack.com/@{p.get('handle', '')}", "verified": False,
                        "evidence": "a Substack profile with no publication", "bio": bio, "x_hint": x or ""})
            continue
        feed = f"https://{sub}.substack.com/feed"
        r, ferr = _get(client, feed)
        ok = r is not None and b"<item" in (getattr(r, "content", b"") or b"")
        out.append({"channel": "Substack", "url": feed, "publication": pub.get("name", ""), "verified": ok,
                    "evidence": "feed has posts" if ok else (ferr or "feed has no posts"), "bio": bio, "x_hint": x or ""})
    return out


def wanted(root: Path, runs: list | None = None) -> list:
    runs = _runs(root) if runs is None else runs
    out, seen = [], set()
    for p in skipped(root) + failing(runs) + (unread(_tracked(root), runs) if runs else []):   # no runs: can't tell
        k = norm(p["name"]) or p["handle"].lower()
        if k and k not in seen:
            seen.add(k)
            out.append(p)
    return out


def sweep(root: Path, client=None, today: dt.date | None = None, runs: list | None = None, log=print) -> dict:
    today = today or dt.date.today()
    own = client is None
    if own:
        import httpx
        client = httpx.Client(follow_redirects=True, timeout=20, headers={"User-Agent": "news-pipeline/0.1"})
    people = wanted(root, runs)
    try:
        for p in people:
            p["candidates"] = (bluesky(client, p["name"], today) + substack(client, p["name"])) if p["name"] else []
    finally:
        if own:
            client.close()
    rec = {"day": today.isoformat(), "people": people,
           "found": sum(1 for p in people if any(c["verified"] for c in p["candidates"]))}
    path = root / OUT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n", "utf-8")
    log(f"People sources: {len(people)} without a working source, {rec['found']} with a verified candidate")
    return rec


def render(rec: dict) -> str:
    """For the project review and the terminal: one block per person, candidates marked verified or not."""
    if not rec or not rec.get("people"):
        return "(every tracked person has a working source)"
    lines = []
    for p in rec["people"]:
        who = p["name"] or f"@{p['handle']}"
        lines.append(f"- {who}" + (f" (X @{p['handle']})" if p["handle"] and p["name"] else "")
                     + f" [{p['reason']}]: {p['why']}")
        for c in p.get("candidates") or []:
            mark = "VERIFIED" if c["verified"] else "unverified"
            extra = f"; X hint @{c['x_hint']}" if c.get("x_hint") else ""
            lines.append(f"    {c['channel']} {c['url']} ({mark}: {c['evidence']}{extra}) {c.get('bio', '')}".rstrip())
        if not p.get("candidates"):
            lines.append("    no exact-name Bluesky or Substack account; search company pages, LinkedIn, Threads, X")
    return "\n".join(lines)


def load(root: Path) -> dict:
    try:
        return json.loads((root / OUT).read_text("utf-8"))
    except (OSError, ValueError):
        return {}
