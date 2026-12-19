"""Selection: lead diversity and primary sources (quality bundle item 1, 2026-12-15).

Content selection is the critic's heaviest weight (18 of 100), and the evidence was one company leading or anchoring
4 or more of 7 days in several weeks, with about a third of placements coming from TechCrunch and Techmeme. Three
parts, all deterministic and logged (no model, nothing dropped):

  measure   day_metrics / week_metrics: the lead's company or entity (the first one its headline names, from
            ENTITIES plus config `selection.entities`), the Must reads' entities, and the class of the source the lead
            cites (primary: the company's own post, a paper, a filing, a government page; report: a direct report;
            commentary; aggregator: Techmeme, newsletter roundups in `secondary_hosts`; social). Read from the
            published archive (data/stories, data/index, data/raw, the reader's cache); `report` prints weeks.
  dual      outlets that both report and aggregate (`dual_hosts`: TechCrunch; Steven, 12-15: "all recommended") are
            a report when the story is their own and an aggregator when they summarise someone else's announcement.
            Deterministic: it is a summary when the article links to a primary page that fits the headline (found by
            resolve, below), or when a sentence in its opening (1,500 characters) has the headline's subject as its
            subject (it starts the sentence, after at most a short clause such as "On Monday,") and says it
            announced, unveiled, launched, released or introduced something, or said it in a blog post, press
            release, statement or filing ("Amazon on Tuesday announced Ergo, ..."). "According to Bloomberg" or
            "Gavin Weinberg, formerly at Anthropic, announced" is not one.
  rule      apply_rule, after selection and story fatigue: over a rolling 7 days a company that already led
            `max_leads_per_entity_week` days (2), or an outlet that already led `max_leads_per_outlet_week` days (2),
            does not lead again unless its score beats the best other Must read by `lead_margin` (1.0); it stays a
            Must read. A company already in `max_must_per_entity_week` Must reads (4) goes to the top of Worth
            knowing, unless clearly bigger than the best other candidate. When the lead cites an aggregator and
            another Must read cites a primary source or a report (or comes from a beat or portfolio source) with a
            score within `primary_margin` (0.3), that one leads. Every move is logged and kept on the story
            (`diversity`) and the day's stories record. The limits are in config.yaml `selection:`.
  resolve   resolve_citations, for the Must reads whose lead cites an aggregator (or a dual outlet): cite the
            original instead, in this order. 1. A primary source among the story's own items (already in the
            archive). 2. A primary page the aggregator links to: the page is fetched through the network guard (wall
            clock, at most `resolve_max_fetch` pages); its outbound links in the article that are primary and fit the
            headline (a paper, filing or government page, or the site of someone the headline names) are tried in
            order, and one is used only when it answers 200 with HTML, is not a paywall stub, and carries the story.
            3. A report among the story's own items that is not paywalled (dive.paywalled, or a profile noted
            "paywalled"); a paywalled report stays a secondary link in the story's sources. A dual outlet's own story
            is left as it is. Checked pages go into the reader's cache. The lead then carries `primary_url` (cited)
            and `primary_via` (the aggregator's link, kept as a "via" link). Never an invented URL.

    python -m pipeline.diversity report [--root PATH] [--end DAY] [--days 42]    concentration by week (read-only)
    python -m pipeline.diversity replay [--root PATH] [--end DAY] [--days 14]    what the rule would have changed
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin, urlparse

DEFAULTS = {
    "diversity": True,
    "window_days": 7,
    "max_leads_per_entity_week": 2,
    "max_must_per_entity_week": 4,
    "max_leads_per_outlet_week": 2,
    "lead_margin": 1.0,
    "primary_margin": 0.3,
    "resolve": True,
    "resolve_max_fetch": 8,
    "resolve_seconds": 60,
    # outlets whose item is a roundup or a pointer to someone else's news: resolved to the original when one answers
    "secondary_hosts": ["techmeme.com", "theneuron.ai", "tldr.tech", "therundown.ai",
                        "superhuman.ai", "deeplearning.ai", "news.smol.ai", "lastweekin.ai", "theaiforthat.com",
                        "bensbites.com", "alphasignal.ai"],
    # outlets that report and also summarise others' announcements: a report or an aggregator, story by story
    "dual_hosts": ["techcrunch.com"],
}

# Public companies and labs, with the product names and chief executives a headline uses for them. Config
# `selection.entities` ({Name: [aliases]}) adds to or replaces an entry.
ENTITIES = {
    "OpenAI": ["OpenAI", "ChatGPT", "GPT-\\d", "Sora", "Sam Altman", "Altman"],
    "Anthropic": ["Anthropic", "Claude", "Dario Amodei", "Amodei"],
    "Google": ["Google", "Alphabet", "DeepMind", "Gemini", "Sundar Pichai", "Waymo"],
    "Meta": ["Meta", "Llama", "Zuckerberg"],
    "Microsoft": ["Microsoft", "Azure", "Satya Nadella", "Nadella"],
    "Nvidia": ["Nvidia", "NVIDIA", "Jensen Huang"],
    "Apple": ["Apple"],
    "Amazon": ["Amazon", "AWS"],
    "xAI": ["xAI", "Grok"],
    "Tesla": ["Tesla"],
    "Mistral": ["Mistral"],
    "DeepSeek": ["DeepSeek"],
    "Alibaba": ["Alibaba", "Qwen"],
    "Moonshot": ["Moonshot", "Kimi"],
    "ByteDance": ["ByteDance", "TikTok"],
    "Huawei": ["Huawei"],
    "Hugging Face": ["Hugging Face"],
    "Perplexity": ["Perplexity"],
    "Cursor": ["Cursor", "Anysphere"],
    "Character.AI": ["Character\\.AI"],
    "Ai2": ["Ai2", "Allen Institute"],
    "Cohere": ["Cohere"],
    "Oracle": ["Oracle"],
    "SoftBank": ["SoftBank"],
    "CoreWeave": ["CoreWeave"],
    "TSMC": ["TSMC"],
    "ASML": ["ASML"],
    "AMD": ["AMD"],
    "Intel": ["Intel"],
    "Broadcom": ["Broadcom"],
    "Samsung": ["Samsung"],
    "Salesforce": ["Salesforce"],
}


def settings(cfg: dict | None) -> dict:
    """The rule's settings: DEFAULTS, then config `selection` (top level)."""
    return {**DEFAULTS, **((cfg or {}).get("selection") or {})}


