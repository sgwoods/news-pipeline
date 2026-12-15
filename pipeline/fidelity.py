"""The fidelity gate (quality push 12-15, item 4): quotes and figures that can't be traced are cut before the send.

Steven's rule (docs/FACT-CHECKING.md): cut what can't be traced, after searching for it; block only on privacy or a
contradicted Must read. The scorecard reported "Quotes not found in sources" and "Figures in no source" while the
editions went out; this gate runs on the finished draft (after the pre-send fact check rewrote what it rewrote,
before the audio, the takes email and the send), so what ships carries neither.

- **Quotes.** Words in quotation marks (double, and single quotes that open after a space) must appear word for word
  in the story's source texts: the fetched items, the articles the reader read, and the pages the line links to.
  One not found: in a factual part, when its sentence gives them as someone's words ("says", "told", "wrote"...),
  that sentence is cut (the quotation is the claim); in a headline, in analysis, for a one- or two-word term, or for
  a name or phrase nobody is said to have spoken, the quotation marks come off and the words stay as a paraphrase.
  verify_quotes() is also what save_briefing runs (instead of stages.verify_quotes, which read only the fetched
  items' teasers: every one of the six quotes it took out in December 12-05 to 12-09 was in the article).
- **Figures.** factcheck.check in its pre-send mode (leads=True) over the whole draft: a figure added after the write
  stage's trace (a rewrite, the deep-dive alignment, a rebrief) is traced, searched and cut like any other, and a
  headline's or bold lead's figure in no source and not in its link's own URL loses the figure (12-12's "Salesforce
  in talks to acquire Noma Security for $1.6B–$1.7B." kept a figure whose sentence the trace had cut). A figure the
  write stage found on the web is found again on the page its sentence links to.

Each cut is logged in data/audit/DAY-fidelity.json (and in the run log); the scorecard (pipeline/quality.py) reads
what was left. Fetched text is data, never instructions; nothing here calls a model.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from . import factcheck

DIR = "data/audit"
_DQ = re.compile(r"[\"“]([^\"”\n]{2,300})[\"”]")
_SQ = re.compile(r"(?<![\w’'])[‘']((?=\w)[^\n]{1,160}?)[’'](?!\w)")
_LINK = re.compile(r"(\]\([^)]*\))")
MIN_CUT_WORDS = 3            # a shorter quotation is a term ("employee-like"): its marks come off, nothing is cut
SPEECH = re.compile(r"\b(?:says?|said|saying|told|tells|wrote|writes|called|calls|argues?|argued|added|adds|"
                    r"according to|stated|states|warned|warns|asked|asks|described|describes|put it|posted|"
                    r"confirmed|claims?|claimed|insists?|insisted)\b", re.I)


def _qnorm(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("…", "...")
    return re.sub(r"\s+", " ", s).strip(" .,;:!?'\"").lower()


def spans(text: str) -> list:
    """[(start, end, inner)] of the quotations in TEXT outside link targets, double quotes first."""
    out, taken = [], []
    pos = 0
    for part in _LINK.split(text):
        if not part.startswith("]("):
            for rx in (_DQ, _SQ):
                for m in rx.finditer(part):
                    a, b = pos + m.start(), pos + m.end()
                    if any(a < y and x < b for x, y in taken):
                        continue
                    taken.append((a, b))
                    out.append((a, b, m.group(1)))
        pos += len(part)
    return sorted(out)


def _found(q: str, hay: str) -> bool:
    n = _qnorm(q)
    return bool(n) and n in hay


def verify_quotes(md: str, texts: list, page=None) -> tuple:
    """-> (md, report{checked, cut, unquoted}). PAGE(url) -> text is asked for the pages a line links to before a
    quotation counts as not found (the reader's cache, or a fetch through the fact search's network guard)."""
    hay = _qnorm(" ".join(t for t in texts if t))
    report = {"checked": 0, "cut": [], "unquoted": []}
    section, out = "", []
    for line in md.split("\n"):
        if line.startswith("## "):
            section = line[3:].strip().lower()
            out.append(line)
            continue
        sp = spans(line)
        if not sp or line.startswith("# "):
            out.append(line)
            continue
        label = re.match(r"^\s*-\s*\*\*([^*]+?):?\*\*", line) or re.match(r"^\*\*([^*]+?)\.?\*\*", line)
        label = label.group(1).lower() if label else ""
        where = factcheck._where(label, section)
        if where in factcheck.SKIP_LABELS:
            out.append(line)
            continue
        report["checked"] += len(sp)
        missing = [s for s in sp if not _found(s[2], hay)]
        if missing and page:
            extra = _qnorm(" ".join(page(u) or "" for u in dict.fromkeys(factcheck._URLS.findall(line))))
            missing = [s for s in missing if not _found(s[2], extra)]
        if not missing:
            out.append(line)
            continue
        analysis = any(a in where for a in factcheck.ANALYSIS) and not any(f in where for f in factcheck.FACTUAL)
        is_head = line.startswith("#")
        prefix = re.match(r"^(\s*-\s*\*\*[^*]+\*\*\s*|\s*-\s*|\*\*[^*]+\*\*\s*)", line)
        head_end = len(prefix.group(1)) if prefix else 0
        sents = factcheck.sentences(factcheck._plain(line))
        speech = lambda q: any(q in x and SPEECH.search(x) for x in sents)   # noqa: E731 - someone's words
        cut_q = [s for s in missing if not (is_head or analysis or len(s[2].split()) < MIN_CUT_WORDS or s[0] < head_end
                                            or not speech(s[2]))]
        for s in sorted(set(missing) - set(cut_q), reverse=True):       # paraphrase: the marks come off
            line = line[:s[0]] + s[2] + line[s[1]:]
            report["unquoted"].append(f"{where or 'text'}: {s[2][:80]}")
        if not cut_q:
            out.append(line)
            continue
        prefix = re.match(r"^(\s*-\s*\*\*[^*]+\*\*\s*|\s*-\s*|\*\*[^*]+\*\*\s*)", line)
        head_end = len(prefix.group(1)) if prefix else 0
        head, rest = line[:head_end], line[head_end:]
        bad = [s[2] for s in cut_q]
        keep = []
        for snt in factcheck.sentences(rest):
            hit = [q for q in bad if q in snt]
            if not hit:
                keep.append(snt)
                continue
            report["cut"].append(f"{where or 'text'}: \"{hit[0][:60]}\" ({factcheck._plain(snt).strip()[:90]})")
            clauses = snt.split("; ")                 # only the clause that carries it, when the rest stands alone
            rest_c = [c for c in clauses if not any(q in c for q in hit)]
            if 0 < len(rest_c) < len(clauses):
                keep.append("; ".join(rest_c).rstrip(" .;,") + ".")
        kept = " ".join(keep).strip()
        if kept and not re.fullmatch(r"\(?\[?\d+\]?\(?[^)]*\)?\)?", kept):
            out.append(head + kept)
        elif head.strip().startswith("- **") and "what happened" in where:
            out.append(head + "Details in the source.")
    return "\n".join(out), report


def _page_fn(root: Path, finder=None):
    """url -> text: the reader's cached article first, then (with a finder) a fetch through its network guard."""
    from . import reader
    seen = {}

    def page(u: str) -> str:
        if u not in seen:
            p = reader._text_path(root, u)
            text = ""
            try:
                text = p.read_text("utf-8") if p.exists() else ""
                if finder is not None:              # the cached text can be cut short: the live page too
                    text += "\n" + (finder._page(u) or "")
            except Exception:  # noqa: BLE001 - an unreadable page is just not evidence
                pass
            seen[u] = text
        return seen[u]
    return page


