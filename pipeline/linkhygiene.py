"""Reader-visible source links that are junk never reach readers (weekly critic 12-19, suggestion 3).

    junk(url)                 -> reason, or '' when the link is fine: a non-web scheme ("email:010201a2..."), a bare
                                 homepage or section front ("https://aidailybrief.ai/", ".../newsletter/"), a newsletter
                                 template or duplicate slug (".../current-november-19-2026-template-duplicate-dont-
                                 replace-..."), a click-tracker or redirect stub
    stale(url, day, max_days) -> reason, or '' : the URL's own path date (/2026/08/18/) is more than max_days before
                                 the edition (12-14 ran an August MIT Technology Review piece as news)
    clean_selection(sel, day) -> before the editorial writes: a record whose citation is junk is cited by its next good
                                 link (the article read, the linked article, the public page) or, with none, by no link
                                 at all (its text stays); a story whose lead is stale-dated is flagged with that date
                                 ("from Tue Aug 18") in every section, never dropped
    scrub_md(md)              -> the safety net on the saved text: any junk link left becomes its label
    problems(md, day)         -> what the scorecard counts: junk links left, stale-dated links shown with no date

Rule-based, no network, no model. What it changed is saved in data/audit/DAY-links.json.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlparse

STALE_DAYS = 21
AUDIT = "data/audit/{day}-links.json"

# A slug made from a newsletter's own template: "...-template-duplicate-dont-replace-...", "ainews-template-substack-
# style-...". The word "template" alone is not enough ("prompt-templates-for-agents" is an article).
_TEMPLATE = re.compile(r"(?:^|[-_/])(?:template[-_](?:duplicate|copy|substack|style|do-?not|dont)|"
                       r"(?:duplicate|copy)[-_]template|dont[-_]replace|do[-_]not[-_](?:replace|use|publish)|"
                       r"untitled[-_](?:post|draft|document)|copy[-_]of[-_]copy)(?:[-_/]|$)", re.I)
# Section fronts: a page that lists articles, not an article.
_FRONT = {"newsletter", "newsletters", "blog", "news", "archive", "archives", "posts", "articles", "latest", "home",
          "index", "index.html", "podcast", "podcasts", "episodes", "p", "issues", "editions", "subscribe", "about",
          "category", "categories", "tag", "tags", "topic", "topics", "section", "sections", "author", "authors"}
_LISTING = {"category", "categories", "tag", "tags", "topic", "topics", "section", "sections", "author", "authors"}
# Redirect stubs that are not the article: search-engine and social click-outs, feed redirects.
_REDIRECT = re.compile(r"^https?://(?:www\.)?(?:google\.[a-z.]+/url\?|news\.google\.com/(?:rss/)?articles/|"
                       r"l\.facebook\.com/l\.php|lm\.facebook\.com/l\.php|out\.reddit\.com/|"
                       r"r\.search\.yahoo\.com/|bing\.com/ck/a\?|[^/]+/(?:redirect|r|click|track)(?:\.php)?\?(?:url|u|q)=)",
                       re.I)
_DATE = re.compile(r"/(20\d\d)/(0?[1-9]|1[0-2])/(0?[1-9]|[12]\d|3[01])(?:/|$)")
_MDLINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")


def junk(url: str) -> str:
    """Why `url` must not be shown to a reader, or ''."""
    u = (url or "").strip()
    if not u:
        return ""
    if not re.match(r"^https?://", u, re.I):
        scheme = u.split(":", 1)[0][:12] if ":" in u else "no scheme"
        return f"not a web link ({scheme})"
    p = urlparse(u)
    if not p.netloc:
        return "not a web link (no host)"
    from .links import is_tracker
    if is_tracker(u) or _REDIRECT.match(u):
        return "a click-tracker or redirect stub"
    if _TEMPLATE.search(p.path):
        return "a newsletter template or duplicate page"
    segs = [s for s in p.path.split("/") if s]
    if not segs and not p.query:
        return "a homepage, not an article"
    if p.query:                                   # "qwen.ai/blog?id=qwen4-max" is an article
        return ""
    if segs and all(s.lower() in _FRONT for s in segs):
        return "a section front, not an article"
    if len(segs) == 2 and segs[0].lower() in _LISTING:
        return "a section front, not an article"
    return ""


def url_date(url: str) -> dt.date | None:
    m = _DATE.search(urlparse((url or "").strip()).path)
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def stale(url: str, day: str, max_days: int = STALE_DAYS) -> str:
    """Why an item citing `url` is old news on `day`, or ''. Only the URL's own /YYYY/MM/DD/ date counts."""
    d = url_date(url)
    try:
        today = dt.date.fromisoformat(day)
    except (TypeError, ValueError):
        return ""
    if d is None or (today - d).days <= max_days:
        return ""
    return f"dated {d.isoformat()} in its URL, {(today - d).days} days before the edition"


