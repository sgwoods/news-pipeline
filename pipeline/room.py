"""The situation room (Steven, 12-20): one screen for how the product is doing day to day and what work is under way,
why, and what comes next; every number reads a file the pipeline already writes (docs/plans/situation-room-2026-12-20.md).

    data(root, cfg, today) -> dict      everything the /room page draws (also served as /room/data.json)
    live(root, cfg) -> dict             what is running right now, in detail (/room/live): the run's stages,
                                        the queue job and its log tail, agents and their goals, work trees, processes
    agents: start(root, name, goal, ...) / stop(root, name)   (./np agents start|stop|list; data/state/agents.json)

Priority order shown on the page and used for status (Steven, 12-20): the daily launch first (edition, podcast and
deep dive on time), then accuracy, craft, growth, cost. Read-only: never writes production files except agents.json,
never calls a model.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
from pathlib import Path

AGENTS = "data/state/agents.json"
SEND_BY = "07:00"                 # an edition sent after this is "late" (the send moved to about 06:30 on 12-16)
DAYS_BACK, DAYS_AHEAD = 7, 3


def _jsonl(p: Path) -> list:
    out = []
    try:
        for ln in p.read_text("utf-8").splitlines():
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def _json(p: Path, default=None):
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:  # noqa: BLE001 - one tile never takes the room down
        return default


def _days(today: str, back: int = DAYS_BACK) -> list:
    d0 = dt.date.fromisoformat(today)
    return [(d0 - dt.timedelta(days=i)).isoformat() for i in range(back - 1, -1, -1)]


# ---------------- the product ----------------

def critic(root: Path) -> dict:
    weeks = []
    for p in sorted((root / "data" / "critic").glob("????-??-??.json")):
        j = _json(p, {})
        o = j.get("ours") or {}
        if o.get("overall") is None:
            continue
        field = sorted([s.get("overall", 0) for s in j.get("shows", [])] + [o["overall"]], reverse=True)
        med = sorted(s.get("overall", 0) for s in j.get("shows", []))
        weeks.append({"date": j.get("date") or p.stem, "overall": o["overall"], "written": o.get("written_overall"),
                      "podcast": o.get("podcast_overall"), "scores": o.get("scores") or {},
                      "rank": field.index(o["overall"]) + 1, "of": len(field),
                      "median": med[len(med) // 2] if med else None})
    return {"weeks": weeks[-8:]}


def launches(root: Path, today: str) -> dict:
    """Per day: newsletter sent (and when), daily checks, podcast, deep dive. Priority #1 (Steven, 12-20)."""
    days = _days(today)
    sends = {}
    for r in _jsonl(root / "data" / "email-log.jsonl"):
        if r.get("ok") and not r.get("test") and r.get("day") in days:
            sends[r["day"]] = {"at": str(r.get("at", ""))[11:16], "sent": r.get("sent")}
    dives = {}
    for r in _jsonl(root / "data" / "deepdives.jsonl"):
        if r.get("day") in days:
            dives[r["day"]] = r                     # the last record of the day wins (published after written)
    eps = (_json(root / "data" / "episodes.json", {}) or {}).get("versions") or {}
    out = []
    for d in days:
        q = _json(root / "data" / "quality" / f"{d}.json", {}) or {}
        s = sends.get(d)
        dv = dives.get(d) or {}
        kind = str((dv.get("pick") or {}).get("kind") or "")
        from .deepdive import EXPLAIN_KINDS
        out.append({
            "day": d,
            "send": {"state": "ok" if s and s["at"] <= SEND_BY else "warn" if s else ("plan" if d == today else "err"),
                     "text": f"sent {s['at']} to {s['sent']}" if s else "not sent"},
            "checks": {"state": "plan" if not q else "ok" if q.get("passed", 0) >= 0.9 * max(1, q.get("total", 1)) else "warn",
                       "text": f"{q.get('passed')} of {q.get('total')} checks passed" if q else "no scorecard yet",
                       "failed": [c.get("label", "")[:80] for c in q.get("checks", []) if not c.get("ok", c.get("pass", True))]},
            "podcast": {"state": "ok" if eps.get(d, {}).get("published") else ("plan" if d == today else "err"),
                        "text": "published" if eps.get(d, {}).get("published") else "no episode"},
            "dive": {"state": "ok" if dv.get("status") == "published" else "err" if dv.get("status") == "failed" else
                     "warn" if dv else "skip",
                     "text": (dv.get("title") or (dv.get("pick") or {}).get("topic") or "") + (f" ({dv.get('reason')})" if dv.get("reason") else ""),
                     "kind": "explainer" if kind in EXPLAIN_KINDS else "news" if kind else ""},
        })
    label = {"send": "newsletter", "podcast": "podcast", "dive": "deep dive"}
    misses = [f"{x['day'][5:]}: {label[k]} {x[k]['text']}" for x in out for k in ("send", "podcast", "dive")
              if x[k]["state"] in ("err", "warn") and x["day"] != today]
    return {"days": out, "misses": misses}