def _entity_res(cfg: dict | None) -> list:
    ents = {**ENTITIES, **(settings(cfg).get("entities") or {})}
    out = []
    for name, aliases in ents.items():
        for a in aliases or []:
            # case-sensitive: "Meta" the company, not "meta"; "Apple", not "apple"
            out.append((re.compile(r"(?<![\w-])" + a + r"(?![\w])"), name))
    return out


def entities_in(text: str, cfg: dict | None = None) -> list:
    """The entities a text names, in the order it names them first."""
    hits = {}
    for rx, name in _entity_res(cfg):
        m = rx.search(text or "")
        if m and (name not in hits or m.start() < hits[name]):
            hits[name] = m.start()
    return [n for n, _ in sorted(hits.items(), key=lambda x: x[1])]


def entity_of(s: dict, cfg: dict | None = None) -> str:
    """The company a story is about: the first entity its headline names, else its lead's title, else its claim or
    'what happened'. '' when it names none of them (a policy story, a small startup)."""
    lead = s.get("lead") or {}
    for text in (s.get("headline"), lead.get("title"), lead.get("headline"), lead.get("claim"), s.get("what_happened")):
        e = entities_in(text or "", cfg)
        if e:
            return e[0]
    return ""


# ---------- what the lead cites ----------

def _host(u: str) -> str:
    h = urlparse(u or "").netloc.lower()
    return h[4:] if h.startswith("www.") else h


def _on(host: str, hosts) -> bool:
    return any(host == h or host.endswith("." + h) for h in hosts)


_ANNOUNCE = re.compile(r"\b(?:announced|unveiled|launched|released|introduced|said in a (?:blog )?post|"
                       r"(?:said )?in a (?:blog post|press release|statement|filing|regulatory filing)|"
                       r"according to (?:a|its) (?:press release|blog post|statement|filing))\b", re.I)


def _subject(headline: str, cfg: dict | None = None) -> str:
    """Who the headline is about: its first named company, else its first capitalised word of 3+ letters."""
    e = entities_in(headline or "", cfg)
    if e:
        return e[0]
    m = re.search(r"\b([A-Z][\w.&'-]{2,})", headline or "")
    return m.group(1) if m else ""


def summarises(headline: str, text: str, cfg: dict | None = None) -> bool:
    """A dual outlet's article summarises its subject's own announcement (see the module doc, "dual")."""
    subj = _subject(headline, cfg)
    if not subj:
        return False
    names = [subj] + [a for a in ({**ENTITIES, **(settings(cfg).get("entities") or {})}.get(subj) or [])
                      if not any(c in a for c in "\\[]")]
    for sent in re.split(r"(?<=[.!?])\s+|\n+", (text or "")[:1500]):
        sent = sent.strip()
        if any(re.match(r"(?:[^,]{0,25},\s*)?(?:The\s+)?" + re.escape(n) + r"(?![\w])", sent) for n in names) \
                and _ANNOUNCE.search(sent):
            return True
    return False


def source_class(url: str, person: str = "", cfg: dict | None = None, headline: str = "", text: str = "") -> str:
    """primary | report | commentary | aggregator | social, for the page a citation points at. A dual outlet
    (TechCrunch) is an aggregator when its article summarises the subject's announcement, else a report."""
    from .profiles import profile
    h = _host(url)
    if not url or not url.startswith("http"):
        return "social"
    st = settings(cfg)
    if _on(h, st["secondary_hosts"]):
        return "aggregator"
    if _on(h, st["dual_hosts"]):
        return "aggregator" if summarises(headline, text, cfg) else "report"
    kind = profile({"url": url, "person": person})["kind"]
    if kind == "primary":
        return "primary"
    if kind == "reporting":
        return "report"
    if kind in ("aggregator", "social"):
        return kind
    return "commentary"


