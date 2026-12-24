"""Builder dashboard: a local, read-mostly view of the pipeline and its archive.

Run:  python run.py --dashboard      (http://127.0.0.1:8775; ports 8770-8779, pipeline/localport.py)

- Binds to 127.0.0.1 only.
- Never modifies data/, briefings/ or perspective.md. The only writes happen through the
  action buttons, which run the same commands you would type (python run.py ...).
- Fetched content is rendered as escaped text, never as HTML.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import secrets
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml
from flask import Flask, abort, jsonify, redirect, render_template, request, url_for

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline.archive import read_jsonl  # noqa: E402
from dashboard import notes as notesmod  # noqa: E402

PAGE_SIZE = 50
ACTIONS = {
    "run": [sys.executable, "run.py"],
    "verify": [sys.executable, "run.py", "--verify-sources"],
    "stages": [sys.executable, "run.py", "--stages-only"],
    "reprocess": [sys.executable, "run.py", "--reprocess"],   # + day (validated)
    "rebrief": [sys.executable, "run.py", "--rebrief"],       # + day
    "audio": [sys.executable, "run.py", "--audio"],           # + day
    "voices": [sys.executable, "run.py", "--voices"],
    "publish": [sys.executable, "run.py", "--publish"],
    "backup": [sys.executable, "run.py", "--backup"],
    "doctor": [sys.executable, "run.py", "--doctor"],
    "service-install": [sys.executable, "run.py", "--service", "install"],
    "run-daily-job": [sys.executable, "run.py", "--service", "run", "daily"],
    "pause-daily": [sys.executable, "run.py", "--service", "pause", "daily"],
    "resume-daily": [sys.executable, "run.py", "--service", "resume", "daily"],
    "restart-ollama": [sys.executable, "run.py", "--service", "restart", "ollama"],
    "suggest": [sys.executable, "run.py", "--sources", "suggest"],
    "find-source": [sys.executable, "run.py", "--sources", "find"],         # + name [note]
    "recheck-source": [sys.executable, "run.py", "--sources", "recheck"],   # + id
    "preview": [sys.executable, "run.py", "--preview"],                     # + day --profile name
    "dive": [sys.executable, "run.py", "--dive"],                           # + day key
    "record-search": [sys.executable, "run.py", "--record", "search"],
    "record-words": [sys.executable, "run.py", "--record", "words"],
    "rebuild-history": [sys.executable, "run.py", "--rebuild-history"],
    "email-test": [sys.executable, "run.py", "--email", "test"],           # + day
    "email-send": [sys.executable, "run.py", "--email", "send"],           # + day
}
SID_RE = __import__("re").compile(r"^[0-9a-f]{8}$")
DAY_ACTIONS = {"reprocess", "rebrief", "audio", "email-test", "email-send"}
DAY_RE = __import__("re").compile(r"^\d{4}-\d{2}-\d{2}$")


def render_markdown_safely(text: str):
    """Briefings are derived from fetched content, so: no raw HTML, only http(s)/relative links."""
    try:
        import markdown
    except ImportError:
        return None
    import re
    html = markdown.markdown(text.replace("&", "&amp;").replace("<", "&lt;"), extensions=["tables"])
    html = re.sub(r'href="(?!https?://|/|#)[^"]*"', 'href="#"', html)
    html = re.sub(r'src="[^"]*"', 'src=""', html)
    return html


def create_app(root: Path = ROOT) -> Flask:
    app = Flask(__name__)
    cfg = yaml.safe_load((root / "config.yaml").read_text("utf-8")) or {}
    paths = cfg.get("paths", {})
    P = {
        "index": root / paths.get("index", "data/index.jsonl"),
        "runs": root / paths.get("runs", "data/runs.jsonl"),
        "current": root / paths.get("run_current", "data/run_current.json"),
        "raw": root / paths.get("raw", "data/raw"),
        "sources": root / paths.get("sources", "sources.yaml"),
        "logs": root / paths.get("logs", "logs"),
        "briefings": root / paths.get("briefings", "briefings"),
        "summaries": root / paths.get("summaries", "data/summaries"),
    }
    app.config["CSRF"] = secrets.token_urlsafe(16)

    @app.before_request
    def localhost_only():
        """DNS-rebinding guard: a web page can point its own hostname at 127.0.0.1, but it cannot fake the Host
        header, so only requests addressed to localhost are served."""
        host = (request.host or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):
            abort(403)
    state = {"proc": None, "action": None, "started": None, "log": None}

    # ---------- data helpers (all read-only) ----------
    def runs():
        return list(reversed(read_jsonl(P["runs"])))

    def current():
        try:
            return json.loads(P["current"].read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def index():
        return read_jsonl(P["index"])

    def sources():
        if not P["sources"].exists():
            return {}, []
        d = yaml.safe_load(P["sources"].read_text("utf-8")) or {}
        return d, d.get("sources") or []

    def raw_items(day: str):
        return read_jsonl(P["raw"] / day / "items.jsonl")

    def find_item(item_id: str):
        for row in index():
            if row.get("id") == item_id:
                for it in read_jsonl(root / row["raw"]):
                    if it.get("id") == item_id:
                        return it, row
                return None, row
        return None, None

    def latest_summaries():
        out = {}
        if P["summaries"].exists():
            for f in sorted(P["summaries"].glob("*.jsonl")):
                for s in read_jsonl(f):
                    out[s.get("id")] = s
        return out

    def summaries_for(item_id: str):
        out = []
        if P["summaries"].exists():
            for f in sorted(P["summaries"].glob("*.jsonl")):
                out += [s for s in read_jsonl(f) if s.get("id") == item_id]
        return out

    def briefings_list():
        if not P["briefings"].exists():
            return []
        return sorted((f.stem for f in P["briefings"].glob("*.md") if DAY_RE.match(f.stem)), reverse=True)

    def action_status():
        p = state["proc"]
        if p is None:
            return None
        code = p.poll()
        return {"action": state["action"], "started": state["started"], "log": state["log"],
                "running": code is None, "exit_code": code}

    def git_head():
        try:
            r = subprocess.run(["git", "log", "-1", "--format=%h %cd %s", "--date=format:%Y-%m-%d %H:%M"],
                               cwd=root, capture_output=True, text=True, timeout=5)
            return r.stdout.strip()
        except Exception:
            return ""

    def _version():
        from pipeline.version import full
        return full(root)

    @app.context_processor
    def inject():
        try:
            from pipeline import feedback as fb
            fbc = fb.counts(root)
        except Exception:  # noqa: BLE001
            fbc = {}
        try:
            from pipeline import brand as _b
            brand = _b.load(root)
        except Exception:  # noqa: BLE001
            brand = {"name": "AI Briefing", "colors": {}, "dark": {}, "taglines": {}}
        from pipeline import localport as lp
        return {"csrf": app.config["CSRF"], "now": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                "action": action_status(), "fb_counts": fbc, "version": _version(), "brand": brand,
                "project": {"label": lp.LABEL, "name": lp.PROJECT, "icon": lp.ICON, "commit": _commit(),
                            "port": app.config.get("PORT") or request.host.rpartition(":")[2] or lp.DEFAULT}}

    def _commit():
        if "COMMIT" not in app.config:
            try:
                r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True,
                                   text=True, timeout=5)
                app.config["COMMIT"] = r.stdout.strip() or "unknown"
            except Exception:  # noqa: BLE001
                app.config["COMMIT"] = "unknown"
        return app.config["COMMIT"]

    @app.route("/whoami")
    def whoami():
        """Shared localhost agreement: which project answers on this port (pipeline/localport.py)."""
        from pipeline import localport as lp
        port = app.config.get("PORT") or int(request.host.rpartition(":")[2] or 0) or None
        return jsonify({"project": lp.PROJECT, "port": port, "pid": os.getpid(), "version": _commit()})

    @app.template_filter("safe_href")
    def safe_href(u):
        return u if isinstance(u, str) and u.startswith(("http://", "https://")) else "#"

    @app.template_filter("short")
    def short(s, n=90):
        s = (s or "").replace("\n", " ")
        return s if len(s) <= n else s[: n - 1] + "…"

    # ---------- pages ----------
    @app.route("/")
    def home():
        """The home screen (2026-11-01): what needs Steven, today's edition, tomorrow, health. Detail is one click away."""
        from pipeline import critic, home as h, trends
        today = dt.date.today().isoformat()
        cfg_now = cfg
        field = trends.field(root, "overall")
        ours = {critic.OURS: field.get(critic.OURS, [])}
        best = sorted(((n, pts) for n, pts in field.items() if n != critic.OURS and pts),
                      key=lambda kv: -kv[1][-1][1])[:3]
        spark = trends.svg_lines({**ours, **dict(best)}, "Weekly critic score: us and the top three", height=220)
        from pipeline import health
        try:
            board = health.board(root, cfg_now)
        except Exception as e:  # noqa: BLE001 - the board never takes the home page down
            board = {"tiles": [], "problems": 0, "warnings": 0, "headline": f"status board unavailable: {e}"[:120]}
        return render_template("home.html", needs=h.needs(root, cfg_now, today), running=h.now_running(root),
                               ed=h.edition(root, cfg_now, today), board=board,
                               tm=h.tomorrow(root, today), hl=h.health(root), spark=spark, today=today)

    @app.route("/api/health")
    def api_health():
        from pipeline import health
        return health.board(root, cfg)

    @app.route("/status")
    def status():
        all_runs = runs()
        idx = index()
        per_day = Counter(r.get("first_seen", "") for r in idx)
        days = sorted(per_day)[-14:]
        per_person = Counter(r.get("person", "") for r in idx)
        last = all_runs[0] if all_runs else None
        failing = []
        if last:
            failing = [s for s in last["stages"].get("fetch", {}).get("per_source", [])
                       if s.get("status") != "ok"]
        cur = current()
        live = cur if cur and cur.get("status") == "running" else None
        return render_template("status.html", last=last, live=live, runs=all_runs[:5],
                               total=len(idx), per_day=[(d, per_day[d]) for d in days],
                               max_day=max(per_day.values()) if per_day else 1,
                               per_person=per_person.most_common(), failing=failing,
                               git=git_head(), n_sources=len(sources()[1]),
                               briefings=briefings_list()[:5])

    @app.route("/partials/live")
    def live_partial():
        cur = current()
        return render_template("_live.html", live=cur if cur and cur.get("status") == "running" else None)

    @app.route("/sources")
    def sources_page():
        meta, rows = sources()
        idx = index()
        counts, latest = Counter(), {}
        for r in idx:
            key = (r.get("person"), r.get("source_kind"))
            counts[key] += 1
            latest[key] = max(latest.get(key, ""), r.get("published", "") or r.get("first_seen", ""))
        from pipeline import sourcehealth
        last_status = sourcehealth.last_status(list(reversed(runs())))   # newest wins; outage runs left out (0.2.64)
        enriched = []
        for s in rows:
            st = last_status.get((s["person"], s["url"]), {})
            k = (s["person"], s["kind"])
            enriched.append({**s, "last": st, "archived": counts.get(k, 0),
                             "newest": (latest.get(k) or "")[:10]})
        reports = sorted(P["logs"].glob("source-verification-*.md"), reverse=True) if P["logs"].exists() else []
        report = reports[0].read_text("utf-8") if reports else ""
        failed_section = report.split("## Failed", 1)[1] if "## Failed" in report else ""
        from pipeline import suggest
        q = suggest.summary(suggest.load_store(root))
        managed = suggest.load_managed(root)
        added = set(managed["people"])
        for e in enriched:
            e["added"] = e["person"] in added
        days = suggest.stale_days(cfg)
        for x in q["pending"]:
            for v in x.get("verified") or []:
                v["stale"] = suggest.is_stale(v, days)
        from pipeline import mailsource
        live = yaml.safe_load((root / "config.yaml").read_text("utf-8")) or {}
        news = mailsource.status(root, live)
        from pipeline import xsource
        xs = xsource.status(root)
        from pipeline import xrelay
        xr = xrelay.status(root)
        bl = (live.get("bluesky") or {})
        bl_counts = Counter(r.get("person") for r in idx if r.get("source_kind") == "bluesky" and r.get("person") not in {s["person"] for s in rows})
        enriched = sorted(enriched, key=lambda r: 0 if (r.get("last") or {}).get("status") == "error" else 1)
        failing = [r for r in enriched if (r.get("last") or {}).get("status") == "error"]
        from pipeline import sourcehealth
        dropped = [u for r in read_jsonl(root / "data" / "deepdives.jsonl")
                   if r.get("day", "") >= (dt.date.today() - dt.timedelta(days=30)).isoformat()
                   for u in (r.get("sources_dropped") or [])]
        from pipeline import sourcedecisions
        health = sourcehealth.table(enriched, last_status, news.get("newsletters") or [], xs, bl, idx, dropped,
                                    decisions=sourcedecisions.load(root))
        return render_template("sources.html", rows=enriched, failing=failing, health=health,
                               health_sum=sourcehealth.summary(health), verified_at=meta.get("verified_at", ""),
                               q=q, removed=managed["removed"], news=news, bluesky=bl, bl_counts=bl_counts, xs=xs, xr=xr,
                               last_status=last_status, busy_suggest=bool((action_status() or {}).get("running")),
                               report_name=reports[0].name if reports else "",
                               failed_section=("## Failed" + failed_section) if failed_section else "")

    @app.route("/items")
    def items_page():
        q = (request.args.get("q") or "").strip().lower()
        person = request.args.get("person") or ""
        kind = request.args.get("kind") or ""
        tag = request.args.get("tag") or ""
        day = request.args.get("day") or ""
        page = max(1, int(request.args.get("page", 1) or 1))
        idx = index()
        people = sorted({r.get("person", "") for r in idx})
        kinds = sorted({r.get("source_kind", "") for r in idx})
        days = sorted({r.get("first_seen", "") for r in idx}, reverse=True)
        summ = latest_summaries()

        def tag_of(r):
            s = summ.get(r["id"])
            if not s:
                return "pending"
            return s.get("tag", "") if s.get("keep") else "filtered out"
        rows = [r for r in idx if (not tag or tag_of(r) == tag)
                and (not person or r.get("person") == person)
                and (not kind or r.get("source_kind") == kind)
                and (not day or r.get("first_seen") == day)]
        if q:  # full-text search over raw files for the candidate rows' days
            texts = {}
            for d in {r.get("first_seen") for r in rows}:
                for it in raw_items(d):
                    texts[it["id"]] = (it.get("title", "") + " " + it.get("text", "")).lower()
            rows = [r for r in rows if q in texts.get(r["id"], r.get("title", "").lower())]
        rows.sort(key=lambda r: (r.get("published") or r.get("first_seen") or ""), reverse=True)
        total = len(rows)
        rows = rows[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        for r in rows:
            s = summ.get(r["id"]) or {}
            r.update({"_tag": tag_of(r), "_imp": s.get("importance"), "_verdict": (s.get("critique_detail") or {}).get("verdict")})
        return render_template("items.html", rows=rows, total=total, page=page, tag=tag,
                               tags=["FULL READ", "SUMMARY ONLY", "filtered out", "pending"],
                               pages=(total + PAGE_SIZE - 1) // PAGE_SIZE, q=q, person=person,
                               kind=kind, day=day, people=people, kinds=kinds, days=days)

    @app.route("/items/<item_id>")
    def item_page(item_id):
        it, row = find_item(item_id)
        if not row:
            abort(404)
        used_in = [b for b in briefings_list()
                   if item_id in (P["briefings"] / f"{b}.md").read_text("utf-8")
                   or (it and it.get("url", "") in (P["briefings"] / f"{b}.md").read_text("utf-8"))]
        return render_template("item.html", it=it, row=row, summaries=summaries_for(item_id),
                               used_in=used_in)

    @app.route("/runs")
    def runs_page():
        return render_template("runs.html", runs=runs())

    @app.route("/runs/<run_id>")
    def run_page(run_id):
        run = next((r for r in runs() if r["run_id"] == run_id), None)
        cur = current()
        if run is None and cur and cur.get("run_id") == run_id:
            run = cur
        if run is None:
            abort(404)
        log_path = root / run.get("log", "")
        log = log_path.read_text("utf-8", errors="replace") if log_path.is_file() else "(log file not found — logs/ is not committed)"
        return render_template("run.html", run=run, log=log)

    def briefing_meta():
        """day -> {latest log row, all versions, audio/script flags, top-of-mind preview}."""
        log = read_jsonl(root / paths.get("briefings_log", "data/briefings.jsonl"))
        out = {}
        for day in briefings_list():
            rows = [b for b in log if b.get("day") == day]
            md = (P["briefings"] / f"{day}.md").read_text("utf-8")
            tom = md.split("## Top of mind", 1)[1].split("\n## ", 1)[0] if "## Top of mind" in md else ""
            bullets = [__import__("re").sub(r"\s*\[\d+\]\(https?://[^)]+\)", "", ln[2:]).strip()
                       for ln in tom.splitlines() if ln.startswith("- ")]
            versions = sorted((P["briefings"] / "versions").glob(f"{day}-*.md"), reverse=True) \
                if (P["briefings"] / "versions").exists() else []
            out[day] = {"day": day, "latest": rows[-1] if rows else {}, "n_versions": len(versions),
                        "versions": [v.stem[len(day) + 1:] for v in versions],
                        "items": len(rows[-1].get("item_ids", [])) if rows else md.count("\n### "),
                        "audio": (P["briefings"] / f"{day}.mp3").is_file(),
                        "script": (P["briefings"] / f"{day}.script.md").is_file(),
                        "bullets": bullets}
        return out

    @app.route("/briefings")
    def briefings_page():
        from pipeline import episodes, tuning
        meta = briefing_meta()
        hidden = episodes.hidden_days(root)
        rows = [{**meta[d], "hidden": d in hidden} for d in sorted(meta, reverse=True)]
        _briefing_extras(rows)
        live = yaml.safe_load((root / "config.yaml").read_text("utf-8")) or {}
        msg = request.args.get("msg", "")
        return render_template("briefings.html", rows=rows, msg=msg, profile=tuning.active_name(live),
                               publish_btn=bool(msg) and not (live.get("publish") or {}).get("auto"))

    def _briefing_extras(rows):
        """Email, takes and corrections per day for the Briefings table (best-effort; missing data shows a dash)."""
        import json as _j
        from pipeline import shipped, takes
        mails = {}
        try:
            for ln in (root / "data" / "email-log.jsonl").read_text("utf-8").splitlines():
                try:
                    e = _j.loads(ln)
                except ValueError:
                    continue
                if not e.get("test") and e.get("day"):
                    mails[e["day"]] = e
        except OSError:
            pass
        try:
            fixes = shipped.corrections(root)
        except Exception:  # noqa: BLE001
            fixes = []
        for r in rows:
            e = mails.get(r["day"])
            r["mail"] = ({"at": (e.get("at") or "")[11:16], "sent": e.get("sent", 0), "ok": e.get("ok")} if e else None)
            try:
                st = takes.state(root, r["day"])
            except Exception:  # noqa: BLE001
                st = {}
            r["takes"] = ("in" if st.get("done") or st.get("published") else "skipped" if st.get("skip")
                          else "held" if st.get("held") else "asked" if st.get("emailed_at") else "")
            r["fixes"] = [c for c in fixes if c.get("day") == r["day"]]

    # One-click jobs for what the home page says needs Steven (2026-11-03: revisions are driven from the chat, the
    # dashboard and notifications, not from commands pasted into Terminal). The click is his approval; jobs the
    # run queue gates on the Mac (approve) still ask in its dialog or on his phone.
    DASH_JOBS = {"send-held": "Send today's held edition", "takes-done": "Release the edition now (takes done)",
                 "approve": "Approve the protected-file changes", "service-install": "Restart the dashboard service",
                 "special-release": "Release today's special edition",
                 "special-draft": "Draft a special edition from this topic"}

    @app.route("/api/queue/<recipe>", methods=["POST"])
    def queue_job(recipe):
        _check_post()
        from pipeline import runner
        if recipe not in DASH_JOBS:
            abort(404)
        args = {}
        if recipe == "approve":
            note = (request.form.get("note") or "").strip()[:200]
            args = {"note": note if note.lower().startswith("reviewed") else "reviewed: " + (note or "changes listed on the dashboard")}
        elif recipe == "service-install":
            args = {"kind": "dashboard"}
        elif recipe == "special-release":
            args = {"day": dt.date.today().isoformat()}
        elif recipe == "special-draft":
            import re
            qid = (request.form.get("qid") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", qid):
                abort(400)
            args = {"qid": qid}
        stamp = f"Steven, {dt.date.today().isoformat()}, dashboard button: {DASH_JOBS[recipe]}"
        try:
            p = runner.enqueue(root, recipe, args, chat_approval=stamp if recipe != "approve" else "", queued_by="Steven (dashboard)")
        except Exception as e:  # noqa: BLE001
            return redirect(url_for("home", msg=f"Not queued: {e}"[:200]))
        return redirect(url_for("home", msg=f"Queued: {DASH_JOBS[recipe]} ({p.stem}). It runs within a minute."))

    # The queue form (2026-11-14, Steven 11-11: "no more Terminal pastes"): any run-queue recipe, its arguments as
    # fields, and Steven's typed "yes" as the chat approval. The form is the last Terminal paste's replacement:
    # Claude cannot write into production's queue from the chat app, so Steven does it here with one click.
    FORM_RECIPES = ["ship", "release", "publish", "send-held", "takes-done", "approve", "correct", "remaster",
                    "rescue-item", "morning-check", "rollback", "tests", "gate", "doctor", "consistency", "compare"]
    FIELD_HELP = {"version": "like 0.2.61-beta", "note": "what you checked; a release note starts with \"reviewed:\"",
                  "lane": "slot (the weekday release) or fix (something is broken / weekend)",
                  "accept": "\"accepted: …\" if the soak compare may differ and you accept that", "day": "YYYY-MM-DD",
                  "id": "the item id (Selection page)", "reason": "why", "qid": "queue item id"}

    def _queue_form_recipes():
        from pipeline import runner
        out = []
        for r in FORM_RECIPES:
            spec = (runner.RECIPES.get(r) or {}).get("args")
            if spec is None:
                continue
            out.append({"name": r, "tier": runner.RECIPES[r]["tier"],
                        "fields": [{"name": k, "kind": kind.rstrip("?"), "optional": kind.endswith("?"),
                                    "help": FIELD_HELP.get(k, kind.rstrip("?"))} for k, kind in spec.items()],
                        "what": " → ".join(" ".join(a for a in step[1] if not a.startswith("{"))
                                           for step in runner.RECIPES[r]["steps"] if isinstance(step, tuple) and len(step) == 2
                                           and step[0] != "approve")[:160]})
        return out

    @app.route("/queue")
    def queue_page():
        from pipeline import runner
        jobs = []
        for state in ("running", "pending"):
            for f in sorted(runner.qdir(root, state).glob("*.json")):
                try:
                    j = json.loads(f.read_text("utf-8"))
                except (OSError, ValueError):
                    continue
                jobs.append({"state": state, "id": j.get("id", f.stem), "recipe": j.get("recipe", ""),
                             "args": j.get("args", {}), "queued_by": j.get("queued_by", "")})
        done = []
        for f in sorted(runner.qdir(root, "done").glob("*.json"), reverse=True)[:12]:
            if f.name.endswith(".queued.json"):
                continue
            try:
                j = json.loads(f.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            done.append({"id": j.get("id", f.stem), "recipe": j.get("recipe", ""), "status": j.get("status", ""),
                         "ended": (j.get("ended") or "")[:16].replace("T", " "), "detail": (j.get("detail") or "")[:160]})
        return render_template("queue.html", recipes=_queue_form_recipes(), jobs=jobs, done=done,
                               today=dt.date.today().isoformat(), version=(root / "VERSION").read_text().strip()
                               if (root / "VERSION").exists() else "")

    @app.route("/api/queue-form", methods=["POST"])
    def queue_form_submit():
        _check_post()
        from pipeline import runner
        recipe = (request.form.get("recipe") or "").strip()
        if recipe not in FORM_RECIPES or recipe not in runner.RECIPES:
            abort(400)
        yes = (request.form.get("yes") or "").strip().lower()
        if yes not in ("yes", "y", "ok", "go"):
            return redirect(url_for("queue_page", msg="Not queued: type yes to approve the job."))
        spec = runner.RECIPES[recipe]["args"]
        args = {k: (request.form.get(f"arg_{k}") or "").strip() for k in spec}
        if recipe == "approve" and args.get("note") and not args["note"].lower().startswith("reviewed"):
            args["note"] = "reviewed: " + args["note"]
        if "note" in spec and spec["note"] == "reviewed" and not args.get("note"):
            args["note"] = "reviewed: queued from the dashboard"
        stamp = f"Steven, {dt.datetime.now():%Y-%m-%d %H:%M}, dashboard queue form: {recipe} — typed yes"
        try:
            p = runner.enqueue(root, recipe, args, chat_approval=stamp if recipe != "approve" else "",
                               queued_by="Steven (dashboard)")
        except Exception as e:  # noqa: BLE001
            return redirect(url_for("queue_page", msg=f"Not queued: {e}"[:220]))
        return redirect(url_for("queue_page", msg=f"Queued: {recipe} ({p.stem}). The runner picks it up within a minute; "
                                                  "progress on this page and under Runs."))

    # ---------- campaigns (2026-11-04): invites, sign-ups, conversions, replies ----------
    def _campaign_inputs():
        from pipeline import feedback as fb, mailer
        try:
            subs = (mailer.subscribers(cfg) or {}).get("subscribers") or []
            err = ""
        except Exception as e:  # noqa: BLE001 - the page still shows the invites
            subs, err = [], f"subscriber list not read: {type(e).__name__}"
        return subs, fb.load(root)["items"], err

    @app.route("/campaigns")
    def campaigns_page():
        from pipeline import campaigns as cm
        subs, fbi, err = _campaign_inputs()
        reps = []
        for cid in cm.all_ids(root):
            try:
                reps.append(cm.report(root, cid, subs, fbi))
            except Exception:  # noqa: BLE001
                continue
        return render_template("campaigns.html", reps=reps, err=err, statuses=cm.STATUSES)

    @app.route("/campaigns/<cid>")
    def campaign_page(cid):
        from pipeline import campaigns as cm
        if cid not in cm.all_ids(root):
            abort(404)
        subs, fbi, err = _campaign_inputs()
        rep = cm.report(root, cid, subs, fbi)
        sample = cm.invite_text(rep, {"email": "friend@example.com", "name": "Alex"})
        return render_template("campaign.html", c=rep, err=err, sample=sample, statuses=cm.STATUSES,
                               msg=request.args.get("msg", ""), today=dt.date.today().isoformat())

    @app.route("/api/campaigns/<cid>/<op>", methods=["POST"])
    def campaign_op(cid, op):
        _check_post()
        from pipeline import campaigns as cm
        if cid not in cm.all_ids(root) or op not in ("add", "invited", "declined", "undecline"):
            abort(404)
        email = request.form.get("email", "")
        try:
            if op == "add":
                cm.add_person(root, cid, email, request.form.get("name", ""), request.form.get("note", ""))
                msg = f"Added {email.strip().lower()}"
            elif op == "invited":
                cm.mark(root, cid, email, "invited", request.form.get("date") or dt.date.today().isoformat())
                msg = f"Marked invited: {email}"
            else:
                cm.mark(root, cid, email, "declined", op == "declined")
                msg = f"{'Declined' if op == 'declined' else 'Back on the list'}: {email}"
        except ValueError as e:
            msg = f"Not done: {e}"
        return redirect(url_for("campaign_page", cid=cid, msg=msg))

    # ---------- audio branding (2026-11-03): hear the three styles, pick one (data/state/audio-brand.json) ----------
    @app.route("/audio-brand")
    def audio_brand_page():
        from pipeline import sonic
        return render_template("audio_brand.html", styles=sonic.STYLES, chosen=sonic.chosen(root),
                               msg=request.args.get("msg", ""))

    @app.route("/audio-brand/<style>.wav")
    def audio_brand_demo(style):
        from flask import send_file
        from pipeline import sonic
        if style not in sonic.STYLES:
            abort(404)
        f = root / sonic.DIR / style / "demo.wav"
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            sonic.demo(root, style, f)
        return send_file(f, mimetype="audio/wav")

    @app.route("/api/audio-brand/<style>", methods=["POST"])
    def audio_brand_choose(style):
        _check_post()
        from pipeline import sonic
        if style not in sonic.STYLES and style != "off":
            abort(404)
        sonic.choose(root, style, "Steven (dashboard)")
        return redirect(url_for("audio_brand_page", msg=("Branding off" if style == "off" else f"Style {style} chosen")
                                + ": the next episode uses it (re-recorded days keep what they had)."))

    @app.route("/api/episodes/<day>/<op>", methods=["POST"])
    def episode_op(day, op):
        _check_post()
        from pipeline import episodes
        from pipeline.archive import Archive
        if not DAY_RE.match(day) or op not in ("hide", "show", "delete-audio"):
            abort(404)
        live = yaml.safe_load((root / "config.yaml").read_text("utf-8")) or {}
        if op == "delete-audio":
            gone = episodes.delete_audio(root, live, day, icloud=bool(request.form.get("icloud")))
            msg = f"Deleted {', '.join(gone) or 'nothing'}. Rebuild with ./np audio {day}."
        else:
            episodes.set_hidden(root, day, op == "hide")
            Archive(root, paths).git_commit(f"episodes: {op} {day} on the public site", paths=("data/episodes.json",))
            msg = f"{day} is now {'hidden from' if op == 'hide' else 'shown on'} the public site and podcast feed."
        if (live.get("publish") or {}).get("auto") and not (action_status() or {}).get("running"):
            P["logs"].mkdir(exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
            log = P["logs"] / f"action-publish-{stamp}.log"
            state.update(proc=subprocess.Popen(list(ACTIONS["publish"]), cwd=root, stdout=log.open("w", encoding="utf-8"),
                                               stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUNBUFFERED": "1"}),
                         action="publish", started=stamp, log=str(log.relative_to(root)))
            msg += " Publishing now."
        return redirect(url_for("briefings_page", msg=msg))

    @app.route("/briefings/latest")
    def briefing_latest():
        days = briefings_list()
        return redirect(url_for("briefing_page", day=days[0])) if days else redirect(url_for("briefings_page"))

    @app.route("/selection")
    @app.route("/selection/<day>")
    def selection_page(day=None):
        """Why today's stories were chosen and what was left out (selection review, 2026-11-13)."""
        from pipeline import selection as _sel
        days = briefings_list()
        day = day or (days[0] if days else dt.date.today().isoformat())
        if not DAY_RE.match(day):
            abort(404)
        view = _sel.day_view(root, P, day)
        return render_template("selection.html", day=day, days=days[:14], **view)

    @app.route("/api/selection/rescue", methods=["POST"])
    def selection_rescue():
        _check_post()
        from pipeline import runner
        day, iid = (request.form.get("day") or "").strip(), (request.form.get("id") or "").strip()
        if not DAY_RE.match(day) or not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", iid):
            abort(400)
        stamp = f"Steven, {day}, dashboard button: rescue {iid}"
        try:
            pth = runner.enqueue(root, "rescue-item", {"day": day, "id": iid}, chat_approval=stamp, queued_by="Steven (dashboard)")
        except Exception as e:  # noqa: BLE001
            return redirect(url_for("selection_page", day=day, msg=f"Not queued: {e}"[:200]))
        return redirect(url_for("selection_page", day=day, msg=f"Queued: rescue ({pth.stem}). It is analysed within a minute; "
                                                                  "a rebuild puts it in today's edition only before the cutoff."))

    @app.route("/briefings/<day>")
    def briefing_page(day):
        if not DAY_RE.match(day):
            abort(404)
        f = P["briefings"] / f"{day}.md"
        if not f.is_file():
            abort(404)
        meta = briefing_meta()
        info = meta.get(day, {})
        v = request.args.get("v", "")
        if v:
            if v not in info.get("versions", []):
                abort(404)
            f = P["briefings"] / "versions" / f"{day}-{v}.md"
        text = f.read_text("utf-8")
        if request.args.get("raw"):
            return text, 200, {"Content-Type": "text/plain; charset=utf-8"}
        script = (P["briefings"] / f"{day}.script.md")
        days = sorted(meta)
        i = days.index(day)
        notes = notesmod.load(root, day)["notes"]
        page_html = render_markdown_safely(text)
        if page_html and not v:          # commentary is on the latest version
            page_html = notesmod.inject(page_html, notes)
        return render_template("briefing.html", day=day, text=text, html=page_html,
                               run_id=(info.get("latest") or {}).get("run_id", ""), n_notes=sum(
                                   1 for n in notes.values() if n.get("text", "").strip()),
                               info=info, v=v, audio=info.get("audio"),
                               script=script.read_text("utf-8") if script.is_file() else "",
                               prev_day=days[i - 1] if i > 0 else None,
                               next_day=days[i + 1] if i + 1 < len(days) else None)

    def _check_post():
        tok = request.headers.get("X-CSRF") or request.form.get("csrf") or (request.get_json(silent=True) or {}).get("csrf")
        if tok != app.config["CSRF"]:
            abort(403)
        origin = request.headers.get("Origin", "")
        if origin and not origin.startswith(("http://127.0.0.1", "http://localhost")):
            abort(403)

    @app.route("/api/commentary/<day>", methods=["POST"])
    def save_commentary(day):
        _check_post()
        if not DAY_RE.match(day) or not (P["briefings"] / f"{day}.md").is_file():
            abort(404)
        body = request.get_json(silent=True) or {}
        key, text = str(body.get("key", "")), str(body.get("text", ""))
        if not notesmod.KEY_RE.match(key) or len(text) > 20000:
            abort(400)
        n = notesmod.save(root, day, key, text, str(body.get("run_id", ""))[:40], str(body.get("title", "")))
        return jsonify({"ok": True, "updated": n["updated"]})

    @app.route("/briefings/<day>/mailout")
    def mailout(day):
        if not DAY_RE.match(day) or not (P["briefings"] / f"{day}.md").is_file():
            abort(404)
        md = notesmod.mailout((P["briefings"] / f"{day}.md").read_text("utf-8"), notesmod.load(root, day)["notes"], day)
        if request.args.get("raw"):
            return md, 200, {"Content-Type": "text/plain; charset=utf-8"}
        return render_template("mailout.html", day=day, md=md, html=render_markdown_safely(md))

    @app.route("/voices")
    def voices_page():
        vdir = P["briefings"] / "voice-samples"
        files = sorted(f.name for f in vdir.glob("*.mp3")) if vdir.exists() else []
        cfg_voice = (cfg.get("audio") or {})
        return render_template("voices.html", files=files, current=f"{cfg_voice.get('engine', '')}:{cfg_voice.get('voice', '')}")

    @app.route("/api/voice", methods=["POST"])
    def set_voice():
        _check_post()
        from pipeline import settings
        choice = (request.get_json(silent=True) or {}).get("voice", "") or request.form.get("voice", "")
        engine, _, voice = choice.partition(":")
        sample = P["briefings"] / "voice-samples" / f"{engine}-{voice or 'default'}.mp3"
        if engine not in ("kokoro", "say") or not sample.is_file():
            abort(400)
        cpath = root / "config.yaml"
        settings.set_value(cpath, "audio", "engine", engine)
        if engine == "kokoro":
            settings.set_value(cpath, "audio", "voice", voice)
            from pipeline import tuning               # the active profile's voice is what the run uses
            live = yaml.safe_load(cpath.read_text("utf-8")) or {}
            prof = tuning.load(root, tuning.active_name(live))
            prof["audio"]["voice"] = voice
            tuning.save(root, prof)
            subprocess.run(["git", "add", "profiles"], cwd=root, capture_output=True)
        else:
            settings.set_value(cpath, "audio", "say_voice", "" if voice == "default" else voice)
        cfg.setdefault("audio", {}).update({"engine": engine, "voice": voice} if engine == "kokoro" else {"engine": engine})
        subprocess.run(["git", "commit", "-q", "-m", f"config: voice {choice} (chosen in dashboard)", "--", "config.yaml", "profiles"],
                       cwd=root, capture_output=True)
        return redirect(url_for("voices_page"))

    @app.route("/voices/<name>")
    def voice_file(name):
        from flask import send_file
        f = P["briefings"] / "voice-samples" / name
        if "/" in name or ".." in name or not name.endswith(".mp3") or not f.is_file():
            abort(404)
        return send_file(f, mimetype="audio/mpeg")

    @app.route("/briefings/<day>.mp3")
    def briefing_audio(day):
        from flask import send_file
        f = P["briefings"] / f"{day}.mp3"
        if not DAY_RE.match(day) or not f.is_file():
            abort(404)
        return send_file(f, mimetype="audio/mpeg")

    # ---------- sources queue ----------
    def _sources_commit(msg):
        from pipeline.archive import Archive
        if cfg.get("archive", {}).get("git_commit", True):
            Archive(root, paths).git_commit(msg, paths=("data/sources", "sources_managed.yaml",
                                                        paths.get("sources", "sources.yaml")))

    @app.route("/api/sources/<sid>/<op>", methods=["POST"])
    def source_decision(sid, op):
        _check_post()
        from pipeline import suggest
        if not SID_RE.match(sid) or op not in ("accept", "deny", "reconsider"):
            abort(404)
        run_cfg = yaml.safe_load((root / "config.yaml").read_text("utf-8")) or {}
        try:
            if op == "accept":
                urls = request.form.getlist("url") if request.form.get("picked") else None
                s = suggest.accept(root, run_cfg, sid, log=lambda *a: None, urls=urls)
            elif op == "deny":
                s = suggest.deny(root, sid, request.form.get("reason", "")[:200])
            else:
                s = suggest.reconsider(root, sid)
        except KeyError:
            abort(404)
        _sources_commit(f"sources: {op} {s['name']} ({s['status']}, dashboard)")
        return redirect(url_for("sources_page") + "#queue")

    @app.route("/api/sources/remove", methods=["POST"])
    def source_remove():
        _check_post()
        from pipeline import suggest
        url = request.form.get("url", "")
        try:
            suggest.remove_source(root, cfg, url, request.form.get("reason", "")[:200])
        except KeyError:
            abort(404)
        _sources_commit(f"sources: removed {url} (dashboard)")
        return redirect(url_for("sources_page"))

    @app.route("/api/sources/restore", methods=["POST"])
    def source_restore():
        _check_post()
        from pipeline import suggest
        suggest.restore_source(root, request.form.get("url", ""))
        _sources_commit("sources: restored a removed URL (dashboard)")
        return redirect(url_for("sources_page") + "#removed")

    # ---------- actions ----------
    @app.route("/actions/<name>", methods=["POST"])
    def do_action(name):
        if request.form.get("csrf") != app.config["CSRF"]:
            abort(403)
        origin = request.headers.get("Origin", "")
        if origin and not origin.startswith(("http://127.0.0.1", "http://localhost")):
            abort(403)
        if name not in ACTIONS and name != "restart-dashboard":
            abort(404)
        back_ok = ("/control", "/", "/sources", "/tuning", "/record", "/briefings", "/subscribers")
        back = request.form.get("back", "")
        back = back if back in back_ok or __import__("re").match(r"^/briefings/\d{4}-\d{2}-\d{2}$", back) or \
            back.startswith("/tuning?profile=") else "/"
        if name == "restart-dashboard":
            from pipeline import service
            ok = service.restart_dashboard_detached()
            return render_template("restarting.html", ok=ok)
        cmd = list(ACTIONS[name])
        if name in DAY_ACTIONS:
            day = request.form.get("day", "")
            if not DAY_RE.match(day):
                abort(400)
            cmd.append(day)
        if name == "find-source":
            who = " ".join(request.form.get("name", "").split())[:80]
            note = " ".join(request.form.get("note", "").split())[:300]
            if not who or who.startswith("-"):
                abort(400)
            cmd += [who] + ([note] if note and not note.startswith("-") else [])
        if name == "preview":
            from pipeline import tuning
            day, prof = request.form.get("day", ""), request.form.get("profile", "")
            if not DAY_RE.match(day) or prof not in tuning.names(root):
                abort(400)
            cmd += [day, "--profile", prof]
        if name == "dive":
            day, key = request.form.get("day", ""), request.form.get("key", "")
            if not DAY_RE.match(day) or not __import__("re").match(r"^[0-9a-f]{12}$", key):
                abort(400)
            cmd += [day, key]
        if name == "recheck-source":
            sid = request.form.get("id", "")
            if not SID_RE.match(sid):
                abort(400)
            cmd.append(sid)
        st = action_status()
        if st and st["running"]:
            return redirect(back)
        P["logs"].mkdir(exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
        log = P["logs"] / f"action-{name}-{stamp}.log"
        fh = log.open("w", encoding="utf-8")
        state.update(proc=subprocess.Popen(cmd, cwd=root, stdout=fh, stderr=subprocess.STDOUT,
                                           env={**os.environ, "PYTHONUNBUFFERED": "1"}),
                     action=name, started=stamp, log=str(log.relative_to(root)))
        return redirect(back)

    @app.route("/control")
    def control():
        from pipeline import service
        s = service.all_status(root, cfg)
        last = runs()[0] if runs() else None
        days = briefings_list()
        size = sum(f.stat().st_size for f in (root / "data").rglob("*") if f.is_file()) if (root / "data").exists() else 0
        remotes = subprocess.run(["git", "remote", "-v"], cwd=root, capture_output=True, text=True).stdout
        pc = cfg.get("publish", {})
        return render_template("control.html", s=s, last=last, latest_day=days[0] if days else "",
                               archive_mb=round(size / 1e6, 1), git=git_head(), backup_remote=("origin" in remotes),
                               cfg_archive=cfg.get("archive", {}), publish=pc,
                               podcast_url=(pc.get("site_url", "").rstrip("/") + "/podcast.xml") if pc.get("site_url") else "",
                               voice=(cfg.get("audio") or {}).get("voice", ""))

    @app.route("/actions/output")
    def action_output():
        st = action_status()
        text = ""
        if st and st["log"]:
            p = root / st["log"]
            text = p.read_text("utf-8", errors="replace")[-6000:] if p.exists() else ""
        return render_template("_action.html", st=st, text=text)

    from dashboard import explore
    explore.register(app, root, cfg, P, _check_post, render_markdown_safely, DAY_RE)
    from dashboard import readers                  # engagement first (Steven, 12-14)
    readers.register(app, root)
    from dashboard import room as roompage          # the situation room (Steven, 12-20)
    roompage.register(app, root, cfg)
    return app


def main(port: int | None = None):
    """Start the dashboard under the shared localhost agreement (pipeline/localport.py): our block 8770-8779,
    127.0.0.1 only, one copy at a time (an older copy of this project is replaced), registry line kept."""
    import atexit
    import signal
    from pipeline import localport as lp
    if port is not None and not lp.in_block(port):
        print(f"{lp.PROJECT}: port {port} is outside this project's block {lp.FIRST}-{lp.LAST}; using the block")
        port = None
    try:
        lp.ensure_registry(str(ROOT))
        freed = lp.replace_old()
        chosen = lp.choose(freed or port)
    except lp.PortsBusy as e:
        print(e)
        sys.exit(1)
    app = create_app()
    app.config["PORT"] = chosen
    lp.write_state(chosen)
    atexit.register(lp.clear_state, os.getpid())
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))      # a stop request is a clean exit: atexit runs
    print(f"{lp.PROJECT} running at http://127.0.0.1:{chosen}/", flush=True)
    app.run(host="127.0.0.1", port=chosen, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
