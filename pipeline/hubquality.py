"""The quality story on the project's hub page (Steven, 12-15: "promote quality assessments (not traffic) more highly
on the project main page ... highlight changes in quality in graphs with explanations ... indicate also when issue
fixed or will be fixed. show only ours and anonymize the others ... goals clearly stated").

- weekly(): the weekly critic (data/critic/*.json): our overall, the field median and rank. Other shows are never
  named or scored one by one: only the median of the field and our place in it leave this module.
- daily(): the daily scorecard (data/quality/*.json): checks passed of checks run.
- timeline(): docs/public/quality-timeline.yaml: strategy, goals, events (what moved the score, when it was or will be
  fixed), the roadmap and what addresses each frequent miss. Written for the public page.
- section(): the HTML panels, charts as inline SVG (a <title> on every mark for hover, a table under each chart).
"""
from __future__ import annotations

import datetime as dt
import html
import json
from pathlib import Path

import yaml

TIMELINE = "docs/public/quality-timeline.yaml"
TEAL, FIELD = "#0f7d8f", "#9aa0a6"          # ours; the field median (recessive, dashed, labelled)
KIND = {"problem": ("▲", "#b5472f", "Problem"), "fix": ("✓", "#2f7d4f", "Fix"), "change": ("●", TEAL, "Change")}
STATUS = {"shipped": "Shipped", "planned": "Planned", "considering": "Under consideration"}


def _d(s) -> dt.date:
    return s if isinstance(s, dt.date) else dt.date.fromisoformat(str(s)[:10])


def _median(xs: list) -> float:
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def weekly(root: Path) -> list:
    """[{date, ours, field_median, rank, of}] oldest first; weeks without a stored overall are skipped."""
    from .critic import overall
    out = []
    for f in sorted((root / "data" / "critic").glob("*.json")):
        try:
            c = json.loads(f.read_text("utf-8"))
            ours = float(c["ours"]["overall"])
            field = [overall(s["scores"]) for s in c.get("shows") or [] if s.get("scores")]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not field:
            continue
        o = c["ours"]
        out.append({"date": f.stem, "ours": round(ours, 1), "field_median": round(_median(field), 1),
                    "rank": 1 + sum(x > ours for x in field), "of": len(field) + 1,
                    "newsletter": o.get("written_overall"), "podcast": o.get("podcast_overall")})
    return out