ORIGINAL = ("primary", "report")          # what "cites the original" means: a primary source or a direct report


def cite_url(r: dict) -> str:
    from .editorial import _cite_url
    try:
        return _cite_url(r) or ""
    except (KeyError, TypeError):
        return r.get("url") or ""


def body_text(r: dict, root: Path | None = None) -> str:
    """What we have of the item's article: its own text, the reader's text, and the reader's cached page."""
    parts = [str(r.get(k) or "") for k in ("read_text", "text", "description")]
    if root is not None:
        from . import reader
        for u in (r.get("url"), r.get("linked_url")):
            p = reader._text_path(Path(root), u) if u else None
            if p is not None and p.exists():
                parts.insert(0, p.read_text("utf-8"))
                break
    return "\n".join(x for x in parts if x)


def story_class(s: dict, cfg: dict | None = None, root: Path | None = None) -> str:
    r = s.get("lead") or {}
    u = cite_url(r)
    if r.get("summarises") and u == r.get("url"):
        return "aggregator"
    if r.get("own_story") and u == r.get("url"):
        return "report"
    head = s.get("headline") or r.get("title", "")
    if _on(_host(u), settings(cfg)["dual_hosts"]):
        return source_class(u, r.get("person", ""), cfg, head, body_text(r, root))
    return source_class(u, r.get("person", ""), cfg)


# ---------- the archive (read-only) ----------

def _rows(p: Path) -> list:
    from .archive import read_jsonl
    return read_jsonl(p)


def published(root: Path, day: str) -> dict:
    """The published edition's stories record for DAY (the data/stories row whose run_id is the day's last
    briefings.jsonl row; else the file's last row), or {}."""
    rows = _rows(Path(root) / "data" / "stories" / f"{day}.jsonl")
    if not rows:
        return {}
    run = _last_run(Path(root)).get(day)
    for r in reversed(rows):
        if run and r.get("run_id") == run:
            return r
    return rows[-1]


_RUNS: dict = {}


def _last_run(root: Path) -> dict:
    p = root / "data" / "briefings.jsonl"
    key = (str(p), p.stat().st_mtime if p.exists() else 0)
    if key not in _RUNS:
        out = {}
        for b in _rows(p):
            if b.get("day") and b.get("run_id"):
                out[b["day"]] = b["run_id"]
        _RUNS.clear()
        _RUNS[key] = out
    return _RUNS[key]


