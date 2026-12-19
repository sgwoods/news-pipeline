"""The weekly critic: how the briefing scores against the top tech and AI shows, and what to improve.

Every Saturday a scheduled Claude session researches the latest episode or issue of the ten benchmark shows,
reviews the past week of our editions with the same rubric, and saves the result as data/critic/<date>.json
(schema below). This module turns those files into the owner's weekly email: our score and rank, bar charts by
characteristic against the field, our trend over the weeks, what shipped, and the top suggestions. Charts are
plain HTML tables (no images), so they render in any mail client. The email goes only to the owner. It also
carries the week's pronunciation review (pipeline/pronreview.py: top ten words the voice may be saying wrong).

    {"date": "YYYY-MM-DD", "method": "...",
     "weights": {"selection": 18, ...},
     "shows": [{"name", "episode", "date", "link", "scores": {dim: 1-10}, "overall"}],
     "ours": {"scores": {dim: n}, "written": {dim: n}, "podcast": {dim: n}, "overall", "written_overall",
              "podcast_overall", "edition_days": [...]},
     "strengths": ["..."], "suggestions": [{"title", "evidence", "options": ["A. ...", ...], "pick": "A"}],
     "first_batch": ["..."], "notes": "..."}

    ./np critic preview [DATE]    the email as text, nothing sent
    ./np critic email [DATE]      send it to the owner (also the run queue's critic-email job)
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
from pathlib import Path

DIR = "data/critic"
DIMS = [("selection", "Content selection", 18), ("accuracy", "Accuracy & sourcing", 15),
        ("depth", "Depth & insight", 14), ("timeliness", "Timeliness & cadence", 10),
        ("structure", "Structure & pacing", 10), ("opinion", "Opinion / point of view", 9),
        ("distinct", "Distinctiveness & fit", 7), ("writing", "Writing / script", 6),
        ("tone", "Tone & voice", 5), ("production", "Production", 6)]
# Craft (Steven, 2026-11-03), judged 1-10 by the same critic for every show; reported beside the weighted score, not
# in it, so the overall trend stays comparable. Code-measured craft numbers (pipeline/craft.py) go in "measured".
CRAFT = [("delivery", "Pace & delivery"), ("paragraphs", "Paragraphs & scannability"), ("focus", "Focus, no rambling"),
         ("clarity", "Walks the reader through; why it matters first"), ("repetition", "No repeated phrases")]
OURS = "AI Briefing (us)"
C = {"us": "#2563eb", "field": "#9ca3af", "best": "#16a34a", "text": "#111827", "muted": "#6b7280",
     "bg": "#f9fafb", "panel": "#ffffff", "border": "#e5e7eb", "low": "#dc2626"}


def overall(scores: dict) -> float:
    return round(sum(scores.get(k, 0) * w for k, _, w in DIMS) / 10, 1)


# Two pillars (docs/CRITIC.md "Trend reporting", Steven 12-15): Timeliness & cadence is reliability (the machines),
# the other nine are show quality (the editorial and generation work). Reporting only: the rubric, weights and
# scores are unchanged. Each pillar is 0-100 with its characteristics' weights rescaled within the pillar, so
# overall = 0.1 * reliability + 0.9 * quality.
PILLARS = {"reliability": ("timeliness",), "quality": tuple(k for k, _, _ in DIMS if k != "timeliness")}
PILLAR_LABELS = [("reliability", "Reliability (timeliness & cadence)"), ("quality", "Show quality (the other nine)"),
                 ("overall", "Combined (overall)")]
TREND_WEEKS = 4
# Steven, 12-15: "newsletter quality too - related but not identical": each product apart, beside the pillars
PRODUCT_LABELS = [("newsletter", "Newsletter (written edition)", "written_overall"),
                  ("podcast", "Podcast (audio)", "podcast_overall")]


def _pillar(scores: dict, keys: tuple) -> float | None:
    """Weighted mean of KEYS on a 0-100 scale. A characteristic missing from SCORES is left out (its weight with it)
    rather than counted as 0; None when none of them is there."""
    w = {k: wt for k, _, wt in DIMS if k in keys and isinstance(scores.get(k), (int, float))}
    if not w:
        return None
    return round(sum(scores[k] * wt for k, wt in w.items()) / sum(w.values()) * 10, 1)


def pillars(record: dict) -> dict:
    """-> {"reliability", "quality", "overall"} (0-100) for one critic record (data/critic/<date>.json), computed
    from ours.scores, so it works on records saved before the split too. "overall" is the record's own blended
    score (ours.overall), recomputed only when missing."""
    ours = record.get("ours") or {}
    scores = ours.get("scores") or {}
    out = {p: _pillar(scores, keys) for p, keys in PILLARS.items()}
    out["overall"] = ours["overall"] if isinstance(ours.get("overall"), (int, float)) else \
        (overall(scores) if scores else None)
    return out


def _trend(records: list, date: str | None = None, weeks: int = TREND_WEEKS) -> dict:
    """The trailing trend at DATE (default: the latest record): the plain mean of each pillar and the overall over
    the records dated within the last WEEKS weeks, DATE included (DATE-7*WEEKS < d <= DATE). A missing week (no
    critic run, e.g. 2026-11-28) is skipped, not counted as 0, so the mean is over the weeks available; "weeks" lists
    the dates used. Spec ambiguity ("a trailing 4-week average or slope"): the simplest reading, a calendar-window
    average, not a slope and not the last 4 records."""
    records = sorted((r for r in records if r.get("date")), key=lambda r: r["date"])
    if date is None:
        date = records[-1]["date"] if records else None
    if not date:
        return {"reliability": None, "quality": None, "overall": None, "weeks": []}
    end = dt.date.fromisoformat(date)
    start = end - dt.timedelta(days=7 * weeks)
    used = [r for r in records if start < dt.date.fromisoformat(r["date"]) <= end]
    vals = [pillars(r) for r in used]
    out = {}
    for p, _ in PILLAR_LABELS:
        xs = [v[p] for v in vals if v[p] is not None]
        out[p] = round(sum(xs) / len(xs), 1) if xs else None
    out["weeks"] = [r["date"] for r in used]
    return out


def products(record: dict) -> dict:
    """-> {"newsletter", "podcast"}: the record's own written and podcast scores (None when not stored)."""
    ours = record.get("ours") or {}
    return {k: ours[src] if isinstance(ours.get(src), (int, float)) else None for k, _, src in PRODUCT_LABELS}