def daily(root: Path, days: int = 45) -> list:
    """[{day, passed, total, misses}] for the last DAYS scorecards, oldest first."""
    out = []
    for f in sorted((root / "data" / "quality").glob("*.json"))[-days:]:
        try:
            q = json.loads(f.read_text("utf-8"))
            passed, total = int(q["passed"]), int(q["total"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        out.append({"day": q.get("day") or f.stem, "passed": passed, "total": total,
                    "misses": [c.get("label", "") for c in q.get("checks") or [] if c.get("ok") is False]})
    return out


def timeline(root: Path) -> dict:
    try:
        return yaml.safe_load((root / TIMELINE).read_text("utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}


def _x(d: dt.date, d0: dt.date, d1: dt.date, x0: float, x1: float) -> float:
    span = max((d1 - d0).days, 1)
    return x0 + (x1 - x0) * (d - d0).days / span


def critic_chart(weeks: list, tl: dict, e) -> str:
    """Our weekly score and the field median, the critic goals as targets, numbered event markers on the axis."""
    if not weeks:
        return ""
    goals = [g for g in tl.get("goals") or [] if g.get("metric") == "critic"]
    events = tl.get("events") or []
    d0 = _d(weeks[0]["date"]) - dt.timedelta(days=3)
    d1 = max(_d(w["date"]) for w in weeks) + dt.timedelta(days=5)
    W, H, L, R, T, B = 680, 280, 40, 92, 16, 56
    lo, hi = 50, 90
    X = lambda d: _x(_d(d), d0, d1, L, W - R)  # noqa: E731
    Y = lambda v: T + (H - T - B) * (hi - v) / (hi - lo)  # noqa: E731
    g = []
    for v in range(lo, hi + 1, 10):              # recessive grid
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="hq-grid"/>'
                 f'<text x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end" class="hq-ax">{v}</text>')
    m = d0.replace(day=1)
    while m <= d1:                               # month ticks
        if m >= d0:
            g.append(f'<text x="{X(m):.1f}" y="{H - B + 16}" text-anchor="middle" class="hq-ax">{m:%b}</text>')
        m = (m + dt.timedelta(days=32)).replace(day=1)
    fm = " ".join(f"{X(w['date']):.1f},{Y(w['field_median']):.1f}" for w in weeks)
    us = " ".join(f"{X(w['date']):.1f},{Y(w['ours']):.1f}" for w in weeks)
    g.append(f'<polyline points="{fm}" class="hq-field"/>')
    g.append(f'<polyline points="{us}" class="hq-ours"/>')
    for w in weeks:
        g.append(f'<circle cx="{X(w["date"]):.1f}" cy="{Y(w["field_median"]):.1f}" r="3" class="hq-fieldpt">'
                 f'<title>{e(w["date"])}: field median {w["field_median"]}</title></circle>')
        g.append(f'<circle cx="{X(w["date"]):.1f}" cy="{Y(w["ours"]):.1f}" r="4.5" class="hq-ourspt">'
                 f'<title>{e(w["date"])}: AI Briefing {w["ours"]} (#{w["rank"]} of {w["of"]}); field median '
                 f'{w["field_median"]}</title></circle>')
    last = weeks[-1]                             # direct labels at the line ends (left of the goal labels)
    g.append(f'<text x="{X(last["date"]) + 8:.1f}" y="{Y(last["ours"]) + 4:.1f}" class="hq-lab hq-ourslab">'
             f'Us {last["ours"]}</text>')
    g.append(f'<text x="{X(last["date"]) + 8:.1f}" y="{Y(last["field_median"]) + 4:.1f}" class="hq-lab">'
             f'Field median {last["field_median"]}</text>')
    for gl in goals:                             # targets: dotted levels, labelled at the right edge
        y = Y(float(gl["target"]))
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}" class="hq-goal">'
                 f'<title>Goal: {e(gl.get("text", ""))}, held {gl.get("hold", 2)} weeks</title></line>'
                 f'<text x="{L + 4}" y="{y - 4:.1f}" class="hq-lab">Goal {gl["target"]}</text>')
    for i, ev in enumerate(events, 1):           # numbered markers under the axis, explained in the list below
        if not d0 <= _d(ev["date"]) <= d1:
            continue
        sym, col, word = KIND.get(ev.get("kind"), KIND["change"])
        x = X(ev["date"])
        g.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{T}" y2="{H - B}" class="hq-evline"/>'
                 f'<g><title>{e(word)}, {e(ev["date"])}: {e(ev["text"])}</title>'
                 f'<circle cx="{x:.1f}" cy="{H - B + 32}" r="9" fill="{col}"/>'
                 f'<text x="{x:.1f}" y="{H - B + 36}" text-anchor="middle" class="hq-evnum">{i}</text></g>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" class="hq-chart" aria-label="Weekly critic score: AI Briefing '
            f'{weeks[0]["ours"]} on {weeks[0]["date"]} to {last["ours"]} on {last["date"]}; field median '
            f'{last["field_median"]}">' + "".join(g) + "</svg>")


def daily_chart(days: list, tl: dict, e) -> str:
    """Checks passed per edition as a share (bars from 0), release markers from the fix events."""
    if not days:
        return ""
    W, H, L, R, T, B = 680, 170, 40, 12, 12, 28
    n = len(days)
    bw = (W - L - R) / n
    Y = lambda v: T + (H - T - B) * (1 - v)  # noqa: E731
    g = [f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="hq-grid"/>'
         f'<text x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end" class="hq-ax">{int(v * 100)}%</text>'
         for v in (0, .5, 1)]
    idx = {d["day"]: i for i, d in enumerate(days)}
    for i, d in enumerate(days):
        s = d["passed"] / d["total"] if d["total"] else 0
        x = L + i * bw + 1
        miss = "; ".join(d["misses"]) or "none"
        g.append(f'<rect x="{x:.1f}" y="{Y(s):.1f}" width="{max(bw - 2, 1):.1f}" height="{Y(0) - Y(s):.1f}" rx="2" '
                 f'class="{"hq-all" if s >= 1 else "hq-bar"}"><title>{e(d["day"])}: {d["passed"]} of {d["total"]} '
                 f'checks passed. Missed: {e(miss)}</title></rect>')
        if i % 7 == 0:
            g.append(f'<text x="{x + bw / 2:.1f}" y="{H - 8}" text-anchor="middle" class="hq-ax">'
                     f'{_d(d["day"]):%b} {_d(d["day"]).day}</text>')
    for ev in tl.get("events") or []:
        if ev.get("kind") == "fix" and str(ev["date"]) in idx:
            x = L + idx[str(ev["date"])] * bw + bw / 2
            g.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{T}" y2="{Y(0):.1f}" class="hq-fixline">'
                     f'<title>{e(ev["text"])}</title></line>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" class="hq-chart" aria-label="Daily checks passed, last {n} '
            f'editions">' + "".join(g) + "</svg>")


