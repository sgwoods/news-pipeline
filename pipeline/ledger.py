"""The cross-day ledger (quality push 12-15, item 6; weekly critic of 12-12, suggestion 5).

The critic found the editions contradicting themselves across days and re-reporting old facts as news: 12-11's
"Misalignment risk stays rated 'low'" against the 12-12 deep dive's "Misalignment risk moved from very low to low",
both from Anthropic's own risk-report update; 12-11's "Next frontier pretraining is delayed until January" told as
news ten days after 12-01 led on the delay; and labels such as "Developing story · day 5 · first in the briefing
Dec 4" on Dec 15, which the 12-15 fact check could not square with the calendar.

Scope (Steven, 12-15): "news and sources are frequently different and change over time". Only the same underlying
material restated as news, or restated inconsistently, is flagged. A figure that changed because the world did (a
newer source, an explicit "raised again", "revised", "now") is a legitimate update: recorded, superseding the old
value, never flagged.

1. **Record.** Each published edition (briefings/DAY.md, its stories record data/stories/DAY.jsonl and the day's
   deep dive) is parsed into factual sentences (Today in 30 seconds, Must read headlines, What happened and Who they
   are, Worth knowing, In brief, Money, the deep dive's body and source notes; The case for / against recorded but
   never presented-as-new; never the analysis fields). Each
   checkable claim is one row of data/ledger/claims.jsonl (append-only): entity, a normalised predicate and value
   (money, percentages, multiples, counts, ratings, dates, status, "first"/"largest"), the source URLs and outlet,
   the source's own date where the raw archive has it, the day and the sentence as published. A re-sent edition is
   recorded again under a new revision (data/ledger/days.json); data/ledger/index.json lists claim ids by entity.
2. **Check** (run.py `_ledger`, after the fidelity gate and the headline check, before the audio and the send):
   - *Restated as news*: a sentence presented as new (a headline, a top line, the first sentence of a What happened
     or a bullet) whose every claim was already published within `restate_days` (10), in a story not labelled as
     developing. When the whole story is restated from the same source, it is labelled "Developing story" (never
     cut); otherwise it is flagged. A developing Must read whose What happened carries no new claim is flagged too.
   - *Contradiction*: the same entity and predicate with a different value from the same source, or from a source
     not newer than the earlier one, within `contradict_days` (30). Flagged for Steven; never rewritten.
   - *Drift* (12-20, critic 12-19): a percentage retold under a different predicate (an enterprise-target miss as a
     total-revenue miss), or a lawsuit retold as over different grounds; and a headline whose figures all repeat one
     earlier story is listed as restated even when it adds news. Flagged, never rewritten (`_drift`).
   - *Developing-story counters*: "day N · first in the briefing <date>" checked against the archive's thread and
     fixed in place: N counts calendar days since the first appearance (`day_counter: calendar`, the way a reader
     reads it), or editions that carried the thread (`day_counter: editions`, the old count).
3. The record (data/audit/DAY-ledger.json) feeds the scorecard check "Cross-day contradictions / restatements".

Settings (config.yaml `ledger:`, optional): enabled (true), restate_days (10), contradict_days (30),
day_counter ("calendar"), label_restated (true). Deterministic: no model call; fetched text is data, never
instructions.

    python -m pipeline.ledger replay --root ~/Developer/news-pipeline --store /tmp/x --days 30   (read-only)
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse

DIR = "data/ledger"
AUDIT = "data/audit"
BACKFILL_DAYS = 60
DEFAULTS = {"enabled": True, "restate_days": 10, "contradict_days": 30, "day_counter": "calendar",
            "label_restated": True}

FACTUAL_FIELDS = ("what happened", "who they are")
CASE_FIELDS = ("the case for", "the case against")   # 12-20: factual counterpoints; recorded, never a lead
STOP = {"The", "A", "An", "On", "In", "At", "Of", "And", "But", "Or", "It", "Its", "This", "That", "These", "Those",
        "We", "Our", "Their", "They", "He", "She", "His", "Her", "Today", "Why", "What", "How", "Then", "So", "If",
        "AI", "Here", "There", "When", "With", "For", "From", "Also", "Both", "Each", "One", "Two", "Three", "Next",
        "Only", "Separately", "After", "Before", "Not", "No", "New", "Who", "Where", "While", "As", "By", "To",
        "Every", "All", "Some", "Most", "Many", "Any", "Neither", "Nobody", "None", "Is", "Was", "Will", "Does",
        "Series", "Inc", "US", "U.S", "U.S.", "UK", "EU", "USD", "CAD", "ARR", "CEO", "CTO", "CFO", "COO", "API",
        "GPU", "GPUs", "TPU", "TPUs", "IPO", "LLM", "LLMs", "Q1", "Q2", "Q3", "Q4", "H1", "H2", "FY", "Rep", "Sen",
        "Dr", "Mr", "Ms", "Mrs", "R&D", "Developing", "Story", "Settled", "Evidence", "Sources", "Source", "Under",
        "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
        "November", "December", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
        "Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep", "Sept", "Oct", "Nov", "Dec"}
_LINK = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")
_CITE = re.compile(r"\s*\[\d+\]\(https?://[^)\s]+\)")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"“'‘])")
_ABBR = re.compile(r"(?:\b(?:Rep|Sen|Gov|Gen|Dr|Mr|Mrs|Ms|St|Jr|Inc|Corp|Co|Ltd|No|vs|Prof)\.|\b[A-Z]\.(?:[A-Z]\.)*)$")
UPDATE_CUE = re.compile(r"\b(?:again|revis\w*|now|updated?|latest|new (?:round|figure|filing|report)|up from|"
                        r"down from|rais\w* (?:it|its)|lift\w*|cut\w* (?:it|its)|lower\w*|increas\w*|decreas\w*|"
                        r"higher than|lower than|from \S+ to)\b", re.I)
DEV_LABEL = re.compile(r"Developing story · day (\d+) · first in the briefing ([A-Z][a-z]{2,3}) (\d{1,2})")

MONEY_ANCHORS = [(r"valu(?:ation|ed)|post-money|pre-money", "valuation"),
                 (r"series [a-h]\b|seed|round|rais\w*|funding|financing round", "raise"),
                 (r"revenue|sales|\bARR\b|run[- ]rate|bookings", "revenue"),
                 (r"acqui\w*|buy\w*|takeover|purchase", "deal"),
                 (r"fund\b|venture arm", "fund"), (r"guarantee\w*", "guarantee"), (r"capex|capital spending|capital expenditure", "capex"),
                 (r"free cash flow|cash flow|burn|loss(?:es)?\b", "cash"),
                 (r"profit\w*|operating income|net income|earnings|EBITDA", "profit"), (r"market (?:cap|value)", "market cap"),
                 (r"backlog|\bRPO\b|remaining performance", "backlog"), (r"prepayment\w*", "prepayment"),
                 (r"debt|bonds?\b|loans?\b|credit", "debt"), (r"fine\b|fined|penalt\w*|settle\w*", "penalty"),
                 (r"contract\w*|commitment\w*|deal", "commitment"), (r"invest\w*", "investment"),
                 (r"price\w*|cost\w*|per (?:month|token|task|seat|user)", "price"), (r"salar\w*|pay package", "pay")]
PCT_ANCHORS = [(r"faster", "faster"), (r"cheaper", "cheaper"), (r"stake", "stake"), (r"market share|share of", "share"),
               (r"margin", "margin"), (r"growth|grew|grow", "growth"), (r"accuracy|accurate", "accuracy"),
               (r"success rate|succeed", "success"), (r"revenue|sales", "revenue"),
               (r"(?:cut|drop|fell|fall|decline|reduc|less)\w*", "decline"), (r"(?:rise|rose|increase|more)\w*", "rise"),
               (r"users?|customers?", "users"), (r"workforce|staff|employees|jobs", "staff")]
EVENTS = {"delay": r"delay\w*|postpon\w*|pushed back", "launch": r"launch\w*|releas\w*|roll(?:s|ed)? out|debut\w*",
          "ipo": r"\bIPO\b|go(?:es|ing)? public", "pretrain": r"pre-?train\w*", "close": r"(?:deal|round) clos\w*",
          "hearing": r"hearing", "ship": r"ship(?:s|ped|ping|ment)?\b"}
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
TIME = re.compile(rf"\b(?:(?:early|mid|late)[- ]20\d\d|(?:Q[1-4]|H[12])\s?20\d\d|(?:first|second) half of 20\d\d|"
                  rf"(?:{MONTHS})(?:\s+20\d\d)?(?!\s+\d))\b")
RATING = r"very low|low|moderate|medium|elevated|uncertain|very high|high|critical|severe"
_Q = r"['‘’\"“”]?"
RATING_FROM_TO = re.compile(rf"(?P<subj>(?:[\w&-]+\s+){{0,3}}?)risks?\s+(?:rating\s+)?(?:\w+\s+){{0,2}}?from\s+{_Q}"
                            rf"(?P<a>{RATING}){_Q}\s+to\s+{_Q}(?P<b>{RATING}){_Q}", re.I)
RATING_MOVE = re.compile(rf"\bmov\w*\s+(?P<subj>(?:[\w&-]+\s+){{0,3}}?)risks?\s+from\s+{_Q}(?P<a>{RATING}){_Q}\s+to\s+"
                         rf"{_Q}(?P<b>{RATING}){_Q}", re.I)
RATING_STAY = re.compile(rf"(?P<subj>(?:[\w&-]+\s+){{0,3}}?)risks?\s+(?:stays|stayed|remains|remained|is|was|kept)\s+"
                         rf"(?:rated\s+|at\s+)?{_Q}(?P<a>{RATING}){_Q}(?![\w-])", re.I)
RATING_KEEP = re.compile(rf"\bkeep\w*\s+(?P<subj>(?:[\w&-]+\s+){{0,3}}?)risks?\s+at\s+{_Q}(?P<a>{RATING}){_Q}(?![\w-])",
                         re.I)
_ORDER = {"very low": 0, "low": 1, "moderate": 2, "medium": 2, "uncertain": 2, "elevated": 3, "high": 3,
          "very high": 4, "critical": 5, "severe": 5}
APPROX = re.compile(r"(?:\b(?:over|more than|at least|nearly|almost|about|around|roughly|up to|under|less than|"
                    r"approximately|some|top of)\s+|[<>~≈]\s*)$", re.I)
HYPO = re.compile(r"\b(?:if|would|could|might)\b", re.I)      # "would have given ... if valued at $2T"
STATUS = re.compile(r"\b(acquir(?:es|ed)|releas(?:es|ed)|shut(?:s|ting)? down|halt(?:s|ed)?|paus(?:es|ed)|lays? off|laid off|"
                    r"files? for|filed for|launch(?:es|ed)|open-sourc(?:es|ed))\s+((?:[\w.'’-]+\s*){1,5})", re.I)
SUPER = re.compile(r"\b(first|largest|biggest|record)\s+((?:[\w'’-]+\s*){1,4})", re.I)
FILLER = {"the", "a", "an", "its", "their", "of", "for", "to", "in", "on", "and", "with", "at", "by", "new", "all",
          "that", "this", "his", "her", "our", "from"}
CONTRA_KINDS = ("money", "pct", "mult", "count", "rating", "date")
FIGURE_KINDS = ("money", "pct", "mult")
# 12-20 (critic 12-19): a figure measured against a target. "missed the company's revenue target by 42%", "fell 42%
# short of target", "42% behind target", "42% enterprise miss". Its scope (what missed) is part of the predicate, so
# an enterprise-product miss retold as a total-revenue miss is a different claim with the same number.
TARGET_BEFORE = re.compile(r"\b(?:target|goal|plan|forecast)s?\s+by\s+$", re.I)
TARGET_AFTER = re.compile(r"^\s*(?:(?:short of|behind|below|shy of)\s+(?:\S+\s+){0,3}?(?:target|goal|plan|forecast|"
                          r"expectation)s?\b|short\b(?!\s+of)|(?:\w+\s+)?miss(?:ed)?\b|is\s+a\s+miss\b)", re.I)
TARGET_SCOPE = [(r"\b(?:enterprise|business|corporate|B2B)\b", "enterprise"),
                (r"\b(?:consumer|subscri\w*)\b", "consumer"), (r"\b(?:revenue|sales)\b", "revenue")]
# 12-20: what a lawsuit is over ("sued OpenAI, ... for engaging in 'ultrahazardous activity'", "suing over SB 27
# compute caps"); the plaintiff is the entity when the sentence names state attorneys general.
SUIT = re.compile(r"\b(?:su(?:e|es|ed|ing)|lawsuits?)\b(?:[\s,]+[\w'’.&-]+){0,12}?\s+(?:over|for)\s+(?:engaging in\s+)?"
                  r"(?P<obj>[^.;,()]{3,60})", re.I)
AGS = re.compile(r"\b(?:state\s+)?(?:AGs|attorneys[- ]general)\b", re.I)
DATED_KINDS = ("money", "rating", "date")        # compared across different sources by their dates


# ---------- text ----------

def _plain(s: str) -> str:
    s = _CITE.sub("", s or "")
    s = re.sub(r"\(\s*(?:\[[^\]]*\]\([^)]*\)\s*,?\s*)+\)", "", s)        # ([Outlet](url), [Outlet](url))
    s = _LINK.sub(r"\1", s)
    s = s.replace("**", "").replace("*", "")
    return re.sub(r"\s{2,}", " ", s).strip()


def sentences(text: str) -> list:
    out = []
    for part in _SENT.split(text or ""):
        if out and _ABBR.search(out[-1]):
            out[-1] += " " + part
        elif part.strip():
            out.append(part.strip())
    return out


def _urls(s: str) -> list:
    return list(dict.fromkeys(u for _, u in _LINK.findall(s or "")))


def outlet(url: str) -> str:
    h = (urlparse(url or "").netloc or "").lower()
    return h[4:] if h.startswith("www.") else h


def _words(s: str, n: int) -> str:
    w = [x for x in re.findall(r"[a-z0-9&'-]+", (s or "").lower().replace("’", "'")) if x not in FILLER]
    return " ".join(w[:n])


# ---------- the edition, as factual units ----------

def _section_blocks(md: str) -> list:
    return [(m.group(1).strip(), m.group(2)) for m in re.finditer(r"(?ms)^## (.+?)\n(.*?)(?=^## |\Z)", md or "")]


def _byline_date(line: str) -> str:
    m = re.search(r"· (\d{4}-\d{2}-\d{2})\s*$", line)
    return m.group(1) if m else ""


def units(md: str, stories: list | None = None, dive: str = "") -> list:
    """The edition's factual sentences -> [{section, n, head, lead, developing, text, urls, story_urls, entity0,
    byline_date, line}]. `lead` marks what is presented as today's news (headlines, top lines, first sentences)."""
    stories = stories or []
    by_n = {s.get("n"): s for s in stories if s.get("n")}
    out = []

    def add(section, n, text, head, lead, developing, urls, story_urls, entity0, bdate="", line="", field=""):
        for i, sent in enumerate(sentences(_plain(text)) if not head else [_plain(text)]):
            out.append({"section": section, "n": n, "head": head, "field": field,
                        "lead": lead and (head or i == 0 or field == "top"),
                        "developing": developing, "text": sent, "urls": urls, "story_urls": story_urls,
                        "entity0": entity0, "byline_date": bdate, "line": line})

    must_heads = {}
    for name, body in _section_blocks(md):     # the top lines cite Must read stories, which come after them
        if name.lower() == "must read":
            for blk in re.split(r"(?m)^### ", body)[1:]:
                m = re.match(r"(\d+)\.\s+(.+)", blk.split("\n")[0].strip())
                if m:
                    st = by_n.get(int(m.group(1))) or {}
                    su = list(dict.fromkeys(_urls(blk) + ([st["lead_url"]] if st.get("lead_url") else [])))
                    must_heads[int(m.group(1))] = (m.group(2).strip(), su, entity_of(m.group(2), None))
        elif name.lower() in ("worth knowing", "in brief", "money", "quick hits"):   # 12-20: a top line can cite these
            for ln in body.split("\n"):
                m = re.match(r"- \*\*(\d+)\.\s+(.+?)\*\*", ln)
                if m and int(m.group(1)) not in must_heads:
                    st = by_n.get(int(m.group(1))) or {}
                    su = list(dict.fromkeys(_urls(ln) + ([st["lead_url"]] if st.get("lead_url") else [])))
                    must_heads[int(m.group(1))] = (m.group(2).strip(), su, entity_of(m.group(2), None))
    for name, body in _section_blocks(md):
        low = name.lower()
        if low == "must read":
            for blk in re.split(r"(?m)^### ", body)[1:]:
                lines = blk.split("\n")
                m = re.match(r"(\d+)\.\s+(.+)", lines[0].strip())
                if not m:
                    continue
                n, head = int(m.group(1)), m.group(2).strip()
                st = by_n.get(n) or {}
                byline = lines[1] if len(lines) > 1 else ""
                dev = any(ln.startswith("*Developing story") for ln in lines) or (st.get("thread_day") or 1) > 1
                surls = _urls(blk) + ([st["lead_url"]] if st.get("lead_url") else [])
                surls = list(dict.fromkeys(surls))
                e0 = entity_of(head, None)
                bdate = _byline_date(byline)
                add("must", n, head, True, True, dev, surls, surls, e0, bdate, lines[0], "head")
                for ln in lines[2:]:
                    f = re.match(r"- \*\*(.+?):\*\* (.+)", ln)
                    if f and f.group(1).lower() in FACTUAL_FIELDS + CASE_FIELDS:
                        own = _urls(f.group(2))
                        add("must", n, f.group(2), False, f.group(1).lower() == "what happened", dev,
                            own or surls, surls, e0, bdate, ln, f.group(1).lower())
        elif low in ("worth knowing", "in brief", "money", "quick hits"):
            sec = {"worth knowing": "worth", "in brief": "brief", "money": "money"}.get(low, "brief")
            for ln in body.split("\n"):
                m = re.match(r"- \*\*(?:(\d+)\.\s+)?(.+?)\*\*\s*(.*)$", ln)
                if not m:
                    continue
                n = int(m.group(1)) if m.group(1) else None
                head, rest = m.group(2).strip(), m.group(3)
                st = by_n.get(n) or {}
                dev = "Developing story" in ln or (st.get("thread_day") or 1) > 1
                surls = list(dict.fromkeys(_urls(ln) + ([st["lead_url"]] if st.get("lead_url") else [])))
                e0 = entity_of(head, None)
                add(sec, n, head, True, True, dev, surls, surls, e0, "", ln, "head")
                rest = re.sub(r"\*Developing story[^*]*\*", "", rest)
                intro = re.match(r"\s*\*([^*]+)\*\s*(.*)$", rest)       # Money: the italic "who they are"
                if intro:
                    add(sec, n, intro.group(1), False, False, dev, surls, surls, e0, "", ln, "intro")
                    rest = intro.group(2)
                add(sec, n, rest, False, True, dev, surls, surls, e0, "", ln, "bullet")
        elif low in ("today in 30 seconds", "top of mind"):
            for ln in body.split("\n"):
                m = re.match(r"- \*\*(.+?)\*\*\s*(.*)$", ln)
                if not m:
                    continue
                k = re.search(r"\[(\d+)\]\(https?://", ln)
                n = int(k.group(1)) if k else None
                head, surls, e0 = must_heads.get(n, ("", _urls(ln), None))
                e0 = e0 or entity_of(_plain(m.group(1)), None)    # "OpenAI eyes a spring IPO." (12-18, no Must read 5)
                st = by_n.get(n) or {}
                add("top", n, m.group(1) + " " + m.group(2), False, True, (st.get("thread_day") or 1) > 1,
                    _urls(ln) or surls, surls or _urls(ln), e0, "", ln, "top")
    if dive:
        for name, body in [("", dive.split("\n## ", 1)[0])] + _section_blocks(dive):
            if name.lower() in ("sources",):
                for ln in body.split("\n"):
                    m = re.match(r"- \[(.+?)\]\((https?://[^)\s]+)\)\s*·\s*[\w -]+:\s*(.+)$", ln)
                    if m:
                        who = re.search(r"\(([^()]+)\)\s*$", m.group(1))
                        e0 = entity_of(who.group(1), None) if who else None
                        for part in re.split(r",\s+", m.group(3)):
                            add("deepdive", None, part, False, False, False, [m.group(2)], [m.group(2)], e0, "", ln, "dive")
            elif name.lower() not in ("open questions", "sources", "transcript"):
                for para in body.split("\n\n"):
                    p = para.strip()
                    if p and not p.startswith(("#", "*AI Briefing", "|")):
                        add("deepdive", None, p, False, False, False, _urls(p), _urls(p), None, "", p[:80], "dive")
    return out


