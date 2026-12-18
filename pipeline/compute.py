"""How much compute the pipeline uses, per day and per ISO week, for the project page's chart.

Two sources, best first:
  data/compute/llm-calls.jsonl  one line per model call (pipeline/llm.py record_call), from 2026-12-15 on: measured.
  data/runs.jsonl + logs/run-*.log  every run's start/end and per-stage seconds: model time is estimated from them.

series(root) -> one row per day; weekly(root) -> one row per ISO week (Monday start). `./np compute` prints them.

What the estimate can't see: model calls made outside a recorded run (takes, deep-dive and special episodes, watchlist,
pronunciations, rehearsals, the weekly critic, the evening probe). Those appear only once llm-calls.jsonl exists, so
measured days include work the estimated days leave out.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics
from pathlib import Path

CLAUDE = ("claude_code", "claude_api")
MODEL_STAGES = ("filter", "rank", "critique", "verify", "cluster", "editorial", "write", "audio")
WRITE_LLM_KEYS = ("factcheck", "tighten", "chart", "presend_check", "who_they_are", "number_fixes", "consistency")
_SCRIPT_RE = re.compile(r"script episode: .*? in ([\d.]+)s")

# What each field means and how it is made (the page can show these as footnotes).
METHODS = {
    "runs": "runs recorded in data/runs.jsonl that day (daily, overnight, audio-only)",
    "run_minutes": "sum of each run's active time: run-log line to line, pauses over 620 s left out (from runs.jsonl "
                   "stage seconds where there is no log)",
    "idle_minutes": "wall clock (runs.jsonl started to ended) less active time: the Mac asleep, or waiting for a "
                    "login or a usage window",
    "claude_minutes": "measured: sum of call seconds in llm-calls.jsonl for claude_code/claude_api. Estimated: seconds "
                      "of the stages whose recorded model is Claude (critique, verify, cluster, editorial, the write "
                      "stage's fact checks, the audio script), plus a full run's time between stages (deep dive, "
                      "pre-send fact check, headline check)",
    "local_minutes": "measured: call seconds in llm-calls.jsonl for the local model. Estimated: seconds of the stages "
                     "whose recorded model is local (filter, rank; earlier, others), including the article reads "
                     "inside them",
    "tts_minutes": "estimated: audio stage seconds minus the script-writing time in the run log (Kokoro voicing); "
                   "without a log line, the median script share of the other runs",
    "other_minutes": "estimated: active run time in no model stage (fetching sources, git, backup)",
    "calls": "model calls in llm-calls.jsonl; null where there is no log",
    "sources_checked": "sum over runs of fetch.sources_total (a source checked twice counts twice)",
    "items_fetched": "sum over runs of fetch.items_new",
}
ESTIMATED_FIELDS = ["claude_minutes", "local_minutes", "tts_minutes", "other_minutes"]


def _jsonl(path: Path) -> list:
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def _ts(s):
    try:
        return dt.datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None


def _kind(model: str) -> str:
    """'claude_code:default + merge local:…' -> 'claude'; 'local:qwen3:30b' -> 'local'; 'code' -> 'code'."""
    head = str(model or "").split("+")[0].strip().split(":")[0]
    return "claude" if head in CLAUDE else ("local" if head == "local" else head)


def _stage_backend(run: dict, stage: str) -> str:
    llm = run.get("llm") or {}
    return (llm.get("stages") or {}).get(stage) or llm.get("backend", "")


def _log_text(root: Path, run: dict):
    log = run.get("log")
    if not log:
        return None
    try:
        return (root / log).read_text("utf-8", errors="ignore")
    except OSError:
        return None


def _script_seconds(root: Path, run: dict, text=None):
    text = _log_text(root, run) if text is None else text
    found = _SCRIPT_RE.findall(text or "")
    return sum(float(x) for x in found) if found else None


_LINE_RE = re.compile(r"^(\d\d):(\d\d):(\d\d) ")
_START_RE = re.compile(r"stage (\w+): start\b")
_END_RE = re.compile(r"stage (\w+): (?:ok|partial|error|skipped|failed)\b")


def _log_seconds(text: str) -> dict:
    """Active seconds per stage (and between stages) from a run log's HH:MM:SS lines. A pause longer than IDLE between
    two lines is the Mac asleep or a wait (for a login, a usage window), not compute: it goes to "idle"."""
    out = {"_between_pre": 0.0, "_between_post": 0.0, "_idle": 0.0}
    prev, cur, after_write, day_add = None, None, False, 0
    for line in text.splitlines():
        m = _LINE_RE.match(line)
        if not m:
            continue
        t = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + day_add
        if prev is not None and t < prev:           # past midnight
            day_add += 86400
            t += 86400
        if prev is not None:
            d = t - prev
            if d > IDLE:
                out["_idle"] += d
            elif cur:
                out[cur] = out.get(cur, 0.0) + d
            else:
                out["_between_post" if after_write else "_between_pre"] += d
        prev = t
        e = _END_RE.search(line)
        if e:
            after_write = after_write or e[1] == "write"
            cur = None
            continue
        b = _START_RE.search(line)
        if b:
            cur = b[1]
    return out


IDLE = 620          # seconds: longer than any one model call can take (claude_code times out at 600)


def _bucket(run: dict, name: str, st: dict) -> str:
    """Which compute bucket a stage's time belongs to: claude, local, audio or other."""
    model = st.get("model") if isinstance(st, dict) else None
    if name == "fetch" or name not in MODEL_STAGES:
        return "other"
    if name == "audio":
        return "audio"
    if name == "write" and _kind(model) not in ("claude", "local"):
        # the write stage itself is code; its fact checks, chart and tighten passes use the critique model
        if any(k in (st or {}) for k in WRITE_LLM_KEYS):
            k = _kind(_stage_backend(run, "critique"))
            return k if k in ("claude", "local") else "other"
        return "other"
    k = _kind(model) if model else _kind(_stage_backend(run, "critique" if name == "verify" else name))
    return k if k in ("claude", "local") else "other"