def max_days(cfg: dict | None) -> int:
    try:
        return int(((cfg or {}).get("link_hygiene") or {}).get("stale_days", STALE_DAYS))
    except (TypeError, ValueError):
        return STALE_DAYS


def _alternatives(r: dict) -> list:
    """The record's other links, best first: the original behind an aggregator, the article read for the evidence
    check, the article a post links to, the public page of an email, the item itself."""
    from .links import is_tracker
    out = []
    for k in ("primary_url", "read_url", "linked_url", "public_url", "url"):
        v = str(r.get(k) or "").strip()
        if v and v not in out and not is_tracker(v) and "bsky.app/profile/" not in v:
            out.append(v)
    return out


def clean_selection(sel: dict, day: str, cfg: dict | None = None) -> dict:
    """Fix the citations of the selected stories in place -> {"replaced": [...], "dropped": [...], "stale": [...]}.
    Sets r["hygiene_url"] (the link to cite, '' for none) and s["stale_from"] (the URL's date)."""
    from .editorial import _cite_url
    rep = {"replaced": [], "dropped": [], "stale": []}
    days = max_days(cfg)
    seen = set()
    for sec in ("must", "worth", "money", "brief"):
        for s in sel.get(sec) or []:
            for r in s.get("records") or [s.get("lead") or {}]:
                if id(r) in seen or not r.get("url"):
                    continue
                seen.add(id(r))
                r.pop("hygiene_url", None)
                u = _cite_url(r)
                why = junk(u)
                if not why:
                    continue
                alt = next((a for a in _alternatives(r) if a != u and not junk(a)), "")
                r["hygiene_url"] = alt
                row = {"section": sec, "headline": str(s.get("headline") or "")[:120], "url": u[:200], "why": why}
                if alt:
                    rep["replaced"].append({**row, "now": alt[:200]})
                else:
                    rep["dropped"].append(row)
            lead = s.get("lead") or {}
            u = _cite_url(lead) if lead.get("url") else ""
            why = stale(u, day, days)
            if why:
                s["stale_from"] = url_date(u).isoformat()
                rep["stale"].append({"section": sec, "headline": str(s.get("headline") or "")[:120],
                                     "url": u[:200], "why": why})
            else:
                s.pop("stale_from", None)
    return rep


def scrub_md(md: str) -> tuple:
    """Any junk link left in the text becomes its label -> (md, [{"url", "why"}])."""
    removed = []

    def fix(m):
        why = junk(m.group(2))
        if not why:
            return m.group(0)
        removed.append({"url": m.group(2)[:200], "why": why})
        return m.group(1)
    return _MDLINK.sub(fix, md or ""), removed


def _marker(d: dt.date) -> str:
    return f"{d.strftime('%a %b')} {d.day}"


def problems(md: str, day: str, days: int = STALE_DAYS) -> list:
    """Junk links in the text, and stale-dated links no line shows with their date (the scorecard's count)."""
    out = [f"junk link ({junk(u)}): {u[:80]}" for _, u in _MDLINK.findall(md or "") if junk(u)]
    lines = (md or "").splitlines()
    for u in dict.fromkeys(u for _, u in _MDLINK.findall(md or "")):
        if stale(u, day, days):
            mark = _marker(url_date(u))
            if not any(u in ln and mark in ln for ln in lines):
                out.append(f"stale-dated link shown as news ({url_date(u).isoformat()}): {u[:80]}")
    return out


def save(root: Path, day: str, report: dict) -> None:
    """data/audit/DAY-links.json: what the hygiene pass changed in the day's edition (last run wins)."""
    p = Path(root) / AUDIT.format(day=day)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"day": day, "at": dt.datetime.now().isoformat(timespec="seconds"), **report},
                            indent=1, ensure_ascii=False) + "\n", "utf-8")


def load(root: Path, day: str) -> dict:
    try:
        return json.loads((Path(root) / AUDIT.format(day=day)).read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