class Items:
    """Archived items by id (data/index.jsonl -> data/raw/<day>/items.jsonl), loaded on demand."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self._where, self._files = None, {}
        try:
            self.fixes = json.loads((self.root / "data/state/link-fixes.json").read_text("utf-8"))
        except (OSError, ValueError):
            self.fixes = {}

    def get(self, iid: str) -> dict:
        if self._where is None:
            self._where = {r["id"]: r.get("raw", "") for r in _rows(self.root / "data" / "index.jsonl") if r.get("id")}
        raw = self._where.get(iid)
        if not raw:
            return {}
        if raw not in self._files:
            self._files[raw] = {r.get("id"): r for r in _rows(self.root / raw)}
        it = dict(self._files[raw].get(iid) or {})
        if it and it.get("source_kind") in ("bluesky", "shared") and not it.get("linked_url"):
            fixed = self.fixes.get(it.get("url", ""))
            if fixed:
                it["linked_url"] = fixed                 # what links.enrich found for it on the day
        return it


def archived_story(rec: dict, items: Items) -> dict:
    """A stories-file row as the shape the rule reads (headline, names, score, lead record, records)."""
    recs = [items.get(i) or {"id": i} for i in rec.get("ids") or []]
    lead = next((r for r in recs if r.get("id") == rec.get("lead_id")), None) or \
        {"id": rec.get("lead_id"), "url": rec.get("lead_url", "")}
    lead = {**lead, "url": lead.get("url") or rec.get("lead_url", "")}
    if rec.get("cite_url"):
        lead["primary_url"] = rec["cite_url"] if rec["cite_url"] != cite_url(lead) else ""
    return {"key": rec.get("key"), "headline": rec.get("headline", ""), "names": rec.get("names") or [],
            "score": rec.get("score") or 0, "ids": rec.get("ids") or [], "lead": lead,
            "records": [r for r in recs if r.get("url")] or [lead], "what_happened": rec.get("what_happened", ""),
            "section": rec.get("section"), "n": rec.get("n")}


def day_metrics(root: Path, day: str, cfg: dict | None = None, items: Items | None = None) -> dict | None:
    """The published edition of DAY: its lead's entity, source and source class, and its Must reads' entities."""
    rec = published(root, day)
    stories = [s for s in rec.get("stories") or [] if s.get("section") == "must"]
    if not stories:
        return None
    items = items or Items(root)
    lead = archived_story(next((s for s in stories if str(s.get("n")) == "1"), stories[0]), items)
    u = cite_url(lead["lead"])
    item_only = {**lead, "lead": {k: v for k, v in lead["lead"].items() if k not in ("primary_url", "linked_url")}}
    return {"day": day, "lead": lead["headline"], "lead_entity": entity_of(lead, cfg),
            "lead_source": (lead["names"] or [""])[0], "lead_host": _host(u),
            "lead_class": story_class(lead, cfg, root),
            "lead_item_class": story_class(item_only, cfg, root),
            "must_entities": [entity_of(archived_story(s, items), cfg) for s in stories],
            "must_sources": [(s.get("names") or [""])[0] for s in stories]}


def window(root: Path, day: str, cfg: dict | None = None, days: int = 7, items: Items | None = None) -> list:
    """day_metrics for the `days` days ending DAY (published editions only, oldest first)."""
    items = items or Items(root)
    d = dt.date.fromisoformat(day)
    out = []
    for k in range(days - 1, -1, -1):
        m = day_metrics(root, (d - dt.timedelta(days=k)).isoformat(), cfg, items)
        if m:
            out.append(m)
    return out


def week_metrics(root: Path, day: str, cfg: dict | None = None, days: int = 7, items: Items | None = None) -> dict | None:
    """The rolling 7 days ending DAY: leads by entity, the top entity's count, distinct lead entities, Must reads by
    entity, leads by source, and the share of leads citing an original (primary source or direct report)."""
    ms = window(root, day, cfg, days, items)
    if not ms:
        return None
    leads = Counter(m["lead_entity"] for m in ms if m["lead_entity"])
    musts = Counter(e for m in ms for e in m["must_entities"] if e)
    n_must = sum(len(m["must_entities"]) for m in ms)
    top, top_n = (leads.most_common(1)[0] if leads else ("", 0))
    classes = Counter(m["lead_class"] for m in ms)
    return {"end": day, "editions": len(ms), "lead_top_entity": top, "lead_top_count": top_n,
            "lead_entities": dict(leads.most_common()), "distinct_lead_entities": len(leads),
            "must_entities": dict(musts.most_common()), "must_slots": n_must,
            "must_top_share": round(musts.most_common(1)[0][1] / n_must, 2) if musts and n_must else 0.0,
            "lead_sources": dict(Counter(m["lead_source"] for m in ms).most_common()),
            "must_sources": dict(Counter(s for m in ms for s in m["must_sources"]).most_common(5)),
            "lead_classes": dict(classes), "lead_item_classes": dict(Counter(m["lead_item_class"] for m in ms)),
            "lead_original_share": round(sum(classes[c] for c in ORIGINAL) / len(ms), 2),
            "lead_primary_share": round(classes["primary"] / len(ms), 2)}


# ---------- the rule ----------

def history(root_or_dir, day: str, cfg: dict | None = None, items: Items | None = None) -> list:
    """The previous window_days-1 published editions before DAY as [(day, lead_entity, [must entities])]."""
    st = settings(cfg)
    root = Path(root_or_dir)
    d = dt.date.fromisoformat(day)
    out = []
    for k in range(int(st["window_days"]) - 1, 0, -1):
        m = day_metrics(root, (d - dt.timedelta(days=k)).isoformat(), cfg, items)
        if m:
            out.append((m["day"], m["lead_entity"], m["must_entities"], m["lead_source"]))
    return out


def _early(s: dict, cfg: dict | None) -> bool:
    from .selection import is_beat
    try:
        return bool(is_beat(s, (cfg or {}).get("analysis") or cfg or {}))
    except Exception:  # noqa: BLE001
        return False


def _outlet(s: dict) -> str:
    return ((s.get("names") or [""])[0]) or (s.get("lead") or {}).get("person", "")


def apply_rule(sel: dict, hist: list, cfg: dict | None = None, log=None, root: Path | None = None) -> list:
    """Reorder today's Must reads in place by the diversity rule. hist: [(day, lead entity, [Must read entities],
    lead outlet)] for the previous days. -> the moves, each {"story", "entity", "move", "why"}. Nothing is dropped:
    a capped lead stays a Must read, a capped Must read goes to Worth knowing."""
    st = settings(cfg)
    must, worth = sel.get("must") or [], sel.setdefault("worth", [])
    moves = []
    if not st.get("diversity", True) or not must:
        return moves
    lead_n = Counter(h[1] for h in hist if h[1])
    must_n = Counter(e for h in hist for e in h[2] if e)
    outlet_n = Counter(h[3] for h in hist if len(h) > 3 and h[3])
    days = len(hist) + 1
    margin, pmargin = float(st["lead_margin"]), float(st["primary_margin"])
    max_lead, max_must = int(st["max_leads_per_entity_week"]), int(st["max_must_per_entity_week"])
    max_outlet = int(st["max_leads_per_outlet_week"])
    ent = {id(s): entity_of(s, cfg) for s in must + worth}

    def note(s, move, why):
        s["diversity"] = why
        m = {"story": s.get("headline", "")[:120], "entity": ent.get(id(s), ""), "move": move, "why": why}
        moves.append(m)
        if log:
            log.info("diversity: %s: %s", move, why)

    def cap_of(s) -> str:
        """Why this story may not lead today ('' if it may)."""
        e, o = ent.get(id(s)), _outlet(s)
        if e and lead_n[e] >= max_lead:
            return f"{e} already led {lead_n[e]} of the last {days} days (cap {max_lead})"
        if o and outlet_n[o] >= max_outlet:
            return f"{o} already supplied the lead {outlet_n[o]} of the last {days} days (cap {max_outlet})"
        return ""

    # 1. the lead: a company or an outlet that already led its cap of the last days gives way unless clearly bigger
    lead = must[0]
    why = cap_of(lead)
    if why and len(must) > 1:
        alt = next((s for s in must[1:] if not cap_of(s) and not s.get("fatigue")), None)
        if alt is None:
            note(lead, "kept lead", f"{why}, but no other Must read can lead")
        elif (lead.get("score") or 0) >= (alt.get("score") or 0) + margin:
            lead["diversity_kept"] = True
            note(lead, "kept lead", f"{why}; kept: score {lead.get('score')} is {margin}+ above the next "
                                    f"candidate ({alt.get('score')})")
        else:
            must.remove(alt)
            must.insert(0, alt)
            note(lead, "lead moved down", f"{why}; '{alt.get('headline', '')[:70]}' leads instead")
    # 2. a lead citing an aggregator gives way to a close one citing the original (or from an early-stage source)
    lead = must[0]
    if story_class(lead, cfg, root) == "aggregator" and not lead.get("diversity_kept"):
        alt = next((s for s in must[1:] if (story_class(s, cfg, root) in ORIGINAL or _early(s, cfg))
                    and not cap_of(s) and not s.get("fatigue")
                    and (s.get("score") or 0) >= (lead.get("score") or 0) - pmargin), None)
        if alt is not None:
            must.remove(alt)
            must.insert(0, alt)
            note(lead, "lead moved down", f"the lead cites an aggregator ({_host(cite_url(lead['lead']))}); "
                                          f"'{alt.get('headline', '')[:70]}' cites "
                                          f"{_host(cite_url(alt['lead'])) or 'its source'} with a score within {pmargin}")
    # 3. Must read slots: an entity already in max_must Must reads this week goes to Worth knowing
    today = Counter()
    keep = []
    for i, s in enumerate(must):
        e = ent.get(id(s))
        if i and e and must_n[e] + today[e] >= max_must:
            others = [x for x in must[i + 1:] + worth if ent.get(id(x)) != e]
            nxt = max((x.get("score") or 0 for x in others), default=0)
            if (s.get("score") or 0) >= nxt + margin:
                note(s, "kept Must read", f"{e} already in {must_n[e] + today[e]} Must reads this week; kept: score "
                                          f"{s.get('score')} is {margin}+ above the next candidate ({nxt})")
            else:
                note(s, "to Worth knowing", f"{e} already in {must_n[e] + today[e]} Must reads in the last {days} "
                                            f"days (cap {max_must})")
                s["fate"] = "worth"
                worth.insert(0, s)
                continue
        today[e] += 1 if e else 0
        keep.append(s)
    must[:] = keep
    max_worth = int(((cfg or {}).get("analysis") or {}).get("max_worth_knowing", 5))
    while len(worth) > max_worth and any(m["move"] == "to Worth knowing" for m in moves):
        s = worth.pop()                          # Worth knowing stays within its cap: its last story goes to In brief
        s["fate"] = "brief"
        sel.setdefault("brief", []).insert(0, s)
        note(s, "to In brief", f"Worth knowing was full after the Must read cap ({max_worth})")
    sel["diversity"] = moves
    return moves


# ---------- cite the original ----------

class _Links:
    """<a href> targets inside <article>/<main> (or the whole page when it has neither), in page order."""

    def __init__(self, html: str, base: str):
        from html.parser import HTMLParser
        out, inner = [], []
        depth = {"article": 0, "main": 0}
        skip = [0]

        class P(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if tag in depth:
                    depth[tag] += 1
                if tag in ("nav", "header", "footer", "aside"):
                    skip[0] += 1
                if tag == "a" and not skip[0]:
                    href = dict(attrs).get("href") or ""
                    if href and not href.startswith(("#", "mailto:", "javascript:")):
                        u = urljoin(base, href)
                        out.append(u)
                        if depth["article"] or depth["main"]:
                            inner.append(u)

            def handle_endtag(self, tag):
                if tag in depth and depth[tag]:
                    depth[tag] -= 1
                if tag in ("nav", "header", "footer", "aside") and skip[0]:
                    skip[0] -= 1
        p = P(convert_charrefs=True)
        try:
            p.feed(html or "")
            p.close()
        except Exception:  # noqa: BLE001 - broken markup: keep what was parsed
            pass
        self.links = list(dict.fromkeys(inner or out))


def outbound_links(html: str, base: str) -> list:
    return _Links(html, base).links


def _usable(u: str, from_host: str) -> bool:
    from .links import ACCOUNT_RE, SHORTENERS, is_tracker
    from .reader import is_social
    h = _host(u)
    return (u.startswith("http") and h and h != from_host and not h.endswith("." + from_host)
            and not is_social(u) and not is_tracker(u) and not ACCOUNT_RE.search(u) and h not in SHORTENERS
            and urlparse(u).path.strip("/") != "")


RECORD_HOSTS = ("arxiv.org", "sec.gov", "courtlistener.com", "openreview.net", "doi.org", "ssrn.com", "federalregister.gov")
_HOST_NOISE = {"www", "blog", "blogs", "news", "newsroom", "press", "investor", "investors", "about", "com", "org",
               "net", "co", "io", "ai", "gov", "html", "the"}


def primary_fits(u: str, headline: str) -> bool:
    """A primary page fits a story when it is a record (a paper, a filing, a court or government page) or the site
    of someone the headline names (openai.com for an OpenAI headline; not openai.com for an Oracle one)."""
    h = _host(u)
    if _on(h, RECORD_HOSTS) or re.search(r"(\.gov|\.gc\.ca|\.gov\.uk|\.europa\.eu)$", h):
        return True
    head = re.sub(r"[^a-z0-9]+", "", (headline or "").lower())
    return any(len(t) >= 4 and t not in _HOST_NOISE and t in head for t in re.split(r"[.-]", h))


def paywalled(u: str) -> bool:
    """A known paywalled outlet (dive.PAYWALLED_HOSTS) or one its profile notes as paywalled."""
    from .dive import paywalled as known
    from .profiles import outlet
    o = outlet(u) or {}
    return known(u) or "paywall" in str(o.get("note") or "").lower()


def in_cluster(s: dict, cfg: dict | None = None, kind: str = "primary") -> dict | None:
    """A record of the story itself whose own link is a primary source (kind "primary"), or an open report (kind
    "report": not paywalled), or None. Judged by the page's site alone: a redirector carrying an outlet's name is
    not that outlet."""
    from .links import SHORTENERS, is_tracker
    for r in s.get("records") or []:
        if r is s.get("lead"):
            continue
        u = cite_url(r)
        if not u or is_tracker(u) or _host(u) in SHORTENERS:
            continue
        if source_class(u, "", cfg) == kind and not (kind == "report" and paywalled(u)):
            return r
    return None


_GENERIC = {"says", "said", "with", "from", "into", "over", "amid", "after", "about", "their", "this", "that",
            "will", "more", "than", "what", "when", "reportedly", "report", "reports", "new", "plans"}


def about_story(headline: str, title: str, text: str, cfg: dict | None = None) -> bool:
    """The page carries the story itself, not just its company: at least two of the headline's words (4+ letters,
    names of the companies it is about left out) appear in the page's title or opening text. An outlet links to a
    company's older posts too (a lawsuit story linking the company's safety post); those are not the original."""
    ents = {w.lower() for e in entities_in(headline, cfg) for w in re.findall(r"[A-Za-z0-9]+", e)}
    words = {w for w in re.findall(r"[a-z0-9$%]{4,}", (headline or "").lower()) if w not in _GENERIC and w not in ents}
    page = (title + " " + text[:4000]).lower()
    return sum(1 for w in words if w in page) >= min(2, len(words))


def _check(client, root: Path, u: str, about: dict, deadline: float, cache: dict) -> bool:
    """The page answers 200 with HTML, is no paywall stub, and is about the same story (reader cache first)."""
    from . import reader
    from .fetchbudget import wall_get
    hit = cache.get(u)
    if hit is not None and hit.get("ok") and reader._text_path(root, u).exists():
        text = reader._text_path(root, u).read_text("utf-8")
        return reader.about_same(about, "", text) and about_story(about["title"], "", text)
    if hit is not None and not hit.get("ok"):
        return False
    r = wall_get(client, u, deadline)
    ok, text = False, ""
    if r.status_code == 200 and "html" in r.headers.get("content-type", "") and len(r.content) <= reader.MAX_BYTES:
        title, text = reader.extract(r.text)
        text = text[:reader.KEEP_CHARS]
        ok = (len(text) >= reader.MIN_CHARS and reader.about_same(about, title, text)
              and not (reader._PAYWALL.search(text[:2000]) and len(text) < 2 * reader.MIN_CHARS))
    cache[u] = {"ok": ok, "chars": len(text), "status": r.status_code}
    if ok:
        p = reader._text_path(root, u)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, "utf-8")
    return ok and about_story(about["title"], title, text)


def resolve_citations(stories: list, root: Path, cfg: dict | None = None, log=None, client=None, clock=None,
                      network: bool = True) -> dict:
    """For each story whose lead cites an aggregator or a dual outlet: cite the original (see the module doc, in
    that order). In place. -> counts. root: where the reader cache lives. client: an httpx-like client (tests pass a
    mock); None opens the network guard's client. network=False: no fetch, nothing written."""
    import time
    from . import reader
    st = settings(cfg)
    stats = {"aggregator_leads": 0, "own_story": 0, "in_cluster": 0, "outbound": 0, "open_report": 0,
             "unresolved": 0, "fetched": 0}
    todo = [s for s in stories if not (s.get("lead") or {}).get("primary_url")
            and (_on(_host(cite_url(s.get("lead") or {})), st["dual_hosts"])
                 or story_class(s, cfg, root) in ("aggregator", "social"))]
    if not todo or not st.get("resolve", True):
        stats["aggregator_leads"] = sum(1 for s in todo if story_class(s, cfg, root) != "report")
        return stats
    clock = clock or time.time
    deadline = clock() + float(st["resolve_seconds"])
    cache = reader._load(Path(root))
    own = None

    def cite(s, r_url, how, key):
        lead = s["lead"]
        lead["primary_url"], lead["primary_via"] = r_url, cite_url(lead)
        s["cite_from"] = how
        stats[key] += 1
        if log:
            log.info("diversity: cite %s for '%s' (%s; %s kept as via)", _host(r_url), s.get("headline", "")[:60],
                     how, _host(lead["primary_via"]))

    try:
        for s in todo:
            lead = s["lead"]
            via = cite_url(lead)
            head = s.get("headline") or lead.get("title", "")
            dual = _on(_host(via), st["dual_hosts"])
            r = in_cluster(s, cfg, "primary")                      # 1. a primary source in the story
            if r is not None and not (dual and story_class(s, cfg, root) != "aggregator"):
                stats["aggregator_leads"] += 1
                cite(s, cite_url(r), "a primary source in the story", "in_cluster")
                continue
            found, page_text = "", ""
            if network and stats["fetched"] < int(st["resolve_max_fetch"]) and clock() < deadline:
                if client is None and own is None:
                    from .netguard import client as guarded
                    ua = ((cfg or {}).get("fetch") or {}).get("user_agent", "news-pipeline/0.1")
                    own = guarded(follow_redirects=True, timeout=12, headers={"User-Agent": ua})
                c = client or own
                about = {"title": head, "text": " ".join(str(lead.get(k) or "") for k in ("title", "claim"))}
                try:
                    from .fetchbudget import wall_get
                    stats["fetched"] += 1
                    page = wall_get(c, via, deadline)
                    links = []
                    if page.status_code == 200:
                        links = outbound_links(page.text, str(page.url) if getattr(page, "url", None) else via)
                        page_text = reader.extract(page.text)[1]
                    for u in [x for x in links if _usable(x, _host(via))]:   # 2. a primary page it links to
                        if source_class(u, "", cfg) != "primary" or not primary_fits(u, head):
                            continue
                        if stats["fetched"] >= int(st["resolve_max_fetch"]) or clock() >= deadline:
                            break
                        stats["fetched"] += 1
                        if _check(c, Path(root), u, about, deadline, cache):
                            found = u
                            break
                except Exception as e:  # noqa: BLE001 - a lookup never stops the edition
                    if log:
                        log.info("diversity: resolve %s failed (%s)", _host(via), type(e).__name__)
            if found:
                from .textutil import clean_url
                if dual:
                    lead["summarises"] = True                  # it links to the subject's own page: a summary
                stats["aggregator_leads"] += 1
                cite(s, clean_url(found), "linked from the article, checked live", "outbound")
                continue
            if dual:
                if summarises(head, page_text + "\n" + body_text(lead, root), cfg):
                    lead["summarises"] = True
                else:
                    lead["own_story"] = True                   # the outlet's own story: a report, left as it is
                    stats["own_story"] += 1
                    continue
            stats["aggregator_leads"] += 1
            r = in_cluster(s, cfg, "primary")                      # (a dual outlet's summary, found late)
            if r is not None:
                cite(s, cite_url(r), "a primary source in the story", "in_cluster")
                continue
            r = in_cluster(s, cfg, "report")                       # 3. an open report in the story
            if r is not None:
                cite(s, cite_url(r), "an open report in the story", "open_report")
            else:
                stats["unresolved"] += 1
    finally:
        if own is not None:
            own.close()
        p = Path(root) / reader.CACHE
        if stats["fetched"]:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(cache, indent=0, sort_keys=True), "utf-8")
    return stats


