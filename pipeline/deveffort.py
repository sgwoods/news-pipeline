"""Development effort: what improving the pipeline costs, per day (Steven, 12-15: goals measured against "sustained
effort ... and cost", "tokens with hours secondary", his own time left out).

Measured: the interactive Claude Code sessions for this project on this Mac (~/.claude/projects/*news-pipeline*,
entrypoint "cli", subagents included). Totals only, never content: tokens (new input + cache writes + output, with
cache reads apart) and agent-hours (each transcript's active time, a gap over IDLE_MINUTES ends a stretch, summed
over a session and its subagents, which run in parallel; the owner's reading and typing time is not counted). The pipeline's own model calls (`claude -p`) are not development and are left out.

Claude Code deletes old transcripts (30 days by default), so each measured day is kept in data/compute/dev-effort.json
and never recounted once the transcripts are gone. Days before the first transcript are estimated from git: commits
clustered into work stretches give hours, and the measured tokens per hour turn those into tokens (marked estimated).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
from pathlib import Path

STORE = "data/compute/dev-effort.json"
IDLE_MINUTES = 10
COMMIT_GAP_HOURS = 2.0           # commits further apart start a new work stretch (estimate)
COMMIT_LEAD_HOURS = 0.5          # time before a stretch's first commit (estimate)
CODE = ("pipeline", "tests", "run.py", "np", "dashboard", "scripts", "prompts", "docs", "CLAUDE.md", "PLAN.md")  # the
# pipeline's own daily commits (editions, data) are not development


def projects_dir() -> Path:
    return Path(os.path.expanduser("~/.claude/projects"))


def _local_day(ts: str) -> tuple:
    t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
    return t, t.date().isoformat()


def scan(base: Path | None = None, match: str = "news-pipeline") -> dict:
    """{day: {tokens, output, cache_read, hours, sessions}} from the transcripts under BASE."""
    base = base or projects_dir()
    days: dict = {}
    stamps: dict = {}                            # day -> [datetime] across all sessions and subagents
    sessions: dict = {}
    seen = set()
    for d in sorted(base.glob(f"*{match}*")):
        for f in d.rglob("*.jsonl"):
            try:
                lines = f.open(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            with lines:
                for ln in lines:
                    try:
                        r = json.loads(ln)
                    except ValueError:
                        continue
                    if r.get("type") not in ("assistant", "user") or r.get("entrypoint") != "cli":
                        continue
                    ts = r.get("timestamp")
                    if not ts:
                        continue
                    t, day = _local_day(ts)
                    stamps.setdefault((day, str(f)), []).append(t)
                    sessions.setdefault(day, set()).add(r.get("sessionId") or f.stem)
                    if r.get("type") != "assistant":
                        continue
                    key = (r.get("message") or {}).get("id") or r.get("requestId")
                    if key in seen:                  # one usage per API response, however many content blocks
                        continue
                    seen.add(key)
                    u = (r.get("message") or {}).get("usage") or {}
                    x = days.setdefault(day, {"tokens": 0, "output": 0, "cache_read": 0})
                    out = int(u.get("output_tokens") or 0)
                    x["tokens"] += int(u.get("input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0) + out
                    x["output"] += out
                    x["cache_read"] += int(u.get("cache_read_input_tokens") or 0)
    secs: dict = {}
    for (day, _f), ts in stamps.items():         # per transcript, so parallel subagents add up
        ts.sort()
        secs[day] = secs.get(day, 0.0) + sum(g for g in ((b - a).total_seconds() for a, b in zip(ts, ts[1:]))
                                              if g <= IDLE_MINUTES * 60)
    for day, sec in secs.items():
        x = days.setdefault(day, {"tokens": 0, "output": 0, "cache_read": 0})
        x["hours"] = round(sec / 3600, 2)
        x["sessions"] = len(sessions.get(day, ()))
    return days


def load(root: Path) -> dict:
    try:
        return json.loads((root / STORE).read_text("utf-8"))
    except (OSError, ValueError):
        return {"days": {}}


def record(root: Path, base: Path | None = None, today: dt.date | None = None) -> dict:
    """Merge measured days into the store. A finished day already stored is kept as it is (its transcripts may be
    gone); today and days the scan sees more of are updated."""
    store = load(root)
    have = store.setdefault("days", {})
    today = (today or dt.date.today()).isoformat()
    for day, x in scan(base).items():
        old = have.get(day)
        if old is None or day >= today or x.get("tokens", 0) > old.get("tokens", 0):
            have[day] = {**x, "method": "measured"}
    p = root / STORE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(store, indent=1, sort_keys=True) + "\n", "utf-8")
    return store


def _commit_times(root: Path) -> list:
    try:
        out = subprocess.run(["git", "log", "--all", "--format=%aI", "--", *CODE], cwd=root, capture_output=True, text=True,
                             timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    ts = []
    for ln in out.split():
        try:
            ts.append(dt.datetime.fromisoformat(ln).astimezone())
        except ValueError:
            pass
    return sorted(set(ts))


def estimate(root: Path, measured: dict, commits: list | None = None) -> dict:
    """{day: {hours, tokens, method: "estimated"}} for days before the first measured day, from commit stretches."""
    commits = _commit_times(root) if commits is None else commits
    if not measured:
        return {}
    first = min(measured)
    hrs = sum(x.get("hours", 0) for x in measured.values())
    rate = sum(x.get("tokens", 0) for x in measured.values()) / hrs if hrs else 0
    out: dict = {}
    stretch: list = []

    def close(s):
        if not s:
            return
        h = (s[-1] - s[0]).total_seconds() / 3600 + COMMIT_LEAD_HOURS
        day = s[0].date().isoformat()
        if day < first:
            x = out.setdefault(day, {"hours": 0.0, "tokens": 0, "method": "estimated"})
            x["hours"] = round(x["hours"] + h, 2)
            x["tokens"] = int(x["hours"] * rate)
    for t in commits:
        if stretch and (t - stretch[-1]).total_seconds() > COMMIT_GAP_HOURS * 3600:
            close(stretch)
            stretch = []
        stretch.append(t)
    close(stretch)
    return out


def series(root: Path) -> dict:
    """Every day with effort: measured where stored, estimated before that."""
    measured = load(root).get("days") or {}
    return {**estimate(root, measured), **measured}


def weekly(root: Path, days: dict | None = None) -> list:
    """[{week (Monday), tokens, hours, estimated}] oldest first."""
    days = series(root) if days is None else days
    weeks: dict = {}
    for day, x in days.items():
        d = dt.date.fromisoformat(day)
        wk = (d - dt.timedelta(days=d.weekday())).isoformat()
        w = weeks.setdefault(wk, {"week": wk, "tokens": 0, "hours": 0.0, "estimated": False})
        w["tokens"] += int(x.get("tokens") or 0)
        w["hours"] = round(w["hours"] + float(x.get("hours") or 0), 2)
        w["estimated"] = w["estimated"] or x.get("method") == "estimated"
    return [weeks[k] for k in sorted(weeks)]


def since(root: Path, day: str, days: dict | None = None) -> dict:
    """Effort from DAY on: {tokens, hours}."""
    days = series(root) if days is None else days
    sel = [x for d, x in days.items() if d >= day]
    return {"tokens": sum(int(x.get("tokens") or 0) for x in sel),
            "hours": round(sum(float(x.get("hours") or 0) for x in sel), 1)}
