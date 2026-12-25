"""The written edition's last deterministic pass (quality push 12-15, items 11 and 12): no model is called here.

    split_long(md)          sentences over 35 words split at a safe clause boundary ("; ", ", which is", ", while",
                            ", but", ": it ..."); what can't be split safely is left for tighten.py's model pass
    lint_links(md)          empty link text ("( via TAAFT - There's An AI For That)"), the same link or the same link
                            text twice in one bullet (12-06: six "The AI Prism" links), unlinked entries in a
                            Sources line: fixed or dropped; an In brief bullet left with no link is dropped
    enforce_cap(md, cap)    the 1,500-word cap (analysis.max_words), counted the way the scorecard counts it
                            (len(md.split())): In brief, then Worth knowing (lowest ranked first, never one the top
                            section cites), then Money and Open questions down to one each. Must read, the top
                            section and Recommended reading are never trimmed; whatever is still over is logged.
    must_diet(md, budget)   each Must read item: a boilerplate Agenda line goes, then optional fields (another lens,
                            Who they are, Our lean, the deciding question) while its analysis runs past
                            analysis.must_words (130) words (weekly critic 12-19, suggestion 8)
    finish(md, cap)         lint, the Must read diet, then the cap: run.py calls it on the final text, after the
                            fact and consistency checks, so the cap holds on what is saved.
    long_sentences(md)      (long, total) counted line by line, for the scorecard (pipeline/quality.py)
    link_problems(md)       what lint_links would fix, for the scorecard
"""
from __future__ import annotations

import re

LONG = 35                     # craft.LONG_SENT
MIN_PART = 8                  # a split leaves at least this many words on each side
TRIM = ("brief", "worth", "money", "open_questions")
FLOOR = {"brief": 0, "worth": 2, "money": 1, "open_questions": 1}   # worth 2: as editorial.fit keeps (Steven, 12-24 "go ahead")
SECTION = {"brief": "In brief", "worth": "Worth knowing", "money": "Money", "open_questions": "Open questions"}
TOP = ("Today in 30 seconds", "Top of mind")

_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]*)\)")
_SENT = re.compile(r"(?:(?<=[.!?])|(?<=[.!?]\*))\s+(?=[A-Z\"“(*])")     # ".* Next" ends an italic intro
_PREFIX = re.compile(r"^(\s*-\s+(?:\*\*[^*]+\*\*\s*)?|\*\*[^*]+:\*\*\s+|\*[^*]+:\*\s+)")
SUBJECT = {"it", "its", "they", "their", "we", "our", "this", "that", "these", "those", "there", "he", "she", "his",
           "her", "the", "a", "an", "some", "most", "others", "none", "each", "both", "one", "no"}
PRONOUN = {"it", "they", "we", "this", "that", "there", "he", "she", "its", "their"}
WHICH_VERB = ("means", "meant", "would", "could", "suggests", "puts", "leaves")   # verbs whose subject is the
#                                       whole clause before: "..., which means X" -> "That means X"; never "which is"


def words(s: str) -> int:
    """Words in a sentence, link text and URLs left out (tighten._words)."""
    return len(re.findall(r"[A-Za-z0-9'’-]+", _LINK.sub("", s)))


def _sections(lines: list) -> list:
    """Section name ('' before the first '## ') for each line."""
    out, cur = [], ""
    for ln in lines:
        if ln.startswith("## "):
            cur = ln[3:].strip()
        out.append(cur)
    return out


def _prose(line: str, section: str) -> bool:
    """A line of running prose: not a heading, byline, Sources line, In brief headline list, table or footer."""
    s = line.strip()
    if not s or s.startswith(("#", "|", "---", ">")) or section in ("In brief", "Sources"):
        return False
    if s.startswith("- **Sources:**") or s.startswith("**[") or (s.startswith("*") and not s.startswith(("**", "*Why"))):
        return False
    if s.startswith("**") and " · " in s:                       # a Must read byline
        return False
    return True


def _protected(s: str) -> list:
    """Character spans a split must not fall inside: links, quotations, parentheses."""
    spans = [m.span() for m in _LINK.finditer(s)]
    spans += [m.span() for m in re.finditer(r"\"[^\"]*\"|“[^”]*”|\([^()]*\)", s)]
    return spans


