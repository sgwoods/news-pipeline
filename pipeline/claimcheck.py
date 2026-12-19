"""The write-time claim check (experiments 2026-12-17: docs/experiments/claimscheck-2026-12-17.md, and the narrowed
version, docs/experiments/claimscheck-narrow-2026-12-17.md).

The pre-send fact check (audit.presend) and the fidelity gate check the finished draft and flag or cut what doesn't
hold. This check runs earlier, in the write stage, right after the editorial text is assembled. Each factual sentence
is checked against its own story's source excerpts (audit._check, the "audit" prompt), in two strengths:

- Facts (the top section, "Today in 30 seconds" / "Top of mind", and each Must read's "What happened"): a sentence
  that is partly right, contradicted or not found is rewritten to what the sources say (the "audit_fix" prompt,
  accepted only under audit._fixed_line and headcheck.adds_nothing); if no rewrite passes, the sentence is dropped
  when the line keeps another sentence and the dropped one carries no link.
- Analysis ("Our read", "The case for/against", "Our lean", "For early-stage", the other-lens "The ... view" lines):
  only a sentence with a specific (a figure, a name, a date or a quote) is checked, and only "partly" or
  "contradicted" acts. Sources never state implications, so "not found" never acts here. The line is narrowed (the
  "claim_narrow" prompt): just that specific is fixed or removed, the point stays, and a rewrite that changes more
  than that (narrowed() below) is refused; then the sentence is left for the pre-send check, never dropped.

Opinion sentences ("We think...", "If that's right...") are not claims and are never checked.
Behind analysis.claim_check (default off). Never stops the edition.
"""
from __future__ import annotations

import re

from . import audit, factcheck
from .stages import _ask, prompt

FACTS = ("top", "what_happened")
ANALYSIS = ("our_read", "case", "lean", "early", "lens")
SECTIONS = FACTS + ANALYSIS
LABELS = {"what_happened": (r"What happened",), "our_read": (r"Our read",),
          "case": (r"The case for", r"The case against"), "lean": (r"Our lean",), "early": (r"For early-stage",),
          "lens": (r"The [\w-]+(?: [\w-]+)? view",)}
