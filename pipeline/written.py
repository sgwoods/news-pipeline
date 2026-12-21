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
FLOOR = {"brief": 0, "worth": 0, "money": 1, "open_questions": 1}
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
    md, st = enforce_cap(md, cap)
    st["diet"] = diet
    for t in st["trimmed"]:
        log(f"word cap: left out {t['section']}" + (f" #{t['n']}" if t.get("n") else "") + f": {t['text'][:70]}")
    if st["trimmed"] or st["over_by"]:
        log(f"word cap: {st['words_before']} -> {st['words']} words (cap {cap})"
            + (f"; still {st['over_by']} over, Must read and the top section are never trimmed" if st["over_by"] else ""))
    st["links"] = notes[:20]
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