def _cap_first(rest: str) -> str | None:
    """'it reads as...' -> 'It reads as...'; None when the next word can't start a sentence safely (a digit, 'iPhone')."""
    m = re.match(r"([A-Za-z][A-Za-z'’-]*)", rest)
    if not m:
        return None
    w = m.group(1)
    if w[0].isupper():
        return rest
    if not re.fullmatch(r"[a-z'’-]+", w):                     # 'xAI', 'iPhone', 'eBay'
        return None
    return rest[0].upper() + rest[1:]


def _candidates(s: str) -> list:
    """[(left, right)] possible splits of one sentence."""
    spans = _protected(s)
    inside = lambda i: any(a <= i < b for a, b in spans)
    out = []
    for m in re.finditer(r"; |, which |, while |, but |: ", s):
        i = m.start()
        if inside(i):
            continue
        sep, left, rest = m.group(0), s[:i].rstrip(), s[m.end():]
        first = (re.match(r"[A-Za-z'’]+", rest) or [""])[0]
        if sep == ", which ":
            v = (re.match(r"(\w+) ", rest) or [None, ""])[1]
            if v not in WHICH_VERB or ", " in rest.rstrip(". "):    # the clause runs to the end of the sentence
                continue
            right = "That " + rest
        elif sep in (", while ", ", but "):
            if not (first[:1].isupper() or first.lower() in SUBJECT):
                continue
            right = ("But " + rest) if sep == ", but " else _cap_first(rest)
        elif sep == ": ":
            if first.lower() not in PRONOUN:
                continue
            right = _cap_first(rest)
        else:
            right = _cap_first(rest)
        if not right or not left or left[-1] in ",;:":
            continue
        out.append((left + ".", right))
    return out


def split_sentence(s: str) -> list:
    """One sentence -> one or more, each over LONG only when no safe boundary was found."""
    if words(s) <= LONG:
        return [s]
    best = None
    for left, right in _candidates(s):
        a, b = words(left), words(right)
        if a < MIN_PART or b < MIN_PART:
            continue
        if best is None or max(a, b) < best[0]:
            best = (max(a, b), left, right)
    if not best:
        return [s]
    return split_sentence(best[1]) + split_sentence(best[2])


def split_long(md: str) -> tuple:
    """-> (md, {"split": n, "left": [sentences still over LONG]})."""
    lines = md.splitlines()
    secs = _sections(lines)
    stats = {"split": 0, "left": []}
    for i, ln in enumerate(lines):
        if not _prose(ln, secs[i]):
            continue
        m = _PREFIX.match(ln)
        head, body = (ln[:m.end()], ln[m.end():]) if m else ("", ln)
        out = []
        for s in _SENT.split(body):
            parts = split_sentence(s)
            if len(parts) > 1:
                stats["split"] += 1
            stats["left"] += [p[:160] for p in parts if words(p) > LONG]
            out += parts
        new = head + " ".join(out)
        if new != ln:
            lines[i] = new
    return "\n".join(lines) + ("\n" if md.endswith("\n") else ""), stats


def long_sentences(md: str) -> tuple:
    """(sentences over LONG, sentences) in the prose lines, each line its own run of sentences: a byline or a
    headline with no full stop never merges with the next line (craft.sentences joins the whole text)."""
    lines = md.splitlines()
    secs = _sections(lines)
    n = long_ = 0
    for i, ln in enumerate(lines):
        if not _prose(ln, secs[i]):
            continue
        body = _PREFIX.sub("", ln, count=1)
        for s in _SENT.split(re.sub(r"[*_`]", "", body)):
            if words(s) >= 3:
                n += 1
                long_ += words(s) > LONG
    return long_, n


# ---------- links ----------