BAD = ("partly", "contradicted", "not found")
BAD_ANALYSIS = ("partly", "contradicted")
MAX_CLAIMS = 40
_MONTH = (r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|"
          r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday")
_QUOTE = re.compile(r"[\"“”][^\"“”]{3,}[\"“”]")


def specific(sent: str) -> bool:
    """A figure, a date, a quote, or a capitalised name past the sentence's first word."""
    if audit._FIG.search(sent) or re.search(r"\d", sent) or _QUOTE.search(sent) or re.search(rf"\b(?:{_MONTH})\b", sent):
        return True
    words = sent.split()[1:]
    return any(re.match(r"[A-Z][\w.&'-]*[a-z0-9]", w.strip("(\"“'")) and w.strip("(\"“'") not in ("I", "AI")
               for w in words) or any(re.match(r"[A-Z]{2,}", w) and w not in ("AI",) for w in words)


def _body(line: str) -> str:
    return re.sub(r"^- \*\*.+?\*\*\s*", "", line)


def claims(md: str, stories: list, sections=SECTIONS) -> list:
    """[{n, text, story, ids, line, raw, section}]: the factual sentences of the chosen lines, each with its story's
    ids. raw is the sentence as written in the markdown (links kept), so it can be dropped. Analysis lines give only
    their sentences with a specific (specific())."""
    by_head = {s.get("headline", ""): s for s in stories}
    pool = []
    must = md.split("## Must read", 1)[1].split("\n## ", 1)[0] if "## Must read" in md else ""
    order = []
    for b in re.split(r"(?m)^### \d+\. ", must)[1:]:
        head = b.splitlines()[0].strip()
        s = by_head.get(head) or next((x for k, x in by_head.items() if k[:40] == head[:40]), {})
        order.append((head, s))
        for sec in sections:
            for lab in LABELS.get(sec, ()):
                for m in re.finditer(rf"(?m)^- \*\*{lab}:\*\* .+$", b):
                    pool.append((head, s, m.group(0), sec))
    if "top" in sections:
        for name in ("Today in 30 seconds", "Top of mind"):
            if f"## {name}" in md:
                for ln in md.split(f"## {name}", 1)[1].split("\n## ", 1)[0].splitlines():
                    r = re.search(r"\[(\d+)\]\(https?://", ln)
                    if ln.startswith("- ") and r and 0 < int(r.group(1)) <= len(order):
                        head, s = order[int(r.group(1)) - 1]
                        pool.append((head, s, ln, "top"))
                break
    pool.sort(key=lambda x: x[3] not in FACTS)       # facts first, so the cap never crowds them out
    out, seen = [], set()
    for head, s, line, sec in pool:
        if not s.get("ids"):
            continue
        for raw in audit._SENT.split(_body(line)):
            sent = audit._plain(raw).strip()
            if len(sent.split()) < 6 or sent in seen or audit.DD_FRAMING.search(sent):
                continue
            if sec not in FACTS and not specific(sent):
                continue                              # analysis with no figure, name, date or quote: nothing to check
            seen.add(sent)
            out.append({"n": len(out) + 1, "text": sent, "story": head, "ids": s["ids"], "line": line,
                        "raw": raw.strip(), "section": sec})
            if len(out) >= MAX_CLAIMS:
                return out
    return out


def drop_sentence(line: str, raw: str) -> str:
    """LINE without the sentence RAW, or "" when that would empty the line or lose a link."""
    if "](" in raw or raw not in line:
        return ""
    rest = [x for x in audit._SENT.split(_body(line)) if x.strip() != raw]
    if not [x for x in rest if len(audit._plain(x).split()) >= 3]:
        return ""
    return line[:len(line) - len(_body(line))] + " ".join(x.strip() for x in rest)


_WORD = re.compile(r"[\w$%.,'-]+")


def _words(t: str) -> list:
    return [w.strip(".,").lower() for w in _WORD.findall(audit._plain(t)) if w.strip(".,")]


def narrowed(old: str, new: str) -> bool:
    """An analysis line was only narrowed: no longer than before, at least 70% of its words kept, and at most three
    words (never a new point) brought in."""
    if len(new) > len(old) + 10:
        return False
    a, b = _words(_body(old)), _words(_body(new))
    if not b:
        return False
    sa, sb = set(a), set(b)
    return len([w for w in a if w in sb]) >= 0.7 * len(a) and len([w for w in b if w not in sa]) <= 3


def _excerpts(cs: list) -> str:
    return "\n\n".join(dict.fromkeys(audit._excerpt(c["texts"], c["text"], audit.WIDE // 2) for c in cs))[:7000]


def _problems(cs: list, checks: dict) -> str:
    return "\n".join(f"- \"{c['text']}\": {checks[c['n']]['verdict']}: {checks[c['n']]['why']}" for c in cs)


def _ask_line(llm, system: str, ask: str, log) -> str:
    try:
        return str((_ask(llm, system, ask, 900) or {}).get("line") or "").strip()
    except Exception as e:  # noqa: BLE001
        log(f"claim check: rewrite failed: {type(e).__name__}: {e}"[:200])
        return ""


def apply(md: str, stories: list, corpus, llm, system: str, log=print, sections=SECTIONS) -> tuple:
    """-> (md, report). corpus(ids) -> source texts. A model failure leaves MD as it was."""
    from .headcheck import adds_nothing
    cl = claims(md, stories, sections)
    rep = {"checked": 0, "supported": 0, "bad": 0, "rewritten": [], "dropped": [], "kept": [], "narrowed": [],
           "analysis_not_found": 0, "lines": []}   # lines: every changed line, before/after, for Steven's review
    if not cl:
        return md, rep
    for c in cl:
        c["texts"] = corpus(c["ids"])
    checks, _v = audit._check(None, cl, llm, system, log)
    rep["checked"] = len(checks)
    rep["supported"] = sum(1 for v in checks.values() if v["verdict"] == "supported")
    verdict = {c["n"]: checks.get(c["n"], {}).get("verdict") for c in cl}
    bad = [c for c in cl if verdict[c["n"]] in (BAD if c["section"] in FACTS else BAD_ANALYSIS)]
    rep["analysis_not_found"] = sum(1 for c in cl if c["section"] not in FACTS and verdict[c["n"]] == "not found")
    rep["bad"] = len(bad)
    by_line = {}
    for c in bad:
        by_line.setdefault(c["line"], []).append(c)
    fix, _ = prompt("audit_fix")
    narrow, _ = prompt("claim_narrow")
    for line, cs in by_line.items():
        if line not in md:
            continue
        story = " ".join(cs[0]["texts"])[:60000]
        if cs[0]["section"] not in FACTS:             # analysis: fix or remove only the specific, keep the point
            ask = (narrow.replace("{{line}}", line).replace("{{problems}}", _problems(cs, checks))
                   .replace("{{excerpts}}", _excerpts(cs)))
            new = _ask_line(llm, system, ask, log)
            if new and new != line and audit._fixed_line(line, new) and adds_nothing(new, line, story) \
                    and narrowed(line, new):
                md = md.replace(line, new, 1)
                rep["narrowed"].append({"before": line, "after": new,
                                        "why": "; ".join(checks[c["n"]]["why"] for c in cs)[:400]})
                rep["lines"].append({**rep["narrowed"][-1], "kind": "narrowed"})
            else:
                rep["kept"] += [{"sentence": c["text"], "verdict": checks[c["n"]]["verdict"]} for c in cs]
            continue
        ask = (fix.replace("{{line}}", line).replace("{{problems}}", _problems(cs, checks))
               .replace("{{excerpts}}", _excerpts(cs)).replace("{{found}}", "(none)"))
        new = _ask_line(llm, system, ask, log)
        if new and audit._fixed_line(line, new) and adds_nothing(new, line, story):
            md = md.replace(line, new, 1)
            rep["rewritten"].append({"before": line, "after": new,
                                     "why": "; ".join(checks[c["n"]]["why"] for c in cs)[:400]})
            rep["lines"].append({**rep["rewritten"][-1], "kind": "rewritten"})
            continue
        cur = line
        for c in cs:
            nxt = drop_sentence(cur, c["raw"])
            if nxt:
                rep["dropped"].append({"sentence": c["text"], "why": checks[c["n"]]["why"]})
                cur = nxt
            else:
                rep["kept"].append({"sentence": c["text"], "verdict": checks[c["n"]]["verdict"]})
        if cur != line:
            rep["lines"].append({"before": line, "after": cur, "kind": "dropped",
                                 "why": "; ".join(checks[c["n"]]["why"] for c in cs)[:400]})
        md = md.replace(line, cur, 1)
    log(f"claim check: {rep['checked']} sentences, {rep['bad']} acted on, {len(rep['rewritten'])} line(s) "
        f"rewritten, {len(rep['narrowed'])} analysis line(s) narrowed, {len(rep['dropped'])} sentence(s) dropped, "
        f"{len(rep['kept'])} left for the pre-send check, {rep['analysis_not_found']} analysis 'not found' left alone")
    return md, rep


def save(root, day: str, rep: dict) -> None:
    """data/audit/DAY-claimcheck.json: the changed lines go to Steven in the takes email as fact-check items
    (pipeline/factopts.py: A keep the change, B go back to the original wording). Never raises."""
    import json
    from pathlib import Path
    try:
        out = Path(root) / audit.DIR / f"{day}-claimcheck.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", "utf-8")
    except OSError:
        pass


def load(root, day: str) -> dict:
    import json
    from pathlib import Path
    try:
        return json.loads((Path(root) / audit.DIR / f"{day}-claimcheck.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def corpus_fn(root):
    cache = {}

    def corp(ids):
        k = tuple(ids)
        if k not in cache:
            cache[k] = factcheck.corpus(root, list(ids))
        return cache[k]
    return corp