# ---------- report and replay (read-only over an archive) ----------

def report(root: Path, end: str, days: int = 42, cfg: dict | None = None) -> str:
    items = Items(root)
    e = dt.date.fromisoformat(end)
    L = [f"Lead and Must read concentration, {days} days ending {end} (rolling 7-day blocks, newest first)", ""]
    allm = []
    for k in range(0, days, 7):
        w = week_metrics(root, (e - dt.timedelta(days=k)).isoformat(), cfg, 7, items)
        if not w:
            continue
        start = (e - dt.timedelta(days=k + 6)).isoformat()
        allm.append(w)
        top_m = next(iter(w["must_entities"].items()), ("", 0))
        L += [f"{start}..{w['end']} ({w['editions']} editions)",
              f"  leads by entity: {w['lead_entities'] or '-'} (top {w['lead_top_entity'] or '-'} "
              f"{w['lead_top_count']}/{w['editions']})",
              f"  Must reads: {w['must_slots']} slots; top {top_m[0] or '-'} {top_m[1]} "
              f"({round(100 * w['must_top_share'])}%); by entity {w['must_entities']}",
              f"  lead sources: {w['lead_sources']}",
              f"  Must read sources (top 5): {w['must_sources']}",
              f"  lead cites: {w['lead_classes']} -> original (primary or report) {round(100 * w['lead_original_share'])}%,"
              f" primary {round(100 * w['lead_primary_share'])}%; lead item itself: {w['lead_item_classes']}", ""]
    return "\n".join(L)