def _fix_line(line: str, in_brief: bool) -> tuple:
    """-> (line or None to drop it, [notes])."""
    notes = []
    links = []

    def keep(m):
        text, url = m.group(1).strip(), m.group(2).strip()
        if not text or not url:
            notes.append(f"empty link {m.group(0)[:60]}")
            return ""
        links.append((text, url))
        return f"\x00{len(links) - 1}\x00"
    masked = _LINK.sub(keep, line)
    if line.lstrip().startswith("- **Sources:**"):
        head, _, rest = masked.partition(":**")
        seen, parts = set(), []
        for p in rest.split(" · "):
            p = p.strip()
            ids = re.findall(r"\x00(\d+)\x00", p)
            if not p:
                continue
            if not ids and not re.fullmatch(r"\+\d+ more", p):
                notes.append(f"unlinked source {p[:60]}")
                continue
            key = tuple(links[int(k)][1] for k in ids)
            if ids and key in seen:
                notes.append(f"duplicate link {links[int(ids[0])][0][:40]}")
                continue
            seen.add(key)
            parts.append(p)
        if not any("\x00" in p for p in parts):
            return None, notes + ["Sources line left with no link"]
        masked = head + ":** " + " · ".join(parts)
    else:
        seen_u = set()

        def group(m):
            pieces = [p.strip() for p in m.group(1).split(",")]
            if not all("\x00" in p or re.match(r"via\s", p) for p in pieces if p):
                return m.group(0)                  # ordinary parentheses ("(Sifted)", "(see [x](u), the paper)")
            kept, seen_t = [], set()                 # same text twice: one group only (12-06's six AI Prism
            for p in pieces:                         # posts); two groups may cite two articles of one outlet
                ids = re.findall(r"\x00(\d+)\x00", p)
                if not ids:
                    if p:
                        notes.append(f"unlinked citation {p[:60]}")
                    continue
                t, u = links[int(ids[0])]
                if t.lower() in seen_t or u in seen_u:
                    notes.append(f"duplicate link {t[:40]}")
                    continue
                seen_t.add(t.lower())
                seen_u.add(u)
                kept.append(p)
            return f"({', '.join(kept)})" if kept else ""
        masked = re.sub(r"\(([^()]*)\)", group, masked)
        masked = re.sub(r"\s+\(\s*\)", "", masked)
        masked = re.sub(r"[ \t]+$", "", re.sub(r"(?<=\S)  +", " ", masked))
        if in_brief and "\x00" not in masked:
            return None, notes + ["In brief item left with no link"]
    out = re.sub(r"\x00(\d+)\x00", lambda m: "[{}]({})".format(*links[int(m.group(1))]), masked)
    return out, notes


def lint_links(md: str) -> tuple:
    """-> (md, notes). Bullets only; prose links are left alone."""
    lines = md.splitlines()
    secs = _sections(lines)
    out, notes = [], []
    for ln, sec in zip(lines, secs):
        if not ln.lstrip().startswith("- ") or ("](" not in ln and " via " not in ln):
            out.append(ln)
            continue
        new, n = _fix_line(ln, sec == "In brief")
        if n:
            notes += [f"{sec or 'top'}: {x}" for x in n]
        if new is not None:
            out.append(new)
        elif sec == "In brief":
            notes.append(f"In brief: dropped {ln[2:80]}")
    return _tidy("\n".join(out) + ("\n" if md.endswith("\n") else "")), notes


def link_problems(md: str) -> int:
    return len(lint_links(md)[1])


# ---------- debris: tracking, private links, shorteners, junk slugs, pipeline phrases, bylines (review 12-25 #3) ----------

_HOUSE_TAG = re.compile(r"[ \t]*\*?\((?:The )?house view:[^)\n]*\)\*?", re.I)
_BYLINE = re.compile(r"^\*\*([^*]+)\*\*(.*)$")
BYLINE_MAX = 4
BRIEF_PER_OUTLET = 2


def _link_bad(text: str, url: str, known: dict) -> tuple:
    """-> (new_url or None to remove the link, rule or '')."""
    from . import links
    if links.private_link(url, text):
        return None, "private"
    if links._host(url) in links.SHORTENERS:
        t = links.expand_known(url, known)
        return (t, "shortener") if t else (None, "shortener")
    if links.junk_slug(url):
        return None, "slug"
    return url, ""


def _drop_marks(line: str) -> str:
    line = re.sub(r"[ \t]*\(\s*\x01\s*\)", "", line)
    line = re.sub(r",[ \t]*\x01", "", line)
    line = re.sub(r"\x01[ \t]*,[ \t]*", "", line)
    line = re.sub(r"[ \t]*·[ \t]*\x01", "", line)
    line = re.sub(r"\x01[ \t]*·[ \t]*", "", line)
    return re.sub(r"[ \t]*\x01", "", line)


def _known_fixes() -> dict:
    """Shortener targets already resolved by links.enrich (data/state/link-fixes.json); {} when none."""
    try:
        from pathlib import Path
        from .links import _load
        return _load(Path(__file__).resolve().parent.parent)
    except Exception:  # noqa: BLE001 - the lint never fails the edition
        return {}


