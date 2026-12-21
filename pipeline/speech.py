"""The speech layer: turn the written audio script into what the voice says, deterministically.

The written script (briefings/<day>.script.md) is the source of truth and stays readable: figures keep
their written form ("$20B", "22%", "GPT-6.1"). Right before synthesis this module produces the spoken
form, without any model:

  expand()     money, percentages, units, ranges, multipliers, versions and a few abbreviations -> words
  pronounce()  names and terms from pronunciations.yaml -> respellings the voice gets right
  spoken()     both, in that order

The spoken form is saved next to the MP3 as briefings/<day>.spoken.txt so every word the voice said can
be checked against the script. Nothing here touches the written briefing or the email.
"""
from __future__ import annotations

import re
from pathlib import Path

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
SCALES = [(10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")]
SUFFIX = {"k": "thousand", "K": "thousand", "m": "million", "M": "million", "mn": "million", "b": "billion",
          "B": "billion", "bn": "billion", "t": "trillion", "T": "trillion", "tn": "trillion",
          "thousand": "thousand", "million": "million", "billion": "billion", "trillion": "trillion"}
CURRENCY = {"$": "dollars", "US$": "US dollars", "C$": "Canadian dollars", "CA$": "Canadian dollars", "€": "euros",
            "£": "pounds", "¥": "yen"}
UNITS = {"GW": "gigawatts", "MW": "megawatts", "kW": "kilowatts", "TWh": "terawatt hours", "GWh": "gigawatt hours",
         "MWh": "megawatt hours", "GB": "gigabytes", "TB": "terabytes", "PB": "petabytes", "MB": "megabytes",
         "ms": "milliseconds", "km": "kilometres", "nm": "nanometre"}
ABBREV = {"SOTA": "state of the art", "YoY": "year over year", "QoQ": "quarter over quarter", "e.g.": "for example",
          "i.e.": "that is", "vs.": "versus", "vs": "versus", "approx.": "about", "~": "about ", "≈": "about ",
          "&": "and", "w/": "with"}


def int_words(n: int) -> str:
    if n < 0:
        return "minus " + int_words(-n)
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (" " + int_words(n % 100) if n % 100 else "")
    for size, word in SCALES:
        if n >= size:
            head, rest = divmod(n, size)
            return int_words(head) + " " + word + (" " + int_words(rest) if rest else "")
    return str(n)


def num_words(s: str) -> str:
    """'1,300' -> 'one thousand three hundred'; '1.3' -> 'one point three'; '0.72' -> 'zero point seven two'."""
    s = s.replace(",", "")
    if "." in s:
        whole, frac = s.split(".", 1)
        return int_words(int(whole or 0)) + " point " + " ".join(ONES[int(d)] for d in frac if d.isdigit())
    return int_words(int(s)) if s.isdigit() else s


_ORD = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth",
        "twelve": "twelfth"}


def ordinal_words(n: int) -> str:
    """25 -> 'twenty-fifth', 3 -> 'third', 20 -> 'twentieth', -6 -> 'minus sixth' (for powers: 'ten to the ...')."""
    w = int_words(n)
    head, sep, last = w.rpartition("-") if "-" in w.split()[-1] else w.rpartition(" ")
    if last in _ORD:
        last = _ORD[last]
    elif last.endswith("y"):
        last = last[:-1] + "ieth"
    else:
        last += "th"
    return head + sep + last


def year_words(y: int) -> str:
    if 2000 <= y <= 2009:
        return int_words(y)
    hi, lo = divmod(y, 100)
    return int_words(hi) + " " + (("oh " + ONES[lo]) if 0 < lo < 10 else int_words(lo) if lo else "hundred")


NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"     # 11-04: "\d[\d,]*" ate the comma after "53," (lost pauses)
END = r"(?![\w]|\.\d)"
_SUF = r"(thousand|million|billion|trillion|bn|mn|tn|[kKmMbBtT])\b"
_MONEY = re.compile(r"(?<![\w$])(US\$|C\$|CA\$|\$|€|£|¥)\s?(" + NUM + r")(?:\s?" + _SUF + r")?"
                    r"(?:\s?(?:–|-|to)\s?(?:US\$|C\$|\$|€|£)?(" + NUM + r")(?:\s?" + _SUF + r")?)?")
_PCT = re.compile(r"(" + NUM + r")(?:\s?(?:–|-|to)\s?(" + NUM + r"))?\s?%")
_MULT = re.compile(r"(?<![\w.])(" + NUM + r")\s?[x×](?![\w])")
_UNIT = re.compile(r"(?<![\w.])(" + NUM + r")\s?(" + "|".join(sorted(UNITS, key=len, reverse=True)) + r")\b")
_SCALED = re.compile(r"(?<![\w.$])(" + NUM + r")\s?(bn|mn|tn|[BMKT])\b")
_VERSION = re.compile(r"\b([A-Z][A-Za-z]*)-(\d+(?:\.\d+)*)([a-z]?)\b")      # GPT-6.1, GLM-5.3
_DOTTED = re.compile(r"(?<![\d.])(\d+)\.(\d+)(?=\s?(?:[A-Z][a-z]|Pro|Max|Flash|Ultra|Mini|Sol|Astra|Argon)\b)")
_YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
_RANGE = re.compile(r"(?<![\w.])(" + NUM + r")\s?[–-]\s?(" + NUM + r")(?![\w%]|\.\d)")
_PLAIN = re.compile(r"(?<![\w.])(" + NUM + r")" + END)


NOT_NOUN = {"of", "in", "for", "to", "and", "or", "from", "per", "a", "an", "the", "on", "at", "by", "with", "as",
            "is", "was", "were", "are", "be", "been", "this", "that", "last", "each", "into", "over", "than", "since",
            "after", "before", "while", "but", "so", "if", "when", "which", "who", "it", "its", "they", "their",
            "annualized", "annually", "total", "more", "less", "worth", "according", "reportedly", "apiece",
            "combined", "earlier", "later", "already", "now", "next", "up", "down", "plus", "or", "nor", "yet",
            "has", "had", "have", "will", "would", "could", "may", "might", "can", "should", "not", "only", "just",
            "last", "this", "then", "there", "here", "about", "against", "under", "above", "below", "through"}


def _adjectival(after: str) -> bool:
    """True when the figure modifies the next word ("$5B loan", "8 GW campus")."""
    m = re.match(r"\s+([A-Za-z][\w-]*)", after)
    if not m:
        return False
    w = m.group(1)
    if w.lower() in NOT_NOUN:
        return False
    return w[0].islower() or w in ("Series",)


def _under_a_dollar(a: str) -> bool:
    """'0.105', '.6', '0.60': a dollar amount written with a fraction and nothing before the point but zero."""
    whole, _, frac = a.replace(",", "").partition(".")
    return bool(frac) and frac.isdigit() and whole in ("", "0") and int(frac) > 0


def _cents(a: str) -> str:
    """'0.105' -> 'ten point five', '0.60' -> 'sixty', '0.005' -> 'zero point five': the amount in cents, in words.
    12-18: "$0.105 per million tokens" was read "zero point one zero five dollars", four times."""
    frac = a.replace(",", "").partition(".")[2].ljust(2, "0")
    whole, rest = frac[:2], frac[2:].rstrip("0")
    return num_words(str(int(whole)) + ("." + rest if rest else ""))


# 12-17: "$600M ARR" was read "six hundred million dollars Ay R R": a recurring-revenue figure after an amount is
# said in words. ARR on its own ("the ARR figures") is left to pronunciations.yaml, said as letters.
_RECURRING = {"ARR": "annual recurring revenue", "MRR": "monthly recurring revenue"}
_AMOUNT_RR = re.compile(r"((?:US\$|C\$|CA\$|\$|€|£|¥)\s?" + NUM + r"(?:\s?" + _SUF + r")?)\s+(?:in\s+)?(ARR|MRR)(?![\w'’-])")


def recurring(text: str) -> str:
    """'$600M ARR' -> '$600M in annual recurring revenue' (also '$50M in ARR', MRR); the amount is expanded later."""
    return _AMOUNT_RR.sub(lambda m: f"{m.group(1)} in {_RECURRING[m.group(3)]}", text)


def _money(m: re.Match) -> str:
    cur, a, sa, b, sb = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
    unit = CURRENCY.get(cur, "dollars")
    sa = SUFFIX.get(sa or "", "")
    sb = SUFFIX.get(sb or "", "") or sa
    if b and not sa and unit == "dollars" and _under_a_dollar(a) and _under_a_dollar(b):
        return f"{_cents(a)} to {_cents(b)} cents"                       # "$0.105 to $0.60" (12-18)
    if b:
        left = num_words(a) + (" " + sa if sa and sa != sb else "")
        return f"{left} to {num_words(b)}{' ' + sb if sb else ''} {unit}"
    if not sa and unit == "dollars" and _under_a_dollar(a) and len(a.split(".")[1]) != 2:
        c = _cents(a)                                                  # $0.105 -> ten point five cents (12-18)
        return f"{c} cent" if c == "one" else f"{c} cents"
    if not sa and "." in a and len(a.split(".")[1]) == 2:              # $0.72, $3.26 -> dollars and cents
        d, c = a.replace(",", "").split(".")
        dollars = int(d or 0)
        if dollars == 0:
            return f"{int_words(int(c))} cent{'' if int(c) == 1 else 's'}"
        unit = unit.rstrip("s") if dollars == 1 else unit                 # "one dollar twenty", not "one dollars"
        return f"{int_words(dollars)} {unit} {int_words(int(c))}" if int(c) else f"{int_words(dollars)} {unit}"
    if not sa and a.replace(",", "") == "1":
        unit = unit.rstrip("s")
    if _adjectival(m.string[m.end():]):
        unit = unit.rstrip("s")
    return f"{num_words(a)}{' ' + sa if sa else ''} {unit}"


def expand(text: str) -> str:
    t = text
    for k in ("e.g.", "i.e.", "vs.", "approx.", "w/"):
        t = t.replace(k, ABBREV[k])
    t = re.sub(r"(?<=\s)~|^~", "about ", t)
    t = t.replace("≈", "about ").replace(" & ", " and ")
    t = re.sub(r"\bSOTA\b", "state of the art", t)
    t = re.sub(r"\bYoY\b", "year over year", t)
    t = re.sub(r"\bQoQ\b", "quarter over quarter", t)
    t = re.sub(r"\bvs\b", "versus", t)
    t = re.sub(r"(?<![\w&])#(\d+)\b", lambda m: "number " + num_words(m.group(1)), t)
    t = re.sub(r"\bpass@(\d+)\b", lambda m: "pass at " + num_words(m.group(1)), t)
    t = re.sub(r"\b[Qq]([1-4])\b", lambda m: "Q " + ONES[int(m.group(1))], t)
    # OpenAI's letter-o models (Steven, 2026-11-04: "4o as 4-oh across the board"): GPT-4o -> four-oh, o3 -> oh three
    t = re.sub(r"(?<![\w.])(\d+)o(?![\w])", lambda m: num_words(m.group(1)) + "-oh", t)
    t = re.sub(r"(?<![\w.])o(\d+)(?![\w.])", lambda m: "oh " + num_words(m.group(1)), t)
    # two to four capitals glued to a number: chips and parts are spelled, then the number ("GB300", "MI300X", "B200s")
    t = re.sub(r"(?<![\w.])([A-Z]{2,4})(\d+)([A-Z]?)(s?)(?![\w])",
               lambda m: " ".join(m.group(1)) + " " + num_words(m.group(2)) + (" " + m.group(3) if m.group(3) else "")
               + m.group(4), t)
    # a single capital glued to a version number ("K3.1", "R1", "H100") is said as letter + number, not "Kthree"
    t = re.sub(r"(?<![\w.])([A-Z])(\d+(?:\.\d+)?)(s?)(?![\w]|\.\d)",
               lambda m: f"{m.group(1)} {num_words(m.group(2))}{m.group(3)}", t)
    t = re.sub(r"([?!])\.(?=\s|$)", r"\1", t)             # "...the Patches?." (a title ending a sentence)
    t = t.replace("and/or", "and or")
    t = re.sub(r"\best\.(?=\)|\s|$)", "estimate", t)
    # model sizes "74B-A9B" (total / active parameters)
    t = re.sub(r"(?<![\w.])(" + NUM + r")\s?B-A(" + NUM + r")\s?B\b",
               lambda m: f"{num_words(m.group(1))} billion total, {num_words(m.group(2))} billion active", t)
    # multiplier ranges "4x-12x", "3–7x"
    t = re.sub(r"(?<![\w.])(" + NUM + r")\s?[x×]?\s?[–-]\s?(" + NUM + r")\s?[x×](?![\w])",
               lambda m: f"{num_words(m.group(1))} to {num_words(m.group(2))} times", t)
    # per-unit rates "$1.3B/mo", "$20/month", "/yr", "/task"
    rates = {"mo": "a month", "month": "a month", "yr": "a year", "year": "a year", "wk": "a week", "week": "a week",
             "day": "a day", "hr": "an hour", "hour": "an hour", "task": "per task", "user": "per user", "seat": "per seat"}
    t = re.sub(r"/(mo|month|yr|year|wk|week|day|hr|hour|task|user|seat)\b", lambda m: " " + rates[m.group(1)], t)
    # token pricing "$2/$10 per million tokens": input, then output
    t = re.sub(r"([$€£]" + NUM + r"(?:\s?[kKmMbB])?)\s?/\s?([$€£]" + NUM + r"(?:\s?[kKmMbB])?)(?=\s+(?:per|a|/)\s*(?:1M|M|million|1,000,000|thousand|1K|K)?\s*(?:input\s+|output\s+)?tokens)",
               lambda m: f"{m.group(1)} for input and {m.group(2)} for output", t)
    t = gaps(t)
    t = recurring(t)
    t = _MONEY.sub(_money, t)
    t = _PCT.sub(lambda m: (num_words(m.group(1)) + " to " + num_words(m.group(2)) if m.group(2)
                            else num_words(m.group(1))) + " percent", t)
    t = _MULT.sub(lambda m: num_words(m.group(1)) + " times", t)
    t = _UNIT.sub(lambda m: num_words(m.group(1)) + " " + (UNITS[m.group(2)].rstrip("s") if _adjectival(m.string[m.end():])
                                                             else UNITS[m.group(2)]), t)
    t = re.sub(r"\bGW\b(?=-)", "gigawatt", t)          # a bare GW left after the figures ("GW-scale")
    t = re.sub(r"\bGW\b", "gigawatts", t)
    t = _SCALED.sub(lambda m: num_words(m.group(1)) + " " + SUFFIX[m.group(2)], t)
    t = _VERSION.sub(lambda m: m.group(1) + " " + " point ".join(int_words(int(x)) for x in m.group(2).split("."))
                     + (" " + m.group(3) if m.group(3) else ""), t)
    t = _DOTTED.sub(lambda m: int_words(int(m.group(1))) + " point " + " ".join(ONES[int(d)] for d in m.group(2)), t)
    t = _YEAR.sub(lambda m: year_words(int(m.group(1))), t)
    t = _RANGE.sub(lambda m: num_words(m.group(1)) + " to " + num_words(m.group(2)), t)
    t = _PLAIN.sub(lambda m: num_words(m.group(1)), t)
    t = re.sub(r"(dollars?|euros?|pounds?|cents?|percent)\s?/\s?", r"\1 and ", t)
    t = drop_usd(t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t


# 12-15 (critic 12-12 #6): tokens the voice read raw. Letters said one by one, with spaces (hyphens were misread).
SPELL = {"VLA": "V L A", "VAM": "V A M", "VLM": "V L M"}
EXPAND = {"WER": "word error rate"}


def gaps(t: str) -> str:
    """The normaliser gaps the 12-12 critic heard, before the figures are expanded: powers ('10^25 FLOP' -> 'ten to
    the twenty-fifth FLOP'), unit compounds ('8-GW Monarch campus' -> 'eight-gigawatt'), 4D, R&D, WER, VLA and
    'USD' after an amount already in dollars."""
    t = re.sub(r"(?<![\w.])(" + NUM + r")\s?\^\s?(-?\d+)\b",
               lambda m: f"{num_words(m.group(1))} to the {ordinal_words(int(m.group(2)))}", t)
    t = re.sub(r"(?<![\w.])(" + NUM + r")-(" + "|".join(sorted(UNITS, key=len, reverse=True)) + r")\b",
               lambda m: f"{num_words(m.group(1))}-{UNITS[m.group(2)].rstrip('s')}", t)
    t = re.sub(r"(?<![\w.])([1-9])D\b", lambda m: f"{ONES[int(m.group(1))]} D", t)          # 4D, 3D
    t = re.sub(r"(?<![\w&])([A-Z])&([A-Z])(?![\w&])", r"\1 and \2", t)                     # R&D, M&A, Q&A
    t = re.sub(r"(?<=\w)-versus-(?=\w)", " versus ", t)                                 # "VAM-versus-VLA framing"
    for k, v in EXPAND.items():
        t = re.sub(rf"\b{k}(s?)\b", lambda m, v=v: v + m.group(1), t)
    for k, v in SPELL.items():
        t = re.sub(rf"\b{k}(s?)\b", lambda m, v=v: v + m.group(1), t)
    return t


def drop_usd(t: str) -> str:
    """'two hundred fifty million dollars USD' -> '... dollars' (the currency said twice)."""
    return re.sub(r"\b(dollars?)\s+(?:USD|US dollars?)\b", r"\1", t)


_ELLIPSIS = re.compile(r"\s*(?:\.{3,}|…+)\s*")


def tidy(text: str) -> str:
    """Typed text (Steven's takes, 12-10: read in lowercase with a trailing '...') made ready for the voice: an
    ellipsis becomes a comma, or a full stop at the end or before a capital; a lowercase word right after a sentence
    end gets its capital ('iPhone', 'eBay' and anything else with a capital inside is left alone); a lone 'i' is
    'I'. The start of the text is left as it is (a take always follows its spoken lead-in, "Here's Steven's take.").
    Line breaks are kept (they are paragraph pauses)."""
    def ell(m):
        after = m.string[m.end():m.end() + 1]
        if not after or after == "\n":
            return "."
        return ". " if after.isupper() else ", "
    t = _ELLIPSIS.sub(ell, text)
    t = re.sub(r"(?<![\w'’.-])i(?=(?:['’](?:m|d|ll|ve))?\b(?![.'’-]))", "I", t)
    def cap(m):
        if re.search(r"(?:\b[A-Za-z]\.){2,}$", m.string[:m.start()]):     # "a U.S. model" is mid-sentence
            return m.group(0)
        return m.group(1) + m.group(2)[0].upper() + m.group(2)[1:]
    t = re.sub(r"(?<=[.!?])(\s+)([a-z][a-z'’]*)(?=[\s,;:.!?]|$)", cap, t)
    return t


# ---------- pronunciation ----------

def load_table(root: Path) -> dict:
    """pronunciations.yaml: {"Andrew Ng": "Andrew Eng", "LeCun": "Luh-Koon", ...} (hand-edited, longest match wins)."""
    import yaml
    p = root / "pronunciations.yaml"
    d = (yaml.safe_load(p.read_text("utf-8")) if p.exists() else None) or {}
    return {str(k): str(v) for k, v in d.items() if k and v}


_PHONEME_MARKUP = re.compile(r"\[[^\[\]]*\]\(/[^)]*/\)")        # [Hwang](/hwɑŋ/): Kokoro's inline phonemes


def _outside_markup(text: str, pat: str, repl: str) -> tuple:
    """re.sub(pat, repl) on the text outside [word](/phonemes/) markup only. -> (text, replaced?)"""
    out, last, hit = [], 0, False
    for m in list(_PHONEME_MARKUP.finditer(text)) + [None]:
        seg = text[last: m.start() if m else len(text)]
        new = re.sub(pat, lambda _m: repl, seg)
        hit = hit or new != seg
        out.append(new)
        if m:
            out.append(m.group(0))
            last = m.end()
    return "".join(out), hit


def pronounce(text: str, table: dict) -> tuple:
    """Longest entry first. Text already inside phoneme markup (written by the script, or by a longer entry such as
    "Marietje Schaake") is left alone, so a shorter entry ("Schaake") can't nest markup inside it (12-14)."""
    hits = []
    for k in sorted(table, key=len, reverse=True):
        pat = r"(?<![\w-])" + re.escape(k) + r"(?![\w]|-[A-Za-z])"     # "GPT-6.1" counts, "Ng-something" doesn't
        if re.search(pat, text):
            text, hit = _outside_markup(text, pat, table[k])
            if hit:
                hits.append(k)
    return text, hits


_GLUED = re.compile(r"\b([A-Z][a-z]{2,})(\d+(?:\.\d+)?)\b")      # 'Qwen3.8' -> 'Qwen 3.8' (10-27: heard "QN3, 8")


# Acronyms that start with A: the voice reads a lone "A" as the article ("a, M-D" for AMD; Steven, 2026-11-12), so
# 3-4 letter all-caps words beginning with A are spelled out with "Ay" unless the table or this list says otherwise.
# Never "AI": the voice reads it right, and "Ay-I" came out as "I.I." on 2026-11-16.
# 12-20 (critic 12-19): the bare "Ay" this rule wrote is not in misaki's lexicon, and Kokoro's espeak fallback reads it
# "eye" ("API" heard "I P I"); pronunciations.yaml moved to [Ay](/ˈA/) on 12-19, and so does this rule.
AY = "[Ay](/ˈA/)"
# Letter names as misaki says them (pronreview.letter_names), for a plural's last letter ("APIs" -> P [Is](/ˈIz/)).
LETTER_PH = {"A": "A", "B": "bi", "C": "si", "D": "di", "E": "i", "F": "ɛf", "G": "ʤi", "H": "Aʧ", "I": "I", "J": "ʤA",
             "K": "kA", "L": "ɛl", "M": "ɛm", "N": "ɛn", "O": "O", "P": "pi", "Q": "kju", "R": "ɑɹ", "S": "ɛs", "T": "ti",
             "U": "ju", "V": "vi", "W": "dʌbᵊlju", "X": "ɛks", "Y": "wI", "Z": "zi"}
_A_WORDS = {"ARM", "ASIC", "AWS", "ATM", "AMA", "APAC", "ANSI", "ARPA", "ASAP", "AAPL", "ACE", "ADA", "AIM", "ALL", "AND",
            "ANY", "APP", "ART", "ASK", "AXE", "AGM", "AOL", "AIR", "AREA"}
_A_ACRONYM = re.compile(r"(?<![\w'’-])A[A-Z0-9]{2,3}(?:s)?(?![\w'’])")   # 3-4 letters: "AI" itself reads fine (11-16: "Ay-I" came out as "I.I.")


def spell_a_acronyms(text: str, table: dict | None = None, phonemes: bool = False) -> str:
    """AMD -> [Ay](/ˈA/) M D, APIs -> [Ay](/ˈA/) P [Is](/ˈIz/): letters said one by one, the A as inline phonemes
    (a bare "Ay" is read "eye", 12-19) when `phonemes` is set, as every voicing path does; without it the plain
    "Ay M D" form (tests/test_listen.py pins it); words with a table entry
    (any case) and pronounceable ones in _A_WORDS are left to the table or the voice."""
    known = {k.upper() for k in (table or {})}

    def sub(m):
        w = m.group(0)
        base = w[:-1] if w.endswith("s") else w
        if base in known or base in _A_WORDS or w in known:
            return w
        if not phonemes:                                     # the old plain form ("Ay M D"), kept for callers that ask for it
            return "Ay " + " ".join(base[1:]) + ("s" if w.endswith("s") else "")
        toks = [AY] + list(base[1:])
        if w.endswith("s"):                                  # "APIs": the last letter's name plus its plural ending
            last = LETTER_PH.get(toks[-1]) if len(toks) > 1 else None
            toks[-1] = f"[{toks[-1]}s](/ˈ{last}{_plural(last)}/)" if last else toks[-1] + "s"
        return " ".join(toks)                                # spaces, like the table's entries: hyphens were misread
    return _A_ACRONYM.sub(sub, text)


def _plural(ps: str) -> str:
    """The same rule as pronreview.plural_ending: "Fs" -> s, "Xs"/"Ss"/"Hs" -> ɪz, otherwise z."""
    if ps.endswith(("s", "ʧ", "ks")):
        return "ɪz"
    return "s" if ps.endswith(("f", "t", "k", "p")) else "z"


def spoken(text: str, table: dict, phonemes: bool = False) -> str:
    """Pronounce first (so names like 'GPT-6.1 Sol' can have entries), then spell acronyms that start with A, then
    expand figures. A name glued to its version number is split first, so the table's entry for the name applies and
    the number is read as a number; a recurring-revenue figure ("$600M ARR") is put in words before the table's ARR
    entry can apply. `phonemes`: A-acronyms the table lacks get the letter A as [Ay](/ˈA/) (the voicing paths)."""
    return tidy(expand(spell_a_acronyms(pronounce(recurring(_GLUED.sub(r"\1 \2", text)), table)[0], table,
                                        phonemes)))


_ODD = re.compile(r"\b(?:[A-Za-z]+\d+[A-Za-z\d.]*|[A-Z]{4,}|[a-z]+[A-Z][A-Za-z]+)\b")


def lint(text: str, table: dict | None = None) -> list:
    """Tokens the voice is likely to garble after expansion (mixed letters and digits, long all-caps runs, camelCase
    brand names) that the pronunciation table doesn't cover. Logged before voicing, for pronunciations.yaml."""
    known = {k.lower() for k in (table or {})}
    out = []
    for m in _ODD.finditer(text or ""):
        w = m.group(0)
        if w.lower() not in known and w not in out:
            out.append(w)
    return out[:20]


def add_pronunciation(root: Path, word: str, said: str, note: str = "") -> str:
    """Append `word: said` to pronunciations.yaml (live content since 0.2.64: it applies from the next voicing and is
    committed with the run's archive commit). From the dashboard's Quality page (11-14). -> the line written."""
    import re
    word, said = word.strip(), said.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .'’&-]{0,40}", word) or not said or len(said) > 80 or "\n" in said:
        raise ValueError("word: letters, digits, spaces, dots, apostrophes; respelling: one line, under 80 characters")
    p = root / "pronunciations.yaml"
    text = p.read_text("utf-8") if p.exists() else ""
    table = load_table(root)
    if word in table:
        lines = text.splitlines()
        for i, ln in enumerate(lines):
            if ln.split(":", 1)[0].strip() == word:
                lines[i] = f'{word}: "{said}"' + (f"   # {note}" if note else "")
                p.write_text("\n".join(lines) + "\n", "utf-8")
                return lines[i]
    line = f'{word}: "{said}"' + (f"   # {note}" if note else "")
    if "# --- from the dashboard ---" not in text:
        text = text.rstrip("\n") + "\n\n# --- from the dashboard ---\n"
    p.write_text(text.rstrip("\n") + "\n" + line + "\n", "utf-8")
    return line
