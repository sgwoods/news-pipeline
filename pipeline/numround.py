"""Repeated figures in the spoken script, said shorter after the first time (weekly critic 12-19, 6B).

Listeners heard the same long figure again and again: "three hundred eighty five repositories" four times (12-16),
"four hundred billion dollars" three times (12-19). The written script (briefings/<day>.script.md) and the written
edition keep every figure exact; this pass runs on the written-form parts right before speech.spoken() expands the
figures, so only the voice says the shorter form.

Within one scope (each "Story N" of the briefing is its own scope; the cold open, intro, quick hits and close share
one; a deep dive is one scope), a figure is the same figure when its value and unit match: "$400B" and "$400
billion", "385 repositories" and "385 repositories".

  - first mention: exact, always.
  - later mentions of a figure with 3+ significant digits: rounded to one significant figure (two when one would be
    off by more than 10%), with "nearly" (rounded up) or "more than" (rounded down): "385 repositories" ->
    "nearly 400 repositories", "$1.25B" -> "nearly $1.3B". After "a"/"an": "a roughly $400M round".
  - a round dollar figure ("$45B", 1-2 significant digits) is left alone unless the episode says it 3+ times; then a
    later mention in its scope drops the currency ("Oracle's $45B of customer hardware" -> "Oracle's 45 billion of
    ...", spoken "forty-five billion of"), and after "the"/"that"/"this" it becomes "that 45 billion". Not when it
    is used as an adjective ("the $5B loan") or carries ARR/MRR ("$50M ARR", see speech.recurring).

The metric (figure_repeats) counts, per scope, the mentions of a figure beyond its first still said exactly and
unhedged: the number the critic heard ("x4").

Never touched: Steven's takes (his words), anything inside quotation marks, a figure already hedged ("about",
"nearly", "more than", "up to", ...) or given as a range or a rate, percentages, years, dates and versions (the
patterns below never match them), and prices without a scale ("$7.50 per hour"). No model is called. Runs in
pronauto.rounded(), which finalize() calls for the briefing and the deep dive; audio.round_repeats: false turns it
off.
"""
from __future__ import annotations

import math
import re
from decimal import ROUND_HALF_UP, Decimal

NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_CUR = r"US\$|C\$|CA\$|\$|€|£|¥"
_SCALE = {"k": 3, "K": 3, "thousand": 3, "m": 6, "M": 6, "mn": 6, "million": 6, "b": 9, "B": 9, "bn": 9,
          "billion": 9, "t": 12, "T": 12, "tn": 12, "trillion": 12}
_SUF = r"thousand|million|billion|trillion|bn|mn|tn|[kKmMbBtT]"
MONEY = re.compile(rf"(?<![\w$.,])({_CUR})\s?({NUM})(?:(\s?)({_SUF})\b)?(?!\s?(?:[/%]|[–-]\s?[$€£\d]|to\s+[$€£\d]))")
_UNITS = r"GW|MW|kW|TWh|GWh|MWh|GB|TB|PB|MB"
COUNT = re.compile(rf"(?<![\w$.,€£¥/-])({NUM})(?:(\s)(thousand|million|billion))?\s+({_UNITS}|[a-z][a-z-]*[a-z])\b"
                   r"(?!\s?%)")
# lowercase words after a number that are not what it counts
NOT_COUNTED = {"percent", "per", "times", "of", "in", "to", "and", "or", "from", "for", "a", "an", "the", "on", "at",
               "by", "with", "as", "is", "was", "were", "are", "be", "this", "that", "into", "over", "than", "after",
               "before", "but", "so", "if", "when", "which", "it", "its", "their", "more", "less", "points", "point",
               "out", "minutes", "seconds", "hours", "days", "weeks", "months", "years", "year", "day", "week",
               "month", "am", "pm", "and-a-half", "or-so", "plus", "up", "down", "alone", "each", "apiece", "while",
               "since", "until", "have", "has", "had", "will", "would", "could", "can", "may", "not", "already"}
HEDGE = re.compile(r"(?:\b(?:about|nearly|almost|roughly|around|approximately|over|under|some|just|only|exactly|"
                   r"precisely|least|most|than|between|another|extra|additional)|~|≈)\s*$", re.I)
_QUOTE = re.compile(r"[\"“][^\"”\n]*[\"”]|(?<![\w’'])[‘'](?=\w)[^\n]{1,160}?[’'](?!\w)")
_DET = re.compile(r"\b(the|a|an|that|this|The|A|An|That|This)\s+$")
_STORY = re.compile(r"^Story \d+$")


def _is_take(name: str) -> bool:
    n = str(name or "").lower()
    return n.startswith("take") or n == "steven_take"


def scope(name: str) -> str:
    """Each briefing story is its own scope; everything else in an episode (frame sections, a dive's beats) is one."""
    return name if _STORY.match(str(name or "")) else "episode"


def _sig(digits: str) -> int:
    d = digits.replace(",", "")
    if "." in d:
        return len(d.replace(".", "").lstrip("0"))
    return len(d.strip("0") or "0") if d.strip("0") else 1


def _round(digits: str):
    """'385' -> Decimal('400'), '1.25' -> Decimal('1.3'); None when rounding wouldn't make it shorter."""
    v = Decimal(digits.replace(",", ""))
    if v <= 0 or _sig(digits) < 3:
        return None
    mag = math.floor(math.log10(v))
    for keep in (1, 2):
        q = Decimal(1).scaleb(mag - keep + 1)
        r = (v / q).quantize(Decimal(1), rounding=ROUND_HALF_UP) * q
        if r != v and abs(r - v) / v <= Decimal("0.05"):
            return r
    return None