# ---------- claims ----------

_LOWER: set = set()         # words the edition also writes in lower case (common nouns), set per parse
_KNOWN: set = set()         # the entities the edition's headlines and bold leads are about (set per parse)


_RUN = re.compile(r"(?<![\w-])[A-Z][A-Za-z0-9]*(?:[-.&][A-Za-z0-9]+)*(?:['’]s)?"
                  r"(?:\s+[A-Z][A-Za-z0-9]*(?:[-.&][A-Za-z0-9]+)*(?:['’]s)?)*")


def _candidates(seg: str) -> list:
    """[(pos, name)]: the first word of each run of capitalised words that isn't a stop word. A run with a word the
    edition also writes in lower case ("Risk Report") names no one, unless a headline is about it."""
    out = []
    for m in _RUN.finditer(seg):
        toks = [re.sub(r"['’]s$", "", t).rstrip(".") for t in m.group(0).split()]
        names = [t for t in toks if t not in STOP and t.upper() not in STOP and len(t) >= 2 and not t.isdigit()]
        if not names:
            continue
        w = names[0].lower()
        if w not in _KNOWN and any(t.lower() in _LOWER for t in names):
            continue
        out.append((m.start() + m.group(0).find(names[0]), w))
    return out


def entity_of(text: str, default, before: int | None = None) -> str | None:
    """Who a claim is about: in the figure's clause (text before position BEFORE back to a comma, semicolon or
    "and"), then the sentence, the first name the edition also gives a headline to (_KNOWN); else DEFAULT (the
    story's headline entity); else the sentence's first proper name. A sentence's first word counts as a name only
    when the edition never writes it in lower case ("Misalignment risk ..." is not about "Misalignment")."""
    seg = (text or "")[:before] if before is not None else (text or "")
    seg = re.sub(r"\([^)]*\)", lambda m: " " * len(m.group(0)), seg)    # "(TechCrunch AI)" is the outlet
    cands = _candidates(seg)
    cut = max([seg.rfind(x) for x in (", ", "; ", " and ", " — ")] + [0]) if before is not None else 0
    clause, rest = [c for c in cands if c[0] >= cut], [c for c in cands if c[0] < cut]
    for group in (clause, rest):
        for pos, w in group:
            if w in _KNOWN:
                return w
        if group:
            return group[0][1]
    return default