def lint_debris(md: str, known: dict | None = None) -> tuple:
    """The deterministic debris pass, no model, no network -> (md, counts per rule).
    tracking   rcm, utm_*, mc_cid, mc_eid, ref_src, fbclid, gclid ... stripped from every link
    private    LinkedIn post links and links credited "Shared internally" removed (replaced, in a Must read byline,
               by the story's next good source link)
    shortener  thein.fo, bit.ly ... -> the target when known (data/state/link-fixes.json), else the citation goes
    slug       template or duplicate slugs and column or signup slugs (links.junk_slug)
    house_view "(House view: ...)" tags and "The item is ..." sentences
    byline     a Must read byline is outlets only (no @handles, no sharers named in the Sources line), at most 4
    brief_cap  at most 2 In brief bullets per outlet
    chart      a Chart of the day that is no real chart is dropped (chartday.real_chart)"""
    from . import links, chartday
    c = dict.fromkeys(("tracking", "private", "shortener", "shortener_kept", "slug", "house_view", "item_is", "byline", "brief_cap", "chart"), 0)
    lines = md.splitlines()
    secs = _sections(lines)
    out, head, block_links, social = [], "", {}, {}
    cur = None
    for i, ln in enumerate(lines):            # per Must read block: its good links, and who shared on social
        if ln.startswith("### "):
            cur = i
            block_links[cur], social[cur] = [], set()
        elif ln.startswith("## "):
            cur = None
        if cur is not None:
            for t, u in _LINK.findall(ln):
                if links.is_social(u):
                    social[cur].add(t.split(":", 1)[0].strip().lower())
                elif not links.private_link(u, t) and not links.is_tracker(u) and not links.ACCOUNT_RE.search(u):
                    block_links[cur].append((t, u))
    cur, brief_seen = None, {}
    for i, (ln, sec) in enumerate(zip(lines, secs)):
        if ln.startswith("### "):
            cur, head = i, ln[4:]
        elif ln.startswith("## "):
            cur, head = None, ""
        new = _HOUSE_TAG.sub("", ln)
        c["house_view"] += new != ln
        ln = new
        m = _PREFIX.match(ln)                  # "The item is ..." sentences: pipeline talk, never the story
        if "The item is " in ln and m:
            body = ln[m.end():]
            parts = _SENT.split(body)
            keep = [p for p in parts if not p.startswith("The item is ")]
            if keep and len(keep) < len(parts):
                ln = ln[:m.end()] + " ".join(keep)
                c["item_is"] += 1
        bm = _BYLINE.match(ln) if cur is not None and sec == "Must read" and ln.startswith("**") else None
        if bm:
            names = [n.strip() for n in bm.group(1).split(" · ")]
            kept = [n for n in names if not n.startswith("@") and not n.lower().startswith("shared internally")
                    and n.lower() not in social.get(cur, set())] or names[:1]
            kept = kept[:BYLINE_MAX]
            rest = bm.group(2)
            rest2 = re.sub(r" · \[via [^\]]*\]\((https?://[^)\s]+)\)", lambda x: "" if links.is_social(x.group(1)) else x.group(0), rest)
            if kept != names or rest2 != rest:
                ln = f"**{' · '.join(kept)}**{rest2}"
                c["byline"] += 1
        if "](" in ln:
            alts = [(t, u) for t, u in block_links.get(cur, [])] if cur is not None else []

            def verdicts(line):
                res = []
                for mm in _LINK.finditer(line):
                    t, u = mm.group(1), mm.group(2)
                    nu = links.strip_tracking(u)
                    new, rule = _link_bad(t, nu, known or {})
                    res.append((mm, nu, new, rule))
                return res
            vs = verdicts(ln)
            survivors = sum(1 for _, _, new, rule in vs if new is not None)

            def fix(mm):
                for m2, nu, new, rule in vs:
                    if m2.start() == mm.start():
                        break
                t, u = mm.group(1), mm.group(2)
                if ln[max(0, mm.start() - 1):mm.start()] == "!":      # an image: only the chart check judges it
                    return f"[{t}]({nu})"
                if nu != u:
                    c["tracking"] += 1
                t2 = re.sub(r"\s*\bvia Shared internally today\b", "", t)
                if t2 != t and rule == "":
                    t = t2
                if rule and new is not None:
                    c[rule] += 1
                    return f"[{t}]({new})"
                if rule == "shortener" and survivors == 0 and not any(
                        a_ for a_ in alts if not _link_bad(a_[0], a_[1], known or {})[1]):
                    c["shortener_kept"] += 1
                    return f"[{t}]({nu})"                      # the only source there is: kept, reported
                if rule:
                    c[rule] += 1
                    if t == "source" and cur is not None and sec == "Must read" and ln.startswith("**"):
                        for at, au in alts:
                            if au != u and not _link_bad(at, au, known or {})[1] and au not in ln:
                                return f"[{t}]({au})"
                    if ln[max(0, mm.start() - 2):mm.start()] == "**" and ln[mm.end():mm.end() + 2] == "**":
                        return t                                # a bold headline link keeps its words
                    return "\x01"
                return f"[{t}]({nu})"
            ln = _drop_marks(_LINK.sub(fix, ln))
        if sec == "In brief" and ln.startswith("- "):
            mo = re.search(r"\(\[([^\]]+)\]\([^)]*\)\)\s*$", ln)
            if mo:
                k = mo.group(1).strip().lower()
                brief_seen[k] = brief_seen.get(k, 0) + 1
                if brief_seen[k] > BRIEF_PER_OUTLET:
                    c["brief_cap"] += 1
                    continue
        out.append(ln)
    md2 = "\n".join(out) + ("\n" if md.endswith("\n") else "")
    md2, why = chartday.drop_unreal(md2)
    c["chart"] += bool(why)
    return md2, c