def _weeks_all_pass(days: list) -> list:
    """[(Monday, days with every check passed, days scored)] for complete weeks, oldest first."""
    wk: dict = {}
    for d in days:
        day = _d(d["day"])
        k = day - dt.timedelta(days=day.weekday())
        a = wk.setdefault(k, [0, 0])
        a[0] += 1 if d["total"] and d["passed"] >= d["total"] else 0
        a[1] += 1
    return [(k, a[0], a[1]) for k, a in sorted(wk.items()) if a[1] >= 7]


def goal_status(g: dict, weeks: list, days: list) -> str:
    """'Met: held N weeks' or 'Not yet: ...' from the latest measurements."""
    hold = int(g.get("hold") or 2)
    if g.get("metric") in ("critic", "newsletter", "podcast"):
        k = "ours" if g["metric"] == "critic" else g["metric"]
        ws = [w for w in weeks if w.get(k) is not None]
        if not ws:
            return "Not measured yet"
        streak = 0
        for w in reversed(ws):
            if float(w[k]) < float(g["target"]):
                break
            streak += 1
        return (f"Met: held {streak} weeks" if streak >= hold else
                f"Not yet: {ws[-1][k]} now" + (f", {streak} of {hold} weeks" if streak else ""))
    if g.get("metric") == "daily":
        full = _weeks_all_pass(days)
        if not full:
            return "Not measured yet"
        streak = 0
        for _k, n, _t in reversed(full):
            if n < int(g["target"]):
                break
            streak += 1
        return (f"Met: held {streak} weeks" if streak >= hold else
                f"Not yet: {full[-1][1]} of 7 last week" + (f", {streak} of {hold} weeks" if streak else ""))
    return ""


def _m(n: float) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1e5 else f"{n / 1e3:.0f}k"


def effort_chart(rows: list, e) -> str:
    """Development tokens per week: measured bars solid, estimated bars pale and labelled 'est.'."""
    if not rows:
        return ""
    W, H, L, R, T, B = 680, 170, 48, 12, 12, 28
    n, peak = len(rows), max(r["tokens"] for r in rows) or 1
    top = next(m * 10 ** k for k in range(3, 13) for m in (1, 2, 5) if m * 10 ** k >= peak)   # a round axis
    bw = (W - L - R) / n
    Y = lambda v: T + (H - T - B) * (1 - v / top)  # noqa: E731
    g = [f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="hq-grid"/>'
         f'<text x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end" class="hq-ax">{_m(v) if v else 0}</text>'
         for v in (0, top / 2, top)]
    for i, r in enumerate(rows):
        x = L + i * bw + 2
        est = r.get("estimated")
        g.append(f'<rect x="{x:.1f}" y="{Y(r["tokens"]):.1f}" width="{max(bw - 4, 1):.1f}" '
                 f'height="{Y(0) - Y(r["tokens"]):.1f}" rx="3" class="{"hq-est" if est else "hq-all"}">'
                 f'<title>Week of {e(r["week"])}: {_m(r["tokens"])} tokens, {r["hours"]:.1f} agent-hours'
                 f'{" (estimated from commits)" if est else " (measured)"}</title></rect>')
        if i % 2 == 0 or i == n - 1:
            g.append(f'<text x="{x + bw / 2 - 2:.1f}" y="{H - 8}" text-anchor="middle" class="hq-ax">'
                     f'{_d(r["week"]):%b} {_d(r["week"]).day}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" class="hq-chart" aria-label="Development tokens per week">'
            + "".join(g) + "</svg>")


