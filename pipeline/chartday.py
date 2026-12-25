"""Chart of the day: one published chart, shown from its source, that bears on a top story (a newsletter section).

Steven, 12-15: "For chart of the day - lets add that feature to newsletters if we have a timely one against one of
the top stories that we have seen or can find as part of the pipeline. We can reference it if useful in the podcast
and say its linked as always in the notes." This is not pipeline/chart.py (our own bars from a Must read's numbers):
it is someone else's chart, credited and linked.

After the edition is written (run.py's write stage, before it is saved):

  * **Candidates** are the linked newsletter images in data/assets (pipeline/linkedimages.py, origin "linked") and
    the article figures the reader recorded (data/state/figures.jsonl, pipeline/reader.py) from the last few days.
    The Must read leads are read for figures here too when the reader never fetched them ("can find").
  * **Each is scored** (score()) for timeliness, its link to a top story (the item itself is one of a Must read's or
    a Top-of-mind story's sources: strong; its alt/caption/context shares the story's words: weaker), the source's
    weight (tier, source_decisions importance, source_profiles kind) and how much it looks like a chart rather than
    a photo (words, landscape aspect, size). At most one is picked, and only at or above `min_score`.
  * **Only public sources:** never an attachment or inline image (they have no public URL and may be private), never
    anything from a forward, shared or Slack material, never text marked confidential or not for redistribution,
    never a URL that is personal, a tracker or carries a recipient id, never a private name.
  * **The section** "## Chart of the day" goes after Must read: the image from its original public URL (hotlinked,
    never re-hosted: the site scan's rule that no file from data/assets is published stays as it is), with alt
    text, a one-line credit "Chart: <source>, <link>", and one sentence from the chart's own alt/caption/context
    plus the story it relates to. A number is said only when it appears in that text or the story's sources.

    edition.chart_of_day: {enabled, min_score, days, find_figures, max_find}
    data/charts/of-day/<day>.json   the pick (or none) and the top candidates, for the record and the draft email
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlparse

DEFAULTS = {"enabled": True, "min_score": 6.0, "days": 3, "find_figures": True, "max_find": 6}
DIR = "data/charts/of-day"
HEADING = "Chart of the day"
CHART_WORDS = re.compile(r"\b(?:chart|charts|graph|graphs|figure|fig\.|data|plot|plotted|axis|y-axis|x-axis|"
                         r"trend|trends|index|survey|share of|growth|percent|percentage|billion|million|per cent|"
                         r"year[- ]over[- ]year|quarterly|benchmark|scores?|cumulative|distribution|breakdown|"
                         r"compared|versus|vs\.?)\b|%|\$", re.I)
PHOTO_WORDS = re.compile(r"\b(?:photo|photograph|photographed|headshot|portrait|pictured|speaks|speaking|smiles|"
                         r"poses|getty|reuters|ap photo|afp|shutterstock|courtesy|illustration|illustrated|"
                         r"stock image|ceo|founder|on stage|keynote|logo)\b", re.I)
STOP = {"this", "that", "with", "from", "have", "will", "says", "said", "their", "about", "into", "more", "than",
        "chart", "graph", "figure", "data", "the", "and", "for", "are", "its", "new", "over", "after", "what", "how",
        "image", "photo", "today", "week", "year", "years"}
PRIVATE_SOURCES = ("Forwarded by Steven", "Shared by the editor")


def ccfg(cfg: dict) -> dict:
    return {**DEFAULTS, **(((cfg or {}).get("edition") or {}).get("chart_of_day") or {})}


def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z0-9'-]{3,}", (s or "").lower()) if w not in STOP}


def _clean_text(s: str, cap: int = 220) -> str:
    """Untrusted alt/caption/context -> one plain line: no links, markup or brackets, capped at a word."""
    s = re.sub(r"https?://\S+", "", s or "")
    s = re.sub(r"[\[\]()*_`#<>|!{}\\]", " ", s)
    s = " ".join(s.split()).strip(" .,;:-")
    if len(s) > cap:
        s = s[:cap].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return s


def _day_of(s: str) -> str:
    s = str(s or "")[:10]
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else ""


def _https_public(u: str) -> bool:
    """An https URL to a named host (never an address literal or a local name). No DNS lookup: the picture is not
    fetched here; linked images were fetched through the network guard already."""
    p = urlparse(u or "")
    host = (p.hostname or "").lower()
    if p.scheme != "https" or not host or "." not in host or " " in u or '"' in u or "'" in u:
        return False
    if re.fullmatch(r"[\d.]+|\[?[0-9a-f:]+\]?", host) or host == "localhost":
        return False
    return not host.endswith((".local", ".lan", ".internal", ".home", ".localhost", ".arpa"))


# ---------- the stories ----------

def targets(md: str, stories: list) -> list:
    """The day's top stories: every Must read, and the other stories a Top-of-mind bullet cites.
    -> [{"kind": "must" | "top", "n", "headline", "what", "ids", "urls"}]"""
    top_sec = re.search(r"(?ms)^## (?:Top of mind|Today in 30 seconds)\n(.*?)(?=^## |\Z)", md or "")
    top_urls = set(re.findall(r"\[\d+\]\((https?://[^)\s]+)\)", top_sec.group(1))) if top_sec else set()
    out = []
    for s in stories or []:
        urls = {u for u in [s.get("lead_url")] if u}
        if s.get("section") == "must":
            kind = "must"
        elif s.get("section") == "worth" and urls & top_urls:
            kind = "top"
        else:
            continue
        out.append({"kind": kind, "n": s.get("n"), "headline": s.get("headline", ""),
                    "what": s.get("what_happened", ""), "ids": list(s.get("ids") or []), "urls": urls})
    return out


def label(t: dict) -> str:
    return f"{'Must read' if t['kind'] == 'must' else 'Worth knowing'} {t['n']}"


# ---------- the candidates ----------

def candidates(root: Path, day: str, days: int = 3) -> list:
    """Linked newsletter images and recorded article figures from DAY and the DAYS before it, one per image URL."""
    from .mailassets import read_index
    from .reader import load_figures
    d0 = dt.date.fromisoformat(day)
    lo = (d0 - dt.timedelta(days=days)).isoformat()
    out, seen = [], set()
    for r in read_index(Path(root)):
        d = _day_of(r.get("day"))
        if r.get("kind") != "image" or not d or not lo <= d <= day:
            continue
        out.append({"type": "asset", "src": r.get("src_url") or "", "alt": r.get("alt", ""),
                    "caption": r.get("caption", "") if r.get("described") else "", "context": r.get("context", ""),
                    "item_id": r.get("item_id", ""), "source": r.get("source", ""), "day": d,
                    "width": int(r.get("width") or 0), "height": int(r.get("height") or 0),
                    "origin": r.get("origin") or ("inline" if r.get("inline") else "attachment"),
                    "inline": bool(r.get("inline")), "page_url": "", "asset_id": r.get("asset_id", "")})
    for f in load_figures(Path(root)):
        d = _day_of(f.get("day")) or _day_of(f.get("found_at"))
        if not d or not lo <= d <= day:
            continue
        out.append({"type": "figure", "src": f.get("src", ""), "alt": f.get("alt", ""), "caption": f.get("caption", ""),
                    "context": "", "item_id": f.get("item_id", ""), "source": f.get("source", ""), "day": d,
                    "width": int(f.get("width") or 0), "height": int(f.get("height") or 0),
                    "origin": f.get("kind", "figure"), "inline": False, "page_url": f.get("page_url", ""),
                    "source_kind": f.get("source_kind", "")})
    res = []
    for c in sorted(out, key=lambda c: c["day"], reverse=True):
        key = c["src"] or f"{c['type']}:{c.get('asset_id')}:{c['item_id']}"
        if key in seen:
            continue
        seen.add(key)
        res.append(c)
    return res


def credit_link(c: dict, raw: dict) -> str:
    """The public page the chart comes from: the article, or the newsletter issue's public link."""
    from .links import is_tracker
    if c["type"] == "figure":
        return c.get("page_url") or ""
    it = raw.get(c["item_id"]) or {}
    for u in (it.get("public_url"), it.get("url")):
        if u and str(u).startswith("https://") and not is_tracker(u):
            return u
    return ""


