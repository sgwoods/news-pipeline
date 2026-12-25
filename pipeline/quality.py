"""Daily quality scorecard: what code can measure about each edition, against the format spec's targets.

    ./np quality [DAY | all]      -> data/quality/<day>.json (+ a table)
    dashboard /quality            -> scorecard by day, trends, Steven's 1-5 rating and readers' ratings

Measured from files already written (briefing, script, briefings log, run log): nothing here calls a model.
Human judgement comes in as ratings: Steven's from the dashboard or the terminal and readers' from replies that
start with a number 1-5 (data/ratings.jsonl, feedback.py), plus one-click stars in the email and on the site
(data/ratings-stars.jsonl, pulled from the mail script by pull_stars). Stars from Steven's own addresses count as
his rating; anonymous site stars are reported separately and never count toward the breakpoint.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

DIR = "data/quality"
RATINGS = "data/ratings.jsonl"
STARS = "data/ratings-stars.jsonl"           # replaced on every pull: the script's ratings tab is the record
# "Must reads naming an opening" (quality push 12-15, item 3). The 11-14 to 12-15 archive failed the old check on 12
# of 30 days, but by hand about 55% of Must reads named an opening: the old word list read only Our read, and missed
# "gain", "favours", "rewards", "cut ... cost", "more room", "a niche for", "now have a ...". Hand-labelled lines from
# those editions are in tests/test_opportunity.py. Bare "wedge", "lifts", "buyers" and "leverage" are left out: the
# archive uses them for risks as often as for openings ("seat-priced UI wedges look weaker").
OPPORTUNITY = re.compile(
    r"\b(?:helps?|opening|opens|opportunit\w*|tailwind|(?<!reported )winners?|wins?|benefit\w*|advantage|upside|"
    r"buy signal|room for|more room|cheaper for|gets? (?:\d+% )?cheaper|good news for|"
    r"(?<!a )(?<!modest )(?<!capability )gain(?:s|ed)?|favou?r(?:s|ed)?|(?<!-)rewards?(?!-)|in (?:their|its) favou?r|"
    r"a niche for|market for|creates? (?:\w+ ){0,2}(?:demand|opening|market|room)|"
    r"(?:a|the|steadier|strong(?:er)?|acquirable|new) wedge|acquir(?:er|able)|strategic buyer|now ha(?:ve|s) an?|"
    r"cuts? (?:\w+[- ]){0,3}(?:costs?|bills?|spend)|shrinks? (?:\w+ ){0,2}(?:lists?|costs?|bills?)|"
    r"keeps? (?:that|the) saving|margins? widen|widen\w* (?:\w+[' ]+){0,2}margins?|lifts? (?:\w+[' ]+){0,3}margins?)\b",
    re.I)
OPPORTUNITY_TARGET = 0.5        # half the Must reads (was a quarter of Our reads; Steven to confirm, 12-15)
DIRECTIVE = re.compile(r"(?:^|[.!?:]\s+)(Ask|Stop|Treat|Don't|Do not|Require|Demand|Insist|Get|Avoid|Make sure|Push|Discount|Accept|"
                       r"Refuse|Reject|Press|Make|Check|Verify|Watch for|Wait for)\b")
VERDICT = re.compile(r"\*\*(?:Evidence check|Critical pass):\*\* (Holds|Mixed|Overstated|Unsupported|Unverified|Too early|Reported|Self-reported|Single source)\b")

MIN_MINUTES, MAX_MINUTES = 6.4, 10.0       # the spec's window for the briefing episode (weekly review 12-25, #4)

# (key, label, target text, test)
TARGETS = [
    ("privacy", "Privacy gate", "pass", lambda v: v == "pass"),
    ("personal_links", "Personal links in copy", "0", lambda v: v == 0),
    ("words", "Written words", "900–1,300 (cap 1,500)", lambda v: 900 <= v <= 1500),
    ("must", "Must read", "≤5", lambda v: v <= 5),
    ("worth", "Worth knowing", "≤5", lambda v: v <= 5),
    ("brief", "In brief", "≤8", lambda v: v <= 8),
    ("must_grounded", "Must read with primary/report/test", "all", lambda v: v is None or v >= 1.0),
    ("critical_share", "Critiques overstated + unsupported", "15–40%", lambda v: v is None or 0.15 <= v <= 0.40),
    ("opportunity_share", "Must reads naming an opening (Our read or For early-stage)", "≥50%",
     lambda v: v is None or v >= OPPORTUNITY_TARGET),
    ("aggregator_link_share", "Links to aggregators/social", "≤30%", lambda v: v is None or v <= 0.30),
    ("quotes_removed", "Quotes not found in sources (left in the sent edition)", "0", lambda v: v in (None, 0)),
    ("directive", "Directive phrasing (Ask…, Stop…, Treat…)", "0", lambda v: v in (None, 0)),
    ("minutes", "Episode length", "6.4–10 min", lambda v: v is None or MIN_MINUTES <= v <= MAX_MINUTES),
    ("script_problems", "Script sections rewritten/left out", "0", lambda v: v in (None, 0)),
    ("number_issues", "Numbers that don't add up (pipeline/numbers.py)", "0", lambda v: v in (None, 0)),
    ("untraced", "Figures in no source (left in the sent edition)", "0", lambda v: v in (None, 0)),
    ("headline_verdict", "Headlines and summaries against their own evidence check", "0", lambda v: v in (None, 0)),
    ("long_sents", "Written sentences over 35 words, line by line (pipeline/written.py)", "≤10%",
     lambda v: v is None or v <= 10),
    ("link_problems", "Empty, unlinked or duplicate links", "0", lambda v: v in (None, 0)),
    ("stock_phrases", "Stock phrases repeated from the last 7 scripts (scriptcraft.py)", "0", lambda v: v in (None, 0)),
    ("chart_of_day", "Chart of the day: sourced and linked", "ok", lambda v: v in (None, "ok")),
    ("ledger_flags", "Cross-day contradictions / restatements (ledger.py)", "0", lambda v: v in (None, 0)),
    ("same_edition", "Contradictions inside the edition (consistency.same_edition)", "0", lambda v: v in (None, 0)),
    ("junk_links", "Junk or stale-dated source links shown to readers (linkhygiene.py)", "0",
     lambda v: v in (None, 0)),
    ("lead_diversity_7d", "Lead diversity (7 days): leads by the most frequent company (diversity.py)", "≤3 of 7",
     lambda v: v is None or v <= 3),
    ("lead_original_7d", "Leads citing a primary source or direct report (7 days)", "≥50%",
     lambda v: v is None or v >= 0.5),
]


def _rows(p: Path) -> list:
    out = []
    if p.exists():
        for ln in p.read_text("utf-8").splitlines():
            try:
                out.append(json.loads(ln))
            except json.JSONDecodeError:
                pass
    return out


def _section(md: str, name: str) -> str:
    m = re.search(rf"(?ms)^## {re.escape(name)}\n(.*?)(?=^## |\Z)", md)
    return m.group(1) if m else ""


def must_pairs(md: str) -> list:
    """Must read stories -> [{n, read, early}]: the Our read and For early-stage lines of each, "" when absent."""
    out = []
    for b in re.split(r"(?m)^### ", _section(md, "Must read"))[1:]:
        m = re.match(r"(\d+)\.", b)
        r = re.search(r"\*\*Our read:\*\* (.+)", b)
        e = re.search(r"\*\*For early-stage:\*\* (.+)", b)
        out.append({"n": int(m.group(1)) if m else len(out) + 1, "read": r.group(1).strip() if r else "",
                    "early": e.group(1).strip() if e else ""})
    return out


def names_opening(pair: dict) -> bool:
    """The Our read or the For early-stage line names who gains, a category it opens or a cost that falls."""
    return bool(OPPORTUNITY.search(pair.get("read", "")) or OPPORTUNITY.search(pair.get("early", "")))


def opportunity_share(md: str):
    """Share of Must reads (with an Our read or For early-stage line) whose pair names an opening; None if none."""
    pairs = [p for p in must_pairs(md) if p["read"] or p["early"]]
    return (sum(1 for p in pairs if names_opening(p)) / len(pairs)) if pairs else None


def _untraced(root: Path, day: str):
    runs = [r for r in _rows(root / "data" / "runs.jsonl") if r.get("day") == day
            and ((r.get("stages") or {}).get("write") or {}).get("factcheck")]
    if not runs:
        return None
    fc = runs[-1]["stages"]["write"]["factcheck"]
    return len(fc.get("cut") or []) + len(fc.get("flagged") or [])


def _written(md: str) -> dict:
    """Long sentences counted line by line, and link problems (pipeline/written.py, 12-15)."""
    try:
        from .written import link_problems, long_sentences
        long_, n = long_sentences(md)
        return {"long_sents": round(100 * long_ / n) if n else None, "link_problems": link_problems(md)}
    except Exception:  # noqa: BLE001
        return {"long_sents": None, "link_problems": None}


def _fidelity(root: Path, day: str, last: dict) -> dict:
    """What the pre-send gates left in the edition, and what they cut (pipeline/fidelity.py, headcheck.py; 12-15).
    Before the gate ran (or without its record), the old counts: quotes the save step changed, figures the write
    stage cut or flagged."""
    from . import fidelity, headcheck
    fg, hc = fidelity.load(root, day), headcheck.load(root, day)
    out = {"quotes_removed": last.get("quotes_removed"), "untraced": _untraced(root, day), "headline_verdict": None}
    if fg:
        q, f = fg.get("quotes") or {}, fg.get("figures") or {}
        out.update({"quotes_removed": len(q.get("left") or []), "untraced": len(f.get("flagged") or []),
                    "quotes_cut": len(q.get("cut") or []) + len(q.get("unquoted") or []),
                    "figures_cut": len(f.get("cut") or [])})
    if hc and (hc.get("checked") or not hc.get("unchecked")):
        out.update({"headline_verdict": len(hc.get("held") or []), "headlines_fixed": len(hc.get("fixed") or [])})
    return out


def _chart_of_day(md: str):
    """Days with a chart of the day (pipeline/chartday.py): "ok" when it has a public image with alt text, a credit
    with a link and a related story in the edition, else what it lacks. None on days without one."""
    try:
        from .chartday import problems
        p = problems(md)
    except Exception:  # noqa: BLE001
        return None
    if p is None:
        return None
    return "ok" if not p else "; ".join(p)


def _same_edition(md: str):
    """Lines that deny what their own item's What happened says (critic 12-19); flag only, never cuts."""
    try:
        from .consistency import same_edition
        return len(same_edition(md))
    except Exception:  # noqa: BLE001
        return None