def replay(root: Path, end: str, days: int = 14, cfg: dict | None = None, resolve: bool = False, log=None) -> list:
    """Re-run the rule over the archived published Must reads and Worth knowing of each day (the full candidate
    lists are not archived), with history from the replayed days, so a move carries forward. resolve=True also runs
    the in-cluster resolution (no network). -> one row per day."""
    items = Items(root)
    e = dt.date.fromisoformat(end)
    out, replayed = [], {}
    first = e - dt.timedelta(days=days - 1)
    st = settings(cfg)
    for k in range(days - 1 + int(st["window_days"]) - 1, -1, -1):
        d = (e - dt.timedelta(days=k)).isoformat()
        rec = published(root, d)
        if not rec:
            continue
        must = [archived_story(s, items) for s in rec.get("stories") or [] if s.get("section") == "must"]
        worth = [archived_story(s, items) for s in rec.get("stories") or [] if s.get("section") == "worth"]
        before = [s["headline"] for s in must]
        rec_outlet = _outlet(must[0]) if must else ""
        moves, res = [], {}
        if dt.date.fromisoformat(d) >= first:
            if resolve:
                res = resolve_citations(must, Path(root), cfg, log, network=False)
            hist = [(x, *replayed[x]) for x in sorted(replayed)
                    if (dt.date.fromisoformat(d) - dt.date.fromisoformat(x)).days < int(st["window_days"])]
            sel = {"must": must, "worth": worth}
            moves = apply_rule(sel, hist, cfg, log, root=Path(root))
            out.append({"day": d, "lead_before": before[0] if before else "", "lead_after": must[0]["headline"] if must else "",
                        "lead_entity_before": entity_of({"headline": before[0]}, cfg) if before else "",
                        "lead_entity_after": entity_of(must[0], cfg) if must else "",
                        "demoted": [m["story"] for m in moves if m["move"] == "to Worth knowing"],
                        "moves": moves, "resolved": res,
                        "lead_class_after": story_class(must[0], cfg, Path(root)) if must else "",
                        "lead_outlet_before": rec_outlet, "lead_outlet_after": _outlet(must[0]) if must else ""})
        replayed[d] = (entity_of(must[0], cfg) if must else "", [entity_of(s, cfg) for s in must],
                       _outlet(must[0]) if must else "")
    return out