def product_trend(records: list, date: str | None = None, weeks: int = TREND_WEEKS) -> dict:
    """The same calendar-window mean as _trend, for the newsletter and the podcast."""
    records = sorted((r for r in records if r.get("date")), key=lambda r: r["date"])
    date = date or (records[-1]["date"] if records else None)
    if not date:
        return {k: None for k, _, _ in PRODUCT_LABELS}
    end = dt.date.fromisoformat(date)
    used = [products(r) for r in records if end - dt.timedelta(days=7 * weeks) < dt.date.fromisoformat(r["date"]) <= end]
    out = {}
    for k, _, _ in PRODUCT_LABELS:
        xs = [u[k] for u in used if u[k] is not None]
        out[k] = round(sum(xs) / len(xs), 1) if xs else None
    return out


def trend(root: Path, weeks: int = TREND_WEEKS, date: str | None = None) -> dict:
    """-> {"reliability", "quality", "overall", "weeks": [dates used]}: the trailing WEEKS-week average at DATE
    (default the latest critic record), read from data/critic/*.json. For the hub page and the dashboard."""
    return _trend(history(root), date, weeks)


def chart_pillars(week: dict, records: list) -> tuple:
    """-> (html, text lines): This week / 4-week trend for Reliability, Show quality and Combined."""
    now, tr = pillars(week), _trend(records, week["date"])
    f = lambda v: "–" if v is None else f"{v:.1f}"                       # noqa: E731
    td = f'style="font-size:13px;padding:4px 10px;text-align:right;color:{C["text"]}"'
    head = "".join(f'<td style="font-size:11px;color:{C["muted"]};text-align:right;padding:0 10px">{h}</td>'
                   for h in ("This week", f"{TREND_WEEKS}-week trend", "vs trend"))
    rows, text = [], []
    for p, label in PILLAR_LABELS:
        a, b = now[p], tr[p]
        d = None if a is None or b is None else round(a - b, 1)
        col = C["muted"] if not d else (C["best"] if d > 0 else C["low"])
        rows.append(f'<tr><td style="font-size:13px;padding:4px 8px 4px 0;white-space:nowrap;color:{C["text"]}">'
                    f'{_esc(label)}</td><td {td}><b>{f(a)}</b></td><td {td}>{f(b)}</td>'
                    f'<td {td}><span style="color:{col}">{"–" if d is None else f"{d:+.1f}"}</span></td></tr>')
        text.append(f"  {label}: {f(a)} this week, {f(b)} {TREND_WEEKS}-week trend")
    pn, pt = products(week), product_trend(records, week["date"])   # each product apart (Steven, 12-15)
    for k, label, _ in PRODUCT_LABELS:
        a, b = pn[k], pt[k]
        if a is None and b is None:
            continue
        d = None if a is None or b is None else round(a - b, 1)
        col = C["muted"] if not d else (C["best"] if d > 0 else C["low"])
        rows.append(f'<tr><td style="font-size:13px;padding:4px 8px 4px 0;white-space:nowrap;color:{C["text"]}">'
                    f'{_esc(label)}</td><td {td}><b>{f(a)}</b></td><td {td}>{f(b)}</td>'
                    f'<td {td}><span style="color:{col}">{"–" if d is None else f"{d:+.1f}"}</span></td></tr>')
        text.append(f"  {label}: {f(a)} this week, {f(b)} {TREND_WEEKS}-week trend")
    n = len(tr["weeks"])
    note = (f'<p style="margin:8px 0 0;font-size:12px;color:{C["muted"]}">Out of 100. Reliability is Timeliness &amp; '
            f'cadence alone (the machines); show quality is the other nine characteristics, weights rescaled; combined '
            f'is the overall score; the newsletter and the podcast are also scored on their own. Trend: mean of the {n} critic week{"s" if n != 1 else ""} in the last '
            f'{TREND_WEEKS} ({_esc(", ".join(x[5:] for x in tr["weeks"]))}); a missing week is skipped.</p>')
    html = (f'<table role="presentation" cellpadding="0" cellspacing="0"><tr><td></td>{head}</tr>{"".join(rows)}'
            f'</table>' + note)
    return html, text


def history(root: Path) -> list:
    out = []
    for p in sorted((root / DIR).glob("????-??-??.json")):
        try:
            out.append(json.loads(p.read_text("utf-8")))
        except ValueError:
            continue
    return out