def _link_hygiene(root: Path, cfg: dict, md: str, day: str) -> dict:
    """Junk links and undated stale links left in the edition (critic 12-19); what the pass changed, for the record."""
    try:
        from . import linkhygiene as lh
        p = lh.problems(md, day, lh.max_days(cfg))
        a = lh.load(root, day)
        return {"junk_links": len(p), "junk_link_list": p[:10],
                "link_hygiene_changes": {k: len(a.get(k) or []) for k in ("replaced", "dropped", "stale", "unlinked")}
                if a else None}
    except Exception:  # noqa: BLE001 - a measurement never breaks the scorecard
        return {}


def _number_issues(md: str):
    try:
        from .numbers import check
        return len(check(md))
    except Exception:  # noqa: BLE001
        return None


def privacy_check(root: Path, cfg: dict, texts: list) -> tuple:
    """(status, details): private names or personal links anywhere in the public copy -> fail."""
    from . import stages
    from .links import _MDLINK, personal, personal_addresses
    details = []
    names = stages.private_names()
    for t in texts:
        _, hits = stages.scrub_private(t, names, stages.allowed_names(names, []))
        details += [f"private name: {h}" for h in hits]
        details += [f"personal link: {u[:60]}" for _, u in _MDLINK.findall(t) if personal(u, cfg)]
        details += [f"address: {a}" for a in personal_addresses(cfg) if "@" in a and a in t.lower()]
        from .links import DISCLOSURE_FLAG
        details += [f"owner or board-seat mention: {m.group(0)[:40]}" for m in DISCLOSURE_FLAG.finditer(t)][:3]
    return ("fail" if details else "pass"), sorted(set(details))[:10]