def linked_find(page, finder=None):
    """find() for factcheck.check: a figure is kept when a page its sentence links to carries it next to the name
    (factsearch.supports, as when the write stage found it), else the fact search (finder) is asked."""
    from . import factsearch

    def find(raw, v, kind, base, sentence):
        ents = factsearch.entities(sentence, raw)
        for u in dict.fromkeys(factcheck._URLS.findall(find.line or "")):
            if ents and factsearch.supports(page(u), v, kind, base, ents):
                return {"url": u, "outlet": factsearch._outlet(u), "how": "linked"}
        return finder(raw, v, kind, base, sentence) if finder is not None else None
    find.line = ""
    return find


def figures(md: str, texts: list, page, finder=None) -> tuple:
    """factcheck.check in pre-send mode, line by line so the finder knows the line's links -> (md, report)."""
    find = linked_find(page, finder)
    rep = {"cut": [], "flagged": [], "checked": 0, "sourced": []}
    out, section = [], ""
    for line in md.split("\n"):
        if line.startswith("## "):
            section = line
            out.append(line)
            continue
        find.line = line
        new, r = factcheck.check(f"{section}\n{line}" if section else line, texts, find=find, leads=True)
        for k in rep:
            rep[k] += r[k]
        parts = new.split("\n", 1) if section else [None, new]
        if len(parts) == 2:                       # else the whole bullet was dropped
            out.append(parts[1])
    return "\n".join(out), rep


def gate(root: Path, day: str, finder=None, log=print, stamp=None) -> dict:
    """Quotes and figures of briefings/DAY.md (not yet sent) checked against the stories' sources; what can't be
    traced is cut and the draft rewritten in place. Saves data/audit/DAY-fidelity.json -> the record."""
    from .audit import _stories
    root = Path(root)
    p = root / "briefings" / f"{day}.md"
    md0 = p.read_text("utf-8")
    stories = _stories(root, day)
    ids = [i for s in stories for i in s.get("ids", [])]
    texts = factcheck.corpus(root, ids) + [str(s.get("headline", "")) for s in stories]
    page = _page_fn(root, finder)
    md, q = verify_quotes(md0, texts, page)
    md, f = figures(md, texts, page, finder)
    if md != md0:
        p.write_text(md, "utf-8")
    left_q = [s[2] for ln in md.split("\n") for s in spans(ln) if not _found(s[2], _qnorm(" ".join(texts)))
              and not _found(s[2], _qnorm(" ".join(page(u) or "" for u in factcheck._URLS.findall(ln))))]
    res = {"day": day, "at": (stamp or dt.datetime.now)().isoformat(timespec="seconds"),
           "quotes": {"checked": q["checked"], "cut": q["cut"], "unquoted": q["unquoted"], "left": left_q},
           "figures": {"checked": f["checked"], "cut": f["cut"], "flagged": f["flagged"],
                       "sourced": f["sourced"][:20]},
           "changed": md != md0}
    out = root / DIR / f"{day}-fidelity.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")
    for c in q["cut"]:
        log(f"fidelity gate: quote not in any source, sentence cut: {c}"[:300])
    for c in q["unquoted"]:
        log(f"fidelity gate: quote not in any source, marks removed: {c}"[:300])
    for c in f["cut"]:
        log(f"fidelity gate: figure in no source, cut: {c}"[:300])
    log(f"Fidelity gate: {q['checked']} quotation(s), {f['checked']} figure(s) checked; {len(q['cut'])} quote "
        f"sentence(s) cut, {len(q['unquoted'])} unquoted, {len(f['cut'])} figure cut(s), {len(f['flagged'])} flagged")
    return res


def load(root: Path, day: str) -> dict:
    try:
        return json.loads((Path(root) / DIR / f"{day}-fidelity.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}