# ---------- the word cap ----------

def _tidy(md: str) -> str:
    """A section heading left with no items goes, with its blank line."""
    lines = md.splitlines()
    out, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("## ") and ln[3:].strip() in SECTION.values():
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j >= len(lines) or lines[j].startswith(("## ", "---")):
                i = j
                continue
        out.append(ln)
        i += 1
    return "\n".join(out) + ("\n" if md.endswith("\n") else "")


def _cited_in_top(lines: list, secs: list) -> set:
    return {int(n) for ln, s in zip(lines, secs) if s in TOP or (s == "" and ln.startswith("**The day in brief"))
            for n in re.findall(r"\[(\d+)\]\(", ln)}


MUST_BUDGET = 180          # words per Must read item (Steven, 12-15: the ~180-word budget, agreed)
MUST_OPTIONAL = ("The AGI-forward view", "The AI-realist view", "The market view", "The policy view", "Who they are")


def enforce_cap(md: str, cap: int, order=TRIM, always=("brief", "worth"), must_budget: int = MUST_BUDGET) -> tuple:
    """-> (md, {"words_before", "words", "trimmed": [{"section", "n", "text", "urls"}], "over_by"}).
    The sections in ALWAYS are trimmed as far as needed; the others (Money, Open questions) only when that brings
    the edition within the cap: losing them and still being over helps no one. Still over: Must read items after the
    first that run past MUST_BUDGET words lose their optional lines (another view, then "Who they are"); what
    happened, the evidence check, our read, for early-stage and the sources always stay, and so does the lead's case
    for and against."""
    out, st = _trim(md, cap, order)
    if st["over_by"] and any(k not in always for k in order):
        out, st = _trim(md, cap, [k for k in order if k in always])
    if st["over_by"] and must_budget:
        out, extra = trim_must(out, cap, must_budget)
        st["trimmed"] += extra
        st["words"] = len(out.split())
        st["over_by"] = max(0, st["words"] - cap)
    return out, st


def trim_must(md: str, cap: int, budget: int = MUST_BUDGET) -> tuple:
    """(md, trimmed) with optional lines dropped from long Must read items after the first, longest item first, until
    the edition is within CAP or nothing optional is left."""
    lines = md.splitlines()
    trimmed = []
    for label in MUST_OPTIONAL:
        while len("\n".join(lines).split()) > cap:
            secs = _sections(lines)
            items, cur = [], None                # [(start, end)] of each "### " item in Must read
            for i, (ln, sec) in enumerate(zip(lines, secs)):
                if sec == "Must read" and ln.startswith("### "):
                    cur = [i, i + 1]
                    items.append(cur)
                elif cur is not None and sec == "Must read":
                    cur[1] = i + 1
            cands = []
            for a, b in items[1:]:
                words = len(" ".join(lines[a:b]).split())
                hit = next((j for j in range(a, b) if lines[j].startswith(f"- **{label}")), None)
                if words > budget and hit is not None:
                    cands.append((words, hit))
            if not cands:
                break
            _w, j = max(cands)
            trimmed.append({"section": "Must read", "n": None, "text": re.sub(r"[*]", "", lines[j][2:])[:90],
                            "urls": [u for _, u in _LINK.findall(lines[j])]})
            del lines[j]
    return "\n".join(lines) + ("\n" if md.endswith("\n") else ""), trimmed