def ahead(root: Path, today: str) -> list:
    from . import deepdive
    up = _safe(lambda: deepdive.queued(root), []) or []
    d0 = dt.date.fromisoformat(today)
    out = []
    for i in range(1, DAYS_AHEAD + 1):
        d = (d0 + dt.timedelta(days=i)).isoformat()
        draft = _safe(lambda: deepdive.latest(root, d), None)
        topic = (draft or {}).get("title") or (up[i - 1]["topic"] if len(up) >= i else "")
        out.append({"day": d, "dive": topic, "drafted": bool(draft)})
    return out


def dives(root: Path, today: str) -> dict:
    from .deepdive import EXPLAIN_KINDS
    days = _days(today)
    rows, by_day = [], {}
    for r in _jsonl(root / "data" / "deepdives.jsonl"):
        if r.get("day") in days:
            by_day[r["day"]] = r
    for d in days:
        r = by_day.get(d)
        if not r:
            continue
        a = _json(root / "data" / "audit" / f"{d}-deepdive.json", {}) or {}
        n, ok = a.get("checked") or 0, a.get("supported") or 0
        rows.append({"day": d, "title": r.get("title") or (r.get("pick") or {}).get("topic", ""), "status": r.get("status"),
                     "kind": (r.get("pick") or {}).get("kind", ""), "checked": n, "supported": ok,
                     "held": len(a.get("held") or []), "share": round(100 * ok / n) if n else None})
    pub = [x for x in rows if x["status"] == "published"]
    expl = sum(1 for x in pub if x["kind"] in EXPLAIN_KINDS)
    shares = [x["share"] for x in rows if x["share"] is not None]
    return {"rows": rows, "explainers": expl, "published": len(pub), "missed": DAYS_BACK - len(pub),
            "share": shares[-1] if shares else None}


def readers(root: Path) -> dict:
    snap = _json(root / "data" / "state" / "email-pending.json", {}) or {}
    sends = [r for r in _jsonl(root / "data" / "email-log.jsonl") if r.get("ok") and not r.get("test")]
    return {"sent": [s.get("sent") for s in sends[-DAYS_BACK:]], "last": sends[-1].get("sent") if sends else None,
            "pending": snap.get("count") if isinstance(snap, dict) else None}


def compute(root: Path, today: str) -> dict:
    days = _days(today)
    per = {d: {"claude": 0, "local": 0, "seconds": 0.0, "failed": 0} for d in days}
    for r in _jsonl(root / "data" / "compute" / "llm-calls.jsonl"):
        d = r.get("day")
        if d in per:
            per[d]["local" if r.get("backend") == "local" else "claude"] += 1
            per[d]["seconds"] += r.get("seconds") or 0
            per[d]["failed"] += 0 if r.get("ok", True) else 1
    return {"days": [{"day": d, **v, "hours": round(v["seconds"] / 3600, 2)} for d, v in per.items()]}


# ---------------- the work ----------------

def goals(root: Path, crit: dict, launch: dict, dv: dict) -> list:
    """docs/public/quality-timeline.yaml goals (Steven, 12-15) plus the three from 12-20, with progress."""
    import yaml
    t = _safe(lambda: yaml.safe_load((root / "docs" / "public" / "quality-timeline.yaml").read_text("utf-8")), {}) or {}
    w = (crit.get("weeks") or [{}])[-1]
    now = {"critic": w.get("overall"), "newsletter": w.get("written"), "podcast": w.get("podcast")}
    days = launch.get("days") or []
    full = sum(1 for x in days if x["checks"]["state"] == "ok" and "0 of" not in x["checks"]["text"]
               and x["checks"]["text"].split(" of ")[0] == x["checks"]["text"].split(" of ")[1].split(" ")[0])
    now["daily"] = full
    now["launch"] = sum(1 for x in days if x["send"]["state"] == "ok" and x["podcast"]["state"] == "ok"
                        and x["dive"]["state"] == "ok")                  # all three out, the send on time
    now["dive_sourced"] = dv.get("share")
    sent = [r.get("sent") for r in _jsonl(root / "data" / "email-log.jsonl") if r.get("ok") and not r.get("test")]
    now["readers"] = sent[-1] if sent else None
    out = []
    for g in t.get("goals") or []:
        v, tgt = now.get(g.get("metric")), g.get("target")
        out.append({"text": g.get("text"), "metric": g.get("metric"), "now": v, "target": tgt, "of": g.get("of"),
                    "progress": min(1.0, (v or 0) / tgt) if tgt else 0, "set": str(g.get("set", ""))})
    out.sort(key=lambda g: g["metric"] != "launch")                     # priority #1 first (Steven, 12-20)
    return out