def effort(root: Path, tl: dict, weeks: list, e) -> str:
    """The effort-and-compute panel: what improving the briefing costs (development) and what running it costs
    (the daily pipeline), per week; the effort since the goals were set."""
    from . import deveffort
    dev = deveffort.weekly(root)
    try:
        from . import compute                    # the pipeline's own model calls (llm-calls.jsonl + estimates)
        run = {r["week"]: r for r in compute.weekly(root)}
    except Exception:  # noqa: BLE001
        run = {}
    if not dev and not run:
        return ""
    out = ['  <section class="panel" id="effort">\n    <h2>Effort and compute</h2>\n    <p>Improvement is measured '
           'against effort, not the calendar. <b>Development</b> is the AI coding sessions that build and fix the '
           'pipeline: tokens, with agent-hours second (sessions and their sub-agents, idle time left out; the '
           'owner\'s own time is not counted). <b>Running</b> is the daily pipeline itself: minutes of model and voice '
           'work per week. Weeks before the session logs begin are estimated from code commits.</p>']
    set_on = min((str(g.get("set")) for g in tl.get("goals") or [] if g.get("set")), default="")
    if set_on:
        s = deveffort.since(root, set_on)
        base = [w for w in weeks if w["date"] <= set_on]
        now = weeks[-1] if weeks else None
        moved = (f"; critic score {base[-1]['ours']} when they were set, {now['ours']} now"
                 if base and now and now["date"] > base[-1]["date"] else "")
        out.append(f"    <p><b>Since the goals were set</b> ({_d(set_on):%b} {_d(set_on).day}): {_m(s['tokens'])} "
                   f"tokens, {s['hours']} agent-hours{moved}.</p>")
    out.append('    <div class="hq-key"><span><span class="hq-sw b"></span>Measured</span>'
               '<span><span class="hq-sw b e"></span>Estimated</span></div>')
    out.append("    " + effort_chart(dev, e))
    rows = []
    for wk in sorted({r["week"] for r in dev} | set(run), reverse=True):
        d = next((r for r in dev if r["week"] == wk), {})
        c = run.get(wk) or {}
        rows.append(f"<tr><td>{e(wk)}</td><td>{_m(d['tokens']) if d else ''}{' est.' if d.get('estimated') else ''}"
                    f"</td><td>{d.get('hours', '')}</td><td>{int(c.get('claude_minutes') or 0) if c else ''}</td>"
                    f"<td>{int(c.get('local_minutes') or 0) if c else ''}</td>"
                    f"<td>{int(c.get('tts_minutes') or 0) if c else ''}</td></tr>")
    out.append('    <details><summary>Week by week</summary><table class="hq-table"><tr><th>Week</th><th>Development '
               'tokens</th><th>Agent-hours</th><th>Running: Claude min</th><th>Local model min</th><th>Voice min</th>'
               '</tr>' + "".join(rows) + "</table></details>")
    return "\n".join(out) + "\n  </section>\n"


PODCAST_CHECKS = ("Episode length", "Script sections", "Spoken pace", "Long spoken paragraphs", "Stock phrases")
BOTH_CHECKS = ("Privacy gate", "Personal links", "Must read with primary", "Critiques overstated", "Quotes not found",
               "Numbers that don't add up", "Figures in no source", "Headlines and summaries")


def product(label: str) -> str:
    """Which product a daily check judges (Steven, 12-15: newsletter quality, not only the podcast's)."""
    if label.startswith(PODCAST_CHECKS):
        return "Podcast"
    if label.startswith(BOTH_CHECKS):
        return "Both"
    return "Newsletter"


def _misses(days: list, tl: dict) -> list:
    """[(label, days missed, what addresses it)] for the last 30 days, most frequent first."""
    count: dict = {}
    for d in days[-30:]:
        for lb in d["misses"]:
            count[lb] = count.get(lb, 0) + 1
    fixes = tl.get("misses") or {}
    out = []
    for lb, k in sorted(count.items(), key=lambda kv: -kv[1]):
        fix = next((v for p, v in fixes.items() if lb.startswith(p)), "")
        out.append((lb, k, fix))
    return out


