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
                         r"(?:Like everything here, this briefing is written and read by AI, from public sources\.|"
                         r"It is written and read by AI, from public sources\.)|^On today's AI Briefing\.\s*")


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