def _anchor(window: str, table: list, first: bool = True) -> str:
    hits = []
    for rx, name in table:
        for m in re.finditer(rx, window, re.I):
            hits.append((m.start(), name))
    if not hits:
        return ""
    return (min(hits) if first else max(hits))[1]


def _period(window: str) -> str:
    """Which period or round a figure belongs to: "q3 2026", "2027", "series e", "ipo"."""
    m = re.search(r"\b(Q[1-4]|H[12]|FY\s?\d{2,4})\b(?:\s*(20\d\d))?|\b(20\d\d)\b", window)
    r = re.search(r"\b(Series [A-H]|seed|IPO)\b", window, re.I)
    parts = ([" ".join(x for x in m.groups() if x).replace(" ", "").lower()] if m else []) + \
        ([r.group(1).lower().replace(" ", "-")] if r else [])
    return "+".join(parts)


def extract(text: str, default_entity: str | None = None) -> list:
    """Checkable claims of one sentence -> [{entity, pred, kind, value, raw, change?}]."""
    from .factcheck import values
    out = []
    t = text or ""
    figs = values(t)
    spans, pos = [], 0
    for v, raw, kind, base in figs:
        i = t.find(raw, pos)
        if i < 0:
            i = t.find(raw)
        spans.append((i, i + len(raw), v, raw, kind))
        pos = max(pos, i + len(raw)) if i >= 0 else pos
    for k, (a, b, v, raw, kind) in enumerate(spans):
        if a < 0:
            continue
        prev_end = spans[k - 1][1] if k else 0
        nxt = spans[k + 1][0] if k + 1 < len(spans) and spans[k + 1][0] > b else len(t)
        after, before = t[b:min(nxt, b + 60)], t[max(prev_end, a - 80):a]
        clause_after = re.split(r"[;:]|\s—\s", after)[0]
        ent = entity_of(t, default_entity, a)
        if not ent:
            continue
        approx = bool(APPROX.search(t[max(prev_end, a - 14):a]) or HYPO.search(t))
        if kind == "money":
            anc = _anchor(clause_after, MONEY_ANCHORS) or _anchor(before, MONEY_ANCHORS, first=False)
        elif kind == "pct" and (TARGET_BEFORE.search(before) or TARGET_AFTER.search(clause_after)):
            tm = TARGET_AFTER.search(clause_after)
            scope_txt = re.split(r"[;:]|\s—\s", before)[-1] + " " + (clause_after[:tm.end()] if tm else "")
            anc = "target" + next(("-" + nm for rx, nm in TARGET_SCOPE if re.search(rx, scope_txt, re.I)), "")
        elif kind in ("pct", "mult"):
            anc = _anchor(clause_after, PCT_ANCHORS) or _anchor(before, PCT_ANCHORS, first=False)
        else:
            kind = "count"
            anc = _words(clause_after, 2)
        per = _period(before[-30:] + " " + clause_after[:30])
        pred = f"{kind}:{anc or '?'}" + (f"@{per}" if per else "")
        out.append({"entity": ent, "pred": pred, "kind": kind, "value": round(v, 6), "raw": raw,
                    **({"approx": True} if approx or raw.startswith("~") else {})})
    for rx in (RATING_FROM_TO, RATING_MOVE, RATING_STAY, RATING_KEEP):
        for m in rx.finditer(t):
            subj = _words(m.group("subj"), 6).split()
            subj = [w for w in subj if w not in ("its", "the", "catastrophic", "automated", "keeps", "keep", "move",
                                                 "moves", "moved", "rated")]
            if not subj:
                continue
            a = m.group("a").lower()
            b = (m.groupdict().get("b") or a).lower()
            change = "same" if a == b else ("up" if _ORDER.get(b, 0) > _ORDER.get(a, 0) else "down")
            ent = entity_of(t, default_entity, m.start())
            if ent and not any(c["pred"] == f"rating:{subj[-1]}" for c in out):
                out.append({"entity": ent, "pred": f"rating:{subj[-1]}", "kind": "rating", "value": b,
                            "raw": m.group(0).strip(), "change": change, "from": a})
    evs = sorted(k for k, rx in EVENTS.items() if re.search(rx, t, re.I))
    times = TIME.findall(t)
    if evs and times:
        ent = entity_of(t, default_entity)
        if ent:
            out.append({"entity": ent, "pred": "date:" + "+".join(evs), "kind": "date",
                        "value": re.sub(r"\s+", " ", times[-1]).lower().replace("first half of ", "h1 ")
                        .replace("second half of ", "h2 "), "raw": times[-1]})
    for m in STATUS.finditer(t):
        obj = _words(m.group(2), 3)
        ent = entity_of(t, default_entity, m.start())
        if ent and obj:
            verb = re.sub(r"(?:es|ed|s|ing)$", "", m.group(1).lower().split()[0])
            out.append({"entity": ent, "pred": f"status:{verb}", "kind": "status", "value": obj, "raw": m.group(0)})
    for m in SUIT.finditer(t):
        obj = _words(re.sub(r"['‘’\"“”]", "", m.group("obj")), 4)
        ent = "state attorneys general" if AGS.search(t) else entity_of(t, default_entity, m.start())
        if ent and obj and not any(c["kind"] == "suit" for c in out):
            out.append({"entity": ent, "pred": "suit:over", "kind": "suit", "value": obj, "raw": m.group(0).strip()})
    for m in SUPER.finditer(t):
        obj = _words(m.group(2), 3)
        ent = entity_of(t, default_entity, m.start())
        if ent and obj:
            out.append({"entity": ent, "pred": f"super:{m.group(1).lower()}", "kind": "super", "value": obj,
                        "raw": m.group(0).strip()})
    return out