def roadmap(root: Path) -> dict:
    import yaml
    t = _safe(lambda: yaml.safe_load((root / "docs" / "public" / "quality-timeline.yaml").read_text("utf-8")), {}) or {}
    planned, shipped = [], []
    for a in t.get("roadmap") or []:
        for it in a.get("items") or []:
            row = {"area": a.get("area"), "text": it.get("text"), "when": it.get("when", ""), "status": it.get("status")}
            (shipped if it.get("status") == "shipped" else planned).append(row)
    return {"planned": planned, "strategy": str(t.get("strategy") or "").strip()}


def releases(root: Path, n: int = 6) -> list:
    """The newest releases with the first line of their CHANGELOG entry (the why)."""
    try:
        text = (root / "CHANGELOG.md").read_text("utf-8")
    except OSError:
        return []
    out = []
    for m in re.finditer(r"^## v(\S+) · (\d{4}-\d{2}-\d{2})\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        bullets = re.findall(r"^- \*\*(.+?)\*\*", m.group(3), re.M) or [m.group(3).strip().split("\n")[0][2:120]]
        out.append({"version": m.group(1), "day": m.group(2), "what": bullets[:4]})
        if len(out) >= n:
            break
    return out


def state_doc(root: Path, cfg: dict | None = None) -> dict:
    """docs/STATE.md, from the dev checkout where it is kept current (production's copy changes only at a ship):
    its open decisions and its dev line (what is built and not shipped)."""
    src = root
    try:
        from .devenv import dev_path
        d = Path(dev_path(root, cfg or {}))
        src = d if (d / "docs" / "STATE.md").exists() else root
    except Exception:  # noqa: BLE001
        pass
    try:
        s = (src / "docs" / "STATE.md").read_text("utf-8")
    except OSError:
        return {}
    sec = lambda h: (re.search(rf"^## {h}.*?\n(.*?)(?=^## |\Z)", s, re.M | re.S) or [None, ""])[1].strip()
    return {"updated": (re.search(r"\*\*Updated:\*\* (.+)", s) or [None, ""])[1], "dev": sec("Dev"),
            "decisions": sec("Open decisions")}


# ---------------- agents and what's running ----------------

def load_agents(root: Path) -> list:
    return (_json(root / AGENTS, {}) or {}).get("agents") or []


def start(root: Path, name: str, goal: str, kind: str = "agent", where: str = "", category: str = "") -> dict:
    """An agent (a Claude session, a background thread, a swarm) says what it is doing and why (Steven, 12-20)."""
    items = [a for a in load_agents(root) if a.get("name") != name]
    a = {"name": name[:60], "goal": goal[:200], "kind": kind[:20], "where": where[:120], "category": category[:20],
         "started": dt.datetime.now().isoformat(timespec="seconds"), "status": "running"}
    items.append(a)
    p = root / AGENTS
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"agents": items[-40:]}, indent=1) + "\n", "utf-8")
    return a


def stop(root: Path, name: str, result: str = "") -> bool:
    items = load_agents(root)
    hit = False
    for a in items:
        if a.get("name") == name and a.get("status") == "running":
            a.update(status="done", ended=dt.datetime.now().isoformat(timespec="seconds"), result=result[:200])
            hit = True
    if hit:
        (root / AGENTS).write_text(json.dumps({"agents": items[-40:]}, indent=1) + "\n", "utf-8")
    return hit


