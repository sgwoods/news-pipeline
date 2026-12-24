"""The 08:00 check while the edition is held for Steven's takes (selection review 2026-11-13, R4).

On 2026-11-12 the Huang resignation broke at 07:40, the edition had been written at 05:00, and Steven re-ran fetch,
reprocess and rebrief by hand from a Terminal during the hold. This does that automatically, with a judgement in
between: a light fetch (feeds, Bluesky, X — not the newsletters), the new items analysed, and one Claude call asking
whether anything would displace the lead or enter the top three. If yes: the cutoff is extended, Steven is told, and
the edition is rebuilt (cluster, selection, editorial, write) from everything known; the holder then records the
audio and releases as usual. If no: nothing changes. Off with morning.enabled: false."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path


def mcfg(cfg: dict) -> dict:
    m = cfg.get("morning") or {}
    return {"enabled": bool(m.get("enabled", True)), "min_importance": int(m.get("min_importance", 4)),
            "min_minutes_left": int(m.get("min_minutes_left", 35)), "extend_minutes": int(m.get("extend_minutes", 20))}


def current_must(root: Path, day: str) -> list:
    """[(n, headline)] of today's Must reads from the latest stories record."""
    from .archive import read_jsonl
    p = root / "data" / "stories" / f"{day}.jsonl"
    if not p.exists():
        return []
    recs = read_jsonl(p)
    stories = recs[-1].get("stories", []) if recs else []
    return [(s.get("n"), s.get("headline", "")) for s in sorted((s for s in stories if s.get("section") == "must"),
                                                              key=lambda s: s.get("n", 99))]


def new_items(root: Path, paths: dict, day: str, since: dt.datetime, min_importance: int) -> list:
    """Summary rows created since `since` (this check's analysis run), kept, with importance >= min_importance."""
    from .archive import read_jsonl
    sm = Path(paths.get("summaries", root / "data" / "summaries")) / f"{day}.jsonl"
    out, seen = [], set()
    for r in (read_jsonl(sm) if sm.exists() else []):
        if r.get("id") in seen or not r.get("keep"):
            continue
        created = r.get("created") or ""
        try:
            if dt.datetime.fromisoformat(created).replace(tzinfo=None) < since.replace(tzinfo=None):
                continue
        except ValueError:
            continue
        if int(r.get("importance") or 0) < min_importance:
            continue
        seen.add(r.get("id"))
        out.append(r)
    return out


def _block(r: dict) -> str:
    c = r.get("critique")                        # analysis records store critique_text(): a string (12-14 crash)
    v = r.get("critique_verdict") or (c.get("verdict") if isinstance(c, dict) else str(c or "")[:120]) or ""
    return (f"- [{r.get('person', '')}] {r.get('headline') or r.get('title', '')} — {str(r.get('claim', ''))[:220]} "
            f"(importance {r.get('importance')}{'; critique: ' + v if v else ''}; {r.get('url', '')})")


def judge(llm, system: str, must: list, items: list, log=None) -> dict:
    """One Claude call: {rebuild, headline, why}. Any failure means no rebuild."""
    from .stages import prompt, _ask
    tmpl, version = prompt("morning")
    user = (tmpl.replace("{{must}}", "\n".join(f"{n}. {h}" for n, h in must) or "(none)")
            .replace("{{items}}", "\n".join(_block(r) for r in items)))
    try:
        out = _ask(llm, system, user, 400) or {}
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"morning check: the judgement call failed ({e}); no rebuild")
        return {"rebuild": False, "why": f"call failed: {e}"[:200], "version": version}
    return {"rebuild": bool(out.get("rebuild")), "headline": str(out.get("headline", ""))[:200],
            "why": str(out.get("why", ""))[:300], "version": version}


def record(root: Path, day: str, entry: dict) -> None:
    p = root / "data" / "state" / "morning.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"day": day, "at": dt.datetime.now().isoformat(timespec="seconds"), **entry},
                           ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- missing-edition watchdog (quality push 1, 12-15)
# 12-08: the 05:00 run hung on a Gmail read from 05:24 to 18:12; the 06:30 and 07:30 retries could not start (launchd
# runs one daily job at a time) and this check logged "no edition is being held today; nothing to do". Now the 08:00
# check first asks whether today's edition was built. If not, or if the run that should build it is stuck (a stage
# running far too long) or dead, Steven is alerted and the edition is rebuilt from the items already archived.

