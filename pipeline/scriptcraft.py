"""Spoken-script craft, by code (quality push 2026-12-15, items 7 and 8; critic 2026-12-12 #7, #8).

  split_paragraphs()  a paragraph over ~90 words is split at sentence ends, preferring the beats (what happened /
                      how well it holds up / our read / the other reading / for early-stage). Runs after the script
                      is written and checked, before speech.py and TTS, for the briefing (audio.build_script) and the
                      deep dive (deepdive.run). A paragraph break is a blank line, which audio.Kokoro voices as a
                      longer pause than a sentence end (PARA_PAUSE), so the split is heard, not only seen.
  stock phrases       formula lines the critic heard day after day ("It matters because", "One question worth asking
                      in diligence this week", "matters more than" in the cold open, ...). The briefing script prompt
                      is told which of them, plus any 5-word run repeated on 4 of the last 7 days, to avoid
                      (avoid_note); quality.py counts the ones today's script still repeats (stock_repeats).
  teaser_problem()    the cold open is a 1-2 sentence teaser (a fact or a question), never the verdict.

No model is called here; everything reads plain files.
"""
from __future__ import annotations

import datetime as dt
import math
import re
from pathlib import Path

CAP = 90                 # words: a spoken paragraph longer than this is split (critic: 238-400-word blocks)
MIN_PARA = 25            # a beat shorter than this joins its neighbour instead of standing alone
LOOKBACK = 7             # days of scripts the stock-phrase check looks at

# A sentence that opens a beat: where a split is preferred (the story path the critic praised in 12-12 "clarity").
BEAT = re.compile(
    r"(?:How (?:well|solid|much|strong)|So how|On the evidence|The evidence|As for the evidence|What holds up|"
    r"Our (?:read|view|take|bet|guess|lean)\b|We (?:think|read|lean|would|'d|doubt|discount)\b|"
    r"There is a (?:fair|serious|real|strong) case|The (?:AGI-forward|AI-realist|market|policy) (?:view|reading|read|case)|"
    r"From an? (?:AGI-forward|AI-realist|market|policy)|Against that|The other reading|The market reading|"
    r"For (?:early-stage|founders|seed|startups|investors|a seed|an early-stage)|"
    r"(?:First|Second|Third|Finally), )")

_ABBR = {"mr.", "mrs.", "ms.", "dr.", "st.", "vs.", "u.s.", "u.k.", "e.g.", "i.e.", "inc.", "corp.", "ltd.", "no.",
         "jr.", "sr.", "co.", "prof.", "gen.", "sen.", "rep.", "gov.", "jan.", "feb.", "aug.", "sept.", "oct.",
         "nov.", "dec.", "approx.", "est."}
_END = re.compile(r"[.!?…][\"'”’)]*\s+(?=[\"'“‘(]?[A-Z0-9])")


def _wc(s) -> int:
    return len(" ".join(s).split()) if isinstance(s, list) else len(s.split())


def sentences(text: str) -> list:
    """Sentences of one paragraph, split at . ! ? before a capital or digit; never after an abbreviation or an
    initial ("U.S. officials", "J. Smith")."""
    out, last = [], 0
    for m in _END.finditer(text):
        left = text[last:m.start() + 1]
        tok = left.split()[-1].lower() if left.split() else ""
        if tok in _ABBR or re.fullmatch(r"[a-z]\.", tok):
            continue
        out.append(text[last:m.end()].strip())
        last = m.end()
    tail = text[last:].strip()
    if tail:
        out.append(tail)
    return out


def _balance(sents: list, cap: int) -> list:
    """Split a run of sentences into the fewest pieces of at most CAP words, as even as the sentence ends allow."""
    total = _wc(sents)
    if total <= cap or len(sents) < 2:
        return [sents]
    n = math.ceil(total / cap)
    cum, run = [], 0
    for s in sents[:-1]:
        run += _wc(s)
        cum.append(run)                          # words before the boundary after sentence i
    cuts, prev = [], -1
    for k in range(1, n):
        target = total * k / n
        i = min((i for i in range(prev + 1, len(cum))), key=lambda i: abs(cum[i] - target), default=None)
        if i is None:
            break
        cuts.append(i)
        prev = i
    pieces, start = [], 0
    for i in cuts:
        pieces.append(sents[start:i + 1])
        start = i + 1
    pieces.append(sents[start:])
    out = []
    for p in pieces:                             # a piece still over the cap (long sentences) is split again
        out += _balance(p, cap) if (_wc(p) > cap and len(p) < len(sents)) else [p]
    return out