def mp3_minutes(path: Path):
    """The real length of an MP3 in minutes (ffprobe), or None when the file or the tool is missing."""
    import subprocess
    try:
        if not Path(path).is_file():
            return None
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30)
        return round(float(r.stdout.strip()) / 60, 1)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def episode_minutes(root: Path, cfg: dict, day: str, runs: list | None = None):
    """The briefing episode's minutes: the MP3's own duration first (the run record's figure is null on days whose
    last audio record is a 'pending' remaster, 12-25 review #4), else the latest run record that has one."""
    bdir = Path(root) / (cfg.get("paths") or {}).get("briefings", "briefings")
    m = mp3_minutes(bdir / f"{day}.mp3")
    if m is not None:
        return m
    for r in reversed(runs or []):
        v = ((r.get("stages") or {}).get("audio") or {}).get("minutes")
        if v:
            return v
    return None


def length_problem(minutes) -> str:
    """'' when the episode is inside the window (or unknown), else a sentence saying how far outside."""
    if minutes is None:
        return ""
    if minutes < MIN_MINUTES:
        return f"the episode runs {minutes:g} minutes, under the {MIN_MINUTES:g}-minute floor"
    if minutes > MAX_MINUTES:
        return f"the episode runs {minutes:g} minutes, over the {MAX_MINUTES:g}-minute cap"
    return ""