MUST_WORDS = 130           # words of analysis per Must read item, What happened and Sources aside (weekly critic 12-19, #8)
MUST_KEEP = ("What happened", "So what", "Agenda", "Evidence check", "Our read", "For early-stage", "Sources",
             "The case for", "The case against", "Steven's take")     # never cut by the diet
LEAD_UNCOUNTED = ("The case for", "The case against")   # the lead's position block (12-15) stays and is not counted
_FIELD = re.compile(r"^- \*\*([^*]+?):\*\*\s*(.*)$")
_STOP = {"that", "this", "with", "from", "than", "they", "their", "what", "which", "would", "could", "about", "into",
         "under", "over", "view", "our", "lean", "the", "and", "for", "not", "but", "are", "its", "has", "have", "will"}


def _stems(s: str) -> set:
    return {w.lower()[:5] for w in re.findall(r"[A-Za-z][A-Za-z'’-]+", _LINK.sub(r"\1", s))
            if len(w) > 3 and w.lower() not in _STOP}


def repeats(line: str, other: str, share: float = 0.3) -> bool:
    """True when most of LINE's content words are already in OTHER (Our lean restating Our read)."""
    a = _stems(line)
    return bool(a) and len(a & _stems(other)) / len(a) >= share


def _diet_rank(label: str, body: str, fields: dict) -> int | None:
    """Cut order for an optional Must read field, lowest priority first; None = never cut."""
    if label in MUST_KEEP or label.startswith("Steven"):
        return None
    if re.fullmatch(r"The .+ view", label):        # another lens: The AGI-forward view, The market view...
        return 0
    if label == "Who they are":
        return 1
    if label == "Our lean":
        return 2 if repeats(body, fields.get("Our read", "")) else 4
    if label == "The deciding question":
        return 3
    return None


def must_diet(md: str, budget: int = MUST_WORDS) -> tuple:
    """(md, cut): each Must read item loses a boilerplate Agenda line, then, while its analysis (every labelled field
    but What happened and Sources; the lead's case for and against aside) runs past BUDGET words, its optional fields,
    lowest priority first: another lens, "Who they are", Our lean when it restates Our read, the deciding question, Our
    lean. What happened, a specific Agenda, the Evidence check, Our read, For early-stage, the case for and against,
    Steven's take and the Sources line always stay. budget 0 = only the Agenda filter."""
    from .editorial import boilerplate_agenda
    lines = md.splitlines()
    secs = _sections(lines)
    items, cur = [], None                        # [[line indexes]] of each "### " item in Must read
    for i, (ln, sec) in enumerate(zip(lines, secs)):
        if sec != "Must read":
            cur = None
            continue
        if ln.startswith("### "):
            cur = []
            items.append(cur)
        elif cur is not None and _FIELD.match(ln):
            cur.append(i)
    drop, cut = set(), []
    for k, idx in enumerate(items):
        fields = {}
        for i in idx:
            m = _FIELD.match(lines[i])
            fields.setdefault(m.group(1), m.group(2))
        live = []
        for i in idx:
            label, body = _FIELD.match(lines[i]).groups()
            if label == "Agenda" and boilerplate_agenda(re.sub(r"[*_\\]", "", body)):
                drop.add(i)
                cut.append({"n": k + 1, "label": label, "why": "boilerplate", "text": body[:90]})
                continue
            live.append((i, label, body))
        uncounted = ("What happened", "Sources") + (LEAD_UNCOUNTED if k == 0 else ())
        total = sum(words(b) for _, lab, b in live if lab not in uncounted)
        if not budget or total <= budget:
            continue
        opt = sorted((r, -n, i, lab, b) for n, (i, lab, b) in enumerate(live)
                     if (r := _diet_rank(lab, b, fields)) is not None)
        for _r, _n, i, lab, b in opt:            # within a rank, the later field goes first
            if total <= budget:
                break
            drop.add(i)
            total -= words(b)
            cut.append({"n": k + 1, "label": lab, "why": f"over {budget} words", "text": b[:90]})
    out = [ln for i, ln in enumerate(lines) if i not in drop]
    return "\n".join(out) + ("\n" if md.endswith("\n") else ""), cut