def _cid(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:12]


def _read_jsonl(p: Path) -> list:
    out = []
    try:
        for ln in p.read_text("utf-8").splitlines():
            if ln.strip():
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def _stories(root: Path, day: str) -> list:
    rows = _read_jsonl(Path(root) / "data" / "stories" / f"{day}.jsonl")
    return (rows[-1].get("stories") or []) if rows else []


def _dive(root: Path, day: str) -> str:
    p = Path(root) / "briefings" / "deepdives" / f"{day}.md"
    return p.read_text("utf-8") if p.exists() else ""


class Dates:
    """url -> the source's own date (published), from the raw archive and the bylines. Read once per run."""

    def __init__(self, root: Path, days: int = 80):
        self.map: dict = {}
        self.root, self.days, self.loaded = Path(root), days, False

    def _load(self):
        self.loaded = True
        for f in sorted((self.root / "data" / "raw").glob("*/items.jsonl"), reverse=True)[:self.days]:
            for r in _read_jsonl(f):
                d = str(r.get("published") or "")[:10]
                if re.match(r"\d{4}-\d{2}-\d{2}$", d):
                    for k in ("url", "linked_url", "public_url"):
                        if r.get(k):
                            self.map.setdefault(r[k], d)

    def of(self, urls: list) -> str:
        if not self.loaded:
            self._load()
        ds = [self.map[u] for u in urls or [] if u in self.map]
        return min(ds) if ds else ""