def style() -> str:
    return ("    .hq-chart{width:100%;height:auto;display:block;margin:8px 0}\n"
            "    .hq-grid{stroke:currentColor;stroke-opacity:.12;stroke-width:1}\n"
            "    .hq-ax{font-size:11px;fill:currentColor;fill-opacity:.65}\n"
            "    .hq-lab{font-size:11.5px;fill:currentColor}\n    .hq-ourslab{font-weight:700}\n"
            f"    .hq-ours{{fill:none;stroke:{TEAL};stroke-width:2.5;stroke-linejoin:round}}\n"
            f"    .hq-field{{fill:none;stroke:{FIELD};stroke-width:2;stroke-dasharray:5 4}}\n"
            f"    .hq-ourspt{{fill:{TEAL};stroke:#fff;stroke-width:2}} .hq-fieldpt{{fill:{FIELD}}}\n"
            f"    .hq-goal{{fill:none;stroke:{TEAL};stroke-width:1.5;stroke-dasharray:1 4;stroke-linecap:round}}\n"
            "    .hq-evline{stroke:currentColor;stroke-opacity:.18;stroke-dasharray:2 3}\n"
            "    .hq-evnum{font-size:10px;font-weight:700;fill:#fff}\n"
            f"    .hq-bar{{fill:{TEAL};fill-opacity:.55}} .hq-all{{fill:{TEAL}}}\n"
            "    .hq-fixline{stroke:#2f7d4f;stroke-width:2}\n"
            "    .hq-key{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;margin:4px 0 8px}\n"
            f"    .hq-sw{{display:inline-block;width:18px;height:0;border-top:3px solid {TEAL};vertical-align:middle;"
            "margin-right:6px}\n"
            f"    .hq-sw.f{{border-top:2px dashed {FIELD}}} .hq-sw.e{{border-top-color:{TEAL};opacity:.35}}\n"
            f"    .hq-est{{fill:{TEAL};fill-opacity:.3}} .hq-sw.b{{width:12px;height:12px;border:0;"
            f"background:{TEAL};border-radius:3px}} .hq-sw.b.e{{opacity:.35}}\n"
            "    .hq-ev{list-style:none;padding:0} .hq-ev li{margin:6px 0;display:flex;gap:8px}\n"
            "    .hq-n{flex:0 0 20px;height:20px;border-radius:50%;color:#fff;font-size:11px;font-weight:700;"
            "text-align:center;line-height:20px}\n"
            "    .hq-tag{font-size:12px;font-weight:600;padding:1px 7px;border-radius:9px;border:1px solid currentColor;"
            "white-space:nowrap}\n"
            "    details{margin:8px 0 14px}\n"
            "    .hq-table{border-collapse:collapse;font-size:13px;width:100%} .hq-table td,.hq-table th{text-align:left;"
            "padding:3px 8px 3px 0;border-bottom:1px solid rgba(127,127,127,.2)}\n"
            "    @media (prefers-color-scheme: dark){.hq-ours,.hq-goal{stroke:#3fb3c4}.hq-ourspt{fill:#3fb3c4;"
            "stroke:#111}.hq-bar,.hq-all,.hq-est{fill:#3fb3c4}.hq-sw{border-top-color:#3fb3c4}}\n")