def alert_length(cfg: dict, day: str, minutes, notify=None, log=print) -> str:
    """Tell Steven's phone when the episode is outside 6.4-10 minutes. Never blocks the send. -> the problem text."""
    why = length_problem(minutes)
    if not why:
        return ""
    log(f"length: {day}: {why}")
    try:
        if notify is None:
            from . import ntfy
            notify = lambda title, text: ntfy.notify(cfg, title, text)   # noqa: E731
        notify(f"AI Briefing {day} length", why[0].upper() + why[1:])
    except Exception:  # noqa: BLE001 - an alert never stops the edition
        pass
    return why


def score_day(root: Path, cfg: dict, day: str) -> dict | None:
    from .profiles import profile, host
    bdir = root / cfg.get("paths", {}).get("briefings", "briefings")
    f = bdir / f"{day}.md"
    if not f.exists():
        return None
    md = f.read_text("utf-8")
    script = (bdir / f"{day}.script.md").read_text("utf-8") if (bdir / f"{day}.script.md").exists() else ""
    log = [b for b in _rows(root / "data" / "briefings.jsonl") if b.get("day") == day]
    last = log[-1] if log else {}
    runs = [r for r in _rows(root / "data" / "runs.jsonl") if r.get("day") == day and (r.get("stages") or {}).get("audio")]
    audio = (runs[-1]["stages"]["audio"] if runs else {}) or {}
    crit_runs = [r for r in _rows(root / "data" / "runs.jsonl") if r.get("day") == day
                 and ((r.get("stages") or {}).get("critique") or {}).get("verdicts")]
    cv = crit_runs[-1]["stages"]["critique"]["verdicts"] if crit_runs else {}

    must = len(re.findall(r"^### ", _section(md, "Must read"), re.M))
    worth = len(re.findall(r"^- ", _section(md, "Worth knowing"), re.M))
    brief = len(re.findall(r"^- ", _section(md, "In brief"), re.M))
    verdicts = VERDICT.findall(md)
    crit = sum(1 for v in verdicts if v in ("Overstated", "Unsupported"))
    judged_md = sum(1 for v in verdicts if v not in ("Unverified", "Too early", "Reported", "Self-reported", "Single source"))
    judged_cv = sum(n for k, n in cv.items() if k != "unverified")
    reads = re.findall(r"\*\*Our read:\*\* (.+)", md)
    voiced = reads + re.findall(r"\*\*The (?:AGI-forward|AI-realist|market|policy) view:\*\* (.+)", md) \
        + re.findall(r"\*\*The day in brief\.\*\* (.+)", md)
    directive = sum(len(DIRECTIVE.findall(t)) for t in voiced)
    from .links import _MDLINK
    urls = [u for _, u in _MDLINK.findall(md)]
    weak = sum(1 for u in urls if profile({"url": u, "person": ""})["kind"] in ("aggregator", "social"))
    bal = last.get("balance") or {}
    privacy, pdetails = privacy_check(root, cfg, [md, script])
    from .links import personal
    plinks = sum(1 for u in urls if personal(u, cfg))
    errs = [e for e in (audio.get("errors") or []) if "script" in str(e)]
    v = {
        "privacy": privacy, "personal_links": plinks, "words": len(md.split()),
        "must": must, "worth": worth, "brief": brief,
        "must_grounded": (bal["must_grounded"] / bal["must"]) if bal.get("must") else None,
        # headline-only items ("unverified") were not judged, so they are not in the share either way
        "critical_share": ((cv.get("overstated", 0) + cv.get("unsupported", 0)) / judged_cv) if judged_cv
        else ((crit / judged_md) if judged_md else None),
        "headline_only": (cv.get("unverified", 0) if cv else sum(1 for x in verdicts if x == "Unverified")),
        "opportunity_share": opportunity_share(md),
        "aggregator_link_share": (weak / len(urls)) if urls else None,
        "directive": directive,
        "minutes": episode_minutes(root, cfg, day, runs) or audio.get("minutes"), "script_problems": len(errs) if audio else None,
        "number_issues": _number_issues(md),
        "same_edition": _same_edition(md),
        **_link_hygiene(root, cfg, md, day),
        **_fidelity(root, day, last),
        **_written(md),
        "chart_of_day": _chart_of_day(md),
    }
    from .scriptcraft import stock_repeats
    v["stock_phrases"], v["stock_phrase_list"] = stock_repeats(bdir, day)
    from .ledger import flags as _ledger_flags
    v["ledger_flags"] = _ledger_flags(root, day)
    try:                                         # selection diversity over the 7 days ending DAY (quality bundle 1)
        from .diversity import week_metrics
        w = week_metrics(root, day, cfg) or {}
        v["lead_diversity_7d"], v["lead_top_entity"] = w.get("lead_top_count"), w.get("lead_top_entity")
        v["lead_original_7d"] = w.get("lead_original_share")
    except Exception:  # noqa: BLE001 - a measurement never breaks the scorecard
        pass
    checks = [{"key": k, "label": lab, "target": tgt, "value": v.get(k), "ok": bool(test(v.get(k)))}
              for k, lab, tgt, test in TARGETS if v.get(k) is not None or k in ("must_grounded", "critical_share")]
    ratings = sorted((r for r in _rows(root / RATINGS) + _rows(root / STARS) if r.get("day") == day),
                     key=lambda r: str(r.get("at") or ""))
    steven = [r["score"] for r in ratings if r.get("who") == "steven"]
    by_reader = {}                               # one vote per reader per day: the latest
    for r in ratings:
        if r.get("who") not in ("steven", "web"):
            by_reader[r.get("id") or r.get("who")] = r["score"]
    readers = list(by_reader.values())
    web = [r["score"] for r in ratings if r.get("who") == "web"]
    out = {"day": day, "at": dt.datetime.now().isoformat(timespec="seconds"), "values": v, "checks": checks,
           "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "privacy_details": pdetails,
           "verdicts": {x: verdicts.count(x) for x in ("Holds", "Mixed", "Overstated", "Unsupported", "Unverified")},
           "balance": bal, "rating_steven": steven[-1] if steven else None,
           "rating_readers": (round(sum(readers) / len(readers), 1) if readers else None), "n_reader_ratings": len(readers),
           "rating_web": (round(sum(web) / len(web), 1) if web else None), "n_web_ratings": len(web)}
    try:                                         # craft (2026-11-03): pace, paragraphs, long sentences, repeats; kept
        from . import craft                      # apart from passed/total so the scorecard trend stays comparable
        m = craft.ours(root, cfg, day)
        out["craft"] = {"metrics": m, "checks": [{"key": k, "label": lab, "ok": bool(ok), "value": val}
                                                  for k, lab, ok, val in craft.checks(m)]}
    except Exception as e:  # noqa: BLE001 - a craft measurement never breaks the scorecard
        out["craft"] = {"error": f"{type(e).__name__}: {e}"[:160]}
    try:                                         # mini-critic (12-15): the local model's daily score; informational, never in
        from . import minicritic                 # passed/total (written after the send, so it may arrive later)
        mc = minicritic.load(root, day)
        out["info"] = [minicritic.info(mc)] if mc.get("status") == "ok" else []
    except Exception:  # noqa: BLE001
        out["info"] = []
    p = root / DIR / f"{day}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return out