def _split_long(p: str, cap: int) -> list:
    sents = sentences(" ".join(p.split()))
    segs = [[]]
    for s in sents:                              # a new beat starts a new segment
        if segs[-1] and BEAT.match(s):
            segs.append([])
        segs[-1].append(s)
    merged = []
    for seg in segs:                             # a beat of a sentence or two rides with the one before it
        if merged and (_wc(merged[-1]) < MIN_PARA or _wc(seg) < MIN_PARA) and _wc(merged[-1]) + _wc(seg) <= cap:
            merged[-1] = merged[-1] + seg
        else:
            merged.append(seg)
    out = []
    for seg in merged:
        out += _balance(seg, cap)
    return [" ".join(x) for x in out if x]


def split_paragraphs(text: str, cap: int = CAP) -> str:
    """Every paragraph over CAP words split at sentence ends, beats first; shorter paragraphs are left as written.
    Paragraphs are separated by a blank line. Deterministic: the same text always splits the same way."""
    if not text or len(text.split()) <= cap:
        return text
    out = []
    for p in re.split(r"\n\s*\n", text.strip()):
        if not p.strip():
            continue
        out += [p.strip()] if len(p.split()) <= cap else _split_long(p, cap)
    return "\n\n".join(out)


def _is_take(name: str) -> bool:
    n = str(name or "").lower()
    return n.startswith("take") or n == "steven_take"


def split_parts(parts: list, cap: int = CAP) -> list:
    """[(name, text)] with long paragraphs split; Steven's takes are his words and are never re-paragraphed."""
    return [(n, t if _is_take(n) else split_paragraphs(t, cap)) for n, t in parts]


def paragraph_lengths(parts: list) -> list:
    return [len(p.split()) for _, t in parts for p in re.split(r"\n\s*\n", t or "") if p.strip()]


# ---------- stock phrases (item 8) ----------

# (the phrase as heard, pattern, only in the cold open)
STOCK = [
    ("matters more than", r"\bmatters? more than\b", True),
    ("One question worth asking in diligence this week", r"\bquestion worth asking in diligence\b", False),
    ("It matters because", r"\bit matters because\b", False),
    ("Stay with me: right after this", r"\bstay with me\b", False),
    ("The main stories first, then a few quick hits", r"\bthe main stories first\b", False),
    ("our read we think", r"\bour read\W+we think\b", False),
]
SIGNPOSTS = ("main stories", "last of the", "and last of")   # audio._plan_spec asks for "the last of the main stories"
FIXED_SECTIONS = ("Opener", "Outro")             # fixed text (audio.opener, audio.outro_for): not the model's choice
_FIXED_TEXT = re.compile(r"This is the AI Briefing(?: deep dive)? for [^.]*\.\s*(?:I'm [^.]*\.\s*)?"
                         r"(?:[^.]*\bwritten and read by AI\b[^.]*\.)|"      # every audio.DISCLOSURES variant
                         r"^On today's AI Briefing\.\s*")


def script_sections(md: str) -> list:
    """[(name, text)] from a written script (briefings/<day>.script.md)."""
    return [(m.group(1).strip(), m.group(2).strip()) for m in re.finditer(r"(?ms)^## (.+?)\n(.*?)(?=^## |\Z)", md or "")]


def _model_text(parts: list) -> list:
    return [(n, _FIXED_TEXT.sub("", t)) for n, t in parts if n not in FIXED_SECTIONS]


def stock_hits(parts: list) -> list:
    """The stock phrases in a script's model-written sections (cold-open-only ones in the cold open alone)."""
    found = []
    for label, pat, cold_only in STOCK:
        for n, t in _model_text(parts):
            if cold_only and n != "Cold open":
                continue
            if re.search(pat, t, re.I):
                found.append(label)
                break
    return found


def _ngrams(parts: list, n: int = 5) -> set:
    out = set()
    for _, t in _model_text(parts):
        w = re.findall(r"[a-z0-9'’]+", t.lower())
        out |= {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}
    return out