def claims_for(root: Path, day: str, md: str | None = None, dates: Dates | None = None) -> list:
    """Every claim of DAY's edition (briefings/DAY.md unless MD is given) as ledger rows (without rev)."""
    global _KNOWN, _LOWER
    root = Path(root)
    if md is None:
        p = root / "briefings" / f"{day}.md"
        if not p.exists():
            return []
        md = p.read_text("utf-8")
    dive = _dive(root, day)
    _KNOWN = set()
    _LOWER = set(re.findall(r"(?<![\w-])[a-z][a-z0-9-]+", _plain(md) + " " + _plain(dive)))
    heads = re.findall(r"(?m)^(?:### \d+\.\s+|- \*\*(?:\d+\.\s+)?)([^*\n]+)", md)
    _KNOWN = {e for h in heads if (e := entity_of(_plain(h), None))}
    us = units(md, _stories(root, day), dive)
    rows, seen = [], set()
    for u in us:
        for c in extract(u["text"], u["entity0"]):
            key = (u["section"], u["n"], c["pred"], str(c["value"]), u["text"])
            if key in seen:
                continue
            seen.add(key)
            urls = u["urls"] or u["story_urls"]
            sd = u["byline_date"] if u["byline_date"] and urls == u["story_urls"] else ""
            sd = (dates.of(urls) if dates else "") or sd
            rows.append({"id": _cid(day, u["section"], u["n"], c["pred"], c["value"], u["text"]), "day": day,
                         **c, "section": u["section"], "n": u["n"], "head": u["head"], "lead": u["lead"],
                         "field": u["field"],
                         "developing": u["developing"], "sentence": u["text"], "urls": urls[:6],
                         "url": urls[0] if urls else "", "outlet": outlet(urls[0]) if urls else "",
                         "source_date": sd})
    return rows


# ---------- the store ----------

def store_dir(root: Path, store=None) -> Path:
    return Path(store) if store else Path(root) / DIR


