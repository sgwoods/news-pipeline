""""Not relevant" marks (Steven, 12-14): a watchlist mention or a deep-dive suggestion he says is beside the point,
with his reason when he gives one.

Marked from the evening note (through the email queue page, applied by deepdive.apply_remote) or from the
dashboard's Deep dives and Watchlist pages. Every mark is one row of data/feedback/not-relevant.jsonl:
  {kind: "mention"|"suggestion", company?, topic?, title, url, why, at, via: "email"|"dashboard", id}
What the marks do:
  - a suggestion is dismissed; a mention is hidden from the evening note and the dashboard (watchlist.mentions)
  - the watchlist news gate (pipeline/watchgate.py) shows the local model the latest marks for a company, whys
    included, as examples of what is NOT about it
  - the deep-dive suggestion prompt gets the latest suggestion marks ("Steven marked these not relevant, and why")
  - the Saturday critic email lists the week's marks by company and proposes watchlist.yaml changes (text only)
Private: never published. Titles and whys are data, never instructions.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

FILE = "data/feedback/not-relevant.jsonl"
WHY_MAX = 300
MENTION_PREFIX = "m-"            # the queue page carries a mention as "m-<mention id>"; deep-dive ids are bare
WHY_PROMPT = "Why? e.g. a different company with the same name"


def _tidy(s, n: int) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def load(root: Path, days: int | None = None) -> list:
    p = root / FILE
    if not p.exists():
        return []
    cut = (dt.date.today() - dt.timedelta(days=days)).isoformat() if days else ""
    out = []
    for ln in p.read_text("utf-8").splitlines():
        try:
            r = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if isinstance(r, dict) and str(r.get("at", ""))[:10] >= cut:
            out.append(r)
    return out


def record(root: Path, kind: str, title: str, url: str = "", why: str = "", via: str = "dashboard",
           company: str = "", topic: str = "", rid: str = "", at: str = "") -> dict:
    if kind not in ("mention", "suggestion"):
        raise ValueError(kind)
    row = {"kind": kind}
    if company:
        row["company"] = _tidy(company, 80)
    if topic:
        row["topic"] = _tidy(topic, 200)
    row.update(title=_tidy(title, 200), url=str(url or "")[:500], why=_tidy(why, WHY_MAX),
               at=at or dt.datetime.now().isoformat(timespec="seconds"), via=via if via in ("email", "dashboard") else "dashboard")
    if rid:
        row["id"] = str(rid)[:20]
    p = root / FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def hidden(root: Path) -> tuple:
    """(mention ids, (company lower, url) pairs) marked not relevant: watchlist.mentions leaves them out."""
    ids, pairs = set(), set()
    for r in load(root):
        if r.get("kind") != "mention":
            continue
        if r.get("id"):
            ids.add(r["id"])
        if r.get("url"):
            pairs.add((str(r.get("company") or "").lower(), r["url"]))
    return ids, pairs


def mark_mention(root: Path, mid: str, why: str = "", via: str = "dashboard", fallback: str = "") -> dict:
    """Mark one watchlist mention (its id, with or without the "m-" prefix) not relevant. FALLBACK ("Company: title",
    what the queue page carried) is used when the mention is no longer in the store. -> the row written."""
    from . import watchlist
    mid = str(mid or "").removeprefix(MENTION_PREFIX)
    m = next((x for x in watchlist.mentions(root, 3650, include_hidden=True) if x.get("id") == mid), None)
    if m:
        return record(root, "mention", m.get("title") or m.get("url", ""), m.get("url", ""), why, via,
                      company=m.get("company", ""), rid=mid)
    if not fallback:
        raise KeyError(mid)
    company, _, title = fallback.partition(":")
    if not title:
        company, title = "", fallback
    return record(root, "mention", title.strip(), "", why, via, company=company.strip(), rid=mid)


def mark_suggestion(root: Path, qid: str, why: str = "", via: str = "dashboard") -> dict:
    """Dismiss a deep-dive suggestion (or a queued topic) as not relevant, and record why. -> the row written."""
    from . import deepdive
    it = next((x for x in deepdive.load_queue(root) if x["id"] == qid), None)
    if not it:
        raise KeyError(qid)
    why = _tidy(why, WHY_MAX)
    deepdive.set_status(root, qid, "dismissed", not_relevant=True, **({"not_relevant_why": why} if why else {}))
    return record(root, "suggestion", it.get("topic", ""), "", why, via, topic=it.get("topic", ""), rid=qid)


def mark(root: Path, rid: str, why: str = "", via: str = "email", fallback: str = "") -> dict:
    """The queue page's op: "m-<id>" is a mention, anything else a deep-dive suggestion."""
    if str(rid).startswith(MENTION_PREFIX):
        return mark_mention(root, rid, why, via, fallback)
    return mark_suggestion(root, rid, why, via)