def estimate_run(root: Path, run: dict, script_share=None) -> dict:
    """One run -> seconds by bucket (claude, local, tts, other, idle), wall, active (wall less idle), sources, items.

    From the run log when there is one (active time between log lines, pauses over IDLE seconds are idle); else from
    the per-stage seconds in runs.jsonl, where a stage longer than its share of the wall clock can't be told apart."""
    out = {"claude": 0.0, "local": 0.0, "tts": 0.0, "other": 0.0, "idle": 0.0, "wall": 0.0, "active": 0.0,
           "sources": 0, "items": 0, "from_log": False}
    stages = run.get("stages") or {}
    text = _log_text(root, run)
    audio_sec = 0.0
    if text and _START_RE.search(text):
        out["from_log"] = True
        secs = _log_seconds(text)
        for name, sec in secs.items():
            if name.startswith("_"):
                continue
            b = _bucket(run, name, stages.get(name) or {})
            if b == "audio":
                audio_sec += sec
            else:
                out[b] += sec
        out["other"] += secs["_between_pre"]
        if (stages.get("write") or {}).get("seconds") is not None:   # deep dive, pre-send and headline checks
            k = _kind(_stage_backend(run, "editorial"))
            out[k if k in ("claude", "local") else "other"] += secs["_between_post"]
        else:
            out["other"] += secs["_between_post"]
        out["idle"] = secs["_idle"]
    else:
        staged = 0.0
        for name, st in stages.items():
            if not isinstance(st, dict) or st.get("seconds") is None:
                continue
            sec = float(st.get("seconds") or 0)
            staged += sec
            b = _bucket(run, name, st)
            if b == "audio":
                audio_sec += sec
            else:
                out[b] += sec
    if audio_sec:
        a = (stages.get("audio") or {})
        script = _script_seconds(root, run, text)
        if script is None:
            script = audio_sec * (script_share if script_share is not None else 0.5)
        script = min(script, audio_sec)
        k = _kind(a.get("model"))
        out[k if k in ("claude", "local") else "claude"] += script
        out["tts"] += audio_sec - script
    a, b = _ts(run.get("started")), _ts(run.get("ended"))
    busy = out["claude"] + out["local"] + out["tts"] + out["other"]
    out["wall"] = (b - a).total_seconds() if a and b and b >= a else busy + out["idle"]
    out["active"] = busy
    f = stages.get("fetch") or {}
    out["sources"] = int(f.get("sources_total") or 0)
    out["items"] = int(f.get("items_new") or 0)
    return out


def _script_share(root: Path, runs: list):
    shares = []
    for r in runs:
        a = (r.get("stages") or {}).get("audio") or {}
        if a.get("seconds"):
            s = _script_seconds(root, r)
            if s is not None and a["seconds"] > 0:
                shares.append(min(1.0, s / float(a["seconds"])))
    return statistics.median(shares) if shares else None