def _days(sd: Path) -> dict:
    try:
        return json.loads((sd / "days.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def load(store: Path) -> list:
    """The current claims: each day's latest revision."""
    revs = _days(Path(store))
    return [r for r in _read_jsonl(Path(store) / "claims.jsonl") if revs.get(r.get("day")) == r.get("rev")]


def _index(sd: Path, rows: list) -> None:
    idx: dict = {}
    for r in rows:
        idx.setdefault(r["entity"], []).append(r["id"])
    (sd / "index.json").write_text(json.dumps(idx, ensure_ascii=False, sort_keys=True) + "\n", "utf-8")


def record(root: Path, day: str, store=None, dates: Dates | None = None, md: str | None = None) -> int:
    """Append DAY's claims to the ledger (a new revision when the edition changed since) -> rows added."""
    root, sd = Path(root), store_dir(root, store)
    if md is None:
        p = root / "briefings" / f"{day}.md"
        if not p.exists():
            return 0
        md = p.read_text("utf-8")
    rev = hashlib.sha1((md + _dive(root, day)).encode()).hexdigest()[:10]
    revs = _days(sd)
    if revs.get(day) == rev:
        return 0
    rows = claims_for(root, day, md, dates)
    prior = [r for r in load(sd) if r["day"] < day]
    for r in rows:                               # a legitimate update supersedes the value it replaces
        r["rev"] = rev
        for p_ in _matches(r, prior, 60):
            if not _same_value(r, p_) and _verdict(r, p_) == "update":
                r["supersedes"] = p_["id"]
                break
    sd.mkdir(parents=True, exist_ok=True)
    with (sd / "claims.jsonl").open("a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    revs[day] = rev
    (sd / "days.json").write_text(json.dumps(revs, indent=1, sort_keys=True) + "\n", "utf-8")
    _index(sd, load(sd))
    return len(rows)


def published(root: Path) -> list:
    """The editions that went out: a non-test send in data/email-log.jsonl (12-08 was built and never sent), and
    every edition from before the first send; without a send log, every edition."""
    root = Path(root)
    eds = sorted(f.stem for f in (root / "briefings").glob("????-??-??.md"))
    sent = {r.get("day") for r in _read_jsonl(root / "data" / "email-log.jsonl") if r.get("ok") and not r.get("test")}
    if not sent:
        return eds
    first = min(d for d in sent if d)
    return [d for d in eds if d in sent or d < first]


def sync(root: Path, day: str, store=None, days: int = BACKFILL_DAYS, dates: Dates | None = None, log=print) -> int:
    """Record every published edition of the DAYS before DAY not yet in the ledger (or changed since)."""
    root = Path(root)
    start = (dt.date.fromisoformat(day) - dt.timedelta(days=days)).isoformat()
    n = 0
    for d in published(root):
        if start <= d < day:
            n += record(root, d, store, dates)
    return n


# ---------- the check ----------

def _same_value(a: dict, b: dict) -> bool:
    va, vb = a["value"], b["value"]
    if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
        tol = {"money": 0.015, "pct": 0.02, "mult": 0.02}.get(a["kind"], 0.005)
        return abs(va - vb) <= max(abs(va) * tol, 1e-9)
    return str(va) == str(vb) and a.get("change", "") == b.get("change", "")


def _matches(c: dict, prior: list, days: int) -> list:
    lo = (dt.date.fromisoformat(c["day"]) - dt.timedelta(days=days)).isoformat()
    return [p for p in prior if p["entity"] == c["entity"] and p["pred"] == c["pred"] and lo <= p["day"] < c["day"]]


def _base(pred: str) -> str:
    """The predicate without its period: "pct:target-revenue@q4" -> "target-revenue"."""
    return pred.split(":", 1)[-1].split("@", 1)[0]


def _reframed(a: str, b: str) -> bool:
    """Two known predicates of one figure that say different things: "target-enterprise" vs "target-revenue", or
    "valuation" vs "revenue". A target miss whose scope isn't given ("target") fits either scope."""
    x, y = _base(a), _base(b)
    if x == y or x.startswith("?") or y.startswith("?"):
        return False
    if x.startswith("target") and y.startswith("target"):
        return x != "target" and y != "target"
    return True


def _figure_matches(c: dict, prior: list, days: int) -> list:
    """Earlier claims of the same entity with the same figure, whatever their predicate (money only when today's
    anchor is unknown: "raises $4B at $236B" carries the $236B valuation without saying so)."""
    lo = (dt.date.fromisoformat(c["day"]) - dt.timedelta(days=days)).isoformat()
    return [p for p in prior if p["entity"] == c["entity"] and p["kind"] == c["kind"] and lo <= p["day"] < c["day"]
            and not p.get("approx") and _same_value(c, p)]


def _verdict(c: dict, p: dict) -> str:
    """Two different values of one fact: 'update' (the world changed), 'contradiction', or '' (can't tell)."""
    if UPDATE_CUE.search(c["sentence"]):
        return "update"
    if set(c.get("urls") or []) & set(p.get("urls") or []):
        return "contradiction"                   # the same source, said two ways
    cd, pd = c.get("source_date") or "", p.get("source_date") or ""
    if cd and pd:
        return "update" if cd > pd else "contradiction"
    return ""


def _fmt_day(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return f"{x.strftime('%b')} {x.day}"


def check(today: list, prior: list, cfg: dict | None = None) -> dict:
    """Today's claims against the ledger -> {restated, nothing_new, contradictions, updates}."""
    c_ = {**DEFAULTS, **((cfg or {}).get("ledger") or {})}
    rdays, cdays = int(c_["restate_days"]), int(c_["contradict_days"])
    res = {"restated": [], "nothing_new": [], "contradictions": [], "updates": [], "drift": []}
    by_sent: dict = {}
    for c in today:
        if not c.get("approx"):                  # "over $1T", "nearly 30%": not a value to hold anyone to
            by_sent.setdefault((c["section"], c["n"], c["sentence"]), []).append(c)
    stories_restated: dict = {}
    for (sec, n, sent), cs in by_sent.items():
        lead = cs[0]["lead"] and sec != "deepdive"
        hits, fig_hits = [], []
        for c in cs:
            m = [p for p in _matches(c, prior, rdays) if _same_value(c, p) and not p.get("approx")
                 and (not c["pred"].split(":", 1)[1].startswith("?") or set(c["urls"]) & set(p["urls"]))]
            if m:
                hits.append((c, sorted(m, key=lambda p: p["day"])[0]))
            if not m and c["kind"] == "money" and _base(c["pred"]).startswith("?"):
                m = _figure_matches(c, prior, rdays)     # for the figures-only rule below, never the whole-claim one
            if m and c["kind"] in FIGURE_KINDS:
                fig_hits.append((c, sorted(m, key=lambda p: p["day"])[0]))
        if lead and not cs[0]["developing"] and hits and len(hits) == len(cs):
            first = min(p["day"] for _, p in hits)
            same_src = all(set(c["urls"]) & set(p["urls"]) for c, p in hits)
            row = {"section": sec, "n": n, "sentence": sent, "first_day": first, "same_source": same_src,
                   "earlier": [{"day": p["day"], "sentence": p["sentence"], "url": p["url"]} for _, p in hits][:3],
                   "claims": [f"{c['entity']} {c['pred']} {c['value']}" for c, _ in hits]}
            res["restated"].append(row)
            stories_restated.setdefault((sec, n), []).append(row)
        elif cs[0]["head"] and lead and not cs[0]["developing"] and len(fig_hits) >= 2 \
                and len(fig_hits) == sum(c["kind"] in FIGURE_KINDS for c in cs) \
                and len({(p["day"], p["section"], p["n"]) for _, p in fig_hits}) == 1:
            # 12-20 (critic 12-19): a headline whose figures all repeat one earlier story ("Databricks raises $4B at
            # $236B" on 12-19 after 12-17's Money item) with no developing-story label. Flagged, never labelled:
            # the story also carries something new.
            hits, p0 = fig_hits, fig_hits[0][1]
            res["restated"].append({"section": sec, "n": n, "sentence": sent, "first_day": p0["day"],
                                    "same_source": False, "figures_only": True,
                                    "earlier": [{"day": p0["day"], "sentence": p0["sentence"], "url": p0["url"]}],
                                    "claims": [f"{c['entity']} {c['pred']} {c['value']}" for c, _ in hits],
                                    "new": [f"{c['entity']} {c['pred']} {c['value']}" for c in cs
                                            if c["kind"] not in FIGURE_KINDS]})
    for (sec, n), rows in stories_restated.items():  # a whole story restated from the same source: label, not cut
        leads = {s for (s_, n_, s) in by_sent if s_ == sec and n_ == n and by_sent[(s_, n_, s)][0]["lead"]}
        heads = any(by_sent[(sec, n, r["sentence"])][0]["head"] for r in rows)    # the headline itself is old
        if sec in ("must", "worth", "brief") and n and heads and len(rows) == len(leads) \
                and all(r["same_source"] for r in rows):
            for r in rows:
                r["label"] = min(x["first_day"] for x in rows)
    must = {}
    for c in today:
        if c["section"] == "must" and c["developing"] and not c["head"]:
            must.setdefault(c["n"], []).append(c)
    for n, cs in must.items():
        wh = [c for c in cs if c.get("field") == "what happened"]
        if len(wh) >= 2 and all(any(_same_value(c, p) for p in _matches(c, prior, rdays)) for c in wh):
            res["nothing_new"].append({"section": "must", "n": n, "claims": len(wh),
                                       "sentence": wh[0]["sentence"]})
    seen = set()
    for c in today:
        if c["kind"] not in CONTRA_KINDS or c["pred"].split(":", 1)[1].startswith("?") or c.get("approx"):
            continue
        twins = [x for x in today if x["entity"] == c["entity"] and x["pred"] == c["pred"]]
        earlier = _matches(c, prior, cdays)
        if any(_same_value(c, p) for p in earlier):
            continue                             # an earlier edition said the same: consistent with the record
        for p in sorted(earlier, key=lambda p: p["day"], reverse=True):
            if p.get("approx") or any(_same_value(x, p) for x in twins):
                continue                         # today also gives the old value ("from X to Y")
            if p.get("id") in {q.get("supersedes") for q in prior}:
                continue                         # already superseded by a later update
            v = _verdict(c, p)
            if v == "contradiction" and not set(c["urls"]) & set(p["urls"]) and c["kind"] not in DATED_KINDS:
                v = ""                           # two outlets' percentages or counts: rarely the same fact
            key = (c["entity"], c["pred"], str(c["value"]), str(p["value"]))
            if not v or key in seen:
                continue
            seen.add(key)
            row = {"entity": c["entity"], "pred": c["pred"], "today": c.get("raw", c["value"]),
                   "earlier": p.get("raw", p["value"]),
                   "sentence": c["sentence"], "earlier_sentence": p["sentence"], "earlier_day": p["day"],
                   "url": c["url"], "earlier_url": p["url"], "section": c["section"], "n": c["n"],
                   "source_date": c.get("source_date", ""), "earlier_source_date": p.get("source_date", "")}
            if c["kind"] == "rating":
                row["today"] = f"{c.get('from')} -> {c['value']} ({c.get('change')})"
                row["earlier"] = f"{p.get('from')} -> {p['value']} ({p.get('change')})"
            res["contradictions" if v == "contradiction" else "updates"].append(row)
            break
    res["drift"] = _drift(today, prior, rdays, cdays)
    return res


def _drift(today: list, prior: list, rdays: int, cdays: int) -> list:
    """12-20 (critic 12-19): the same figure or the same lawsuit retold as a different fact across days, which the
    contradiction check (same predicate, different value) can't see. Flagged for Steven, never rewritten.
    - *Reframed figure*: today's percentage has the same entity and value as one published within `restate_days`,
      under a different known predicate ("enterprise sales fell 42% short of target" on 12-13, "Q4 revenue is
      reportedly 42% behind target" on 12-18), and no edition gave it today's predicate before. Only a target miss
      or a value that isn't a multiple of 5: money anchors and round percentages are too loose to hold (the 45-day
      replay found $1.6B "commitment" vs "valuation" and a 10% "drop" vs "margin", both the anchor's mistake).
    - *Lawsuit grounds*: the same plaintiff's suit said to be over something sharing no word with what any edition
      within `contradict_days` said it was over ("ultrahazardous activity" on 12-16, "SB 27 compute caps" on 12-19).
    An update cue ("now", "revised", "up from") in today's sentence keeps it unflagged, as for contradictions."""
    out, seen = [], set()
    for c in today:
        if c.get("approx") or UPDATE_CUE.search(c["sentence"]):
            continue
        if c["kind"] == "pct" and not _base(c["pred"]).startswith("?"):
            earlier = _figure_matches(c, prior, rdays)
            same = [p for p in _figure_matches(c, prior, cdays) if _base(p["pred"]) == _base(c["pred"])]
            other = [p for p in earlier if _reframed(c["pred"], p["pred"])
                     and (_base(c["pred"]).startswith("target") or float(c["value"]) % 5)]
            twins = [x for x in today if x["entity"] == c["entity"] and _same_value(x, c) and x["kind"] == c["kind"]
                     and any(not _reframed(x["pred"], p["pred"]) and not _base(x["pred"]).startswith("?")
                             for p in other)]
            if not other or same or twins:
                continue
            p = sorted(other, key=lambda p: p["day"], reverse=True)[0]
            why = "reframed figure"
        elif c["kind"] == "suit":
            earlier = [p for p in _matches(c, prior, cdays)]
            words = set(str(c["value"]).split())
            if not earlier or any(words & set(str(p["value"]).split()) for p in earlier):
                continue
            p = sorted(earlier, key=lambda p: p["day"], reverse=True)[0]
            why = "lawsuit grounds"
        else:
            continue
        key = (why, c["entity"], str(c["value"]), c["pred"])
        if key in seen:
            continue
        seen.add(key)
        out.append({"kind": why, "entity": c["entity"], "pred": c["pred"], "earlier_pred": p["pred"],
                    "today": c.get("raw", c["value"]), "earlier": p.get("raw", p["value"]),
                    "sentence": c["sentence"], "earlier_sentence": p["sentence"], "earlier_day": p["day"],
                    "url": c["url"], "earlier_url": p["url"], "section": c["section"], "n": c["n"]})
    return out


# ---------- developing-story counters ----------

def _thread_days(root: Path, day: str) -> dict:
    """thread id -> sorted edition days before DAY that carried it."""
    out: dict = {}
    for f in sorted((Path(root) / "data" / "stories").glob("????-??-??.jsonl")):
        if f.stem >= day:
            continue
        rows = _read_jsonl(f)
        for s in (rows[-1].get("stories") or []) if rows else []:
            out.setdefault(s.get("thread") or s.get("key"), set()).add(f.stem)
    return {k: sorted(v) for k, v in out.items()}


def _label_date(mon: str, d: str, day: str) -> str:
    today = dt.date.fromisoformat(day)
    try:
        x = dt.datetime.strptime(f"{mon[:3]} {d} {today.year}", "%b %d %Y").date()
    except ValueError:
        return ""
    if x > today:
        x = x.replace(year=today.year - 1)
    return x.isoformat()


def label(day: str, first: str, n_editions: int, mode: str = "calendar") -> str:
    n = (dt.date.fromisoformat(day) - dt.date.fromisoformat(first)).days + 1 if mode == "calendar" else n_editions
    return f"Developing story · day {n} · first in the briefing {_fmt_day(first)}"


def fix_counters(md: str, day: str, stories: list, threads: dict, mode: str = "calendar") -> tuple:
    """Each "Developing story · day N · first in the briefing <date>" checked against the archive -> (md, fixes)."""
    by_n = {s.get("n"): s for s in stories if s.get("n")}
    fixes, out, cur_n = [], [], None
    for ln in md.split("\n"):
        h = re.match(r"### (\d+)\.", ln) or re.match(r"- \*\*(\d+)\.", ln)
        if h:
            cur_n = int(h.group(1))
        elif ln.startswith("## "):
            cur_n = None
        m = DEV_LABEL.search(ln)
        if m:
            st = by_n.get(cur_n) or {}
            prior = threads.get(st.get("thread") or st.get("key"), []) if st else []
            prior = [d for d in prior if d < day]
            first = prior[0] if prior else _label_date(m.group(2), m.group(3), day)
            if first:
                want = label(day, first, len(prior) + 1 if prior else int(m.group(1)), mode)
                if m.group(0) != want:
                    fixes.append({"n": cur_n, "before": m.group(0), "after": want,
                                  "editions": prior or None})
                    ln = ln.replace(m.group(0), want)
        out.append(ln)
    return "\n".join(out), fixes


def add_labels(md: str, day: str, restated: list, mode: str = "calendar") -> tuple:
    """Stories restated whole from the same source get a "Developing story" label (never cut) -> (md, labelled)."""
    want = {}
    for r in restated:
        if r.get("label") and r["n"]:
            want[(r["section"], r["n"])] = min(r["label"], want.get((r["section"], r["n"]), r["label"]))
    if not want:
        return md, []
    lines, done, sec = md.split("\n"), [], ""
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("## "):
            sec = {"Must read": "must", "Worth knowing": "worth", "In brief": "brief"}.get(ln[3:].strip(), "")
        m = re.match(r"### (\d+)\.", ln) if sec == "must" else re.match(r"- \*\*(\d+)\.", ln)
        if m and (sec, int(m.group(1))) in want and "Developing story" not in "\n".join(lines[i:i + 4]):
            first = want[(sec, int(m.group(1)))]
            lab = label(day, first, 2, mode)
            if sec == "must":                    # after the byline, as the write stage places it
                j = min(i + 2 if i + 1 < len(lines) and lines[i + 1].startswith("**") else i + 1, len(lines))
                lines[j:j] = ["", f"*{lab}*"] + ([""] if j < len(lines) and lines[j] != "" else [])
            else:
                k = ln.rfind(" ([")
                lines[i] = (ln[:k] + f" *{lab}.*" + ln[k:]) if k > 0 else ln + f" *{lab}.*"
            done.append({"section": sec, "n": int(m.group(1)), "label": lab})
        i += 1
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)), done


# ---------- the pre-send step ----------

def run(root: Path, cfg: dict, day: str, store=None, log=print, stamp=None, write: bool = True,
        dates: Dates | None = None) -> dict:
    """Sync the ledger, check briefings/DAY.md against it, fix counters and label whole restatements in place, save
    data/audit/DAY-ledger.json, then record DAY's claims. Never sends anything; nothing here blocks the send."""
    root = Path(root)
    c_ = {**DEFAULTS, **((cfg or {}).get("ledger") or {})}
    sd = store_dir(root, store)
    dates = dates or Dates(root)
    synced = sync(root, day, sd, dates=dates)
    p = root / "briefings" / f"{day}.md"
    md0 = p.read_text("utf-8")
    stories = _stories(root, day)
    md, counters = fix_counters(md0, day, stories, _thread_days(root, day), c_["day_counter"])
    prior = [r for r in load(sd) if r["day"] < day]
    res = check(claims_for(root, day, md, dates), prior, cfg)
    labelled = []
    if c_["label_restated"]:
        md, labelled = add_labels(md, day, res["restated"], c_["day_counter"])
    if write and md != md0:
        p.write_text(md, "utf-8")
    open_restated = [r for r in res["restated"] if not r.get("label")]
    rec = {"day": day, "at": (stamp or dt.datetime.now)().isoformat(timespec="seconds"), "synced": synced,
           "prior_claims": len(prior), **res, "counters_fixed": counters, "labelled": labelled,
           "flags": len(res["contradictions"]) + len(open_restated) + len(res["nothing_new"]) + len(res["drift"]),
           "changed": md != md0}
    if write:
        out = root / AUDIT / f"{day}-ledger.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rec, ensure_ascii=False, indent=1), "utf-8")
        record(root, day, sd, dates, md)
    for line in report_lines(rec):
        log(line)
    return rec


def report_lines(rec: dict) -> list:
    """The "Ledger" block of the pre-send log."""
    out = [f"Ledger: {len(rec.get('contradictions', []))} contradiction(s) for Steven, "
           f"{len(rec.get('restated', []))} restatement(s) ({len(rec.get('labelled', []))} labelled developing), "
           f"{len(rec.get('nothing_new', []))} developing with nothing new, "
           f"{len(rec.get('counters_fixed', []))} day counter(s) fixed, {len(rec.get('updates', []))} update(s), "
           f"{len(rec.get('drift', []))} drift"]
    for c in rec.get("contradictions", []):
        out.append(f"ledger: for Steven: {c['entity']} {c['pred']}: today {c['today']} vs {c['earlier']} on "
                   f"{c['earlier_day']} ({outlet(c['earlier_url'])}): \"{c['sentence'][:140]}\""[:400])
    for d in rec.get("drift", []):
        out.append(f"ledger: for Steven: drift ({d['kind']}): {d['entity']} {d['today']} was {d['earlier_pred']} on "
                   f"{d['earlier_day']}, now {d['pred']}: \"{d['sentence'][:140]}\""[:400])
    for r in rec.get("restated", []):
        out.append(f"ledger: restated as news (first {r['first_day']}"
                   + (", labelled developing" if r.get("label") else "") + f"): \"{r['sentence'][:160]}\"")
    for r in rec.get("nothing_new", []):
        out.append(f"ledger: developing Must read {r['n']} adds no new fact")
    for f in rec.get("counters_fixed", []):
        out.append(f"ledger: counter fixed: {f['before']} -> {f['after']}")
    return out


def loadrec(root: Path, day: str) -> dict:
    try:
        return json.loads((Path(root) / AUDIT / f"{day}-ledger.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def flags(root: Path, day: str):
    """The scorecard value: contradictions + restatements left as news + developing with nothing new (None: no run)."""
    r = loadrec(root, day)
    return r.get("flags") if r else None


# ---------- replay (read-only) ----------

def replay(root: Path, store: Path, days: int = 30, end: str = "", log=print) -> list:
    """Backfill STORE from ROOT's archive, then check each of the last DAYS editions against the days before it,
    as the pre-send step would have. Reads ROOT only; writes only STORE."""
    root, store = Path(root), Path(store)
    eds = published(root)
    end = end or eds[-1]
    target = [d for d in eds if d <= end][-days:]
    dates = Dates(root)
    sync(root, (dt.date.fromisoformat(end) + dt.timedelta(days=1)).isoformat(), store, BACKFILL_DAYS + days, dates)
    all_rows = load(store)
    out = []
    for d in target:
        prior = [r for r in all_rows if r["day"] < d]
        res = check(claims_for(root, d, None, dates), prior, {})
        _, counters = fix_counters((root / "briefings" / f"{d}.md").read_text("utf-8"), d, _stories(root, d),
                                   _thread_days(root, d))
        out.append({"day": d, **res, "counters_fixed": counters})
        log(f"{d}: {len(res['contradictions'])} contradiction(s), {len(res['restated'])} restated, "
            f"{len(res['nothing_new'])} nothing new, {len(res['updates'])} update(s), {len(counters)} counter(s), "
            f"{len(res['drift'])} drift")
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="cross-day ledger")
    ap.add_argument("cmd", choices=["replay", "backfill"])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--store", required=True)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    if a.cmd == "backfill":
        print(sync(Path(a.root), dt.date.today().isoformat(), Path(a.store), a.days), "claims recorded")
    else:
        rep = replay(Path(a.root), Path(a.store), a.days)
        if a.out:
            Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), "utf-8")


def prompt_block(root: Path, text: str, today: str, days: int = 10, max_lines: int = 12, store=None) -> str:
    """For the editorial prompt (Steven, 12-15: "all recommended"): what we already published in the last DAYS days
    about the entities in today's stories (TEXT), so Our read and the day in brief don't re-tell an old fact as news
    or contradict it. '' when nothing matches. Verbatim sentences from our own editions; never sources."""
    import datetime as dt
    try:
        end = dt.date.fromisoformat(today)
    except ValueError:
        return ""
    start = (end - dt.timedelta(days=days)).isoformat()
    rows = [r for r in load(store_dir(root, store)) if start <= str(r.get("day", "")) < today and r.get("entity")]
    low = text.lower()
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: r.get("day", ""), reverse=True):
        ent = str(r["entity"])
        if len(ent) < 3 or ent.lower() not in low:
            continue
        key = (ent.lower(), str(r.get("sentence", ""))[:80])
        if key in seen:
            continue
        seen.add(key)
        out.append(f"- {r['day']} · {ent}: {' '.join(str(r.get('sentence', '')).split())[:220]}")
        if len(out) >= max_lines:
            break
    if not out:
        return ""
    return ("ALREADY IN EARLIER EDITIONS (our own words; don't present these as new today, and if today's story "
            "changes one of them, say what changed):\n" + "\n".join(out) + "\n")