def recent_scripts(bdir: Path, day: str, days: int = LOOKBACK) -> list:
    """[(day, parts)] for the briefing scripts of the DAYS days before DAY that exist."""
    try:
        d0 = dt.date.fromisoformat(day)
    except (TypeError, ValueError):
        return []
    out = []
    for k in range(days, 0, -1):
        d = (d0 - dt.timedelta(days=k)).isoformat()
        p = Path(bdir) / f"{d}.script.md"
        if p.exists():
            try:
                out.append((d, script_sections(p.read_text("utf-8"))))
            except OSError:
                pass
    return out


def repeated_phrases(bdir: Path, day: str, days: int = LOOKBACK, min_days: int = 4, extra: int = 5) -> list:
    """Phrases to avoid in DAY's script: the stock phrases used in any of the last DAYS scripts, then up to EXTRA
    5-word runs the model wrote on MIN_DAYS or more of those days (a new formula, before the critic finds it)."""
    rec = recent_scripts(bdir, day, days)
    used = []
    for _, parts in rec:
        used += [x for x in stock_hits(parts) if x not in used]
    counts = {}
    for _, parts in rec:
        for g in _ngrams(parts):
            counts[g] = counts.get(g, 0) + 1
    stock_low = " | ".join(" ".join(re.findall(r"[a-z0-9'’]+", x.lower())) for x, _, _ in STOCK)
    picked = []
    for g, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if c < min_days or len(picked) >= extra:
            break
        w = g.split()
        if " ".join(w[:4]) in stock_low or " ".join(w[1:]) in stock_low or any(x in g for x in SIGNPOSTS):
            continue                             # already listed, or a signpost the plan asks for
        if any(" ".join(w[:4]) in p or " ".join(w[1:]) in p for p in picked):
            continue                             # an overlapping run of one longer phrase
        picked.append(g)
    return used + picked


def avoid_note(phrases: list) -> str:
    """The line the script prompt gets ({{avoid}}); "" when nothing repeats."""
    if not phrases:
        return ""
    return ("Recent episodes leaned on these phrases. Do not use them or close variants today; find fresh wording: "
            + "; ".join(f'"{p}"' for p in phrases) + ".")


def stock_repeats(bdir: Path, day: str, days: int = LOOKBACK):
    """-> (count, phrases): stock phrases in DAY's script that were also used in the DAYS days before; (None, [])
    when DAY has no script. quality.py's "Stock phrases repeated" check (target 0)."""
    p = Path(bdir) / f"{day}.script.md"
    if not p.exists():
        return None, []
    today = stock_hits(script_sections(p.read_text("utf-8")))
    before = {x for _, parts in recent_scripts(bdir, day, days) for x in stock_hits(parts)}
    rep = [x for x in today if x in before]
    return len(rep), rep


# ---------- the cold open teaser ----------

_VERDICT = re.compile(r"\b(?:we think|we'd|we would|we lean|we read|our (?:read|view|take|bet)|matters? more than|"
                      r"overstated|unsupported|the real story|the story is|should|must)\b", re.I)


def teaser_problem(text: str) -> str:
    """Why a cold-open teaser can't be used, or "". 1-2 sentences, at most 35 words, a fact or a question, no verdict."""
    t = (text or "").strip()
    if not t:
        return "empty"
    if len(t.split()) > 35:
        return f"teaser too long ({len(t.split())} words)"
    if len(sentences(t)) > 2:
        return "teaser over two sentences"
    m = _VERDICT.search(t)
    if m:
        return f"teaser gives a verdict ('{m.group(0)}')"
    return ""


# ---------- aggregator credits aloud (weekly review 12-25, #4) ----------
# "According to Techmeme", "Techmeme carried the details", "TechCrunch and Techmeme both report" credit a link
# roundup, not the outlet that did the reporting. The written edition already knows the outlet ("bloomberg.com via
# Techmeme"); the spoken script names that outlet instead.