def save(root: Path, week: dict) -> Path:
    for s in week.get("shows", []):
        s["overall"] = overall(s["scores"])
    week["ours"]["overall"] = overall(week["ours"]["scores"])
    # The pillar split and the trailing trend, saved on the record for `./np critic list` and the dashboard
    # (docs/CRITIC.md "Trend reporting"). Past records are not rewritten: pillars()/trend() compute them on the fly.
    week["ours"]["pillars"] = pillars(week)
    others = [w for w in history(root) if w.get("date") != week["date"]]
    week["ours"]["trend"] = _trend(others + [week], week["date"])
    p = root / DIR / f"{week['date']}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(week, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return p


# ---------------------------------------------------------------- charts (HTML tables)
def _bar(value: float, scale: float, color: str, h: int = 12) -> str:
    pct = max(0.0, min(100.0, 100.0 * value / scale))
    rest = 100 - pct
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td style="width:{pct:.0f}%;background:{color};height:{h}px;border-radius:3px"></td>'
            + (f'<td style="width:{rest:.0f}%;height:{h}px"></td>' if rest > 0 else "") + "</tr></table>")


def _esc(s) -> str:
    return htmllib.escape(str(s))


def chart_by_dimension(week: dict) -> str:
    """Our score per characteristic against the field average and the best show."""
    shows = week.get("shows", [])
    rows = []
    for k, label, w in DIMS:
        vals = [s["scores"].get(k, 0) for s in shows]
        avg = sum(vals) / len(vals) if vals else 0
        best = max(shows, key=lambda s: s["scores"].get(k, 0)) if shows else None
        us = week["ours"]["scores"].get(k, 0)
        color = C["low"] if us < avg - 0.5 else C["us"]
        rows.append(
            f'<tr><td style="padding:6px 8px 6px 0;font-size:13px;color:{C["text"]};white-space:nowrap">{_esc(label)}'
            f'<div style="font-size:11px;color:{C["muted"]}">weight {w}</div></td>'
            f'<td style="padding:6px 0;width:100%">{_bar(us, 10, color)}<div style="height:3px"></div>{_bar(avg, 10, C["field"], 6)}</td>'
            f'<td style="padding:6px 0 6px 8px;font-size:13px;white-space:nowrap;color:{C["text"]}"><b>{us:g}</b> '
            f'<span style="color:{C["muted"]}">avg {avg:.1f} · best {best["scores"].get(k, 0) if best else 0:g} '
            f'({_esc((best or {}).get("name", "")[:18])})</span></td></tr>')
    legend = (f'<div style="font-size:12px;color:{C["muted"]};margin:0 0 8px">'
              f'<span style="color:{C["us"]}">■</span> us &nbsp; <span style="color:{C["low"]}">■</span> us, below the field '
              f'&nbsp; <span style="color:{C["field"]}">■</span> field average (out of 10)</div>')
    return legend + f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rows)}</table>'


def chart_craft(week: dict) -> str:
    """Craft scores (judged) for us against the field, and the code-measured numbers when the week has them."""
    shows = [s for s in week.get("shows", []) if s.get("craft")]
    ours = (week.get("ours") or {}).get("craft") or {}
    if not (shows or ours):
        return ""
    rows = []
    for k, label in CRAFT:
        vals = [s["craft"].get(k) for s in shows if isinstance(s["craft"].get(k), (int, float))]
        avg = sum(vals) / len(vals) if vals else 0
        best = max(shows, key=lambda s: s["craft"].get(k) or 0) if shows else None
        us = ours.get(k) or 0
        color = C["low"] if us < avg - 0.5 else C["us"]
        rows.append(
            f'<tr><td style="padding:6px 8px 6px 0;font-size:13px;color:{C["text"]};white-space:nowrap">{_esc(label)}</td>'
            f'<td style="padding:6px 0;width:100%">{_bar(us, 10, color)}<div style="height:3px"></div>{_bar(avg, 10, C["field"], 6)}</td>'
            f'<td style="padding:6px 0 6px 8px;font-size:13px;white-space:nowrap;color:{C["text"]}"><b>{us:g}</b> '
            f'<span style="color:{C["muted"]}">avg {avg:.1f} · best {(best or {}).get("craft", {}).get(k, 0) or 0:g} '
            f'({_esc((best or {}).get("name", "")[:18])})</span></td></tr>')
    out = f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rows)}</table>'
    meas = week.get("measured") or {}
    if meas:
        cols = [("para_words", "words/para"), ("long_sent_pct", "long sent %"), ("repeat_per_1k", "repeats/1k"),
                ("filler_per_1k", "filler/1k"), ("grade", "grade")]
        head = "".join(f'<th style="text-align:right;padding:3px 6px;font-size:11px;color:{C["muted"]}">{_esc(l)}</th>' for _, l in cols)
        body = "".join(
            f'<tr><td style="padding:3px 6px 3px 0;font-size:12px;color:{C["text"]}{";font-weight:700" if n == OURS else ""}">{_esc(n[:34])}</td>'
            + "".join(f'<td style="text-align:right;padding:3px 6px;font-size:12px">{"" if v.get(k) is None else _esc(v.get(k))}</td>' for k, _ in cols)
            + "</tr>" for n, v in sorted(meas.items(), key=lambda x: (x[0] != OURS, x[0])))
        out += (f'<p style="margin:10px 0 4px;font-size:12px;color:{C["muted"]}">Measured the same way for every newsletter '
                f'we receive (medians, last two weeks):</p><table role="presentation" cellpadding="0" cellspacing="0">'
                f'<tr><th></th>{head}</tr>{body}</table>')
    return out