def wcfg(cfg: dict) -> dict:
    m = cfg.get("morning") or {}
    wait = float(((cfg.get("llm") or {}).get("claude_code") or {}).get("wait_minutes", 60))
    return {"watchdog": bool(m.get("watchdog", True)), "stuck_minutes": float(m.get("stuck_minutes", 60)),
            "editor_wait_minutes": wait}


def _when(s: str) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.astimezone()


def _built(rec: dict, day: str) -> bool:
    return (rec.get("day") == day and not rec.get("experiment")
            and ((rec.get("stages") or {}).get("write") or {}).get("status") == "ok")


def pid_alive(pid) -> bool:
    import os
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (TypeError, ValueError, OSError):
        return False
    return True


def watchdog(root: Path, cfg: dict, day: str, now: dt.datetime | None = None, alive=pid_alive,
             daily_pids=lambda: []) -> dict:
    """Today's edition: {"state": built | running | stuck | dead | missing, "why", "run_id", "pid", "stage", "minutes"}.
    built: a run of the day wrote it. running: a run is making progress (left alone). stuck: the current run's stage
    has run longer than morning.stuck_minutes (60; the longest normal stage, rank, took 31 min), or with no stage
    running, nothing has moved for that plus the Claude wait (llm.claude_code.wait_minutes). dead: the run record says
    running but its process is gone. missing: no run is going and none wrote the edition (unless a daily process is
    alive, still before its run: the network wait; daily_pids() lists those). Ages are wall clock: a Mac asleep in the
    middle of a hung run counts."""
    from .archive import read_jsonl
    paths = cfg.get("paths") or {}
    now = now or dt.datetime.now().astimezone()
    w = wcfg(cfg)
    runs_p = root / paths.get("runs", "data/runs.jsonl")
    runs = read_jsonl(runs_p) if runs_p.exists() else []
    done = [r for r in runs if _built(r, day)]
    if done:
        return {"state": "built", "why": f"built by run {done[-1].get('run_id', '')}", "run_id": done[-1].get("run_id", "")}
    try:
        cur = json.loads((root / paths.get("run_current", "data/run_current.json")).read_text("utf-8"))
    except (OSError, ValueError):
        cur = {}
    if cur and _built(cur, day):
        return {"state": "built", "why": f"written by run {cur.get('run_id', '')} (still finishing)",
                "run_id": cur.get("run_id", "")}
    today_runs = [r for r in runs if r.get("day") == day and not r.get("experiment") and r.get("kind") != "overnight"]
    if not cur or cur.get("ended") or cur.get("status") != "running":
        last = today_runs[-1] if today_runs else {}
        bad = "; ".join(f"{k}: {v.get('error') or v.get('reason') or v.get('status')}"
                        for k, v in (last.get("stages") or {}).items()
                        if isinstance(v, dict) and v.get("status") in ("error", "skipped"))[:300]
        why = (f"no edition for {day}: the last run ({last.get('run_id')}) ended {last.get('status')}"
               + (f" ({bad})" if bad else "") if last else f"no edition for {day}: no daily run on record today")
        waiting = [p for p in (daily_pids() or []) if alive(p)]
        if waiting:
            return {"state": "running", "why": f"the daily run (process {waiting[0]}) has not started its run yet "
                                               "(the network wait?)", "run_id": "", "pid": waiting[0]}
        return {"state": "missing", "why": why, "run_id": last.get("run_id", "")}
    base = {"run_id": cur.get("run_id", ""), "pid": cur.get("pid")}
    if cur.get("pid") and not alive(cur["pid"]):
        return {**base, "state": "dead", "why": f"run {cur.get('run_id')} is recorded as running, but its process "
                                                f"({cur['pid']}) is gone"}
    stages = cur.get("stages") or {}
    running = [(k, _when(v.get("started"))) for k, v in stages.items() if isinstance(v, dict) and v.get("status") == "running"]
    running = [(k, t) for k, t in running if t]
    if running:
        stage, since = running[-1]
        limit = w["stuck_minutes"]
    else:
        marks = [_when(cur.get("started"))]
        for v in stages.values():
            t = _when((v or {}).get("started")) if isinstance(v, dict) else None
            if t:
                marks.append(t + dt.timedelta(seconds=float(v.get("seconds") or 0)))
        marks = [t for t in marks if t]
        stage, since = "between stages", (max(marks) if marks else now)
        limit = w["stuck_minutes"] + w["editor_wait_minutes"]
    minutes = (now - since).total_seconds() / 60
    base.update({"stage": stage, "minutes": round(minutes)})
    if minutes > limit:
        return {**base, "state": "stuck", "why": f"run {cur.get('run_id')} is stuck: {stage} for {minutes:.0f} min "
                                                 f"(since {since:%H:%M}; the limit is {limit:.0f})"}
    return {**base, "state": "running", "why": f"run {cur.get('run_id')} is still going: {stage} for {minutes:.0f} min"}