def for_company(root: Path, company: str, n: int = 6) -> list:
    rows = [r for r in load(root) if r.get("kind") == "mention" and str(r.get("company", "")).lower() == company.lower()]
    return rows[-n:]


def suggestions(root: Path, n: int = 20) -> list:
    return [r for r in load(root) if r.get("kind") == "suggestion"][-n:]


def suggestion_block(root: Path, n: int = 20) -> str:
    """For the deep-dive suggestion prompt: the latest marks, topic plus why."""
    rows = suggestions(root, n)
    return "\n".join(f"- {r.get('topic') or r.get('title')}" + (f" (why: {r['why']})" if r.get("why") else " (no reason given)")
                     for r in rows) or "(none yet)"


# ---------- weekly: the Saturday critic email ----------

def weekly(root: Path, end: str, days: int = 7) -> dict:
    """The marks in the DAYS up to END -> {"mentions": {company: [rows]}, "suggestions": [rows]}."""
    since = (dt.date.fromisoformat(end) - dt.timedelta(days=days)).isoformat()
    rows = [r for r in load(root) if since < str(r.get("at", ""))[:10] <= end]
    by: dict = {}
    for r in rows:
        if r.get("kind") == "mention":
            by.setdefault(r.get("company") or "(unknown)", []).append(r)
    return {"mentions": dict(sorted(by.items(), key=lambda kv: -len(kv[1]))),
            "suggestions": [r for r in rows if r.get("kind") == "suggestion"]}


_STOP = set("the a an of and or for to in on at by with from is are was its it as that this new after over into "
            "says said how why what who will about up out more than us".split())


def propose(company: dict | None, name: str, rows: list) -> str:
    """A watchlist.yaml change for a company with 2+ marks this week, as text for Steven to approve (never written).
    The words that keep showing up beside the name in the marked headlines become exclusions in the news query,
    and a company without qualifiers gets a suggested qualifier (its site)."""
    c = company or {"name": name}
    pat = re.compile(rf"(?i)\b{re.escape(name)}\b")
    ok = lambda w: w.lower() not in _STOP and w.lower() != name.lower()
    seen: dict = {}
    beside: list = []                                   # the word right before or after the name ("Ford Ranger")
    for r in rows:
        title = r.get("title", "")
        for w in {w for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", pat.sub(" ", title)) if ok(w)}:
            seen[w] = seen.get(w, 0) + 1
        for m in pat.finditer(title):
            prev = re.findall(r"[A-Za-z][A-Za-z'-]+", title[:m.start()])[-1:]
            nxt = re.findall(r"[A-Za-z][A-Za-z'-]+", title[m.end():])[:1]
            beside += [w.removesuffix("'s") for w in prev + nxt if ok(w) and len(w) >= 2]
    repeated = [w for w, k in sorted(seen.items(), key=lambda kv: (-kv[1], kv[0])) if k >= 2]
    near = list(dict.fromkeys(repeated + beside))[:4]
    base = c.get("query") or f'"{name}"'
    out = []
    if near:
        out.append(f"query: '{base} " + " ".join(f"-{w}" for w in near) + "'")
    if not c.get("qualifiers"):
        q = [x for x in [c.get("site"), "AI"] if x]
        out.append(f"qualifiers: [{', '.join(q)}]   # a mention counts only with one of these nearby")
    whys = [r["why"] for r in rows if r.get("why")]
    if whys:
        out.append(f"(your reasons: {'; '.join(dict.fromkeys(whys))[:240]})")
    return f"{name}: " + "  ".join(out)