def main(argv=None) -> int:
    import argparse
    import yaml
    ap = argparse.ArgumentParser(prog="python -m pipeline.diversity")
    ap.add_argument("cmd", choices=["report", "replay"], nargs="?", default="report")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--days", type=int, default=None)
    a = ap.parse_args(argv)
    root = Path(a.root)
    try:
        cfg = yaml.safe_load((root / "config.yaml").read_text("utf-8")) or {}
    except OSError:
        cfg = {}
    if a.cmd == "report":
        print(report(root, a.end, a.days or 42, cfg))
        return 0
    rows = replay(root, a.end, a.days or 14, cfg, resolve=True)
    for r in rows:
        changed = r["lead_before"] != r["lead_after"] or r["demoted"]
        print(f"{r['day']}  {'CHANGED' if changed else 'same   '}  lead: {r['lead_entity_after'] or '-'}: "
              f"{r['lead_after'][:70]}")
        for m in r["moves"]:
            print(f"      {m['move']}: {m['why']}")
        if r["resolved"].get("in_cluster"):
            print(f"      cite: {r['resolved']['in_cluster']} lead(s) resolved to a primary source in the story")
    n = sum(1 for r in rows if r["lead_before"] != r["lead_after"])
    dm = sum(len(r["demoted"]) for r in rows)
    print(f"\n{len(rows)} editions replayed: lead changed on {n}, {dm} Must read(s) moved to Worth knowing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