AGGREGATORS = ("Techmeme", "Memeorandum", "Google News", "Hacker News")
OUTLET_NAMES = {
    "bloomberg.com": "Bloomberg", "reuters.com": "Reuters", "cnbc.com": "CNBC", "nytimes.com": "The New York Times",
    "ft.com": "the Financial Times", "wsj.com": "The Wall Street Journal", "techcrunch.com": "TechCrunch",
    "axios.com": "Axios", "semafor.com": "Semafor", "wired.com": "Wired", "forbes.com": "Forbes",
    "fortune.com": "Fortune", "theverge.com": "The Verge", "arstechnica.com": "Ars Technica",
    "businessinsider.com": "Business Insider", "theinformation.com": "The Information", "thein.fo": "The Information",
    "cyberscoop.com": "CyberScoop", "theguardian.com": "The Guardian", "cbsnews.com": "CBS News",
    "fastcompany.com": "Fast Company", "calcalistech.com": "Calcalist", "asia.nikkei.com": "Nikkei Asia",
    "quantamagazine.org": "Quanta Magazine", "fiercebiotech.com": "Fierce Biotech", "freightwaves.com": "FreightWaves",
    "betakit.com": "BetaKit", "technode.com": "TechNode", "washingtonpost.com": "The Washington Post",
    "theatlantic.com": "The Atlantic", "technologyreview.com": "MIT Technology Review", "venturebeat.com": "VentureBeat",
    "artificialanalysis.ai": "Artificial Analysis", "bbc.com": "the BBC", "bbc.co.uk": "the BBC", "politico.com": "Politico", "theregister.com": "The Register",
}
_VIA = re.compile(r"\[(?P<dom>[a-z0-9][a-z0-9.-]*\.[a-z]{2,}) via (?P<agg>" + "|".join(AGGREGATORS) +
                  r")(?:: (?P<head>[^\]]*))?\]\(")
_STOPW = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "at", "by", "from", "as", "is", "its",
          "new", "says", "after", "over", "into", "about", "ai", "that", "this", "has", "have", "was", "are", "will"}


def outlet_name(domain: str) -> str:
    d = (domain or "").lower().removeprefix("www.")
    while d:
        if d in OUTLET_NAMES:
            return OUTLET_NAMES[d]
        d = d.split(".", 1)[1] if "." in d else ""
    return ""


def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z0-9$%.]{3,}", (s or "").lower()) if w not in _STOPW}


def aggregator_items(md: str) -> list:
    """Items of the edition cited as 'outlet via aggregator': [{outlet, agg, words}], where words come from the line the
    citation sits on (the headline and sentence beside it) so a spoken sentence can be matched to its item."""
    out = []
    for ln in (md or "").splitlines():
        for m in _VIA.finditer(ln):
            name = outlet_name(m.group("dom"))      # '' for an outlet we can't name: it still competes in the match
            out.append({"outlet": name, "agg": m.group("agg"), "words": _words(re.sub(r"\]\([^)]*\)", " ", ln))})
    return out


def resolve_aggregators(text: str, items: list) -> tuple:
    """Spoken TEXT with each aggregator credit replaced by the outlet of the item that sentence is about (best word
    overlap with the sentence and the one before it; never a guess from a lone outlet). A credit it
    can't place is left alone. -> (text, [(aggregator, outlet)])."""
    if not text or not items or not any(a in text for a in AGGREGATORS):
        return text, []
    sents = re.split(r"(?<=[.!?])\s+", text)
    fixed = []
    for k, sent in enumerate(sents):
        for agg in AGGREGATORS:
            if agg not in sent:
                continue
            ctx = _words(sent) | (_words(sents[k - 1]) if k else set())
            scored = sorted(((len(ctx & i["words"]), i["outlet"]) for i in items if i["agg"] == agg), reverse=True)
            best = None
            if scored and scored[0][0] >= 2 and (len(scored) == 1 or scored[0][0] > scored[1][0]
                                                 or scored[0][1] == scored[1][1]):
                best = scored[0][1]               # a lone mapped outlet is NOT assumed: 12-22's credit was another site
            if not best or best.lower() in sent.lower():
                continue                                  # "Techmeme linked to Bloomberg's report": leave it
            sent = re.sub(rf"\b{re.escape(agg)}\b", best, sent)
            fixed.append((agg, best))
        sents[k] = sent
    out = " ".join(sents)
    out = re.sub(r"\b(\w[\w .'-]*?) and \1 both report\b", r"\1 reports", out)
    return out, fixed


# ---------- the diligence question in the spoken episode (weekly review 12-25, #4) ----------

DILIGENCE_LEAD = "A question worth asking in diligence this week:"