def _trim(md: str, cap: int, order) -> tuple:
    before = len(md.split())
    stats = {"words_before": before, "words": before, "trimmed": [], "over_by": 0}
    if not cap or before <= cap:
        return md, stats
    lines = md.splitlines()
    for key in order:
        while len("\n".join(lines).split()) > cap:
            secs = _sections(lines)
            top = _cited_in_top(lines, secs)
            items = [i for i, (ln, s) in enumerate(zip(lines, secs)) if s == SECTION[key] and ln.startswith("- ")]
            if key == "worth":
                items = [i for i in items if not (m := re.match(r"- \*\*(\d+)\. ", lines[i])) or int(m.group(1)) not in top]
            total = sum(1 for ln, s in zip(lines, secs) if s == SECTION[key] and ln.startswith("- "))
            if not items or total <= FLOOR.get(key, 0):
                break
            i = items[-1]
            n = re.match(r"- \*\*(\d+)\. ", lines[i])
            stats["trimmed"].append({"section": SECTION[key], "n": int(n.group(1)) if n else None,
                                     "text": re.sub(r"[*]", "", _LINK.sub(r"\1", lines[i][2:]))[:90],
                                     "urls": [u for _, u in _LINK.findall(lines[i])]})
            del lines[i]
            lines = _tidy("\n".join(lines)).splitlines()
    out = "\n".join(lines) + ("\n" if md.endswith("\n") else "")
    stories = sum(1 for t in stats["trimmed"] if t["section"] != "Open questions")
    if stories:                                   # the footer's "N more stories in the dashboard" counts them
        out = re.sub(r"(\d+) more stories in the dashboard", lambda m: f"{int(m.group(1)) + stories} more stories in the dashboard",
                     out, count=1)
    stats["words"] = len(out.split())
    stats["over_by"] = max(0, stats["words"] - cap)
    return out, stats


def finish(md: str, cap: int, log=print, must_words: int = MUST_WORDS) -> tuple:
    """Lint the links, put the Must reads on their diet (must_diet), then hold the cap. -> (md, stats). Never raises on
    odd input: returns what it could do."""
    md, notes = lint_links(md)
    for n in notes:
        log(f"links: {n}")
    md, diet = must_diet(md, must_words)
    for d in diet:
        log(f"must read diet: #{d['n']} left out {d['label']} ({d['why']}): {d['text'][:60]}")
    md, debris = lint_debris(md, _known_fixes())      # after the diet, so the diet's word counts are unchanged
    for k, v in debris.items():
        if v:
            log(f"debris: {k} x{v}")
    if any(debris[k] for k in ("private", "shortener", "slug", "brief_cap")):
        md, more = lint_links(md)                     # an In brief bullet left with no link goes
        notes += more
        for n in more:
            log(f"links: {n}")
    md, st = enforce_cap(md, cap)
    st["diet"] = diet
    for t in st["trimmed"]:
        log(f"word cap: left out {t['section']}" + (f" #{t['n']}" if t.get("n") else "") + f": {t['text'][:70]}")
    if st["trimmed"] or st["over_by"]:
        log(f"word cap: {st['words_before']} -> {st['words']} words (cap {cap})"
            + (f"; still {st['over_by']} over, Must read and the top section are never trimmed" if st["over_by"] else ""))
    st["links"] = notes[:20]
    st["debris"] = debris
    return md, st


def prune(order: list, srec: dict, sel: dict, trimmed: list) -> list:
    """Stories the cap left out leave the item order and the story records too (matched by their cited URLs)."""
    from .editorial import _cite_url
    urls = {u for t in trimmed for u in t.get("urls", [])}
    if not urls:
        return order
    gone = set()
    for k in ("worth", "brief", "money"):
        for s in sel.get(k, []):
            if any(_cite_url(r) in urls for r in s.get("records") or [s["lead"]]):
                gone.update(s.get("ids", []))
    if srec:
        srec["stories"] = [s for s in srec.get("stories", []) if not (set(s.get("ids", [])) & gone)]
        srec["more"] = srec.get("more", 0) + sum(1 for t in trimmed if t["section"] != "Open questions")
    return [i for i in order if i not in gone]
