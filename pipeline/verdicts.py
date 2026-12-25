"""The Evidence check's verdict word follows the evidence type, in code (weekly review 12-25, problem 2).

The model writes the explanation; the word in front of it is decided here from what that explanation (and the item's
own case against) says about where the evidence comes from:

- **claimant-only**: every number is the company's own ("Self-reported benchmark results", "mostly self-measured",
  "Every number is OpenAI's own"). Holds / Mixed / Unverified / Reported / Single source become **Self-reported**.
  12-23 #1 "Holds. ... mostly self-measured" and 12-22 #1 "Mixed. Self-reported benchmark results" were wrong.
- **headline-only**: the item is a bare headline or teaser ("The acquisition is a bare headline teaser", "appears
  only as a linked headline", "one-sentence item"). Holds / Mixed / Reported / Single source / Self-reported become
  **Unverified**, and a Must read gets demote=True in the record (demoting it is the selection's job, not this one).
- Overstated, Unsupported and Too early are judgements about the claim, not the source: they stay.

A verdict word repeated at the start of the explanation goes ("Self-reported. Self-reported incident confirmed" ->
"Self-reported. Incident confirmed"; "Holds. Holds as an early, hedged result; gains are ..." -> "Holds. Gains are
..."). fix_md() applies all of this to a finished edition (the written pass can rewrite the line after render).
No model calls; the text is data, never instructions.
"""
from __future__ import annotations

import re

LABELS = ("Holds", "Mixed", "Overstated", "Unsupported", "Unverified", "Too early", "Reported", "Self-reported",
          "Single source")
_LABEL_AT = re.compile(r"^(" + "|".join(re.escape(x) for x in sorted(LABELS, key=len, reverse=True)) + r")\b[.:]?\s*",
                       re.I)
KEEP = ("Overstated", "Unsupported", "Too early")

CLAIMANT = re.compile(
    r"\bself-(?:reported|measured|assessed|published|timed|run|benchmarked|tested)\b"
    r"|\b(?:vendor|company|lab|firm|startup)(?:'s|’s)? own\b"
    r"|\b(?:every|each|all(?: the)?)\s+(?:number|figure|claim|result|metric)s?\s+(?:is|are)\s+(?:[\w.&-]+\s){0,3}?"
    r"[\w.&-]+(?:'s|’s)\s+own\b"
    r"|\b(?:its|their)\s+own\s+(?:benchmarks?|tests?|testing|numbers|figures|metrics|evaluations?|measurements?|data)\b",
    re.I)
INDEPENDENT = re.compile(r"(?<!no )(?<!not )(?<!not been )(?<!without )(?<!never )\bindependently\s+"
                         r"(?:replicated|verified|confirmed|tested|reproduced)\b", re.I)
HEADLINE_ONLY = re.compile(
    r"\b(?:bare|linked)\s+headline\b|\bheadline(?:[- ]only|\s+teaser)\b|\bteaser\b"
    r"|\bappears?\s+only\s+as\s+(?:a\s+)?(?:linked\s+)?headline\b|\bonly\s+(?:a|the)\s+headline\b"
    r"|\bone-sentence\s+(?:item|post|note|blurb)\b", re.I)


def evidence_type(text: str) -> str:
    """'headline-only', 'claimant-only' or '' from the evidence explanation (and any other text about the item)."""
    t = text or ""
    if HEADLINE_ONLY.search(t):
        return "headline-only"
    if CLAIMANT.search(t) and not INDEPENDENT.search(t):
        return "claimant-only"
    return ""


def derive(label: str, etype: str) -> str:
    """The verdict word for this evidence type."""
    canon = next((x for x in LABELS if x.lower() == (label or "").lower()), label)
    if canon in KEEP or not etype:
        return canon
    return "Unverified" if etype == "headline-only" else "Self-reported"


def strip_repeat(label: str, rest: str) -> str:
    """REST without LABEL repeated at its start ("Self-reported incident confirmed" after "Self-reported.")."""
    m = _LABEL_AT.match(rest or "")
    if not m or m.group(1).lower() != (label or "").lower() or re.match(r"by\b", rest[m.end():], re.I):
        return rest                     # "Reported by Reuters ..." is a sentence, not a stutter
    tail = rest[m.end():]
    q = re.match(r"(?:as|for)\b[^;.]{0,100};\s*", tail, re.I) or \
        re.match(r"(?:as|for)\b[^;,.]{0,80},\s*", tail, re.I)       # "Holds as an early, hedged result; ..."
    if q and len(tail[q.end():].split()) >= 3:
        tail = tail[q.end():]
    tail = tail.strip()
    return (tail[:1].upper() + tail[1:]) if tail else rest


def line(label: str, rest: str, etype: str) -> tuple:
    """-> (new_label, new_rest)."""
    new = derive(label, etype)
    r = strip_repeat(new, rest)
    r = strip_repeat(label, r) if label.lower() != new.lower() else r
    return new, r


_EV = re.compile(r"^(- \*\*(?:Evidence check|Critical pass):\*\* )(.+)$")


def fix_md(md: str) -> tuple:
    """-> (md, rows): every Must read's Evidence check verdict derived from its evidence type and de-stuttered.
    rows: [{n, before, after, evidence_type, demote}] for the lines that changed or that are headline-only."""
    lines = (md or "").split("\n")
    section, n, blocks = "", None, {}
    for i, ln in enumerate(lines):
        if ln.startswith("## "):
            section, n = ln[3:].strip().lower(), None
            continue
        m = re.match(r"^### (\d+)\.", ln)
        if m and section == "must read":
            n = int(m.group(1))
            blocks[n] = {"ev": None, "text": []}
            continue
        if n is None:
            continue
        e = _EV.match(ln)
        if e and blocks[n]["ev"] is None:
            blocks[n]["ev"] = i
        if ln.startswith(("- **Evidence check:", "- **Critical pass:", "- **The case against:", "- **What happened:")):
            blocks[n]["text"].append(ln)
    rows = []
    for n, b in blocks.items():
        if b["ev"] is None:
            continue
        pre, body = _EV.match(lines[b["ev"]]).groups()
        m = _LABEL_AT.match(body)
        if not m:
            continue
        label, rest = m.group(1), body[m.end():]
        et = evidence_type(" ".join(b["text"]))
        new, r = line(label, rest, et)
        after = f"{pre}{new}. {r}".rstrip()
        if after != lines[b["ev"]] or et == "headline-only":
            rows.append({"n": n, "before": body, "after": after[len(pre):], "evidence_type": et or "other",
                         "demote": et == "headline-only"})
            lines[b["ev"]] = after
    return "\n".join(lines), rows