def chart_ranking(week: dict) -> str:
    rows = sorted([(s["name"], s["overall"]) for s in week.get("shows", [])] + [(OURS, week["ours"]["overall"])],
                  key=lambda r: -r[1])
    out = []
    for i, (name, score) in enumerate(rows, 1):
        us = name == OURS
        out.append(f'<tr><td style="padding:4px 8px 4px 0;font-size:13px;white-space:nowrap;color:{C["text"]};'
                   f'font-weight:{700 if us else 400}">{i}. {_esc(name)}</td>'
                   f'<td style="padding:4px 0;width:100%">{_bar(score, 100, C["us"] if us else C["field"])}</td>'
                   f'<td style="padding:4px 0 4px 8px;font-size:13px;font-weight:{700 if us else 400}">{score:.1f}</td></tr>')
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(out)}</table>'


def chart_trend(weeks: list, n: int = 8) -> str:
    """Our score per characteristic over the last n weeks: one small bar per week."""
    weeks = weeks[-n:]
    note = (f'<p style="font-size:12px;color:{C["muted"]};margin:8px 0 0">First week on record: each Saturday adds a '
            f'bar per characteristic, so the trend shows from next week.</p>') if len(weeks) == 1 else ""
    head = "".join(f'<td style="font-size:11px;color:{C["muted"]};text-align:center;padding:0 2px">'
                   f'{_esc(w["date"][5:])}</td>' for w in weeks)
    rows = []
    for k, label, _ in [("overall", "Overall (÷10)", 0)] + DIMS:
        cells = []
        for w in weeks:
            v = w["ours"]["overall"] / 10 if k == "overall" else w["ours"]["scores"].get(k, 0)
            hpx = int(round(4 + 3.2 * v))
            cells.append(f'<td style="vertical-align:bottom;text-align:center;padding:0 2px">'
                         f'<div style="font-size:10px;color:{C["muted"]}">{v:.1f}</div>'
                         f'<div style="height:{hpx}px;width:14px;margin:0 auto;background:{C["us"]};border-radius:2px">'
                         f'</div></td>')
        first, last = (weeks[0]["ours"]["overall"] / 10, weeks[-1]["ours"]["overall"] / 10) if k == "overall" else \
            (weeks[0]["ours"]["scores"].get(k, 0), weeks[-1]["ours"]["scores"].get(k, 0))
        d = last - first
        arrow = f'<span style="color:{C["best"] if d > 0 else (C["low"] if d < 0 else C["muted"])}">' \
                f'{"▲" if d > 0 else ("▼" if d < 0 else "·")} {d:+.1f}</span>'
        rows.append(f'<tr><td style="font-size:12px;padding:4px 8px 4px 0;white-space:nowrap">{_esc(label)}</td>'
                    f'{"".join(cells)}<td style="font-size:12px;padding-left:8px;white-space:nowrap">{arrow}</td></tr>')
    return (f'<table role="presentation" cellpadding="0" cellspacing="0"><tr><td></td>{head}<td></td></tr>'
            f'{"".join(rows)}</table>' + note)


def chart_field(weeks: list, n: int = 6) -> str:
    """Overall score of every show (and us) over the last n weeks, newest right: the running trend in email form."""
    weeks = weeks[-n:]
    names = sorted({s["name"] for w in weeks for s in w.get("shows", [])})
    def val(w, name):
        if name == OURS:
            return w["ours"].get("overall")
        return next((s.get("overall") for s in w.get("shows", []) if s["name"] == name), None)
    rows = sorted([OURS] + names, key=lambda nm: -(val(weeks[-1], nm) or 0))
    head = "".join(f'<td style="font-size:11px;color:{C["muted"]};text-align:right;padding:0 6px">{_esc(w["date"][5:])}</td>'
                   for w in weeks)
    body = []
    for nm in rows:
        us = nm == OURS
        cells = "".join(f'<td style="font-size:12px;text-align:right;padding:2px 6px;{"font-weight:700;color:" + C["us"] if us else ""}">'
                        f'{"" if val(w, nm) is None else f"{val(w, nm):.1f}"}</td>' for w in weeks)
        body.append(f'<tr><td style="font-size:12px;padding:2px 8px 2px 0;white-space:nowrap;{"font-weight:700" if us else ""}">'
                    f'{_esc(nm)}</td>{cells}</tr>')
    return (f'<table role="presentation" cellpadding="0" cellspacing="0"><tr><td></td>{head}</tr>{"".join(body)}</table>'
            f'<p style="font-size:12px;color:{C["muted"]};margin:8px 0 0">Line charts of every characteristic: dashboard → Quality.</p>')


# ---------------------------------------------------------------- the email
def shipped(root: Path, since: str, until: str) -> list:
    p = root / "data" / "state" / "releases.jsonl"
    rows = []
    for x in (p.read_text("utf-8").splitlines() if p.exists() else []):
        try:
            r = json.loads(x)
        except ValueError:
            continue
        if since <= r.get("at", "")[:10] <= until and r.get("kind") == "release":
            rows.append(f"v{r['version']}: {r.get('note', '').replace('reviewed:', '').strip()[:140]}")
    return rows