_GENERIC = {"model", "models", "product", "products", "company", "companies", "tomorrow", "week", "break", "breaks",
            "best", "worth", "asking", "diligence", "what", "your", "their", "would", "could", "does", "have", "more",
            "than", "when", "which", "where", "whose", "being", "other", "stack", "agent", "agents"}


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s", "d", "e"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def bare_question(q: str) -> str:
    """The diligence question without its written lead ('A question worth asking in diligence this week:')."""
    return re.sub(r"^\W*(?:a|the)?\s*(?:one )?question worth asking in diligence(?: this week)?\s*[:.\-]*\s*", "",
                  (q or "").strip(), flags=re.I).strip()


def _content(s: str) -> set:
    """Stems of the content words of S (generic words out), for matching a question to what was said."""
    return {_stem(w) for w in re.findall(r"[a-z0-9$%]{3,}", (s or "").lower()) if w not in _STOPW and w not in _GENERIC}


def question_ties(question: str, texts: list, need: int = 2) -> bool:
    """True when the question shares at least NEED content words with one spoken story or quick-hit text, i.e. it
    refers to something the episode actually said (12-25: the close asked about a provider gating its best model; the
    episode never reached that story)."""
    q = _content(question)
    return bool(q) and any(len(q & _content(t)) >= min(need, len(q)) for t in texts)


def prefer_tied(items: list, question: str, keep: int) -> list:
    """ITEMS (quick-hit lines), at most KEEP, in their own order, but with the ones the question refers to (two or more
    shared content words) taking the places first, so the episode reaches the story its close asks about."""
    q = _content(question)
    score = [len(q & _content(t)) if len(q & _content(t)) >= 2 else 0 for t in items]
    chosen = sorted(sorted(range(len(items)), key=lambda i: (-score[i], i))[:keep])
    return [items[i] for i in chosen]


def drop_question(text: str, question: str) -> str:
    """TEXT without the sentences that restate QUESTION (used when the question refers to a story not spoken)."""
    q = _content(question)
    keep = [s for s in re.split(r"(?<=[.!?])\s+", text or "") if len(q & _content(s)) < max(2, int(len(q) * 0.6))]
    return " ".join(keep).strip()


_DATE_RE = re.compile(r"^(?P<wd>Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]* (?P<mon>[A-Z][a-z]{2}) (?P<d>\d{1,2})(?:, (?P<y>\d{4}))?$")
_WD = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday", "Fri": "Friday", "Sat": "Saturday",
       "Sun": "Sunday"}
_MON = {"Jan": "January", "Feb": "February", "Mar": "March", "Apr": "April", "May": "May", "Jun": "June",
        "Jul": "July", "Aug": "August", "Sep": "September", "Oct": "October", "Nov": "November", "Dec": "December"}


def spoken_date(stamp: str) -> str:
    """'Fri Dec 18' -> 'Friday, December 18' ('Mon Sep 14, 2026' -> 'Monday, September 14, 2026'); '' if not a stamp."""
    m = _DATE_RE.match((stamp or "").strip())
    if not m or m.group("mon") not in _MON:
        return ""
    return f"{_WD[m.group('wd')]}, {_MON[m.group('mon')]} {m.group('d')}" + (f", {m.group('y')}" if m.group("y") else "")


def ensure_date(text: str, stamp: str) -> str:
    """A story whose source is 48+ hours old says so aloud (12-20 ran a September piece undated). Left alone when the
    section already gives the date (month and day, or the weekday of the stamp); otherwise one plain sentence goes in
    after the second sentence (the first is the signpost)."""
    when = spoken_date(stamp)
    if not text or not when:
        return text
    wd, md_ = when.split(", ", 1)[0], when.split(", ", 1)[1].split(",")[0]
    mon, day = md_.rsplit(" ", 1)
    if re.search(rf"\b(?:{mon[:3]}\w*\.? {day}\b|{day} {mon[:3]}\w*)", text, re.I) or \
            re.search(rf"\b(?:last|on|this past) {wd}\b", text, re.I):
        return text
    sents = sentences(text)
    off = 0
    for sent in sents[:min(2, len(sents))]:
        off = text.index(sent, off) + len(sent)
    return f"{text[:off]} That source is from {when}.{text[off:]}"
