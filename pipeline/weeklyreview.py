"""The weekly project review (Steven, 12-20: "launch an effort to evaluate the project, its goals and what not at
least weekly to see if there are other experiments, model changes, upgrades or approaches (harnessing, swarms, etc)
that we could integrate into the project to advance our goals"; "3. sure" to Sundays after the 15:30 draft).

    ./np scout [run|preview]     run: write data/reviews/DAY.md and email it to Steven; preview: the prompt only

Runs from the advance run (./np advance) on project_review.weekday (default 6, Sunday) once a week. One `claude -p`
call with web search, reading what the pipeline already knows: the latest weekly critic, the goals, the last
releases, STATE.md and last week's review. The first review (12-20) is docs/research/review-2026-12-20.md.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

DIR = "data/reviews"


def rcfg(cfg: dict) -> dict:
    return {"enabled": True, "weekday": 6, "timeout_seconds": 1800, **(cfg.get("project_review") or {})}


def _read(p: Path, chars: int = 6000) -> str:
    try:
        return p.read_text("utf-8")[:chars]
    except OSError:
        return ""


def last_review(root: Path, before: str) -> tuple:
    """(day, text) of the newest review before BEFORE: data/reviews/, else docs/research/review-*.md."""
    cands = sorted([*(root / DIR).glob("????-??-??.md"), *(root / "docs" / "research").glob("review-????-??-??.md")],
                   key=lambda p: p.stem[-10:])
    cands = [p for p in cands if p.stem[-10:] < before]
    return (cands[-1].stem[-10:], _read(cands[-1], 9000)) if cands else ("", "")


def usage_snapshots(root: Path, day: str, n: int = 2) -> str:
    """The newest N /usage snapshots up to DAY (docs/research/claude-code-usage-DAY-HHMM.md; Steven pastes one each
    Sunday, 12-20 "2 yes"), oldest first, so the review can compare the trend."""
    snaps = sorted(p for p in (root / "docs" / "research").glob("claude-code-usage-????-??-??-*.md")
                   if p.name[len("claude-code-usage-"):][:10] <= day)
    return "\n\n".join(f"--- {p.name} ---\n{_read(p, 3000)}" for p in snaps[-n:])


def people_sources(root: Path) -> str:
    from . import peoplesources
    return peoplesources.render(peoplesources.load(root))


def readings(root: Path, day: str) -> str:
    crit = sorted((root / "data" / "critic").glob("????-??-??.md"))
    changelog = _read(root / "CHANGELOG.md", 40000)
    m = [x.start() for x in re.finditer(r"^## v", changelog, re.M)]
    recent = changelog[m[0]:m[min(4, len(m) - 1)]] if len(m) > 1 else changelog[:6000]
    lday, last = last_review(root, day)
    use = usage_snapshots(root, day)
    parts = [("THE LATEST WEEKLY CRITIC", _read(crit[-1], 9000) if crit else "(none)"),
             ("GOALS AND ROADMAP (docs/public/quality-timeline.yaml)", _read(root / "docs" / "public" / "quality-timeline.yaml", 7000)),
             ("WHAT SHIPPED RECENTLY (CHANGELOG)", recent[:8000]),
             ("STATE (docs/STATE.md)", _read(root / "docs" / "STATE.md", 6000)),
             (f"LAST WEEK'S REVIEW ({lday or 'none'})", last or "(none)"),
             ("CLAUDE USAGE SNAPSHOTS (Steven's /usage, newest last)", use or "(none this week)"),
             ("PEOPLE WE TRACK BUT DON'T READ (data/state/people-sources.json, this week's sweep)", people_sources(root))]
    return "\n\n".join(f"=== {t} ===\n{x}" for t, x in parts)


def due(root: Path, cfg: dict, day: str) -> bool:
    c = rcfg(cfg)
    if not c["enabled"] or dt.date.fromisoformat(day).weekday() != int(c["weekday"]):
        return False
    lday, _ = last_review(root, (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat())
    return not lday or (dt.date.fromisoformat(day) - dt.date.fromisoformat(lday)).days >= 6


def run(root: Path, cfg: dict, day: str, llm=None, send=None, log=print) -> dict:
    from . import stages
    tmpl, ver = stages.prompt("project_review")
    system, _ = stages.web_system_prompt(_read(root / cfg["paths"]["perspective"], 20000))
    if llm is None:
        from . import llm as llmmod
        llm = llmmod.for_stage(cfg, "review")
        if isinstance(llm, llmmod.ClaudeCode):
            llm.web = True
            llm.timeout = max(llm.timeout, int(rcfg(cfg)["timeout_seconds"]))
    try:                                        # 12-21: look for the people we track but don't read, every week
        from . import peoplesources
        peoplesources.sweep(root, log=log)
    except Exception as e:  # noqa: BLE001 - the sweep never stops the review
        log(f"People sources sweep skipped: {e}"[:200])
    out = stages._ask(llm, system, tmpl.replace("{{readings}}", readings(root, day)), 8000)
    md = str((out or {}).get("markdown") or "").strip()
    if len(md) < 200:
        log("Weekly review: no usable answer")
        return {"status": "failed"}
    p = root / DIR / f"{day}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"# Weekly project review, {day}\n\n*Written by `claude -p` with web search (prompt {ver}); "
                 f"read-only. Candidates are proposals: nothing is installed or changed until Steven decides.*\n\n{md}\n", "utf-8")
    log(f"Weekly review: {p.relative_to(root)}")
    sent = False
    try:
        sent = (send or _email)(root, cfg, day, md)
    except Exception as e:  # noqa: BLE001 - the file is the record; the email is a convenience
        log(f"Weekly review email skipped: {e}"[:200])
    return {"status": "written", "file": str(p.relative_to(root)), "emailed": bool(sent)}


def _email(root: Path, cfg: dict, day: str, md: str) -> bool:
    import html
    from . import mailer
    to = (mailer.ecfg(cfg).get("test_to") or "").strip()
    if not to:
        return False
    msg = {"subject": f"AI Briefing · weekly project review · {day}", "text": md,
           "html": "<pre style=\"white-space:pre-wrap;font:14px/1.5 -apple-system,sans-serif\">" + html.escape(md) + "</pre>"}
    if mailer.privacy_gate({**msg, "to": to}, cfg):
        return False
    return bool(mailer.call(cfg, "send", subject=msg["subject"], html=msg["html"], text=msg["text"], to=to).get("ok"))