def pronunciation(root: Path, cfg: dict | None, end: str, days: int = 7, limit: int = 10) -> tuple:
    """The weekly pronunciation review's top candidates (pipeline/pronreview.py) -> (html, text lines). Never raises:
    without misaki (the voice's G2P) or on any error the section says so and the email still goes."""
    try:
        from . import pronreview
        rep = pronreview.build(root, cfg or {}, days=days, end=end)
    except Exception as e:  # noqa: BLE001 - a section of a private email, never a failure
        msg = f"Pronunciation review unavailable: {type(e).__name__}: {e}"[:200]
        return f'<p style="margin:0;font-size:13px;color:{C["muted"]}">{_esc(msg)}</p>', [msg]
    rows = rep.get("candidates", [])[:limit]
    cnt = rep.get("counts") or {}
    summary = (f"{len(rep.get('candidates', []))} candidates in the last {days} days: {cnt.get('prefix', 0)} prefix "
               f"compounds, {cnt.get('misheard', 0)} names misheard, {cnt.get('lint', 0)} lint tokens, "
               f"{cnt.get('unknown', 0)} words the voice's dictionary doesn't know.")
    warn = "" if rep.get("misaki", True) else (rep.get("error") or "misaki unavailable") + \
        ": the prefix and unknown-word checks were skipped."
    lines = [summary] + ([warn] if warn else [])
    th = f'style="text-align:left;padding:3px 8px 3px 0;font-size:11px;color:{C["muted"]}"'
    td = f'style="padding:3px 8px 3px 0;font-size:12px;color:{C["text"]};vertical-align:top"'
    body = []
    for x in rows:
        entry = "; ".join(pronreview.entry_lines(x))
        if entry and x.get("changes") is False:
            entry += " (no change in the voice: needs a better respelling)"
        hint = entry or (f'heard "{x["heard"]}"' if x.get("heard") else "") or x.get("note", "")
        body.append(f'<tr><td {td}><b>{_esc(x["word"])}</b></td><td {td}>{_esc(", ".join(x["sources"]))}</td>'
                    f'<td {td}>{len(x["days"])}</td><td {td}>{_esc(hint)}</td></tr>')
        lines.append(f"  {x['word']} ({', '.join(x['sources'])}; {len(x['days'])}d){': ' + hint if hint else ''}")
    html = (f'<p style="margin:0 0 8px;font-size:13px;color:{C["text"]}">{_esc(summary)}</p>'
            + (f'<p style="margin:0 0 8px;font-size:13px;color:{C["low"]}">{_esc(warn)}</p>' if warn else ""))
    if body:
        html += (f'<table role="presentation" cellpadding="0" cellspacing="0"><tr><th {th}>Word</th><th {th}>From</th>'
                 f'<th {th}>Days</th><th {th}>Proposed entry / heard as</th></tr>{"".join(body)}</table>')
    html += (f'<p style="margin:8px 0 0;font-size:12px;color:{C["muted"]}">Full list: ./np pronounce review. '
             f'Entries go in pronunciations.yaml; audition names with ./np say first.</p>')
    h2, l2 = pronunciation_auto(root, end, days)
    h3, l3 = pronunciation_lint(root)
    return html + h3 + h2, lines + l3 + l2


def pronunciation_lint(root: Path) -> tuple:
    """Acronym entries the last voicing found not said as their letters (data/pronunciation/lint.json, written by
    pronauto.checked_table; 12-19 "API" said "I P I"). They were voiced as letters; the table line still needs the
    fix shown. -> (html, text lines); nothing when clean or never checked."""
    try:
        probs = json.loads((root / "data" / "pronunciation" / "lint.json").read_text("utf-8")).get("problems") or []
    except (OSError, ValueError, AttributeError):
        return "", []
    if not probs:
        return "", []
    head = (f"{len(probs)} acronym entr{'y' if len(probs) == 1 else 'ies'} in pronunciations.yaml not said as "
            f"letters (voiced as letters meanwhile; fix the line, ./np pronounce check):")
    items = [f'{b["key"]}: "{b["value"]}" -> "{b["proposed"]}"' for b in probs[:12]]
    html = (f'<p style="margin:8px 0 4px;font-size:13px;color:{C["low"]}">{_esc(head)}</p><ul style="margin:0">'
            + "".join(f'<li style="font-size:12px;color:{C["text"]}">{_esc(i)}</li>' for i in items) + "</ul>")
    return html, [head] + [f"  {i}" for i in items]


def pronunciation_auto(root: Path, end: str, days: int = 7) -> tuple:
    """The week's automatic pronunciation work (pipeline/pronauto.py): entries added before voicing, entries
    researched with a source, and the words no source settled, as numbered questions. -> (html, text lines)."""
    try:
        from . import pronauto
        wk = pronauto.week(root, end, days)
    except Exception as e:  # noqa: BLE001
        msg = f"Automatic pronunciations unavailable: {type(e).__name__}: {e}"[:200]
        return f'<p style="margin:8px 0 0;font-size:13px;color:{C["muted"]}">{_esc(msg)}</p>', [msg]
    p = f'style="margin:8px 0 4px;font-size:13px;color:{C["text"]}"'
    li = f'style="font-size:12px;color:{C["text"]}"'
    html, lines = "", []

    def block(title, rows, fmt, ordered=False):
        nonlocal html, lines
        if not rows:
            return
        tag = "ol" if ordered else "ul"
        html += f'<p {p}><b>{_esc(title)}</b></p><{tag} style="margin:0;padding-left:20px">' + \
            "".join(f"<li {li}>{_esc(fmt(r))}</li>" for r in rows) + f"</{tag}>"
        lines.append(title)
        lines.extend(f"  {i}. {fmt(r)}" if ordered else f"  - {fmt(r)}" for i, r in enumerate(rows, 1))

    block(f"Added automatically this week ({len(wk['auto'])}, prefix compounds the voice's dictionary verified)", wk["auto"],
          lambda r: f"{r['word']} → {r.get('entry')} ({r.get('reason') or r.get('how')}, {r.get('date')})")
    block(f"Researched and added ({len(wk['researched'])})", wk["researched"],
          lambda r: f"{r['word']} → {r.get('entry')} (source: {r.get('source')})")
    if wk["fine"]:
        line = "Researched, the voice already says it right: " + ", ".join(r["word"] for r in wk["fine"])
        html += f'<p {p}>{_esc(line)}</p>'
        lines.append(line)
    block("Questions for you: how are these said? (no source settled it)", wk["questions"],
          lambda r: f"{r['word']}" + (f": {r['evidence']}" if r.get("evidence") else ""), ordered=True)
    return html, lines