def load_all(root: Path) -> list:
    out = []
    for p in sorted((root / DIR).glob("????-??-??.json"), reverse=True):
        try:
            out.append(json.loads(p.read_text("utf-8")))
        except (OSError, json.JSONDecodeError):
            pass
    return out


def pull_stars(root: Path, cfg: dict) -> int:
    """Fetch the star ratings from the mail script into data/ratings-stars.jsonl -> rows. Needs email.ratings."""
    from . import mailer
    if not mailer.ecfg(cfg).get("ratings"):
        return 0
    rows = []
    for r in mailer.ratings(cfg):
        try:
            sc = int(r.get("score"))
        except (TypeError, ValueError):
            continue
        if not (1 <= sc <= 5) or not re.match(r"^\d{4}-\d{2}-\d{2}$", str(r.get("day", ""))[:10]):
            continue
        who = r.get("who") if r.get("who") in ("steven", "reader", "web") else "web"
        at = str(r.get("at") or "")
        try:                                     # the script stamps UTC; local ratings are local time
            at = dt.datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone().replace(tzinfo=None) \
                .isoformat(timespec="seconds")
        except ValueError:
            pass
        rows.append({"day": str(r["day"])[:10], "score": sc, "who": who, "id": str(r.get("id") or "")[:16],
                     "note": str(r.get("note") or "")[:600], "at": at, "src": "stars"})
    p = root / STARS
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), "utf-8")
    return len(rows)


def add_rating(root: Path, day: str, score: int, who: str = "steven", note: str = "") -> dict:
    if not (1 <= int(score) <= 5):
        raise ValueError("score must be 1-5")
    row = {"day": day, "score": int(score), "who": who, "note": note[:300],
           "at": dt.datetime.now().isoformat(timespec="seconds")}
    p = root / RATINGS
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def fmt(v) -> str:
    if v is None:
        return "–"
    if isinstance(v, float) and v <= 1.0 and not isinstance(v, bool):
        return f"{v:.0%}"
    return str(v)