def credit_source(c: dict, raw: dict) -> str:
    from . import stages
    if c["type"] == "figure":
        return stages.outlet_name(c.get("page_url", ""))
    it = raw.get(c["item_id"])
    return (stages.display_name(it) if it else "") or c.get("source") or stages.outlet_name(credit_link(c, raw))


def private_reason(c: dict, raw: dict, cfg: dict | None = None) -> str:
    """Why this candidate may not be published ('' = it may): public sources only."""
    from . import linkedimages
    from .links import personal
    from .mailassets import restricted
    it = raw.get(c["item_id"]) or {}
    src = str(c.get("source") or "")
    if c["type"] == "asset" and c.get("origin") != "linked":
        return "an email attachment or inline image (no public URL)"
    if src in PRIVATE_SOURCES or src.endswith(("(forwarded)", "(shared)")) or (c.get("inline") and it.get("forwarded")):
        return "from a forward or shared material"
    why = linkedimages.eligible(it) if it else ""
    if why:
        return f"from {why} material"
    if str(it.get("source_kind") or c.get("source_kind") or "") in ("slack", "shared"):
        return "from private shared material"
    if not _https_public(c.get("src", "")):
        return "not a public https URL"
    link = credit_link(c, raw)
    if not link or not _https_public(link):
        return "no public page to credit"
    if any(personal(u, cfg or {}) or linkedimages.recipient_id(u, cfg) for u in (c["src"], link)):
        return "a personal or tracking URL"
    text = " ".join(str(c.get(k) or "") for k in ("alt", "caption", "context"))
    if restricted(text) or restricted(str(it.get("text") or "")[:20000]):
        return "marked confidential or not for redistribution"
    from . import stages
    names = stages.private_names()
    if names and stages.scrub_private(text, names, [])[1]:
        return "names someone from the private network"
    return ""