def _processes() -> list:
    """Pipeline and Claude processes on this Mac (what is actually running, whatever the files say)."""
    try:
        r = subprocess.run(["ps", "-axo", "pid,etime,command"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for ln in r.stdout.splitlines()[1:]:
        parts = ln.split(None, 2)
        if len(parts) < 3:
            continue
        cmd = parts[2]
        if "run.py --dashboard" in cmd or "ps -axo" in cmd:
            continue
        if "shell-snapshots" in cmd:            # a Claude Code session's command wrapper: show what it runs
            m = re.search(r"eval '(.+?)' (?:\\)?<", cmd) or re.search(r"&& eval '(.+)", cmd)
            if not m:
                continue
            cmd = "terminal session: " + m.group(1)
        if re.search(r"run\.py --|/np |claude -p|\bclaude\b.*--print|ollama runner|backfill|import run", cmd):
            what = re.sub(r"/Users/[^/ ]+", "~", cmd)
            what = re.sub(r"\S*/Python\.app/Contents/MacOS/Python", "python", what)
            what = re.sub(r"/private/tmp/claude-\d+/[^ ]*?/scratchpad/", "scratch/", what)
            what = re.sub(r"(claude -p) --output-format json .*", r"\1 (a pipeline stage, no tools)", what)
            out.append({"pid": parts[0], "for": parts[1], "what": what[:160]})
    return out[:20]


def _worktrees(root: Path) -> list:
    try:
        r = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=root, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out, cur = [], {}
    for ln in r.stdout.splitlines() + [""]:
        if ln.startswith("worktree "):
            cur = {"path": re.sub(r"^/Users/[^/]+", "~", ln[9:])}
        elif ln.startswith("branch "):
            cur["branch"] = ln.split("/")[-1]
        elif not ln and cur:
            out.append(cur)
            cur = {}
    return out


def compute_now() -> dict:
    """The Mac right now (Steven, 12-20: "where ... does it show active compute activities"): models loaded in
    Ollama, memory free, CPU load, and how many claude -p calls are in flight."""
    out = {"models": [], "mem_free_pct": None, "load": None, "cpus": None}
    try:
        r = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=5)
        for ln in r.stdout.splitlines()[1:]:
            parts = re.split(r"\s{2,}", ln.strip())
            if len(parts) >= 4:
                out["models"].append({"name": parts[0], "size": parts[2], "where": parts[3],
                                      "until": parts[-1] if len(parts) > 5 else ""})
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        r = subprocess.run(["memory_pressure"], capture_output=True, text=True, timeout=5)
        m = re.search(r"free percentage: (\d+)%", r.stdout)
        out["mem_free_pct"] = int(m.group(1)) if m else None
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        import os
        out["load"] = round(os.getloadavg()[0], 1)
        out["cpus"] = os.cpu_count()
    except OSError:
        pass
    return out


def _kind(what: str) -> str:
    return ("claude -p" if re.search(r"claude(\s|$).*(-p\b|--print)", what) else "local model" if "ollama" in what
            else "pipeline" if "run.py" in what or "/np " in what else "background")


def live(root: Path, cfg: dict) -> dict:
    from . import runner
    cur = _json(root / ((cfg.get("paths") or {}).get("run_current") or "data/run_current.json"), None)
    job = runner.running(root)
    tail = ""
    if job and job.get("id"):
        lp = root / "logs" / f"runner-{job['id']}.txt"
        tail = _safe(lambda: "\n".join(lp.read_text("utf-8", errors="replace").splitlines()[-25:]), "")
    waiting = [_json(p, {}) for p in sorted(runner.qdir(root, "waiting").glob("*.json"))]
    pending = [j for j in (_json(p, {}) for p in sorted(runner.qdir(root, "pending").glob("*.json")))
               if not (job and j.get("id") == job.get("id"))]          # the running job's file stays in pending
    win = {}
    if (root / "data" / "state" / "release-window.json").exists():
        w = _json(root / "data" / "state" / "release-window.json", {}) or {}
        win = {k: w.get(k) for k in ("day", "opened", "until", "ships", "reason", "closed")}
    return {"run": cur if cur and cur.get("status") == "running" else None, "job": job, "tail": tail,
            "waiting": [{"id": j.get("id"), "recipe": j.get("recipe")} for j in waiting],
            "pending": [{"id": j.get("id"), "recipe": j.get("recipe"), "deferred": j.get("deferred", "")} for j in pending],
            "agents": load_agents(root), "processes": [{**p, "kind": _kind(p["what"])} for p in _processes()],
            "worktrees": _worktrees(root), "window": win, "compute": compute_now()}


# ---------------- the page ----------------

def needs(root: Path, cfg: dict, today: str) -> list:
    from . import home
    return _safe(lambda: home.needs(root, cfg, today), []) or []


def data(root: Path, cfg: dict, today: str | None = None) -> dict:
    root = Path(root)
    today = today or dt.date.today().isoformat()
    crit = _safe(lambda: critic(root), {"weeks": []})
    launch = _safe(lambda: launches(root, today), {"days": [], "misses": []})
    dv = _safe(lambda: dives(root, today), {"rows": []})
    from .version import full
    return {"at": dt.datetime.now().isoformat(timespec="seconds"), "today": today, "version": _safe(lambda: full(root), ""),
            "critic": crit, "launch": launch, "ahead": _safe(lambda: ahead(root, today), []), "dives": dv,
            "readers": _safe(lambda: readers(root), {}), "compute": _safe(lambda: compute(root, today), {"days": []}),
            "goals": _safe(lambda: goals(root, crit, launch, dv), []), "roadmap": _safe(lambda: roadmap(root), {}),
            "releases": _safe(lambda: releases(root), []), "state": _safe(lambda: state_doc(root, cfg), {}),
            "needs": needs(root, cfg, today), "live": _safe(lambda: live(root, cfg), {})}