def series(root, runs_path=None, calls_path=None) -> list:
    """One row per day, oldest first. See METHODS for each field."""
    root = Path(root)
    runs = _jsonl(Path(runs_path) if runs_path else root / "data" / "runs.jsonl")
    calls = _jsonl(Path(calls_path) if calls_path else root / "data" / "compute" / "llm-calls.jsonl")
    share = _script_share(root, runs)
    days: dict = {}

    def row(day):
        return days.setdefault(day, {"day": day, "runs": 0, "run_minutes": 0.0, "claude_minutes": 0.0,
                                     "local_minutes": 0.0, "tts_minutes": 0.0, "other_minutes": 0.0, "calls": None,
                                     "idle_minutes": 0.0, "sources_checked": 0, "items_fetched": 0, "_first_run": None,
                                     "_est": {"claude": 0.0, "local": 0.0}})

    for r in runs:
        day = str(r.get("day") or "")[:10]
        if not re.match(r"\d{4}-\d\d-\d\d$", day):
            continue
        e = estimate_run(root, r, share)
        d = row(day)
        d["runs"] += 1
        d["run_minutes"] += e["active"] / 60
        d["idle_minutes"] += max(0.0, e["wall"] - e["active"]) / 60
        d["_est"]["claude"] += e["claude"] / 60
        d["_est"]["local"] += e["local"] / 60
        d["tts_minutes"] += e["tts"] / 60
        d["other_minutes"] += e["other"] / 60
        d["sources_checked"] += e["sources"]
        d["items_fetched"] += e["items"]
        a = _ts(r.get("started"))
        if a and (d["_first_run"] is None or a < d["_first_run"]):
            d["_first_run"] = a

    logged: dict = {}
    for c in calls:
        day = str(c.get("day") or "")[:10]
        if not re.match(r"\d{4}-\d\d-\d\d$", day):
            continue
        g = logged.setdefault(day, {"claude": 0.0, "local": 0.0, "calls": 0, "first": None})
        g["calls"] += 1
        k = _kind(c.get("backend"))
        if k in ("claude", "local"):
            g[k] += float(c.get("seconds") or 0) / 60
        at = _ts(c.get("at"))
        if at and (g["first"] is None or at < g["first"]):
            g["first"] = at

    out = []
    for day in sorted(set(days) | set(logged)):
        d = row(day)
        g = logged.get(day)
        # the log covers the day only if it started before the day's first run (else the first day is partial)
        full = bool(g) and (d["_first_run"] is None or (g["first"] is not None and g["first"] <= d["_first_run"]))
        if full:
            d["claude_minutes"], d["local_minutes"], d["calls"] = g["claude"], g["local"], g["calls"]
            d["estimated"] = False
            d["estimated_fields"] = ["tts_minutes", "other_minutes"]
            d["method"] = "llm-calls.jsonl (model minutes measured); runs.jsonl"
        else:
            d["claude_minutes"], d["local_minutes"] = d["_est"]["claude"], d["_est"]["local"]
            d["calls"] = g["calls"] if g else None
            d["estimated"] = True
            d["estimated_fields"] = list(ESTIMATED_FIELDS)
            d["method"] = "runs.jsonl stage seconds + run logs (estimated)" + (
                "; call log started mid-day" if g else "")
        d.pop("_first_run"), d.pop("_est")
        for k in ("run_minutes", "idle_minutes", "claude_minutes", "local_minutes", "tts_minutes", "other_minutes"):
            d[k] = round(d[k], 1)
        out.append(d)
    return out


def week_start(day: str) -> str:
    d = dt.date.fromisoformat(day)
    return (d - dt.timedelta(days=d.weekday())).isoformat()


def weekly(root, rows=None, **kw) -> list:
    """Per ISO week (Monday start): sums of the daily rows, days counted, estimated if any day is."""
    rows = series(root, **kw) if rows is None else rows
    weeks: dict = {}
    for r in rows:
        w = weeks.setdefault(week_start(r["day"]), {
            "week": week_start(r["day"]), "days": 0, "runs": 0, "run_minutes": 0.0, "idle_minutes": 0.0,
            "claude_minutes": 0.0,
            "local_minutes": 0.0, "tts_minutes": 0.0, "other_minutes": 0.0, "calls": None, "sources_checked": 0,
            "items_fetched": 0, "estimated": False, "estimated_days": 0})
        w["days"] += 1
        for k in ("runs", "run_minutes", "idle_minutes", "claude_minutes", "local_minutes", "tts_minutes", "other_minutes",
                  "sources_checked", "items_fetched"):
            w[k] += r[k]
        if r.get("calls") is not None:
            w["calls"] = (w["calls"] or 0) + r["calls"]
        if r.get("estimated"):
            w["estimated"] = True
            w["estimated_days"] += 1
    out = []
    for k in sorted(weeks):
        w = weeks[k]
        for f in ("run_minutes", "idle_minutes", "claude_minutes", "local_minutes", "tts_minutes", "other_minutes"):
            w[f] = round(w[f], 1)
        out.append(w)
    return out


def table(rows: list, key: str) -> str:
    cols = [(key, 10), ("days", 4), ("runs", 4), ("run_min", 8), ("idle", 6), ("claude", 7), ("local", 7), ("tts", 6),
            ("other", 6), ("calls", 6), ("sources", 8), ("items", 6), ("est", 4)]
    lines = ["  ".join(n.rjust(w) if i else n.ljust(w) for i, (n, w) in enumerate(cols))]
    for r in rows:
        vals = [r[key], r.get("days", 1), r["runs"], r["run_minutes"], r["idle_minutes"], r["claude_minutes"], r["local_minutes"],
                r["tts_minutes"], r["other_minutes"], "-" if r.get("calls") is None else r["calls"],
                r["sources_checked"], r["items_fetched"], "yes" if r.get("estimated") else "no"]
        lines.append("  ".join(str(v).rjust(w) if i else str(v).ljust(w) for i, (v, (_n, w)) in
                               enumerate(zip(vals, cols))))
    return "\n".join(lines)