def not_relevant(root: Path, end: str, days: int = 7) -> tuple:
    """The week's "not relevant" marks (pipeline/notrelevant.py, 12-14), mentions grouped by company, and for a company
    with 2+ marks a proposed watchlist.yaml change, as text for Steven to approve (never written) -> (html, text
    lines). Never raises."""
    try:
        from . import notrelevant, watchlist
        wk = notrelevant.weekly(root, end, days)
        cos = {c["name"].lower(): c for c in watchlist.load(root)}
    except Exception as e:  # noqa: BLE001 - a section of a private email, never a failure
        msg = f"Not-relevant marks unavailable: {type(e).__name__}: {e}"[:200]
        return f'<p style="margin:0;font-size:13px;color:{C["muted"]}">{_esc(msg)}</p>', [msg]
    by, sugg = wk["mentions"], wk["suggestions"]
    if not by and not sugg:
        msg = f"No marks in the last {days} days."
        return f'<p style="margin:0;font-size:13px;color:{C["muted"]}">{msg}</p>', [msg]
    li = f'style="font-size:13px;margin:0 0 6px;color:{C["text"]}"'
    html, lines, props = "", [], []
    if by:
        html += '<ul style="margin:0 0 8px;padding-left:20px">'
        for name, rows in by.items():
            items = "; ".join(f'"{r.get("title", "")[:90]}"' + (f" ({r['why']})" if r.get("why") else "") for r in rows[:5])
            html += f'<li {li}><b>{_esc(name)}</b> · {len(rows)}: {_esc(items)}</li>'
            lines.append(f"  {name} ({len(rows)}): {items}")
            if len(rows) >= 2:
                props.append(notrelevant.propose(cos.get(name.lower()), name, rows))
        html += "</ul>"
    if sugg:
        s = "; ".join(r.get("topic") or r.get("title", "") for r in sugg[:8])
        html += f'<p style="margin:0 0 8px;font-size:13px;color:{C["text"]}"><b>Deep-dive suggestions</b> · {len(sugg)}: {_esc(s)}</p>'
        lines.append(f"  Deep-dive suggestions ({len(sugg)}): {s}")
    if props:
        html += (f'<p style="margin:8px 0 4px;font-size:13px;color:{C["text"]}"><b>Proposed watchlist.yaml changes</b> '
                 f'(for your OK; nothing is changed until you edit the file):</p><ul style="margin:0;padding-left:20px">'
                 + "".join(f'<li style="font-size:12px;margin:0 0 4px;font-family:Menlo,monospace;color:{C["text"]}">'
                           f'{_esc(p)}</li>' for p in props) + "</ul>")
        lines += ["  Proposed watchlist.yaml changes (for your OK, never written):"] + [f"    {p}" for p in props]
    return html, lines


def _metrics(root: Path, cfg: dict | None, end: str, slack_call=None, lister=None):
    from . import weekly
    m = weekly.collect(root, cfg or {}, end, slack_call=slack_call, lister=lister)
    return m, weekly


def render_metrics_only(root: Path, date: str, cfg: dict | None = None, slack_call=None, lister=None) -> dict:
    """A week with no critic result (the Saturday session didn't run): the numbers go out anyway."""
    m, weekly = _metrics(root, cfg, date, slack_call, lister)
    blocks, T = weekly.section(m, C)
    d = dt.date.fromisoformat(date)
    subject = f"AI Briefing · Weekly report · {d.strftime('%a %b')} {d.day}: {weekly.headline(m)}"
    cell = f'style="padding:20px 22px;background:{C["panel"]};border:1px solid {C["border"]};border-radius:14px"'
    head = (f'<tr><td {cell}><div style="font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:{C["muted"]}">'
            f'Weekly report · private</div><h1 style="margin:8px 0 6px;font-size:22px;color:{C["text"]}">'
            f'{_esc(weekly.headline(m))}</h1><p style="margin:0;font-size:14px;color:{C["text"]}">No critic result this '
            f'week: the Saturday critic session did not save one (data/critic/{_esc(date)}.json).</p></td></tr>')
    pron_html, pron_text = pronunciation(root, cfg, date)
    nr_html, nr_text = not_relevant(root, date)
    sp = '<tr><td style="height:14px"></td></tr>'
    H2 = f'style="margin:0 0 10px;font-size:17px;color:{C["text"]}"'
    blocks += [sp + f'<tr><td {cell}><h2 {H2}>Pronunciation review</h2>{pron_html}</td></tr>',
               sp + f'<tr><td {cell}><h2 {H2}>Marked not relevant this week</h2>{nr_html}</td></tr>']
    html = _page([head] + blocks)
    text = "\n".join([subject, "", "No critic result this week."] + T + ["", "PRONUNCIATION REVIEW"] + pron_text
                     + ["", "MARKED NOT RELEVANT THIS WEEK"] + nr_text)
    return {"subject": subject, "html": html, "text": text, "date": date, "critic": False}