def _fmt(r: Decimal, had_commas: bool) -> str:
    r = r.normalize()
    if r == r.to_integral_value():
        n = int(r)
        return f"{n:,}" if n >= 1000 and (had_commas or n >= 10000) else str(n)
    return format(r, "f")


def _value(cur: str, digits: str, suf: str) -> tuple:
    return (cur, Decimal(digits.replace(",", "")).scaleb(_SCALE.get(suf or "", 0)).normalize())


def _mentions(text: str) -> list:
    """[(start, end, key, kind, match)] for the figures in TEXT outside quotation marks, in order."""
    quoted = [m.span() for m in _QUOTE.finditer(text)]
    inq = lambda i: any(a <= i < b for a, b in quoted)  # noqa: E731
    out, taken = [], []
    for m in MONEY.finditer(text):
        if inq(m.start()):
            continue
        out.append((m.start(), m.end(), ("money",) + _value(m.group(1), m.group(2), m.group(4)), "money", m))
        taken.append(m.span())
    for m in COUNT.finditer(text):
        noun = m.group(4)
        if inq(m.start()) or noun.lower() in NOT_COUNTED or any(a <= m.start() < b for a, b in taken):
            continue
        d = m.group(1).replace(",", "")
        if re.fullmatch(r"(?:19|20)\d\d", d) and not m.group(3):
            continue                                       # a year ("2031 revenue")
        out.append((m.start(), m.end(), ("count", noun.lower().rstrip("s")) + _value("", m.group(1), m.group(3)),
                    "count", m))
    return sorted(out, key=lambda x: x[0])


def _counts(parts: list) -> dict:
    n = {}
    for name, text in parts:
        if _is_take(name):
            continue
        for *_, key, _k, _m in _mentions(text or ""):
            n[key] = n.get(key, 0) + 1
    return n


def shorten(parts: list) -> tuple:
    """-> (parts with repeated figures shortened, [(section, before, after)]). Takes and quotes untouched."""
    totals = _counts(parts)
    seen, out, changes = {}, [], []
    for name, text in parts:
        if _is_take(name) or not text:
            out.append((name, text))
            continue
        sc, edits = scope(name), []
        for start, end, key, kind, m in _mentions(text):
            k = (sc, key)
            seen[k] = seen.get(k, 0) + 1
            if seen[k] == 1 or HEDGE.search(text[:start]):
                continue
            new = _shorter(text, start, end, kind, m, totals.get(key, 0))
            if new:
                edits.append(new)
        changes += [(name, text[a:b], rep) for a, b, rep in edits]
        for a, b, rep in reversed(edits):
            text = text[:a] + rep + text[b:]
        out.append((name, text))
    return out, changes


def _shorter(text: str, start: int, end: int, kind: str, m, total: int):
    """(from, to, replacement) for one later mention, or None to leave it exact."""
    digits = m.group(2) if kind == "money" else m.group(1)
    det = _DET.search(text[:start])
    if kind == "money" and not m.group(4) and "." in digits:
        return None                                       # a price ("$7.50", "$4.15 per hour") stays exact
    r = _round(digits)
    if r is not None:
        fig = _fmt(r, "," in digits)
        hedge = "nearly" if r > Decimal(digits.replace(",", "")) else "more than"
        a = start
        if det and det.group(1).lower() in ("a", "an"):
            a, hedge = det.start(), ("A" if det.group(1)[0].isupper() else "a") + " roughly"
        if kind == "money":
            return a, end, f"{hedge} {m.group(1)}{fig}{m.group(3) or ''}{m.group(4) or ''}"
        return a, end, f"{hedge} {fig}{m.group(2) or ''}{m.group(3) or ''} {m.group(4)}"
    if kind == "money" and total >= 3 and m.group(4) and m.group(1) in ("$", "US$") and not _adjectival(text[end:]) \
            and not re.match(r"\s+(?:in\s+)?[AM]RR\b", text[end:]):          # "$50M ARR" stays (speech.recurring)
        scale = {3: "thousand", 6: "million", 9: "billion", 12: "trillion"}[_SCALE[m.group(4)]]
        if det and det.group(1).lower() in ("the", "that", "this"):
            that = "That" if det.group(1)[0].isupper() else "that"
            return det.start(), end, f"{that} {m.group(2)} {scale}"
        return start, end, f"{m.group(2)} {scale}"
    return None


def _adjectival(after: str) -> bool:
    m = re.match(r"\s+([a-z][\w-]*)", after)
    return bool(m) and m.group(1) not in NOT_COUNTED and m.group(1) not in ("in", "a", "an", "last", "this")


def figure_repeats(parts: list) -> dict:
    """The repetition metric: per scope, every mention of a figure beyond its first that is still said exactly the
    same way. -> {"repeats": n, "worst": (figure, times)}. Takes are not counted."""
    said = {}
    for name, text in parts:
        if _is_take(name):
            continue
        for s, _e, key, _k, m in _mentions(text or ""):
            if not HEDGE.search(text[:s]):
                said.setdefault((scope(name), key), []).append(m.group(0))
    rep, worst = 0, ("", 0)
    for forms in said.values():
        n = len(forms)
        if n > 1:
            rep += n - 1
            if n > worst[1]:
                worst = (forms[0], n)
    return {"repeats": rep, "worst": worst}