def _is_pipeline(pid) -> bool:
    """Only a process of this pipeline is ever stopped (its command line runs run.py)."""
    import subprocess
    try:
        r = subprocess.run(["ps", "-p", str(int(pid)), "-o", "command="], capture_output=True, text=True, timeout=10)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return "run.py" in r.stdout


def stop_run(pid, wait: float = 30.0, alive=pid_alive, is_ours=_is_pipeline, kill=None, sleep=None) -> bool:
    """Stop a stuck run's process: SIGTERM, then SIGKILL after `wait` seconds. -> True once it is gone."""
    import os
    import signal
    import time
    kill = kill or os.kill
    sleep = sleep or time.sleep
    if not pid or not alive(pid):
        return True
    if not is_ours(pid):
        return False
    try:
        kill(int(pid), signal.SIGTERM)
        for _ in range(int(wait)):
            if not alive(pid):
                return True
            sleep(1)
        kill(int(pid), signal.SIGKILL)
        sleep(1)
    except ProcessLookupError:
        return True
    except OSError:
        return False
    return not alive(pid)


def overnight_deadline(cfg: dict, now: dt.datetime | None = None) -> dt.datetime | None:
    """12-24: the overnight runs stop here (schedule.overnight_deadline, "04:30"; "off" = none), so the 05:00 edition
    never waits behind one (12-23 23:30 run: the Mac slept on battery, the run was still going at 09:00). The next
    time that clock reads the deadline, when `now` (the schedule's clock, naive) is overnight (22:00 to the deadline);
    None for a run started in the daytime by hand."""
    v = str(((cfg.get("schedule") or {}).get("overnight_deadline", "04:30"))).strip()
    if not v or v.lower() == "off":
        return None
    from . import clock
    now = now or clock.now(cfg)
    t = dt.time.fromisoformat(v)
    dl = dt.datetime.combine(now.date(), t)
    if now.time() >= dt.time(22, 0):
        return dl + dt.timedelta(days=1)
    return dl if now < dl else None


def stale_run(root: Path, cfg: dict, now: dt.datetime | None = None, alive=pid_alive, me: int = 0) -> dict | None:
    """A run still going that started before today's first daily run time (05:00) while that time has passed: it holds
    the model and the 05:00 run must not wait behind it. -> {"run_id", "pid", "kind", "minutes", "why"} or None."""
    from . import clock, schedule
    paths = cfg.get("paths") or {}
    try:
        cur = json.loads((root / paths.get("run_current", "data/run_current.json")).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    pid = cur.get("pid")
    if not cur or cur.get("ended") or cur.get("status") != "running" or not pid or pid == me or not alive(pid):
        return None
    started = _when(cur.get("started"))
    first = dt.time.fromisoformat((schedule.times(cfg, "daily") or ["05:00"])[0])
    z = clock.zone(cfg)
    now = (now or dt.datetime.now().astimezone())
    local = now.astimezone(z) if z else now.astimezone()
    cut = local.replace(hour=first.hour, minute=first.minute, second=0, microsecond=0)
    if started is None or local < cut or started >= cut:
        return None
    mins = round((now - started).total_seconds() / 60)
    kind = cur.get("kind") or "run"
    return {"run_id": cur.get("run_id", ""), "pid": pid, "kind": kind, "minutes": mins,
            "why": f"{kind} run {cur.get('run_id')} (started {started.strftime('%H:%M')}) was still going at "
                   f"{local.strftime('%H:%M')} ({mins} min), holding the model"}


def close_run(root: Path, cfg: dict, verdict: dict, who: str = "the 08:00 watchdog") -> None:
    """The stopped (or dead) run gets its record: status error, its stage marked, in data/runs.jsonl, and
    run_current.json no longer says running (the run queue waits on that)."""
    from .archive import Archive
    paths = cfg.get("paths") or {}
    p = root / paths.get("run_current", "data/run_current.json")
    try:
        cur = json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return
    if cur.get("run_id") != verdict.get("run_id") or cur.get("ended"):
        return
    note = f"stopped by {who}: {verdict.get('why', '')}"[:300]
    for v in (cur.get("stages") or {}).values():
        if isinstance(v, dict) and v.get("status") == "running":
            v.update({"status": "error", "error": note})
    cur.update({"status": "error", "ended": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "watchdog": note})
    a = Archive(root, paths)
    a.append_run(cur)
    a.write_current(cur)