def section(root: Path, e=None) -> str:
    """The quality panels for the hub page, or '' when there is nothing measured yet."""
    e = e or (lambda s: html.escape(str(s), quote=True))
    tl, weeks, days = timeline(root), weekly(root), daily(root)
    if not weeks and not days:
        return ""
    out = ['  <section class="panel" id="quality">\n    <h2>Quality, measured</h2>']
    if tl.get("strategy"):
        out.append(f"    <p>{e(tl['strategy'])}</p>")
    goals = tl.get("goals") or []
    if goals:
        out.append("    <h3>Goals</h3>\n    <p>Levels, not dates: a goal is met when it holds two weeks in a row. "
                   "What it takes is shown as effort (below), not predicted.</p>\n    <ul>" + "".join(
            f"<li><b>{e(g['text'])}</b>, held {g.get('hold', 2)} weeks <span class=\"hq-tag\">"
            f"{e(goal_status(g, weeks, days))}</span></li>" for g in goals) + "</ul>")
    if weeks:
        w = weeks[-1]
        out.append(f"    <h3>Weekly critic score</h3>\n    <p>Out of 100, on a ten-part rubric (selection, accuracy, "
                   f"depth, timeliness, structure, opinion, distinctiveness, writing, tone, production). Latest "
                   f"({e(w['date'])}): <b>{w['ours']}</b>, #{w['rank']} of {w['of']} in the field. The field's other "
                   f"shows are not named; only their median is shown. The newsletter and the podcast are scored "
                   f"separately"
                   + (f": newsletter <b>{w['newsletter']}</b>, podcast <b>{w['podcast']}</b>" if w.get("newsletter") is not None
                      and w.get("podcast") is not None else "") + ".</p>")
        out.append('    <div class="hq-key"><span><span class="hq-sw"></span>AI Briefing</span>'
                   '<span><span class="hq-sw f"></span>Field median</span><span>··· Goal level</span>'
                   '<span>Numbered: what changed (below)</span></div>')
        out.append("    " + critic_chart(weeks, tl, e))
        evs = tl.get("events") or []
        if evs:
            lis = []
            for i, ev in enumerate(evs, 1):
                sym, col, word = KIND.get(ev.get("kind"), KIND["change"])
                fixed = (f' <span class="hq-tag">{e(ev["fixed"])}</span>' if ev.get("fixed") else "")
                lis.append(f'<li><span class="hq-n" style="background:{col}">{i}</span><span><b>{e(word)}, '
                           f'{_d(ev["date"]):%b} {_d(ev["date"]).day}.</b> {e(ev["text"])}{fixed}</span></li>')
            out.append('    <ul class="hq-ev">' + "".join(lis) + "</ul>")
        rows = "".join(f"<tr><td>{e(x['date'])}</td><td>{x['ours']}</td><td>{x.get('newsletter') if x.get('newsletter') is not None else ''}"
                       f"</td><td>{x.get('podcast') if x.get('podcast') is not None else ''}</td><td>#{x['rank']} of {x['of']}</td>"
                       f"<td>{x['field_median']}</td></tr>" for x in reversed(weeks))
        out.append('    <details><summary>Weekly scores as a table</summary><table class="hq-table"><tr><th>Week'
                   '</th><th>Score</th><th>Newsletter</th><th>Podcast</th><th>Rank</th><th>Field median</th></tr>' + rows
                   + "</table></details>")
    if days:
        allp = sum(1 for d in days if d["total"] and d["passed"] >= d["total"])
        out.append(f"    <h3>Daily checks</h3>\n    <p>Each edition runs about {days[-1]['total']} automatic checks "
                   f"(privacy, sourcing, figures, quotes, length, balance, the audio). Share passed per edition, "
                   f"last {len(days)} editions; every check passed on {allp} of them. Green lines mark releases "
                   f"with fixes.</p>")
        out.append("    " + daily_chart(days, tl, e))
        ms = _misses(days, tl)[:6]
        if ms:
            out.append('    <table class="hq-table"><tr><th>Missed most often (last 30 days)</th><th>Days</th>'
                       '<th>Addressed by</th><th>For</th></tr>' + "".join(
                           f"<tr><td>{e(lb)}</td><td>{k}</td><td>{e(fx) or 'open'}</td><td>{product(lb)}</td></tr>"
                           for lb, k, fx in ms) + "</table>")
    out.append("  </section>\n")
    out.append(effort(root, tl, weeks, e))
    rm = tl.get("roadmap") or []
    if rm:
        parts = ['  <section class="panel" id="roadmap">\n    <h2>Roadmap</h2>\n    <p>Ranked by what costs the most '
                 'points in the weekly critic. Shipped items are measured in the scores above from the following '
                 'week.</p>']
        for a in rm:
            lis = "".join(f'<li>{e(i["text"])} <span class="hq-tag">{e(STATUS.get(i.get("status"), i.get("status", "")))}'
                          f'{(" · " + e(i["when"])) if i.get("when") else ""}</span></li>' for i in a.get("items") or [])
            parts.append(f"    <h3>{e(a['area'])}</h3>\n    <ul>{lis}</ul>")
        out.append("\n".join(parts) + "\n  </section>\n")
    return "\n".join(out)