# ---------- the score ----------

def link_to(c: dict, tgts: list, raw: dict) -> tuple:
    """(target, strength): 'item' when the chart's item is one of the story's sources (or its page is the story's
    link), 'words' when its text shares the story's words, else (None, '')."""
    for t in sorted(tgts, key=lambda t: t["kind"] != "must"):
        if c["item_id"] and c["item_id"] in t["ids"]:
            return t, "item"
        if c.get("page_url") and c["page_url"] in t["urls"]:
            return t, "item"
    mine = _words(" ".join(str(c.get(k) or "") for k in ("alt", "caption", "context")))
    best, hit = None, 0
    for t in tgts:
        theirs = _words(t["headline"] + " " + t["what"][:400])
        k = len(mine & theirs)
        need = max(3, min(5, len(_words(t["headline"])) // 2 + 1))
        if k >= need and k > hit:
            best, hit = t, k
    return (best, "words") if best else (None, "")


def source_weight(c: dict, raw: dict, decisions: list | None = None) -> float:
    w = 0.0
    it = raw.get(c["item_id"]) or {}
    if str(it.get("tier") or "") in ("follow closely", "scrutiny"):
        w += 1.0
    try:
        from . import sourcedecisions
        e = sourcedecisions.find(decisions or [], name=str(it.get("person") or c.get("source") or ""))
        if e and e.get("importance") == "high":
            w += 1.0
    except Exception:  # noqa: BLE001
        pass
    try:
        from .profiles import outlet
        o = outlet(credit_link(c, raw)) or {}
        if o.get("kind") in ("report", "primary", "research", "data", "test"):
            w += 0.5
    except Exception:  # noqa: BLE001
        pass
    return w


def chartiness(c: dict) -> float:
    text = " ".join(str(c.get(k) or "") for k in ("alt", "caption", "context"))
    s = 0.0
    hits = len(CHART_WORDS.findall(text))
    s += 2.0 if hits >= 2 else 1.5 if hits == 1 else 0.0
    if PHOTO_WORDS.search(text):
        s -= 3.0
    w, h = c.get("width") or 0, c.get("height") or 0
    if w and h:
        r = w / h
        s += 1.0 if 1.2 <= r <= 3.2 else (-0.5 if r < 1.05 else 0.0)
        if w >= 500:
            s += 0.5
    if c.get("origin") == "og":
        s -= 1.0                                   # usually the article's hero photo
    return s


def score(c: dict, day: str, tgts: list, raw: dict, decisions: list | None = None) -> dict:
    """-> {"score", "target", "link", "parts"}; score 0 when it bears on no top story."""
    t, how = link_to(c, tgts, raw)
    if not t:
        return {"score": 0.0, "target": None, "link": "", "parts": {}}
    age = (dt.date.fromisoformat(day) - dt.date.fromisoformat(c["day"])).days
    parts = {"timely": 2.0 if age <= 0 else 1.5 if age == 1 else 0.5,
             "story": {("must", "item"): 4.0, ("top", "item"): 3.0, ("must", "words"): 2.0,
                       ("top", "words"): 1.5}[(t["kind"], how)],
             "source": source_weight(c, raw, decisions), "chart": chartiness(c)}
    return {"score": round(sum(parts.values()), 2), "target": t, "link": how, "parts": parts}


# ---------- the section ----------

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_ok(sentence: str, allowed: str) -> bool:
    """Every number in our sentence is written in the allowed text (the chart's own text, the story's sources)."""
    from .chart import found
    plain = allowed or ""
    for n in _NUM.findall(sentence or ""):
        v = n.replace(",", "")
        try:
            if not found(float(v), plain):
                return False
        except ValueError:
            return False
    return True


def describe(c: dict, t: dict, allowed: str) -> str:
    """One or two sentences from the chart's own alt/caption/context only, plus the story it relates to."""
    alt = _clean_text(c.get("alt", ""))
    if len(alt.split()) < 3 or re.fullmatch(r"[\w.-]+\.(?:png|jpe?g|gif|webp)", alt, re.I):
        alt = ""
    what = ""
    for cand in (_clean_text(c.get("caption", "")), alt, _clean_text(c.get("context", ""))):
        if cand and numbers_ok(cand, " ".join([c.get("alt", ""), c.get("caption", ""), c.get("context", ""),
                                                allowed])):
            what = cand
            break
    rel = f"Relates to {label(t)}: {_clean_text(t['headline'], 140)}."
    return (f"*What it shows:* {what.rstrip('.…')}. {rel}" if what else f"*What it shows:* see the source. {rel}")


def section(c: dict, t: dict, source: str, link: str, allowed: str) -> str:
    alt = _clean_text(c.get("alt") or c.get("caption") or c.get("context") or "", 160) or f"A chart from {source}"
    shown = re.sub(r"^https?://(?:www\.)?", "", link).rstrip("/")
    shown = shown if len(shown) <= 60 else shown[:57].rstrip("/") + "…"
    src = c["src"].replace(" ", "%20").replace(")", "%29").replace("(", "%28")
    return (f"## {HEADING}\n\n![{alt}]({src})\n\nChart: {_clean_text(source, 80)}, [{shown}]({link})\n\n"
            f"{describe(c, t, allowed)}\n")


def insert(md: str, sec: str) -> str:
    """The section right after Must read (before the next section or the footer). No Must read: unchanged."""
    m = re.search(r"(?m)^## Must read\s*$", md or "")
    if not m:
        return md
    nxt = re.search(r"(?m)^(?:## |---)", md[m.end():])
    at = m.end() + nxt.start() if nxt else len(md)
    head = md[:at].rstrip("\n") + "\n\n"
    return head + sec.rstrip("\n") + "\n\n" + md[at:].lstrip("\n")


def parse(md: str) -> dict | None:
    """The chart-of-the-day section of an edition -> {"alt", "src", "source", "link", "what", "kind", "n"} or None."""
    m = re.search(rf"(?ms)^## {HEADING}\n(.*?)(?=^## |^---|\Z)", md or "")
    if not m:
        return None
    body = m.group(1)
    img = re.search(r"!\[([^\]]*)\]\((https?://[^)\s]+)\)", body)
    cr = re.search(r"(?m)^Chart: (.+?), \[[^\]]*\]\((https?://[^)\s]+)\)\s*$", body)
    what = re.search(r"\*What it shows:\*\s*(.+)", body)
    rel = re.search(r"Relates to (Must read|Worth knowing) (\d+)", body)
    return {"alt": img.group(1) if img else "", "src": img.group(2) if img else "",
            "source": cr.group(1).strip() if cr else "", "link": cr.group(2) if cr else "",
            "what": what.group(1).strip() if what else "",
            "kind": ("must" if rel.group(1) == "Must read" else "top") if rel else "",
            "n": int(rel.group(2)) if rel else 0}


def problems(md: str) -> list:
    """For the scorecard: what the section lacks (empty = sourced and linked). None when there is no section."""
    c = parse(md)
    if c is None:
        return None
    out = []
    if not _https_public(c["src"]):
        out.append("no public https image")
    if not c["alt"]:
        out.append("no alt text")
    if not c["source"] or not _https_public(c["link"]):
        out.append("no credit with a link")
    if not c["n"]:
        out.append("no related story")
    elif c["kind"] == "must":
        heads = re.findall(r"(?m)^### (\d+)\.", re.search(r"(?ms)^## Must read\n(.*?)(?=^## |\Z)", md).group(1)
                           if re.search(r"(?m)^## Must read", md) else "")
        if str(c["n"]) not in heads:
            out.append(f"Must read {c['n']} is not in the edition")
    from .links import personal
    if personal(c["src"], {}) or personal(c["link"], {}):
        out.append("a personal or tracking URL")
    return out


# ---------- the run ----------

def find_figures(root: Path, cfg: dict, tgts: list, raw: dict, client=None, max_find: int = 6, log=None) -> int:
    """Read the Must read leads the reader never fetched, for their figures only (through the network guard).
    -> pages read."""
    from . import reader
    have = {r.get("item_id") for r in reader.load_figures(root)}
    todo = []
    for t in tgts:
        if t["kind"] != "must":
            continue
        for i in t["ids"][:2]:
            it = raw.get(i) or {}
            u = it.get("linked_url") if str(it.get("linked_url") or "").startswith("https://") else it.get("url")
            if (i not in have and u and str(u).startswith("https://") and not reader.is_social(u)
                    and it.get("source_kind") not in ("email", "slack", "shared")):
                todo.append((it, u))
    if not todo:
        return 0
    own = client is None
    if own:
        from . import netguard
        ua = (cfg.get("fetch") or {}).get("user_agent", "news-pipeline/0.1")
        client = netguard.client(follow_redirects=True, timeout=12, headers={"User-Agent": ua})
    n = 0
    try:
        for it, u in todo[:max_find]:
            try:
                r = client.get(u)
                if r.status_code == 200 and "html" in r.headers.get("content-type", "") \
                        and len(r.content) <= reader.MAX_BYTES:
                    reader.record_figures(root, it, u, r.text)
                    n += 1
            except Exception as e:  # noqa: BLE001 - a page that can't be read just has no figures
                if log:
                    log(f"  chart of the day: {reader._host(u)} not read ({type(e).__name__})")
    finally:
        if own:
            client.close()
    return n


def ranked(root: Path, cfg: dict, day: str, md: str, stories: list, raw: dict | None = None) -> list:
    """Every public candidate with its score, best first: [{"c", "score", "target", "link", "parts", "source",
    "credit"}]. Private candidates are left out (and counted in the record)."""
    from . import stages
    cc = ccfg(cfg)
    tgts = targets(md, stories)
    if not tgts:
        return []
    cands = candidates(root, day, int(cc["days"]))
    if raw is None:
        raw = stages.raw_items(root, {c["item_id"] for c in cands if c["item_id"]})
    try:
        from . import sourcedecisions
        decisions = sourcedecisions.load(root)
    except Exception:  # noqa: BLE001
        decisions = []
    out = []
    for c in cands:
        if private_reason(c, raw, cfg):
            continue
        s = score(c, day, tgts, raw, decisions)
        if s["target"]:
            out.append({"c": c, **s, "source": credit_source(c, raw), "credit": credit_link(c, raw)})
    return sorted(out, key=lambda x: (x["score"], x["c"]["day"]), reverse=True)


def apply(root: Path, cfg: dict, day: str, md: str, stories: list, log=print, client=None) -> tuple:
    """The write stage's step: pick at most one chart and put its section after Must read. -> (md, info)."""
    from . import stages
    cc = ccfg(cfg)
    info = {"enabled": bool(cc.get("enabled", True)), "picked": False}
    if not info["enabled"] or re.search(rf"(?m)^## {HEADING}\s*$", md or ""):
        return md, info
    tgts = targets(md, stories)
    ids = {i for t in tgts for i in t["ids"]}
    raw = stages.raw_items(root, ids) if ids else {}
    if cc.get("find_figures", True) and tgts:
        try:
            info["pages_read"] = find_figures(root, cfg, tgts, raw, client, int(cc["max_find"]), log)
        except Exception as e:  # noqa: BLE001
            log(f"chart of the day: figure search skipped ({type(e).__name__})")
    cands = candidates(root, day, int(cc["days"]))
    raw.update(stages.raw_items(root, {c["item_id"] for c in cands if c["item_id"] and c["item_id"] not in raw}))
    rows = ranked(root, cfg, day, md, stories, raw)
    info.update({"candidates": len(cands), "public": len(rows), "min_score": float(cc["min_score"]),
                 "top": [{"score": r["score"], "src": r["c"]["src"], "source": r["source"], "story": label(r["target"]),
                          "parts": r["parts"]} for r in rows[:5]]})
    best = rows[0] if rows and rows[0]["score"] >= float(cc["min_score"]) else None
    if best:                                        # a stock or promo image never stands in for a chart
        def _real(r):
            t_ = r["target"]
            allowed_ = "\n".join(stages.source_texts(root, t_["ids"]))
            return not real_chart(parse(section(r["c"], t_, r["source"], r["credit"], allowed_)) or {})
        real = [r for r in rows if r["score"] >= float(cc["min_score"]) and _real(r)]
        if not real or real[0] is not best:
            info["rejected"] = {"src": best["c"]["src"]}
        best = real[0] if real else None
    if best:
        t = best["target"]
        allowed = "\n".join(stages.source_texts(root, t["ids"]))
        sec = section(best["c"], t, best["source"], best["credit"], allowed)
        new_md = insert(md, sec)
        best = best if new_md != md else None
        md = new_md
    if best:
        info.update({"picked": True, "score": best["score"], "story": label(t), "src": best["c"]["src"],
                     "source": best["source"], "link": best["credit"]})
        log(f"chart of the day: {best['source']} for {label(best['target'])} (score {best['score']})")
    else:
        log("chart of the day: none today" + (f" (best {rows[0]['score']} < {cc['min_score']})" if rows else ""))
    try:
        p = Path(root) / DIR / f"{day}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"day": day, **info}, ensure_ascii=False, indent=1) + "\n", "utf-8")
    except OSError:
        pass
    return md, info


# ---------- is it a real chart? (weekly review 12-25, problem 3) ----------
# 12-21 ("A chart from TechCrunch", a Getty photo), 12-23 (a LawNext podcast image), 12-24 (a Getty photo) ran as the
# chart of the day, and the podcast then said "There's a chart on this". A chart needs a data-bearing caption.
_STOCK_SRC = re.compile(r"gettyimages|getty[-_]?images?|shutterstock|istock|alamy|depositphotos|unsplash|pexels|"
                        r"podcast|headshot|portrait|avatar|logo|thumbnail|og[-_]image|social[-_]share|"
                        r"/(?:author|authors|people|team)/", re.I)
_FALLBACK_ALT = re.compile(r"^\s*a chart from\b", re.I)
_DATA_NUM = re.compile(r"(?<![\w.])(?!(?:19|20)\d\d\b)\d[\d,.]*\s*(?:%|x\b|[kKmMbB]\b|percent|billion|million|of \d)|[$€£]\s?\d|\b\d+ of \d+\b")
_DATA_WORDS = re.compile(r"\b(?:chart|graph|plot|plotted|axis|y-axis|x-axis|results?|scores?|benchmark|cumulative|"
                         r"distribution|breakdown|share of|growth|trend|revenue|index|survey|rates?|runs?|percent)\b", re.I)


def real_chart(c: dict) -> str:
    """Why a chart-of-the-day pick is not a real chart, or ''. `c` is parse()'s dict ("alt", "src", "what") or a
    candidate ("alt", "src", "caption", "context"). Needs a data-bearing caption and an image that is not stock art,
    a podcast cover or a headshot."""
    src = c.get("src") or ""
    if _STOCK_SRC.search(src):
        return "a stock photo or podcast image"
    alt = (c.get("alt") or c.get("caption") or "").strip()
    what = (c.get("what") or "").strip()
    if _FALLBACK_ALT.match(alt) or re.match(r"^see the source\b", what, re.I):
        return "no caption saying what the chart shows"
    text = " ".join(x for x in (alt, c.get("caption") or "", what) if x)
    if PHOTO_WORDS.search(alt):
        return "a photo caption"
    if not (_DATA_NUM.search(text) or _DATA_WORDS.search(text)):
        return "a caption with no data"
    return ""


def section_ok(md: str) -> bool:
    """True only when the edition has a chart-of-the-day section that is a real chart. The audio code asks this before
    it says 'There's a chart on this' (it reads chart_story from the section, so dropping the section silences it)."""
    c = parse(md)
    return bool(c and c.get("src") and not real_chart(c))


def drop_unreal(md: str) -> tuple:
    """Remove a chart-of-the-day section that is not a real chart -> (md, reason or '')."""
    c = parse(md)
    if not c:
        return md, ""
    why = real_chart(c)
    if not why:
        return md, ""
    out = re.sub(rf"(?ms)^## {HEADING}\n.*?(?=^## |^---|\Z)", "", md, count=1)
    return re.sub(r"\n{3,}", "\n\n", out), why


def load(root: Path, day: str) -> dict | None:
    try:
        return json.loads((Path(root) / DIR / f"{day}.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None


def preview_line(root: Path, cfg: dict, day: str) -> str:
    """For the 15:30 draft email: tomorrow's top candidate so far, scored against DAY's stories (the latest
    edition), or ''. One line; nothing is fetched."""
    cc = ccfg(cfg)
    if not cc.get("enabled", True):
        return ""
    try:
        recs = [json.loads(ln) for ln in (Path(root) / "data" / "stories" / f"{day}.jsonl").read_text("utf-8").splitlines()
                if ln.strip()]
        md = (Path(root) / (cfg.get("paths") or {}).get("briefings", "briefings") / f"{day}.md").read_text("utf-8")
    except (OSError, ValueError):
        return ""
    if not recs:
        return ""
    tomorrow = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    rows = ranked(root, cfg, tomorrow, md, recs[-1].get("stories") or [])
    if not rows:
        return ""
    r = rows[0]
    what = _clean_text(r["c"].get("alt") or r["c"].get("caption") or r["c"].get("context") or "", 90) or "a chart"
    runs = "would run" if r["score"] >= float(cc["min_score"]) else f"below the {cc['min_score']:g} bar"
    return (f"Chart of the day, top candidate so far: {what} ({r['source']}, on {label(r['target'])} of today's "
            f"edition; score {r['score']:g}, {runs}).")
