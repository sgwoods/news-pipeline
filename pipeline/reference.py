"""Reference reports kept for a year: annual outlooks Steven marks as critical context (Steven, 12-15, the Battery
Ventures State of AI 2026: "a critical annual report to take into account as prioritizations, state of the art and
future projections in AI").

data/reference/<slug>/meta.yaml holds name, publisher, published, expires, a bias note and the report's own slide or
section titles (verbatim); text.txt and the original file sit beside it (private: data/ never reaches the public
code). The editor sees a short background block: what each report argues, whose view it is, and that it is not
today's news. A report past its `expires` date drops out; next year's edition replaces it.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

DIR = "data/reference"


def reports(root, today: dt.date | None = None) -> list:
    """Current reports (not expired), newest first: [{slug, name, publisher, published, expires, bias, headlines}]."""
    import yaml
    today = today or dt.date.today()
    out = []
    for meta in sorted((Path(root) / DIR).glob("*/meta.yaml")):
        try:
            m = yaml.safe_load(meta.read_text("utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue
        exp = str(m.get("expires") or "")
        if exp and exp < today.isoformat():
            continue
        if not m.get("name") or not m.get("headlines"):
            continue
        out.append({"slug": meta.parent.name, "name": str(m["name"]), "publisher": str(m.get("publisher") or ""),
                    "published": str(m.get("published") or ""), "expires": exp,
                    "bias": " ".join(str(m.get("bias") or "").split()),
                    "headlines": [str(h) for h in m.get("headlines") or []]})
    return sorted(out, key=lambda r: r["published"], reverse=True)


def prompt_block(root, today: dt.date | None = None, max_headlines: int = 40) -> str:
    """The editor's background block, or '' when there is no current report."""
    rs = reports(root, today)
    if not rs:
        return ""
    lines = ["REFERENCE REPORTS (background for priorities, the state of the art and projections; not today's news):"]
    for r in rs:
        lines.append(f"- {r['publisher']}, \"{r['name']}\" ({r['published']}). Whose view: {r['bias']}")
        lines += [f"    * {h}" for h in r["headlines"][:max_headlines]]
    lines.append("Use these only to frame why a story matters or where it fits a trend. When one shapes Our read, "
                 "name it (\"Battery Ventures' State of AI 2026 argues ...\") and treat it as that firm's view. "
                 "Never use it as evidence for today's story, and never take a figure from it: only the stories' own "
                 "sources supply facts and numbers.")
    return "\n".join(lines) + "\n"