def _page(blocks: list) -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            f'initial-scale=1"></head><body style="margin:0;background:{C["bg"]}"><table role="presentation" width="100%" '
            f'cellpadding="0" cellspacing="0" style="background:{C["bg"]}"><tr><td align="center" style="padding:18px 10px">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:680px;'
            f'font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif">{"".join(blocks)}</table></td></tr></table>'
            f'</body></html>')


def render(root: Path, date: str | None = None, cfg: dict | None = None, slack_call=None, lister=None) -> dict:
    """The Saturday email: the critic's scores with the week's numbers (pipeline/weekly.py). DATE with no critic
    result for it -> the numbers alone (render_metrics_only)."""
    weeks = history(root)
    if date and not any(w["date"] == date for w in weeks):
        return render_metrics_only(root, date, cfg, slack_call, lister)
    if not weeks:
        raise RuntimeError("no critic results yet (data/critic/*.json)")
    week = next((w for w in weeks if w["date"] == date), weeks[-1]) if date else weeks[-1]
    upto = [w for w in weeks if w["date"] <= week["date"]]
    prev = upto[-2] if len(upto) > 1 else None
    ours = week["ours"]
    rank_rows = sorted([s["overall"] for s in week["shows"]] + [ours["overall"]], reverse=True)
    rank = rank_rows.index(ours["overall"]) + 1
    delta = f"{ours['overall'] - prev['ours']['overall']:+.1f} since {prev['date']}" if prev else "First week on record"
    gaps = sorted(DIMS, key=lambda d: ours["scores"].get(d[0], 0) - max(s["scores"].get(d[0], 0) for s in week["shows"]))
    top = week.get("suggestions", [])[:5]
    since = (dt.date.fromisoformat(week["date"]) - dt.timedelta(days=7)).isoformat()
    ships = shipped(root, since, week["date"])
    d = dt.date.fromisoformat(week["date"])
    m, weekly = _metrics(root, cfg, week["date"], slack_call, lister)
    subject = (f"AI Briefing · Weekly critic and report · {d.strftime('%a %b')} {d.day}: {ours['overall']:.1f}/100, "
               f"#{rank} of {len(rank_rows)} · {weekly.headline(m)}")
    pillars_html, pillars_text = chart_pillars(week, upto)
    cell = f'style="padding:20px 22px;background:{C["panel"]};border:1px solid {C["border"]};border-radius:14px"'
    H2 = f'style="margin:0 0 10px;font-size:17px;color:{C["text"]}"'
    P = f'style="margin:0 0 10px;font-size:14px;line-height:1.55;color:{C["text"]}"'
    sp = '<tr><td style="height:14px"></td></tr>'
    blocks = [
        f'<tr><td {cell}><div style="font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:{C["muted"]}">'
        f'Weekly critic · private</div><h1 style="margin:8px 0 6px;font-size:24px;color:{C["text"]}">'
        f'{ours["overall"]:.1f} / 100 · #{rank} of {len(rank_rows)}</h1>'
        f'<p {P}>{_esc(delta)}. Written edition {ours.get("written_overall", ours["overall"]):.1f}, podcast '
        f'{ours.get("podcast_overall", ours["overall"]):.1f}. Biggest gaps to the best show: '
        f'{", ".join(_esc(lbl) for _, lbl, _ in gaps[:3])}.</p>'
        f'<p style="margin:0;font-size:12px;color:{C["muted"]}">{_esc(week.get("method", ""))}</p></td></tr>',
        sp + f'<tr><td {cell}><h2 {H2}>Top suggestions this week</h2><ol style="margin:0;padding-left:20px">'
        + "".join(f'<li style="margin:0 0 10px;font-size:14px;line-height:1.5;color:{C["text"]}"><b>{_esc(s["title"])}</b>'
                  f'<br><span style="color:{C["muted"]}">{_esc(s.get("evidence", ""))}</span><br>'
                  f'Recommended: {_esc(next((o for o in s.get("options", []) if o.startswith(s.get("pick", "A"))), (s.get("options") or [""])[0]))}</li>'
                  for s in top) + "</ol>"
        + (f'<p {P}><b>Suggested first batch:</b> {_esc("; ".join(week.get("first_batch", [])))}</p>' if week.get("first_batch") else "")
        + "</td></tr>",
        sp + f'<tr><td {cell}><h2 {H2}>Reliability and show quality</h2>{pillars_html}</td></tr>',
        sp + f'<tr><td {cell}><h2 {H2}>How we stack up, by characteristic</h2>{chart_by_dimension(week)}</td></tr>',
        *([sp + f'<tr><td {cell}><h2 {H2}>Craft: pace, paragraphs, focus, clarity, repetition</h2>{chart_craft(week)}</td></tr>']
          if chart_craft(week) else []),
        sp + f'<tr><td {cell}><h2 {H2}>Overall ranking (latest episode or issue each)</h2>{chart_ranking(week)}</td></tr>',
        sp + f'<tr><td {cell}><h2 {H2}>Our trend</h2>{chart_trend(upto)}</td></tr>',
        sp + f'<tr><td {cell}><h2 {H2}>The field over time (overall)</h2>{chart_field(upto)}</td></tr>',
    ]
    m_blocks, m_text = weekly.section(m, C)
    blocks[1:1] = m_blocks[:2]                       # readers and quality right under the score
    blocks += m_blocks[2:3]                          # sources after the field charts
    if ships:
        blocks.append(sp + f'<tr><td {cell}><h2 {H2}>Shipped this week</h2><ul style="margin:0;padding-left:20px">'
                      + "".join(f'<li style="font-size:13px;margin:0 0 4px">{_esc(x)}</li>' for x in ships) + "</ul></td></tr>")
    pron_html, pron_text = pronunciation(root, cfg, week["date"])
    blocks.append(sp + f'<tr><td {cell}><h2 {H2}>Pronunciation review</h2>{pron_html}</td></tr>')
    nr_html, nr_text = not_relevant(root, week["date"])
    blocks.append(sp + f'<tr><td {cell}><h2 {H2}>Marked not relevant this week</h2>{nr_html}</td></tr>')
    if week.get("strengths"):
        blocks.append(sp + f'<tr><td {cell}><h2 {H2}>Keep doing</h2><ul style="margin:0;padding-left:20px">'
                      + "".join(f'<li style="font-size:13px;margin:0 0 4px">{_esc(x)}</li>' for x in week["strengths"])
                      + "</ul></td></tr>")
    rest = week.get("suggestions", [])[5:]
    if rest:
        blocks.append(sp + f'<tr><td {cell}><h2 {H2}>Other suggestions</h2><ol start="6" style="margin:0;padding-left:20px">'
                      + "".join(f'<li style="font-size:13px;margin:0 0 6px">{_esc(s["title"])}</li>' for s in rest)
                      + "</ol></td></tr>")
    shows = "".join(f'<li style="font-size:12px;margin:0 0 3px">{_esc(s["name"])}: '
                    f'<a href="{_esc(s.get("link", ""))}" style="color:{C["us"]}">{_esc(s.get("episode", "")[:80])}</a> '
                    f'({_esc(s.get("date", ""))}) · {s["overall"]:.1f}</li>' for s in week["shows"])
    blocks.append(sp + f'<tr><td {cell}><h2 {H2}>What was rated</h2><ul style="margin:0;padding-left:20px">{shows}</ul>'
                  f'<p style="margin:8px 0 0;font-size:12px;color:{C["muted"]}">Rubric (weights): '
                  + _esc(", ".join(f"{lbl} {w}" for _, lbl, w in DIMS)) + ". Each 1-10; overall = weighted sum ÷ 10."
                  + (f" {_esc(week['notes'])}" if week.get("notes") else "") + "</p></td></tr>")
    blocks += m_blocks[3:]                           # the dashboard links last
    html = _page(blocks)
    L = [subject, "", f"{ours['overall']:.1f}/100, #{rank} of {len(rank_rows)} ({delta}).", "", "TOP SUGGESTIONS"]
    L += [f"{i}. {s['title']}: {s.get('evidence', '')}" for i, s in enumerate(top, 1)]
    L += m_text[:m_text.index("SOURCES") - 1]
    L += ["", f"RELIABILITY AND SHOW QUALITY (this week, {TREND_WEEKS}-week trend)"] + pillars_text
    L += ["", "BY CHARACTERISTIC (us / field avg)"]
    for k, label, w in DIMS:
        vals = [s["scores"].get(k, 0) for s in week["shows"]]
        L.append(f"  {label} ({w}): {ours['scores'].get(k, 0):g} / {sum(vals) / len(vals):.1f}")
    L += ["", "RANKING"] + [f"  {n}: {v:.1f}" for n, v in sorted([(s["name"], s["overall"]) for s in week["shows"]]
                                                                + [(OURS, ours["overall"])], key=lambda r: -r[1])]
    if ships:
        L += ["", "SHIPPED THIS WEEK"] + [f"  {x}" for x in ships]
    L += ["", "PRONUNCIATION REVIEW"] + pron_text
    L += ["", "MARKED NOT RELEVANT THIS WEEK"] + nr_text
    L += m_text[m_text.index("SOURCES") - 1:]
    return {"subject": subject, "html": html, "text": "\n".join(L), "date": week["date"], "critic": True}


def sent_on(root: Path, date: str) -> bool:
    """A weekly email already went out for DATE (with or without the critic's scores)."""
    try:
        rows = [json.loads(x) for x in (root / DIR / "sent.jsonl").read_text("utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return False
    return any(r.get("date") == date for r in rows)


def send(root: Path, cfg: dict, date: str | None = None) -> str:
    """To the owner only (email.test_to), through the gated mailer."""
    from . import mailer
    m = render(root, date, cfg)
    to = mailer.ecfg(cfg).get("test_to")
    if not to:
        raise RuntimeError("email.test_to (the owner's address) is not set")
    mailer.call(cfg, "send", subject=m["subject"], html=mailer.defuse(m["html"]), text=mailer.defuse(m["text"]), to=to)
    p = root / DIR / "sent.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"date": m["date"], "at": dt.datetime.now().isoformat(timespec="seconds"),
                            "critic": m.get("critic", True)}) + "\n")
    return f"weekly report for {m['date']} sent to the owner" + ("" if m.get("critic") else " (no critic result)")
